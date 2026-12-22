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

import io
import json
import sys
import time
from datetime import date, datetime, timezone
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
import requests
import urllib3

import consumo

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


IPC_INDEC = "https://www.indec.gob.ar/ftp/cuadros/economia/serie_ipc_divisiones.csv"
BANDAS_XLSX = "https://www.bcra.gob.ar/archivos/Pdfs/PublicacionesEstadisticas/serie-completa-bandas-cambiarias.xlsx"


@lru_cache(maxsize=1)
def _ipc_indec() -> pd.DataFrame:
    """CSV del INDEC con el IPC por divisiones, categorías (núcleo, regulados, estacionales) y
    bienes/servicios. Se usa la región Nacional."""
    txt = get(IPC_INDEC).content.decode("latin-1")
    df = pd.read_csv(io.StringIO(txt), sep=";", dtype=str)
    df = df[df["Region"].str.strip() == "Nacional"].copy()
    df["fecha"] = pd.to_datetime(df["Periodo"].str.strip(), format="%Y%m")
    df["v"] = pd.to_numeric(df["Indice_IPC"].str.replace(",", ".", regex=False), errors="coerce")
    df["Codigo"] = df["Codigo"].str.strip()
    return df


def src_indec_ipc(codigo: str) -> pd.Series:
    df = _ipc_indec()
    s = df[df["Codigo"] == codigo].set_index("fecha")["v"].dropna().sort_index()
    return s[~s.index.duplicated(keep="last")]


@lru_cache(maxsize=1)
def _bandas() -> pd.DataFrame:
    """Piso y techo de la banda cambiaria. Desde 2026: Excel oficial del BCRA. Abril-diciembre de 2025:
    calculados con la regla vigente entonces ($1.000 y $1.400 el 14/4/2025, ±1% por mes)."""
    x = pd.read_excel(io.BytesIO(get(BANDAS_XLSX).content), header=None)
    filas = []
    for row in x.itertuples(index=False):
        vals = list(row)
        for i, v in enumerate(vals[:-2]):
            if isinstance(v, (pd.Timestamp, datetime)):
                try:
                    filas.append((pd.Timestamp(v).normalize(), float(vals[i + 1]), float(vals[i + 2])))
                except (TypeError, ValueError):
                    pass
                break
    df = pd.DataFrame(filas, columns=["fecha", "piso", "techo"]).dropna().set_index("fecha").sort_index()
    d25 = pd.bdate_range("2025-04-14", "2025-12-31")
    meses = (d25 - pd.Timestamp("2025-04-14")).days / (365.25 / 12)
    df25 = pd.DataFrame({"piso": 1000 * 0.99 ** meses, "techo": 1400 * 1.01 ** meses}, index=d25)
    df = pd.concat([df25[df25.index < df.index.min()], df]) if not df.empty else df25
    # el Excel trae también los valores ya fijados para las próximas semanas: se guardan solo hasta hoy
    return df[df.index <= pd.Timestamp.today().normalize()]


def src_bandas(lado: str) -> pd.Series:
    return _bandas()[lado]


def src_nedd(col: str) -> pd.Series:
    import nedd
    return nedd.serie(col)


def src_consumo(nombre: str) -> pd.Series:
    return consumo.serie(nombre)


SOURCES = {
    "indec_ipc": src_indec_ipc,
    "bandas": src_bandas,
    "nedd": src_nedd,
    "consumo": src_consumo,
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
    extra_d, extra_m = derive_analisis(data, d, m)
    d.update(extra_d)
    m.update(extra_m)
    m.update(sin_frenar(consumo.derivar, data))
    return d, m


def sin_frenar(f, *args) -> dict:
    """Corre un bloque opcional: si falla, avisa y el resto del dashboard se actualiza igual."""
    try:
        return f(*args)
    except Exception as e:  # noqa: BLE001
        print(f"  FAIL {f.__module__}.{f.__name__}: {type(e).__name__}: {e}")
        return {}


def encajes_por_flujo(idx, flujo: pd.Series, n1m: pd.Series) -> pd.Series:
    """Encajes en dólares de los bancos en el BCRA, diarios.

    El BCRA publica cada día la variación de reservas por "efectivo mínimo" (el cambio en las cuentas
    en dólares de los bancos en el BCRA). Su suma acumulada da la forma de la serie; falta el nivel.
    El nivel sale de la planilla NEDD: su partida "Autoridades Monetarias, egresos a 1 mes" incluye los
    encajes más los depósitos en dólares del Tesoro en el BCRA. Cada año se toma como ancla el mes en
    que la planilla queda más cerca del flujo acumulado (cuando los depósitos del Tesoro son mínimos),
    con un piso móvil de tres años, y entre anclas se interpola. Así los depósitos del Tesoro, que el
    FMI cuenta como reservas propias, no se restan como si fueran encajes. La serie empieza con la
    primera planilla disponible (enero de 2014).
    """
    nada = pd.Series(np.nan, index=idx)
    flujo, n1m = flujo.dropna().sort_index(), n1m.dropna().sort_index()
    if flujo.empty or n1m.empty:
        return nada
    acum = flujo.cumsum()
    acum_fm = acum.resample("ME").last()
    brecha = (n1m - acum_fm.reindex(n1m.index)).dropna()
    if brecha.empty:
        return nada
    anual = brecha.groupby(brecha.index.year).agg(["min", "idxmin"])
    piso = anual["min"].rolling(3, center=True, min_periods=1).min()
    anclas = pd.Series(piso.values, index=pd.DatetimeIndex(anual["idxmin"].values)).sort_index()
    u = idx.union(anclas.index)
    # sin extrapolar hacia atrás: antes de la primera planilla (2014) el flujo acumulado se desvía
    nivel = anclas.reindex(u).interpolate(method="time").ffill().reindex(idx)
    acum_d = acum.reindex(idx.union(acum.index)).ffill().reindex(idx)
    return (acum_d + nivel).clip(lower=0)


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

    # ---- Reservas netas (criterio propio). Ver scripts/reservas_netas.py
    res = g("reservas")
    if not res.empty:
        idx = res.index
        cny = g("usdcny")
        swap = pd.Series(0.0, index=idx)
        if not cny.empty:
            cny = cny.reindex(idx.union(cny.index)).ffill().bfill().reindex(idx)
            swap = (rn.SWAP_CHINA_CNY / cny).where(idx >= rn.SWAP_CHINA_DESDE, 0.0)

        def escalon(s_m):
            """Dato de fin de mes -> valor diario que se mantiene hasta la planilla siguiente.
            El dato rige desde el último día hábil del mes (la planilla es al cierre del mes)."""
            s_m = s_m.dropna().sort_index()
            pos = idx.searchsorted(s_m.index, side="right") - 1
            ok = pos >= 0
            s2 = pd.Series(s_m.values[ok], index=idx[pos[ok]])
            s2 = s2[~s2.index.duplicated(keep="last")]
            return s2.reindex(idx).ffill()

        cero = pd.Series(0.0, index=idx)
        # (1) Encajes en dólares de los bancos en el BCRA: flujo diario de "efectivo mínimo" acumulado,
        #     anclado a la planilla NEDD (ver encajes_por_flujo). Empieza en 2014.
        enc = encajes_por_flujo(idx, g("var_res_encajes"), g("nedd_am_1m"))
        # (2) Repos y otros pagos del BCRA en moneda extranjera a 12 meses (planilla NEDD, punto II.3)
        # (3) Otros swaps además del de China (planilla, punto II.2; por ejemplo, el del Tesoro de EE.UU.)
        corte = pd.Timestamp(rn.NEDD_DESDE)
        nrep, nfw = g("nedd_am_repos"), g("nedd_am_forwards")
        repos, otros = cero.copy(), cero.copy()
        if not nrep.empty:
            repos = escalon(nrep[nrep.index >= corte]).where(idx >= corte, 0).fillna(0)
        if not nfw.empty:
            china_fm = (rn.SWAP_CHINA_CNY / g("usdcny")).resample("ME").last()
            nfw = nfw[nfw.index >= corte]
            extra = (nfw - china_fm.reindex(nfw.index)).clip(lower=0).dropna()
            # menos de US$ 300 M es diferencia de valuación del yuan, no otro swap
            extra = extra.where(extra > 300, 0)
            if not extra.empty:
                otros = escalon(extra).where(idx >= corte, 0).fillna(0)
        # (4) Ajustes manuales: pasivos nuevos posteriores a la última planilla
        for _, desde, hasta, monto in rn.OTROS_PASIVOS:
            mask = (idx >= pd.Timestamp(desde)) & ((idx < pd.Timestamp(hasta)) if hasta else True)
            otros = otros + pd.Series(mask * monto, index=idx)
        desde_enc = enc.first_valid_index()
        if desde_enc is not None:
            vale = idx >= desde_enc
            d["encajes_usd"] = enc[vale]
            d["swap_china_usd"] = swap[vale]
            d["repos_usd"] = repos[vale]
            d["otros_pasivos_usd"] = otros.fillna(0)[vale]
            d["reservas_netas"] = (res - enc - swap - repos - otros.fillna(0))[vale].dropna()
    return d, m



METODO_SA = ""


def derive_analisis(data, d0, m0):
    """Inflación por categorías, desestacionalización, programa con el FMI, bandas y deuda."""
    import desestacionalizar as ds
    import programa as pg
    import reservas_netas as rn

    global METODO_SA
    d, m = {}, {}
    E = pd.Series(dtype=float)
    g = lambda k: data.get(k, E)  # noqa: E731
    ipc = to_month(g("ipc"), "last")

    # ---- Inflación por categorías
    for k in ("ipc_nucleo", "ipc_regulados", "ipc_estacionales", "ipc_bienes", "ipc_servicios"):
        x = to_month(g(k), "last")
        if not x.empty:
            m[f"{k}_mensual"] = (x.pct_change() * 100).dropna()
            m[f"{k}_ia"] = (x.pct_change(12) * 100).dropna()

    # ---- Desestacionalización y tasas anualizadas
    metodos = set()

    def sa(x, nombre, tipo="nivel"):
        if x.empty:
            return E
        out, met = ds.ajustar(x.rename(nombre), tipo=tipo)
        if met:
            metodos.add(met)
            print(f"  s.e. {nombre}: {met}")
        return out

    for k, pre in (("ipc", "ipc"), ("ipc_nucleo", "ipc_nucleo")):
        x = sa(ipc if k == "ipc" else to_month(g(k), "last"), k, "precio")
        if not x.empty:
            m[f"{pre}_sa_mensual"] = (x.pct_change() * 100).dropna()
            m[f"{pre}_3m_anualizada"] = ds.var_anualizada_3m(x)
    # actividad: series que el INDEC ya publica sin estacionalidad
    for k, nk in (("emae", "emae_3m3m"), ("ipi", "ipi_3m3m"), ("super_desest", "super_3m3m")):
        x = to_month(g(k), "last")
        if not x.empty:
            m[nk] = ds.tasa_3m3m(x)
    # series desestacionalizadas acá
    x = sa(to_month(g("isac"), "last"), "isac")
    if not x.empty:
        m["isac_sa"] = x
        m["isac_3m3m"] = ds.tasa_3m3m(x)
    rec = to_month(g("recaudacion"), "last")
    if not rec.empty and not ipc.empty:
        p = ipc.reindex(ipc.index.union(rec.index)).ffill().reindex(rec.index)
        x = sa((rec * ipc.iloc[-1] / p).dropna(), "recaudacion_real")
        if not x.empty:
            m["recaudacion_real_sa"] = x
            m["recaudacion_3m3m"] = ds.tasa_3m3m(x)
    ex = sa(to_month(g("exportaciones"), "last"), "exportaciones")
    im = sa(to_month(g("importaciones"), "last"), "importaciones")
    if not ex.empty and not im.empty:
        m["expo_sa"], m["impo_sa"] = ex, im
        m["saldo_sa"] = (ex - im).dropna()
    METODO_SA = " y ".join(sorted(metodos)) or "sin datos"

    # ---- Bandas cambiarias
    may, techo, piso = g("tc_mayorista"), g("banda_techo"), g("banda_piso")
    if not may.empty and not techo.empty:
        u = may.index.union(techo.index)
        t = techo.reindex(u).ffill().reindex(may.index)
        pi = piso.reindex(u).ffill().reindex(may.index)
        d["banda_dist_techo"] = ((t / may - 1) * 100).dropna()
        d["banda_dist_piso"] = ((may / pi - 1) * 100).dropna()

    # ---- Compras del BCRA acumuladas en cada año
    c = g("compras_bcra").sort_index()
    if not c.empty:
        d["compras_bcra_acum"] = c.groupby(c.index.year).cumsum()

    # ---- Resultado primario acumulado en el año (billones de pesos)
    pr = to_month(g("resultado_primario"), "last")
    if not pr.empty:
        m["primario_acum_anio"] = pr.groupby(pr.index.year).cumsum() / 1e6

    # ---- Reservas netas criterio FMI (aproximación) y su variación contra la meta
    rn_ = d0.get("reservas_netas", E)
    if not rn_.empty:
        idx = rn_.index
        eff = pd.Series(0.0, index=idx)
        for f, monto, _ in pg.DESEMBOLSOS_FMI:
            eff = eff + pd.Series((idx >= pd.Timestamp(f)) * float(monto), index=idx)
        desde = idx >= pd.Timestamp("2025-01-01")
        d["desembolsos_fmi_acum"] = eff[desde]
        # El FMI solo resta pasivos con plazo original menor a un año: los repos vigentes del BCRA
        # (2025-2026, renovados hasta 2028) no se restan. Ver scripts/reservas_netas.py
        rep = d0.get("repos_usd", E)
        suma = rep.reindex(idx).fillna(0) if (not rep.empty and not rn.REPOS_EN_RIN_FMI) else 0.0
        rin = (rn_ + suma - eff)[desde]
        d["rin_fmi"] = rin
        oz, oro = g("nedd_oro_oz"), g("oro_usd")
        ref = pd.Timestamp(pg.RIN_BASE_FECHA)
        if not oz.empty and not oro.empty and not rin.empty and (oro.index <= ref).any():
            u = rin.index
            ozd = oz.reindex(u.union(oz.index)).ffill().bfill().reindex(u)
            po = oro.reindex(u.union(oro.index)).ffill().reindex(u)
            p_ref = float(oro[oro.index <= ref].iloc[-1])
            rin_p = (rin - ozd * (po - p_ref)).dropna()
            d["rin_fmi_prog"] = rin_p
            base = rin_p[rin_p.index <= ref]
            if not base.empty:
                var = rin_p[rin_p.index > ref] - base.iloc[-1]
                if not var.empty:
                    d["rin_fmi_var"] = var
                    d["meta_rin"] = pd.Series(float(pg.RIN_OBJETIVO_2026), index=var.index)

    # ---- Futuros de dólar del BCRA
    fc, fl = to_month(g("nedd_fut_cortas"), "last"), to_month(g("nedd_fut_largas"), "last")
    if not fc.empty:
        neta = (fl.reindex(fc.index).fillna(0) - fc).dropna()
        m["futuros_neta"] = neta
        if "rin_fmi" in d:
            m["rin_fmi_con_futuros"] = (to_month(d["rin_fmi"], "last") + neta).dropna()

    # ---- Deuda: vencimientos en moneda extranjera de los próximos 12 meses (planilla NEDD)
    g1, g2, g3 = (to_month(g(k), "last") for k in ("nedd_gc_1m", "nedd_gc_1a3m", "nedd_gc_3a12m"))
    if not g1.empty:
        vg = (g1 + g2 + g3).dropna()
        m["venc_gc_12m"] = vg
        partes = [to_month(g(k), "last") for k in ("nedd_am_1a3m", "nedd_am_3a12m", "nedd_am_repos")]
        partes = [x for x in partes if not x.empty]
        if partes:
            m["venc_bcra_12m"] = pd.concat(partes, axis=1).sum(axis=1, min_count=1).dropna()
        if not rn_.empty:
            m["cobertura_venc"] = (to_month(rn_, "last") / vg).replace([float("inf"), -float("inf")], pd.NA).dropna()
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
    "consumo_privado_real_ia": ("Consumo privado real, variación interanual (deflactado con IPC)", "% i.a. real", "Q", "Consumo",
                                "Aproximación propia. Para modelos conviene consumo_oficial_ia, que usa los precios constantes del INDEC."),
    # ---- Indicador de consumo privado y consumo online (scripts/consumo.py)
    "consumo_ind_ia": ("Indicador de consumo privado (trimestre móvil)", "% i.a.", "M", "Consumo",
                       "Estima la variación interanual del consumo privado con los pagos reales en tarjeta, QR y efectivo de los últimos 3 meses."),
    "consumo_ind_min": ("Indicador de consumo: límite inferior", "% i.a.", "M", "Consumo", "Indicador menos su error típico fuera de muestra."),
    "consumo_ind_max": ("Indicador de consumo: límite superior", "% i.a.", "M", "Consumo", "Indicador más su error típico fuera de muestra."),
    "consumo_ind_q": ("Indicador de consumo privado, por trimestre", "% i.a.", "Q", "Consumo",
                      "El mismo indicador en trimestres calendario, fechado en el primer mes como el dato oficial. Cada punto usa solo los trimestres oficiales anteriores (2022 y 2023 usan la recta de esos dos años)."),
    "consumo_oficial_ia": ("Consumo privado, dato oficial (INDEC)", "% i.a.", "Q", "Consumo",
                           "Cuentas Nacionales, a precios constantes."),
    "pagos_real": ("Pagos reales: tarjetas, QR y efectivo", "millones de $ constantes", "M", "Consumo",
                   "Suma de los cuatro medios de pago en pesos del último mes. Débito empalmado desde agosto de 2026."),
    "pagos_real_ia": ("Pagos reales, variación interanual del mes", "% i.a. real", "M", "Consumo", ""),
    "compras_credito_real": ("Tarjeta de crédito, en pesos de hoy", "millones de $ constantes", "M", "Consumo", ""),
    "compras_debito_real": ("Tarjeta de débito, en pesos de hoy", "millones de $ constantes", "M", "Consumo",
                            "Empalmada: desde agosto de 2026 se divide por el salto que dejó el cambio de fuente del BCRA."),
    "compras_qr_real": ("QR y tarjetas prepagas, en pesos de hoy", "millones de $ constantes", "M", "Consumo", ""),
    "efectivo_real": ("Extracciones de efectivo, en pesos de hoy", "millones de $ constantes", "M", "Consumo", ""),
    "meli_real_ia": ("Mercado Libre Argentina, ventas reales", "% i.a. real", "Q", "Consumo", "GMV en moneda local deflactado con el IPC."),
    "super_online_real_ia": ("Supermercados, ventas online reales", "% i.a. real", "Q", "Consumo", "Deflactadas con los precios implícitos de supermercados."),
    "ecommerce_real_ia": ("Compras por internet con tarjeta de crédito, reales", "% i.a. real", "Q", "Consumo", "Deflactadas con el IPC."),
    "super_online_pct": ("Supermercados: peso de la venta online", "% de las ventas", "M", "Consumo", ""),
    "patent_autos_ia": ("Patentamientos de autos, variación interanual", "% i.a.", "M", "Consumo", ""),
    "patent_motos_ia": ("Patentamientos de motos, variación interanual", "% i.a.", "M", "Consumo", ""),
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
    "repos_usd": ("Repos y otros pagos del BCRA a 12 meses", "millones de USD", "D", "Reservas"),
    "otros_pasivos_usd": ("Otros swaps del BCRA (además del de China)", "millones de USD", "D", "Reservas"),
    "reservas_netas": ("Reservas netas (estimación propia)", "millones de USD", "D", "Reservas"),
    "base_monetaria_ia": ("Base monetaria, variación interanual", "% i.a.", "M", "Monetario"),
    "m2_ia": ("M2, variación interanual", "% i.a.", "M", "Monetario"),
    "depositos_ia": ("Depósitos, variación interanual", "% i.a.", "M", "Financiero"),
    "prestamos_ia": ("Préstamos al sector privado, variación interanual", "% i.a.", "M", "Financiero"),
    "saldo_comercial": ("Saldo comercial (expo - impo)", "millones de USD", "M", "Externo"),
    "emae_mensual": ("EMAE desestacionalizado, variación mensual", "% m/m", "M", "Actividad"),
    "emae_interanual": ("EMAE original, variación interanual", "% i.a.", "M", "Actividad"),
    # ---- Inflación por categorías
    "ipc_nucleo_mensual": ("Inflación núcleo, mensual", "% m/m", "M", "Precios"),
    "ipc_regulados_mensual": ("Inflación de regulados, mensual", "% m/m", "M", "Precios"),
    "ipc_estacionales_mensual": ("Inflación de estacionales, mensual", "% m/m", "M", "Precios"),
    "ipc_bienes_mensual": ("Inflación de bienes, mensual", "% m/m", "M", "Precios"),
    "ipc_servicios_mensual": ("Inflación de servicios, mensual", "% m/m", "M", "Precios"),
    "ipc_nucleo_ia": ("Inflación núcleo, interanual", "% i.a.", "M", "Precios"),
    "ipc_regulados_ia": ("Inflación de regulados, interanual", "% i.a.", "M", "Precios"),
    "ipc_estacionales_ia": ("Inflación de estacionales, interanual", "% i.a.", "M", "Precios"),
    "ipc_bienes_ia": ("Inflación de bienes, interanual", "% i.a.", "M", "Precios"),
    "ipc_servicios_ia": ("Inflación de servicios, interanual", "% i.a.", "M", "Precios"),
    # ---- Desestacionalizadas y tasas anualizadas
    "ipc_sa_mensual": ("Inflación mensual desestacionalizada", "% m/m s.e.", "M", "Precios", "Desestacionalizada con {metodo}."),
    "ipc_3m_anualizada": ("Inflación de los últimos 3 meses, anualizada (s.e.)", "% anualizado", "M", "Precios",
                          "Variación del IPC desestacionalizado en 3 meses, llevada a un año: (P_t / P_t-3)^4 - 1. Desestacionalizado con {metodo}."),
    "ipc_nucleo_sa_mensual": ("Inflación núcleo mensual desestacionalizada", "% m/m s.e.", "M", "Precios", "Desestacionalizada con {metodo}."),
    "ipc_nucleo_3m_anualizada": ("Inflación núcleo de los últimos 3 meses, anualizada (s.e.)", "% anualizado", "M", "Precios",
                                 "Desestacionalizada con {metodo}."),
    "emae_3m3m": ("EMAE: últimos 3 meses contra los 3 anteriores, anualizado", "% anualizado", "M", "Actividad",
                  "Sobre el EMAE desestacionalizado del INDEC."),
    "ipi_3m3m": ("IPI manufacturero: 3 meses contra 3 meses, anualizado", "% anualizado", "M", "Inversión real",
                 "Sobre la serie desestacionalizada del INDEC."),
    "super_3m3m": ("Supermercados: 3 meses contra 3 meses, anualizado", "% anualizado", "M", "Consumo",
                   "Sobre la serie desestacionalizada del INDEC."),
    "isac_sa": ("ISAC desestacionalizado", "índice 2004=100", "M", "Inversión real", "Desestacionalizado con {metodo}."),
    "isac_3m3m": ("ISAC: 3 meses contra 3 meses, anualizado", "% anualizado", "M", "Inversión real", "Desestacionalizado con {metodo}."),
    "recaudacion_real_sa": ("Recaudación real desestacionalizada", "millones de $ constantes", "M", "Fiscal", "Desestacionalizada con {metodo}."),
    "recaudacion_3m3m": ("Recaudación real: 3 meses contra 3 meses, anualizado", "% anualizado", "M", "Fiscal", "Desestacionalizada con {metodo}."),
    "expo_sa": ("Exportaciones desestacionalizadas", "millones de USD", "M", "Externo", "Desestacionalizadas con {metodo}."),
    "impo_sa": ("Importaciones desestacionalizadas", "millones de USD", "M", "Externo", "Desestacionalizadas con {metodo}."),
    "saldo_sa": ("Saldo comercial desestacionalizado", "millones de USD", "M", "Externo", "Exportaciones menos importaciones, ambas desestacionalizadas."),
    # ---- Programa monetario y cambiario
    "banda_dist_techo": ("Distancia del dólar mayorista al techo de la banda", "%", "D", "Programa",
                         "Cuánto puede subir el mayorista hasta que el BCRA tenga que vender."),
    "banda_dist_piso": ("Distancia del dólar mayorista al piso de la banda", "%", "D", "Programa", ""),
    "compras_bcra_acum": ("Compras del BCRA acumuladas en el año", "millones de USD", "D", "Programa", ""),
    "primario_acum_anio": ("Resultado primario acumulado en el año", "billones de $", "M", "Fiscal",
                           "Suma de enero al mes indicado (IMIG). Se compara con la meta fiscal del acuerdo con el FMI."),
    "desembolsos_fmi_acum": ("Desembolsos del FMI acumulados (acuerdo de 2025)", "millones de USD", "D", "Reservas", ""),
    "rin_fmi": ("Reservas netas criterio FMI (aproximación)", "millones de USD", "D", "Reservas",
                "Reservas netas propias menos los desembolsos del acuerdo de 2025 con el FMI."),
    "rin_fmi_prog": ("Reservas netas criterio FMI, a precio del oro del programa", "millones de USD", "D", "Reservas",
                     "Como la anterior, pero con el oro valuado al precio del 31/12/2025, como mide el FMI."),
    "rin_fmi_var": ("Variación de las RIN criterio FMI desde el 31/12/2025", "millones de USD", "D", "Programa",
                    "Seguimiento propio de la meta de reservas del acuerdo (sin los ajustadores del programa)."),
    "meta_rin": ("Meta de RIN del acuerdo con el FMI para diciembre", "millones de USD", "D", "Programa", ""),
    "futuros_neta": ("Posición neta del BCRA en futuros de dólar", "millones de USD", "M", "Reservas",
                     "Negativo = posición vendida: el BCRA se compromete a entregar el equivalente en pesos de esos dólares."),
    "rin_fmi_con_futuros": ("RIN criterio FMI ajustadas por futuros", "millones de USD", "M", "Reservas",
                            "Reservas netas criterio FMI de fin de mes más la posición neta en futuros (resta la posición vendida)."),
    # ---- Deuda
    "venc_gc_12m": ("Vencimientos de deuda en moneda extranjera del Gobierno, próximos 12 meses", "millones de USD", "M", "Deuda",
                    "Capital más intereses, según la planilla de liquidez del BCRA de cada fin de mes."),
    "venc_bcra_12m": ("Pagos en moneda extranjera del BCRA, próximos 12 meses", "millones de USD", "M", "Deuda",
                      "Repos, BOPREAL y préstamos que vencen en el año; no incluye encajes ni el swap con China."),
    "cobertura_venc": ("Reservas netas / vencimientos del Gobierno a 12 meses", "veces", "M", "Deuda",
                       "Mayor a 1: las reservas netas alcanzan para pagar los vencimientos en dólares del próximo año."),
}


def programa_payload(dfd, dfm):
    """Metas del FMI con el último dato de seguimiento, para la sección Programa económico."""
    import nedd
    import programa as pg

    def ultimo(k):
        for df in (dfd, dfm):
            if k in df.columns and df[k].notna().any():
                s = df[k].dropna()
                return s.index.max().strftime("%Y-%m-%d"), round(float(s.iloc[-1]), 2)
        return None, None

    metas = []
    for mt in pg.METAS_FMI:
        mt = dict(mt)
        if mt.get("seguimiento"):
            mt["fecha_dato"], mt["valor"] = ultimo(mt["seguimiento"])
        metas.append(mt)
    tabla = nedd.tabla()
    ok = tabla[tabla.get("ok", 1) == 1] if not tabla.empty and "ok" in tabla.columns else tabla
    return {
        "metas": metas,
        "desembolsos": pg.DESEMBOLSOS_FMI,
        "rin_base": pg.RIN_BASE_FECHA,
        "rin_objetivo": pg.RIN_OBJETIVO_2026,
        "primario_objetivo": pg.PRIMARIO_OBJETIVO_2026,
        "compras_objetivo": pg.COMPRAS_BCRA_2026,
        "bandas_texto": pg.BANDAS_TEXTO,
        "metodo_sa": METODO_SA,
        "nedd_ultima": ok.index.max().strftime("%Y-%m-%d") if not ok.empty else None,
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
        nombre, unidad, freq, grupo, *resto = DERIVADAS[k]
        catalogo.append({
            "clave": k, "nombre": nombre, "unidad": unidad, "frecuencia": freq, "grupo": grupo,
            "fuente": "Cálculo propio", "descripcion": (resto[0] if resto else "").replace("{metodo}", METODO_SA),
            "ultima_fecha": s.index.max().date().isoformat() if not s.empty else "",
            "ultimo_valor": round(float(s.iloc[-1]), 4) if not s.empty else None,
            "estado": "ok", "derivada": True,
        })
        if freq == "D":
            daily[k] = s
            monthly[k] = to_month(s, "mean" if k.startswith(("brecha", "merval", "gd30", "al30", "tasa", "banda")) else "last")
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
        "programa": programa_payload(dfd, dfm),
        "consumo": sin_frenar(consumo.resumen, dfm),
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
