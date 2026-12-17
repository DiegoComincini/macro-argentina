"""Descarga las series macroeconómicas de Argentina y genera los archivos del dashboard.

Salidas (todas en docs/data/):
  series/<clave>.csv   historia completa de cada serie (fecha, valor)
  diario.csv           tabla ancha con las series diarias (una columna por variable)
  mensual.csv          tabla ancha mensual: series mensuales + promedios mensuales de las diarias + derivadas
  catalogo.csv         qué es cada columna, unidad, fuente y último dato
  dashboard.json       lo que lee la página web

Si una fuente falla, se conserva la historia ya guardada: la base nunca se pierde.
"""
from __future__ import annotations

import json
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd
import requests
import urllib3

urllib3.disable_warnings()

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "data"
SERIES_DIR = OUT / "series"
START = "2003-01-01"

S = requests.Session()
S.headers["User-Agent"] = "Mozilla/5.0 (macro-argentina-dashboard)"


def get(url, params=None, verify=True, tries=3):
    last = None
    for i in range(tries):
        try:
            r = S.get(url, params=params, timeout=90, verify=verify)
            r.raise_for_status()
            return r
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(3 * (i + 1))
    raise last


# ---------------------------------------------------------------- fuentes
def src_datosgob(sid: str, factor: float = 1.0) -> pd.Series:
    """API de Series de Tiempo de datos.gob.ar (INDEC, BCRA, Economía)."""
    r = get(
        "https://apis.datos.gob.ar/series/api/series/",
        {"ids": sid, "limit": 5000, "start_date": START, "format": "json", "metadata": "none"},
    )
    rows = r.json()["data"]
    s = pd.Series({pd.Timestamp(d): v for d, v in rows}, dtype="float64")
    return s.dropna() * factor


def src_bcra(var_id: int) -> pd.Series:
    """API de Estadísticas Monetarias del BCRA (v4, con respaldo en v3)."""
    out = {}
    first_year = int(START[:4])
    for ver in ("v4.0", "v3.0"):
        base = f"https://api.bcra.gob.ar/estadisticas/{ver}/monetarias/{var_id}"
        try:
            for y in range(first_year, date.today().year + 1):
                desde, hasta = f"{y}-01-01", min(f"{y}-12-31", date.today().isoformat())
                offset = 0
                while True:
                    j = get(base, {"desde": desde, "hasta": hasta, "limit": 3000, "offset": offset}, verify=False).json()
                    res = j.get("results", [])
                    pts = []
                    for item in res:
                        if "detalle" in item:
                            pts.extend(item["detalle"])
                        else:
                            pts.append(item)
                    for p in pts:
                        out[pd.Timestamp(p["fecha"])] = p["valor"]
                    if len(pts) < 3000:
                        break
                    offset += 3000
            if out:
                break
        except Exception as e:  # noqa: BLE001
            print(f"    BCRA {ver} var {var_id}: {e}")
    if not out:
        raise RuntimeError(f"BCRA var {var_id} sin datos")
    return pd.Series(out, dtype="float64").sort_index()


def src_dolar(casa: str) -> pd.Series:
    """Cotización de venta: historia de argentinadatos.com + dato del día de dolarapi.com."""
    j = get(f"https://api.argentinadatos.com/v1/cotizaciones/dolares/{casa}").json()
    s = pd.Series({pd.Timestamp(x["fecha"]): x["venta"] for x in j}, dtype="float64")
    try:
        hoy = get(f"https://dolarapi.com/v1/dolares/{casa}").json()
        f = pd.Timestamp(hoy["fechaActualizacion"][:10])
        s.loc[f] = float(hoy["venta"])
    except Exception as e:  # noqa: BLE001
        print(f"    dolarapi {casa}: {e}")
    return s.sort_index()


def src_riesgo_pais(_=None) -> pd.Series:
    j = get("https://api.argentinadatos.com/v1/finanzas/indices/riesgo-pais").json()
    s = pd.Series({pd.Timestamp(x["fecha"]): x["valor"] for x in j}, dtype="float64")
    try:
        u = get("https://api.argentinadatos.com/v1/finanzas/indices/riesgo-pais/ultimo").json()
        s.loc[pd.Timestamp(u["fecha"])] = float(u["valor"])
    except Exception:  # noqa: BLE001
        pass
    return s.sort_index()


def src_yahoo(ticker: str, factor: float = 1.0) -> pd.Series:
    j = get(
        f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}",
        {"period1": int(pd.Timestamp(START).timestamp()), "period2": int(time.time()), "interval": "1d"},
    ).json()["chart"]["result"][0]
    ts = pd.to_datetime(j["timestamp"], unit="s").normalize()
    close = j["indicators"]["quote"][0]["close"]
    s = pd.Series(close, index=ts, dtype="float64").dropna() * factor
    s = s[~s.index.duplicated(keep="last")]
    return s[s.index >= START]


def src_merval(_=None) -> pd.Series:
    """Merval: historia de datos.gob.ar (hasta 2024) completada con Yahoo Finance."""
    partes = []
    for f in (lambda: src_yahoo("^MERV"), lambda: src_datosgob("169.1_MALVAL_0_0_6")):
        try:
            partes.append(f())
        except Exception as e:  # noqa: BLE001
            print(f"    merval: {e}")
    if not partes:
        raise RuntimeError("Merval sin datos")
    s = partes[0]
    for p in partes[1:]:
        s = s.combine_first(p)
    return s.sort_index()


def src_bono(ticker: str) -> pd.Series:
    j = get(f"https://data912.com/historical/bonds/{ticker}").json()
    return pd.Series({pd.Timestamp(x["date"]): x["c"] for x in j}, dtype="float64").sort_index()


def src_fci(_=None) -> pd.Series:
    """Patrimonio de FCI money market en pesos (millones).
    Hasta jul-2024: serie mensual de datos.gob.ar. Desde ago-2024: suma de los fondos
    publicados por argentinadatos (fin de cada mes y último día disponible)."""
    old = load_old("fci_mm")
    out = {}
    try:
        out.update(src_datosgob("171.3_FMERCADERO_0_0_18").to_dict())
    except Exception as e:  # noqa: BLE001
        print(f"    fci datos.gob.ar: {e}")

    def total(lista):
        if not isinstance(lista, list) or len(lista) < 80:  # día con datos incompletos
            return None
        pesos = [x for x in lista if not any(w in x["fondo"].lower() for w in ("dólar", "dolar", "usd", "u$s"))]
        # se descartan valores imposibles (errores de carga de más de $8 billones en un solo fondo)
        vals = [x.get("patrimonio") or 0 for x in pesos if (x.get("patrimonio") or 0) < 8e12]
        return sum(vals) / 1e6 if vals else None

    base = "https://api.argentinadatos.com/v1/finanzas/fci/mercadoDinero"
    # Los cortes históricos por fecha de argentinadatos mezclan fondos con datos viejos y
    # no son comparables; solo se usa el último dato publicado y la serie crece día a día.
    for fin_mes in []:
        if not old.empty and any(abs((d - fin_mes).days) <= 6 for d in old.index[old.index >= pd.Timestamp("2024-08-01")]):
            continue
        for k in range(6):
            d = fin_mes - pd.Timedelta(days=k)
            try:
                lista = get(f"{base}/{d:%Y/%m/%d}", tries=1).json()
            except Exception:  # noqa: BLE001
                lista = []
            v = total(lista) if isinstance(lista, list) else None
            if v:
                out[d] = v
                break
    try:
        lista = get(f"{base}/ultimo").json()
        v = total(lista)
        if v:
            out[pd.Timestamp(lista[0]["fecha"])] = v
    except Exception as e:  # noqa: BLE001
        print(f"    fci último: {e}")
    if not out:
        raise RuntimeError("FCI sin datos")
    return pd.Series(out, dtype="float64").sort_index()


SOURCES = {
    "datosgob": src_datosgob,
    "bcra": src_bcra,
    "dolar": src_dolar,
    "riesgo": src_riesgo_pais,
    "yahoo": src_yahoo,
    "merval": src_merval,
    "bono": src_bono,
    "fci": src_fci,
}

# ---------------------------------------------------------------- catálogo
# freq: D diaria, M mensual, Q trimestral, S semestral
# agg: cómo se pasa una diaria a mensual (mean = promedio del mes, last = fin de mes)
from indicadores import INDICADORES  # noqa: E402


# ---------------------------------------------------------------- utilidades
def load_old(key: str) -> pd.Series:
    p = SERIES_DIR / f"{key}.csv"
    if not p.exists():
        return pd.Series(dtype="float64")
    df = pd.read_csv(p, parse_dates=["fecha"])
    return df.set_index("fecha")["valor"].astype("float64")


def save(key: str, s: pd.Series):
    s = s.dropna().sort_index()
    s = s[~s.index.duplicated(keep="last")]
    s.rename("valor").rename_axis("fecha").to_frame().to_csv(SERIES_DIR / f"{key}.csv", date_format="%Y-%m-%d")


def to_month(s: pd.Series, how: str = "mean") -> pd.Series:
    if s.empty:
        return s
    g = s.resample("MS")
    if how == "sum":
        return g.sum(min_count=1).dropna()
    return (g.last() if how == "last" else g.mean()).dropna()


def fetch_all():
    data, status = {}, {}
    for ind in INDICADORES:
        k = ind["clave"]
        old = load_old(k)
        try:
            args = ind["args"] if isinstance(ind["args"], (list, tuple)) else [ind["args"]]
            new = SOURCES[ind["fuente"]](*args)
            if new.empty:
                raise RuntimeError("serie vacía")
            s = new.combine_first(old) if not old.empty else new
            status[k] = "ok"
            print(f"  OK   {k:24s} {len(new):6d} obs, último {new.index.max().date()}")
        except Exception as e:  # noqa: BLE001
            s = old
            status[k] = f"error: {str(e)[:120]}"
            print(f"  FAIL {k:24s} {e}")
        if not s.empty:
            s = s.sort_index()
            s = s[~s.index.duplicated(keep="last")]
            save(k, s)
        data[k] = s
    return data, status


def derive(data: dict[str, pd.Series]):
    """Variables calculadas a partir de las descargadas."""
    d, m = {}, {}
    ofi = data.get("tc_mayorista", pd.Series(dtype=float))
    for k in ("blue", "mep", "ccl"):
        x = data.get(f"tc_{k}", pd.Series(dtype=float))
        if not x.empty and not ofi.empty:
            b = (x / ofi.reindex(x.index, method="ffill") - 1) * 100
            d[f"brecha_{k}"] = b.dropna()

    ipc = data.get("ipc", pd.Series(dtype=float))
    if not ipc.empty:
        ipc = to_month(ipc, "last")
        # datos.gob.ar suele cargar el IPC días después que el INDEC; el BCRA lo carga el mismo día.
        # Se extiende el índice con la inflación mensual del BCRA para los meses que falten.
        bcra_m = to_month(data.get("ipc_bcra", pd.Series(dtype=float)), "last")
        for mes, v in bcra_m[bcra_m.index > ipc.index.max()].items():
            if mes == ipc.index.max() + pd.offsets.MonthBegin(1):
                ipc.loc[mes] = ipc.iloc[-1] * (1 + v / 100)
                print(f"  IPC {mes.date()} completado con dato del BCRA: {v}%")
        ipc = ipc.sort_index()
        data["ipc"] = ipc
        m["ipc_mensual"] = (ipc.pct_change() * 100).dropna()
        m["ipc_interanual"] = (ipc.pct_change(12) * 100).dropna()

        def real(key, newkey):
            x = data.get(key, pd.Series(dtype=float))
            if x.empty:
                return
            x = to_month(x, "last")
            r = (x / ipc).dropna()
            base = r.loc["2017-01-01"] if pd.Timestamp("2017-01-01") in r.index else r.iloc[0]
            m[newkey] = r / base * 100

        real("salarios", "salario_real")
        real("ripte", "ripte_real")

        def constantes(key, newkey):
            x = data.get(key, pd.Series(dtype=float))
            if x.empty:
                return None
            x = to_month(x, "last")
            r = (x * ipc.iloc[-1] / ipc.reindex(x.index)).dropna()
            if newkey:
                m[newkey] = r
            return r

        constantes("resultado_primario", "primario_real")
        constantes("resultado_financiero", "financiero_real")
        rec = constantes("recaudacion", None)
        if rec is not None and not rec.empty:
            m["recaudacion_real_ia"] = (rec.pct_change(12) * 100).dropna()

    rem = data.get("rem_12m", pd.Series(dtype=float))
    for tk in ("tasa_politica", "badlar", "tamar"):
        t = data.get(tk, pd.Series(dtype=float))
        if not t.empty and not rem.empty:
            tm, rm = to_month(t), to_month(rem, "last")
            m[f"{tk}_real"] = (((1 + tm / 100) / (1 + rm / 100) - 1) * 100).dropna()

    for k in ("base_monetaria", "m2", "depositos", "prestamos"):
        x = data.get(k, pd.Series(dtype=float))
        if not x.empty:
            xm = to_month(x, "mean")
            m[f"{k}_ia"] = (xm.pct_change(12) * 100).dropna()

    ex, im = data.get("exportaciones", pd.Series(dtype=float)), data.get("importaciones", pd.Series(dtype=float))
    if data.get("saldo_comercial", pd.Series(dtype=float)).empty and not ex.empty and not im.empty:
        m["saldo_comercial"] = (to_month(ex) - to_month(im)).dropna()

    emae = data.get("emae", pd.Series(dtype=float))
    if not emae.empty:
        e = to_month(emae, "last")
        m["emae_mensual"] = (e.pct_change() * 100).dropna()
    emae_o = data.get("emae_original", pd.Series(dtype=float))
    if not emae_o.empty:
        e = to_month(emae_o, "last")
        m["emae_interanual"] = (e.pct_change(12) * 100).dropna()

    extra_d, extra_m = derive_ampliado(data)
    d.update(extra_d)
    m.update(extra_m)
    return d, m


def derive_ampliado(data):
    """Consumo, ahorro, inversión, mercados y reservas netas."""
    import reservas_netas as rn

    d, m = {}, {}
    E = pd.Series(dtype=float)
    g = lambda k: data.get(k, E)  # noqa: E731
    ipc = to_month(g("ipc"), "last")

    def ia(x):
        return (x.pct_change(12) * 100).dropna()

    def real(x_m):
        """Serie mensual en pesos corrientes -> pesos del último mes con IPC."""
        if ipc.empty or x_m.empty:
            return E
        # para meses sin IPC publicado todavía se usa el último IPC disponible
        p = ipc.reindex(ipc.index.union(x_m.index)).ffill().reindex(x_m.index)
        return (x_m * ipc.iloc[-1] / p).dropna()

    def real_q(x_q):
        """Serie trimestral nominal -> variación interanual real (deflactada con IPC promedio del trimestre)."""
        if ipc.empty or x_q.empty:
            return E
        ipc_q = ipc.resample("QS").mean()
        r = (x_q.resample("QS").last() / ipc_q).dropna()
        return (r.pct_change(4) * 100).dropna()

    # ---- Consumo
    for k, nk in (("super_const", "super_ia"), ("mayoristas_const", "mayoristas_ia")):
        if not g(k).empty:
            m[nk] = ia(to_month(g(k), "last"))
    if not g("prest_personales").empty and not g("prest_tarjetas").empty:
        cons = (g("prest_personales") + g("prest_tarjetas").reindex(g("prest_personales").index, method="ffill")).dropna()
        d["credito_consumo"] = cons
        m["credito_consumo_real_ia"] = ia(real(to_month(cons, "last")))
    if not g("consumo_privado").empty:
        m["consumo_privado_real_ia"] = real_q(g("consumo_privado"))

    # ---- Ahorro
    if not g("pf_privado_tradicional").empty:
        pf = g("pf_privado_tradicional").add(g("pf_privado_uva"), fill_value=0)
        d["pf_privado"] = pf
        m["pf_privado_real"] = real(to_month(pf, "last"))
        m["pf_privado_real_ia"] = ia(m["pf_privado_real"])
    rem = to_month(g("rem_12m"), "last")
    if not g("tasa_pf").empty and not rem.empty:
        tea = ((1 + to_month(g("tasa_pf")) / 100 * 30 / 365) ** (365 / 30) - 1) * 100
        d["tasa_pf_tea"] = (((1 + g("tasa_pf") / 100 * 30 / 365) ** (365 / 30) - 1) * 100).dropna()
        m["tasa_pf_real"] = (((1 + tea / 100) / (1 + rem / 100) - 1) * 100).dropna()
    if not g("fci_mm").empty:
        m["fci_mm_real"] = real(to_month(g("fci_mm"), "last"))
    if not g("ahorro_nacional").empty:
        m["ahorro_nacional_real_ia"] = real_q(g("ahorro_nacional"))

    if not g("depositos_usd").empty and not g("tc_mayorista").empty:
        d_usd = (to_month(g("depositos_usd"), "last") / to_month(g("tc_mayorista"), "mean")).dropna()
        d["depositos_usd_usd"] = d_usd

    # ---- Inversión real
    for k, nk in (("isac", "isac_ia"), ("ipi_original", "ipi_ia"), ("impo_bk", "impo_bk_ia")):
        if not g(k).empty:
            m[nk] = ia(to_month(g(k), "last"))
    if not g("fbcf").empty:
        m["fbcf_real_ia"] = real_q(g("fbcf"))

    # Participaciones en el ingreso (suma móvil de 4 trimestres, sin estacionalidad)
    ing = g("ingreso_disponible")
    if not ing.empty:
        ing4 = ing.resample("QS").last().rolling(4).sum()
        for k, nk in (("consumo_privado", "consumo_pct_ingreso"), ("fbcf", "inversion_pct_ingreso")):
            if not g(k).empty:
                m[nk] = (g(k).resample("QS").last().rolling(4).sum() / ing4 * 100).dropna()

    # ---- Inversión financiera
    ccl, mep = g("tc_ccl"), g("tc_mep")
    if not g("merval").empty and not ccl.empty:
        d["merval_ccl"] = (g("merval") / ccl.reindex(g("merval").index, method="ffill")).dropna()
    if not g("gd30").empty and not ccl.empty:
        d["gd30_usd"] = (g("gd30") / ccl.reindex(g("gd30").index, method="ffill")).dropna()
    if not g("al30").empty and not mep.empty:
        d["al30_usd"] = (g("al30") / mep.reindex(g("al30").index, method="ffill")).dropna()
    if not g("prest_hipotecarios").empty:
        m["hipotecarios_real_ia"] = ia(real(to_month(g("prest_hipotecarios"), "last")))

    # ---- Reservas netas
    res = g("reservas")
    if not res.empty:
        idx = res.index
        dep = d.get("depositos_usd_usd", E).sort_index()
        enc = pd.Series(0.0, index=idx)
        if not dep.empty:
            base = (dep * rn.COEF_ENCAJES)
            # el dato mensual se toma como saldo del fin de ese mes
            base.index = base.index + pd.offsets.MonthEnd(0)
            enc = base.reindex(idx.union(base.index)).ffill().reindex(idx)
            ult = base.index.max()
            flujo = g("var_res_encajes").sort_index()
            flujo = flujo[flujo.index > ult].cumsum()
            if not flujo.empty:
                extra = flujo.reindex(idx.union(flujo.index)).ffill().reindex(idx).fillna(0)
                enc = enc + extra.where(idx > ult, 0)
            enc = enc.fillna(0)
        cny = g("usdcny")
        swap = pd.Series(0.0, index=idx)
        if not cny.empty:
            cny = cny.reindex(idx.union(cny.index)).ffill().bfill().reindex(idx)
            swap = (rn.SWAP_CHINA_CNY / cny).where(idx >= rn.SWAP_CHINA_DESDE, 0.0)
        otros = pd.Series(0.0, index=idx)
        for _, desde, hasta, monto in rn.OTROS_PASIVOS:
            mask = (idx >= pd.Timestamp(desde)) & ((idx < pd.Timestamp(hasta)) if hasta else True)
            otros = otros + pd.Series(mask * monto, index=idx)
        d["encajes_usd"] = enc
        d["swap_china_usd"] = swap
        d["otros_pasivos_usd"] = otros
        d["reservas_netas"] = (res - enc - swap - otros).dropna()
    return d, m


DERIVADAS = {
    "brecha_blue": ("Brecha dólar blue vs. oficial mayorista", "%", "D", "Cambiario"),
    "brecha_mep": ("Brecha dólar MEP vs. oficial mayorista", "%", "D", "Cambiario"),
    "brecha_ccl": ("Brecha dólar CCL vs. oficial mayorista", "%", "D", "Cambiario"),
    "ipc_mensual": ("Inflación mensual (IPC)", "% m/m", "M", "Precios"),
    "ipc_interanual": ("Inflación interanual (IPC)", "% i.a.", "M", "Precios"),
    "salario_real": ("Salario real (Índice de salarios / IPC)", "índice ene-2017=100", "M", "Ingresos"),
    "ripte_real": ("RIPTE real (RIPTE / IPC)", "índice ene-2017=100", "M", "Ingresos"),
    "tasa_politica_real": ("Tasa de política real ex ante (vs. inflación esperada REM)", "% anual", "M", "Monetario"),
    "tamar_real": ("Tasa TAMAR real ex ante (vs. inflación esperada REM)", "% anual", "M", "Monetario"),
    "badlar_real": ("Tasa BADLAR real ex ante (vs. inflación esperada REM)", "% anual", "M", "Monetario"),
    "primario_real": ("Resultado primario SPN, en pesos del último mes", "millones de $ constantes", "M", "Fiscal"),
    "financiero_real": ("Resultado financiero SPN, en pesos del último mes", "millones de $ constantes", "M", "Fiscal"),
    "recaudacion_real_ia": ("Recaudación real, variación interanual", "% i.a. real", "M", "Fiscal"),
    "super_ia": ("Ventas en supermercados (precios constantes), variación interanual", "% i.a.", "M", "Consumo"),
    "mayoristas_ia": ("Ventas en mayoristas (precios constantes), variación interanual", "% i.a.", "M", "Consumo"),
    "credito_consumo": ("Crédito al consumo (personales + tarjetas)", "millones de $", "D", "Consumo"),
    "credito_consumo_real_ia": ("Crédito al consumo real, variación interanual", "% i.a. real", "M", "Consumo"),
    "consumo_privado_real_ia": ("Consumo privado real, variación interanual (deflactado con IPC)", "% i.a. real", "Q", "Consumo"),
    "pf_privado": ("Plazos fijos del sector privado (total)", "millones de $", "D", "Ahorro"),
    "pf_privado_real": ("Plazos fijos privados en pesos de hoy", "millones de $ constantes", "M", "Ahorro"),
    "pf_privado_real_ia": ("Plazos fijos privados reales, variación interanual", "% i.a. real", "M", "Ahorro"),
    "tasa_pf_tea": ("Tasa de plazo fijo 30 días, efectiva anual", "% TEA", "D", "Ahorro"),
    "tasa_pf_real": ("Tasa real de plazo fijo ex ante (TEA vs. inflación esperada REM)", "% anual", "M", "Ahorro"),
    "fci_mm_real": ("FCI money market en pesos de hoy", "millones de $ constantes", "M", "Ahorro"),
    "ahorro_nacional_real_ia": ("Ahorro nacional bruto real, variación interanual", "% i.a. real", "Q", "Ahorro"),
    "consumo_pct_ingreso": ("Consumo privado, % del ingreso nacional disponible (últimos 4 trimestres)", "% del ingreso", "Q", "Consumo"),
    "inversion_pct_ingreso": ("Inversión (FBCF), % del ingreso nacional disponible (últimos 4 trimestres)", "% del ingreso", "Q", "Inversión real"),
    "ahorro_pct_ingreso": ("Tasa de ahorro nacional, % del ingreso disponible (últimos 4 trimestres)", "% del ingreso", "Q", "Ahorro"),
    "isac_ia": ("ISAC, variación interanual", "% i.a.", "M", "Inversión real"),
    "ipi_ia": ("IPI manufacturero, variación interanual", "% i.a.", "M", "Inversión real"),
    "impo_bk_ia": ("Importaciones de bienes de capital, variación interanual", "% i.a.", "M", "Inversión real"),
    "fbcf_real_ia": ("Inversión (FBCF) real, variación interanual (deflactada con IPC)", "% i.a. real", "Q", "Inversión real"),
    "merval_ccl": ("Merval en dólares CCL", "USD", "D", "Inversión financiera"),
    "gd30_usd": ("GD30 en dólares (precio en pesos / CCL)", "USD por 100 VN", "D", "Inversión financiera"),
    "al30_usd": ("AL30 en dólares (precio en pesos / MEP)", "USD por 100 VN", "D", "Inversión financiera"),
    "hipotecarios_real_ia": ("Préstamos hipotecarios reales, variación interanual", "% i.a. real", "M", "Inversión financiera"),
    "depositos_usd_usd": ("Depósitos en dólares del sector privado", "millones de USD", "M", "Ahorro"),
    "encajes_usd": ("Encajes en dólares (estimados)", "millones de USD", "D", "Reservas"),
    "swap_china_usd": ("Swap con China valuado en dólares", "millones de USD", "D", "Reservas"),
    "otros_pasivos_usd": ("Otros pasivos de corto plazo (repos)", "millones de USD", "D", "Reservas"),
    "reservas_netas": ("Reservas netas (estimación propia)", "millones de USD", "D", "Reservas"),
    "base_monetaria_ia": ("Base monetaria, variación interanual", "% i.a.", "M", "Monetario"),
    "m2_ia": ("M2, variación interanual", "% i.a.", "M", "Monetario"),
    "depositos_ia": ("Depósitos, variación interanual", "% i.a.", "M", "Financiero"),
    "prestamos_ia": ("Préstamos al sector privado, variación interanual", "% i.a.", "M", "Financiero"),
    "saldo_comercial": ("Saldo comercial (expo - impo)", "millones de USD", "M", "Externo"),
    "emae_mensual": ("EMAE desestacionalizado, variación mensual", "% m/m", "M", "Actividad"),
    "emae_interanual": ("EMAE original, variación interanual", "% i.a.", "M", "Actividad"),
}


def build_outputs(data, status, d_der, m_der):
    catalogo = []
    daily, monthly = {}, {}
    for ind in INDICADORES:
        k, s = ind["clave"], data[ind["clave"]]
        catalogo.append({
            "clave": k, "nombre": ind["nombre"], "unidad": ind["unidad"], "frecuencia": ind["freq"],
            "grupo": ind["grupo"], "fuente": ind["fuente_txt"], "descripcion": ind.get("desc", ""),
            "ultima_fecha": s.index.max().date().isoformat() if not s.empty else "",
            "ultimo_valor": round(float(s.iloc[-1]), 4) if not s.empty else None,
            "estado": status.get(k, ""), "derivada": False,
        })
        if s.empty:
            continue
        if ind["freq"] == "D":
            daily[k] = s
            monthly[k] = to_month(s, ind.get("agg", "mean"))
        else:
            monthly[k] = to_month(s, "last")
    for k, s in {**d_der, **m_der}.items():
        nombre, unidad, freq, grupo = DERIVADAS[k]
        catalogo.append({
            "clave": k, "nombre": nombre, "unidad": unidad, "frecuencia": freq, "grupo": grupo,
            "fuente": "Cálculo propio", "descripcion": "",
            "ultima_fecha": s.index.max().date().isoformat() if not s.empty else "",
            "ultimo_valor": round(float(s.iloc[-1]), 4) if not s.empty else None,
            "estado": "ok", "derivada": True,
        })
        if freq == "D":
            daily[k] = s
            monthly[k] = to_month(s, "mean" if k.startswith(("brecha", "merval", "gd30", "al30", "tasa")) else "last")
        else:
            monthly[k] = s

    dfd = pd.DataFrame(daily).sort_index()
    dfd.index.name = "fecha"
    dfm = pd.DataFrame(monthly).sort_index()
    dfm.index.name = "mes"
    dfd.to_csv(OUT / "diario.csv", date_format="%Y-%m-%d", float_format="%.4f")
    dfm.to_csv(OUT / "mensual.csv", date_format="%Y-%m-%d", float_format="%.4f")
    pd.DataFrame(catalogo).to_csv(OUT / "catalogo.csv", index=False)

    def pack(df, since):
        o = {}
        for c in df.columns:
            s = df[c].dropna()
            s = s[s.index >= since]
            o[c] = [[i.strftime("%Y-%m-%d"), round(float(v), 4)] for i, v in s.items()]
        return o

    payload = {
        "actualizado": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
        "catalogo": catalogo,
        "diario": pack(dfd, "2010-01-01"),
        "mensual": pack(dfm, START),
        "pasivos": __import__("reservas_netas").OTROS_PASIVOS,
    }
    (OUT / "dashboard.json").write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))


def main():
    SERIES_DIR.mkdir(parents=True, exist_ok=True)
    print("Descargando series...")
    data, status = fetch_all()
    d_der, m_der = derive(data)
    build_outputs(data, status, d_der, m_der)
    fails = [k for k, v in status.items() if v != "ok"]
    print(f"\nListo. {len(status) - len(fails)} OK, {len(fails)} con error: {', '.join(fails) or '-'}")
    # Falla el job solo si no se pudo bajar casi nada (caída general de red)
    if len(fails) > len(status) * 0.6:
        sys.exit(1)


if __name__ == "__main__":
    main()
