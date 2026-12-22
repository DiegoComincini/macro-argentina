"""Indicador de consumo privado: pagos reales de los hogares, calibrados contra el dato oficial del INDEC.

El consumo privado de Cuentas Nacionales sale una vez por trimestre, unos 80 días después de que termina.
Los pagos minoristas del BCRA salen todos los meses, con unos 58 días de rezago. El indicador se arma así:

  1. Pagos reales = (crédito + débito + prepagas + QR interoperable + extracciones de efectivo) / IPC
  2. x = variación interanual de los pagos reales del trimestre móvil (el mes y los dos anteriores)
  3. Indicador = a + b · x, con a y b estimados por MCO contra la variación interanual oficial desde 2022.
     Cada punto usa solo los trimestres oficiales anteriores: es lo que se habría estimado en ese momento.

Mercado Libre y los supermercados online se siguen aparte. Solos no miden el consumo total, porque crecen
también cuando la gente cambia de canal; la tabla de validez (resumen) lo muestra con números y se recalcula
en cada corrida. Lo que se compra en esos sitios con tarjeta o QR ya está dentro de los pagos.

Para agregar el dato trimestral de Mercado Libre, sumá una línea a MELI_GMV.
"""
from __future__ import annotations

import io
import re
import time
from functools import lru_cache

import numpy as np
import pandas as pd
import requests

CALIBRA_DESDE = "2022-01-01"  # antes la relación era otra: cuarentena y salto de los pagos digitales
PRUEBA_DESDE = "2024-01-01"   # primer trimestre que se evalúa fuera de muestra
MIN_TRIM = 8                  # trimestres mínimos para calibrar

# En agosto de 2026 el BCRA pasó a tomar los datos de tarjetas de otro régimen informativo (Com. A 8310) y las
# compras con débito saltaron 21% real en un mes en el que siempre bajan. Ver _empalmar.
QUIEBRE_DEBITO = pd.Timestamp("2026-08-01")

# Ventas de Mercado Libre en Argentina (GMV): variación interanual sin efecto cambiario ("FX-neutral"), en %.
# Fuente: comunicado de resultados de cada trimestre (https://investor.mercadolibre.com o formulario 8-K de la SEC).
MELI_GMV = {
    "2022Q2": 66, "2022Q3": 87, "2022Q4": 83,
    "2023Q1": 107, "2023Q2": 119, "2023Q3": 147, "2023Q4": 235,
    "2024Q1": 214, "2024Q2": 252, "2024Q3": 218, "2024Q4": 141,
    "2025Q1": 126, "2025Q2": 75, "2025Q3": 44, "2025Q4": 42,
    "2026Q1": 41, "2026Q2": 38, "2026Q3": 40,
}

BCRA = "https://www.bcra.gob.ar/archivos/Pdfs/PublicacionesEstadisticas/informes/"
INDEC = "https://www.indec.gob.ar/ftp/cuadros/economia/"
DNRPA = "https://datos.jus.gob.ar/api/3/action/package_show"
DATOSGOB = "https://apis.datos.gob.ar/series/api/series/"

S = requests.Session()
S.headers["User-Agent"] = "Mozilla/5.0 (compatible; economic-data-script/1.0)"


# ---------------------------------------------------------------- descargas
def _get(url, params=None, tries=3):
    """Devuelve la respuesta, o None si el archivo no existe."""
    for i in range(tries):
        try:
            r = S.get(url, params=params, timeout=90)
            if r.status_code == 404:
                return None
            r.raise_for_status()
            return r
        except requests.RequestException:
            if i == tries - 1:
                raise
            time.sleep(3 * (i + 1))


def _excel(urls) -> dict[str, pd.DataFrame]:
    """Hojas del primer Excel que exista en la lista (va del más nuevo al más viejo)."""
    for u in urls:
        r = _get(u)
        # un archivo que no existe puede volver como página web con código 200
        if r is not None and r.content[:2] in (b"PK", b"\xd0\xcf"):
            hojas = pd.read_excel(io.BytesIO(r.content), sheet_name=None, header=None, engine="calamine")
            return {k.strip(" .").lower(): v for k, v in hojas.items()}
    raise RuntimeError(f"no se encontró el archivo: {urls[0]}")


def _tabla(hoja: pd.DataFrame) -> pd.DataFrame:
    """Hoja mensual con encabezados en varias filas -> tabla con índice de mes y nombres "grupo | detalle"."""
    fechas = pd.to_datetime(hoja[0], errors="coerce", format="mixed")
    cab = hoja.loc[: fechas.first_valid_index() - 1]
    cab = cab[cab.drop(columns=0).notna().any(axis=1)].astype("string").ffill(axis=1).fillna("")
    d = hoja[fechas.notna()].drop(columns=0).apply(pd.to_numeric, errors="coerce")
    d.columns = [" | ".join(re.sub(r"\s+", " ", t).strip() for t in cab[c] if t.strip()) for c in d.columns]
    d.index = pd.DatetimeIndex(fechas.dropna()).to_period("M").to_timestamp()
    return d


def _col(d: pd.DataFrame, patron: str) -> pd.Series:
    """Primera columna cuyo encabezado coincide con el patrón."""
    i = next((i for i, c in enumerate(d.columns) if re.search(patron, c, re.I)), None)
    if i is None:
        raise RuntimeError(f"no está la columna {patron!r}")
    return d.iloc[:, i]


@lru_cache(maxsize=1)
def _pagos() -> dict[str, pd.Series]:
    """Series del Informe Mensual de Pagos Minoristas del BCRA, en millones de pesos."""
    hoy = pd.Timestamp.today()
    meses = [(hoy - pd.DateOffset(months=k)).strftime("%Y-%m") for k in range(1, 10)]
    x = _excel([f"{BCRA}{n}-{m}.xlsx" for m in meses
                for n in ("series-informe-mensual-pagos-minoristas", "series-informe-pagos-minoristas")])
    tar, tra, can, res = (_tabla(x[h]) for h in (
        "tarjetas", "transferencias de fondos", "tarjeta de credito por canal", "resto"))
    cajeros = _col(res, r"Extracciones en cajeros.*\| Monto")
    otras = res.loc[:, [bool(re.search(r"Extracciones extrabancarias.*\| Monto", c)) for c in res.columns]]
    out = {
        "credito": _col(tar, r"^Tarjetas de crédito \| Monto"),
        "debito": _col(tar, r"^Tarjetas de débito \| Monto"),
        "prepagas": _col(tar, r"^Tarjetas prepagas \| Monto"),
        "qr": _col(tra, r"Pagos con transferencia interoperables \| Monto"),
        "efectivo": cajeros + otras.sum(axis=1),
        "ecommerce": _col(can, r"e-commerce \| Monto"),
    }
    return {k: s.dropna() / 1e6 for k, s in out.items()}


@lru_cache(maxsize=1)
def _super() -> dict[str, pd.Series]:
    """Encuesta de Supermercados del INDEC: ventas por canal (millones de pesos) y precios implícitos."""
    x = _excel([INDEC + "serie_supermercados.xlsx"])
    canal, indices = _tabla(x["cuadro 4"]), _tabla(x["cuadro 2"])
    return {
        "super_total": _col(canal, r"^Ventas totales").dropna() / 1e3,
        "super_online": _col(canal, r"Canales online").dropna() / 1e3,
        "super_precios": _col(indices, r"^Índice de precios implícitos").dropna(),
    }


@lru_cache(maxsize=2)
def _patentamientos(tipo: str) -> pd.Series:
    """Inscripciones iniciales de vehículos en el Registro Automotor (DNRPA), todo el país."""
    j = _get(DNRPA, {"id": f"estadistica-de-tramites-de-{tipo}"}).json()
    url = next(r["url"] for r in j["result"]["resources"] if re.search(r"iniciales.*\.csv$", r["url"]))
    d = pd.read_csv(io.StringIO(_get(url).content.decode("utf-8-sig")))
    f = pd.to_datetime(dict(year=d["anio_inscripcion_inicial"], month=d["mes_inscripcion_inicial"], day=1))
    return d["cantidad_inscripciones_iniciales"].groupby(f.values).sum().astype("float64")


def _oficial_original(d: pd.DataFrame) -> pd.Series:
    """Cuadro 1 de Oferta y Demanda Globales: un trimestre por columna."""
    es_trim = d.astype("string").apply(lambda c: c.str.match(r"\s*[1-4]\D{0,3}trim", case=False)).fillna(False)
    i = es_trim.sum(axis=1).idxmax()
    anios = d.loc[i - 1].ffill()
    fila = d[d[1].astype("string").str.match(r"\s*Consumo privado", case=False).fillna(False)].iloc[0]
    out = {}
    for c in d.columns[es_trim.loc[i]]:
        if pd.notna(fila[c]):
            trim = int(str(d.at[i, c]).strip()[0])
            out[pd.Timestamp(int(str(anios[c])[:4]), 3 * trim - 2, 1)] = float(fila[c])
    return pd.Series(out)


def _oficial_sa(d: pd.DataFrame) -> pd.Series:
    """Serie desestacionalizada: año en la columna 0, trimestre en romanos en la 1 y una columna por componente."""
    es_cons = d.astype("string").apply(lambda c: c.str.match(r"\s*Consumo privado", case=False)).fillna(False)
    col = d.columns[es_cons.any()][0]
    trim = d[1].map({"I": 1, "II": 2, "III": 3, "IV": 4})
    anio = pd.to_numeric(d[0], errors="coerce").ffill()
    ok = trim.notna() & d[col].notna()
    idx = [pd.Timestamp(int(a), int(3 * t - 2), 1) for a, t in zip(anio[ok], trim[ok])]
    return pd.Series(pd.to_numeric(d.loc[ok, col]).values, index=idx, dtype="float64")


@lru_cache(maxsize=2)
def _oficial(sa: bool) -> pd.Series:
    """Consumo privado a precios de 2004 (INDEC). El Excel sale antes que en datos.gob.ar, que queda de respaldo."""
    hoy = pd.Timestamp.today()
    meses = [f for f in (hoy - pd.DateOffset(months=k) for k in range(15)) if f.month % 3 == 0]
    nombre = "sh_oferta_demanda_desest_" if sa else "sh_oferta_demanda_"
    try:
        x = _excel([f"{INDEC}{nombre}{f:%m_%y}.xls" for f in meses])
        return _oficial_sa(next(iter(x.values()))) if sa else _oficial_original(x["cuadro 1"])
    except Exception as e:  # noqa: BLE001
        print(f"  Excel de consumo del INDEC no disponible ({str(e)[:80]}); se usa datos.gob.ar")
        r = _get(DATOSGOB, {"ids": "3.2_DGCP_D_2004_T_27" if sa else "4.2_MGCP_2004_T_25",
                            "limit": 5000, "format": "json", "metadata": "none"})
        return pd.Series({pd.Timestamp(f): v for f, v in r.json()["data"]}, dtype="float64").dropna()


def serie(nombre: str) -> pd.Series:
    """Punto de entrada para fetch.py (fuente "consumo" del catálogo)."""
    if nombre == "meli_gmv":
        return pd.Series({pd.Period(k, "Q").start_time: float(v) for k, v in MELI_GMV.items()})
    if nombre in ("oficial", "oficial_sa"):
        return _oficial(nombre == "oficial_sa")
    if nombre in ("automotores", "motovehiculos"):
        return _patentamientos(nombre)
    return (_super() if nombre.startswith("super") else _pagos())[nombre]


# ---------------------------------------------------------------- cálculo
def _ia(s: pd.Series, n: int) -> pd.Series:
    return ((s / s.shift(n) - 1) * 100).dropna()


def _trim_ia(s: pd.Series) -> pd.Series:
    """Serie mensual -> variación interanual de la suma de cada trimestre completo."""
    return _ia(s.resample("QS").sum(min_count=3), 4)


def _empalmar(deb: pd.Series) -> tuple[pd.Series, float]:
    """Corrige el salto de las compras con débito (en términos reales) de agosto de 2026.

    Compara cuánto subieron de julio a agosto, septiembre y octubre de 2026 con la mediana de esos mismos meses en
    los años anteriores. La diferencia es el factor de empalme, que divide los datos desde agosto de 2026. No usa el
    dato oficial de consumo. Si el BCRA corrige la historia hacia atrás, el salto desaparece y el factor vuelve a 1."""
    log, base = np.log(deb), QUIEBRE_DEBITO - pd.DateOffset(months=1)
    saltos = []
    for h in range(3):
        mes = QUIEBRE_DEBITO + pd.DateOffset(months=h)
        previos = [log.get(mes - pd.DateOffset(years=k), np.nan) - log.get(base - pd.DateOffset(years=k), np.nan)
                   for k in range(1, 10)]
        saltos.append(log.get(mes, np.nan) - log.get(base, np.nan) - np.nanmedian(previos))
    salto = np.nanmean(saltos) if np.isfinite(saltos).any() else 0.0
    if abs(salto) < 0.10:  # dentro de lo que cambia un año normal
        return deb, 1.0
    factor = float(np.exp(salto))
    return deb.where(deb.index < QUIEBRE_DEBITO, deb / factor), factor


def _recta(x: pd.Series, y: pd.Series, antes_de=None, minimo=MIN_TRIM):
    """Coeficientes (a, b) de y = a + b·x desde CALIBRA_DESDE, solo con los trimestres anteriores a `antes_de`."""
    z = pd.concat([x, y], axis=1, keys=["x", "y"]).dropna().loc[CALIBRA_DESDE:]
    if antes_de is not None:
        z = z[z.index < antes_de]
    if len(z) < minimo:
        return None
    b, a = np.polyfit(z["x"], z["y"], 1)
    return a, b


def _indicador(pagos: pd.Series, ofi: pd.Series) -> pd.Series:
    """Indicador mensual (trimestre móvil). Los dos primeros años usan la recta de esos mismos años."""
    x = _ia(pagos.rolling(3).sum(), 12)
    x = x[x.index >= pd.Timestamp(CALIBRA_DESDE) + pd.DateOffset(months=2)]
    xq = _a_trimestre(x)
    inicial = _recta(xq, ofi, antes_de=PRUEBA_DESDE)
    out = {}
    for t, v in x.items():
        coef = _recta(xq, ofi, antes_de=t.to_period("Q").start_time) or inicial
        if coef:
            out[t] = coef[0] + coef[1] * v
    return pd.Series(out, dtype="float64")


def _a_trimestre(s: pd.Series) -> pd.Series:
    """Del trimestre móvil a los trimestres calendario, fechados en su primer mes como el dato oficial."""
    q = s[s.index.month % 3 == 0]
    return pd.Series(q.values, index=q.index - pd.DateOffset(months=2), dtype="float64")


def derivar(data: dict[str, pd.Series]) -> dict[str, pd.Series]:
    """Series calculadas del bloque de consumo."""
    def g(k):
        return data.get(k, pd.Series(dtype="float64"))

    m, ipc = {}, g("ipc")
    if ipc.empty:
        return m

    def real(k):
        return (g(k) * ipc.iloc[-1] / ipc.reindex(g(k).index)).dropna()

    ofi = _ia(g("consumo_const"), 4)
    if not ofi.empty:
        m["consumo_oficial_ia"] = ofi

    # ---- Pagos reales e indicador
    cred, deb, efe = real("pagos_credito"), real("pagos_debito"), real("extracciones_efectivo")
    if not cred.empty and not deb.empty and not efe.empty:
        partes = pd.concat({
            "compras_credito_real": cred, "compras_debito_real": _empalmar(deb)[0],
            "compras_qr_real": real("pagos_qr").add(real("pagos_prepagas"), fill_value=0), "efectivo_real": efe,
        }, axis=1).dropna()
        m.update({k: partes[k] for k in partes})
        m["pagos_real"] = partes.sum(axis=1)
        m["pagos_real_ia"] = _ia(m["pagos_real"], 12)
        if not ofi.empty:
            ind = _indicador(m["pagos_real"], ofi)
            m["consumo_ind_ia"], m["consumo_ind_q"] = ind, _a_trimestre(ind)
            error = _errores(m["consumo_ind_q"], ofi)
            if len(error):
                rmse = float(np.sqrt((error ** 2).mean()))
                m["consumo_ind_min"], m["consumo_ind_max"] = ind - rmse, ind + rmse

    # ---- Consumo online, por trimestre para compararlo con el dato oficial
    if not g("meli_gmv").empty:
        precios = _ia(ipc.resample("QS").mean(), 4)
        m["meli_real_ia"] = (((1 + g("meli_gmv") / 100) / (1 + precios / 100) - 1) * 100).dropna()
    if not g("super_online").empty and not g("super_precios").empty:
        m["super_online_real_ia"] = _trim_ia((g("super_online") / g("super_precios")).dropna())
        m["super_online_pct"] = (g("super_online") / g("super_total") * 100).dropna()
    if not g("ecommerce_credito").empty:
        m["ecommerce_real_ia"] = _trim_ia(real("ecommerce_credito"))

    # ---- Patentamientos
    for k in ("patent_autos", "patent_motos"):
        if not g(k).empty:
            m[f"{k}_ia"] = _ia(g(k), 12)
    return {k: s for k, s in m.items() if not s.empty}


# ---------------------------------------------------------------- validez
def _errores(est: pd.Series, ofi: pd.Series) -> pd.Series:
    return (ofi - est).dropna().loc[PRUEBA_DESDE:]


def _puntaje(nombre: str, est: pd.Series, ofi: pd.Series, corr=None, n_corr=None) -> dict:
    """Error y aciertos de dirección (acelera o frena contra el trimestre anterior) fuera de muestra."""
    e = _errores(est, ofi)
    previo = ofi.shift(1).reindex(e.index)
    acierta = np.sign(ofi.reindex(e.index) - previo) == np.sign(est.reindex(e.index) - previo)
    return {"nombre": nombre, "corr": None if corr is None else round(float(corr), 2), "n_corr": n_corr,
            "rmse": round(float(np.sqrt((e ** 2).mean())), 1) if len(e) else None,
            "dir": int(acierta.sum()), "n": len(e)}


def _probar(nombre: str, x: pd.Series, ofi: pd.Series) -> dict:
    """Le toma a otra serie el mismo examen que al indicador: recta con los trimestres previos y comparación."""
    z = pd.concat([x, ofi], axis=1, keys=["x", "y"]).dropna().loc[CALIBRA_DESDE:]
    est = {}
    for t in z.loc[PRUEBA_DESDE:].index:
        coef = _recta(x, ofi, antes_de=t, minimo=6)
        if coef:
            est[t] = coef[0] + coef[1] * z.at[t, "x"]
    return _puntaje(nombre, pd.Series(est, dtype="float64"), ofi, z["x"].corr(z["y"]), len(z))


def resumen(dfm: pd.DataFrame) -> dict:
    """Tabla de validez y seguimiento para el dashboard, a partir de la tabla mensual."""
    def g(k):
        return dfm[k].dropna() if k in dfm else pd.Series(dtype="float64")

    ofi, ind, ind_q = g("consumo_oficial_ia"), g("consumo_ind_ia"), g("consumo_ind_q")
    if ofi.empty or ind.empty:
        return {}
    e = _errores(ind_q, ofi)
    rmse = float(np.sqrt((e ** 2).mean()))
    xq = _a_trimestre(_ia(g("pagos_real").rolling(3).sum(), 12))
    a, b = _recta(xq, ofi)
    z = pd.concat([xq, ofi], axis=1, keys=["x", "y"]).dropna().loc[CALIBRA_DESDE:]

    tabla = [_puntaje("Indicador: pagos reales (tarjetas, QR y efectivo)", ind_q, ofi, z["x"].corr(z["y"]), len(z))]
    sa = g("consumo_const_sa")
    if not sa.empty:
        # variación interanual que resulta si el consumo desestacionalizado no cambia contra el trimestre anterior
        arrastre = ((sa.shift(1) / sa.shift(4) - 1) * 100).dropna()
        tabla.append(_puntaje("Referencia: suponer que el consumo no cambió desde el último dato", arrastre, ofi))
    for nombre, x in (
        ("Actividad económica (EMAE)", _trim_ia(g("emae_original"))),
        ("Supermercados, ventas totales", _trim_ia(g("super_const"))),
        ("Mayoristas", _trim_ia(g("mayoristas_const"))),
        ("Patentamientos de autos", _trim_ia(g("patent_autos"))),
        ("Patentamientos de motos", _trim_ia(g("patent_motos"))),
        ("Mercado Libre Argentina, ventas", g("meli_real_ia")),
        ("Supermercados, ventas online", g("super_online_real_ia")),
    ):
        if not x.empty:
            tabla.append(_probar(nombre, x, ofi))
    tabla.sort(key=lambda f: (f["rmse"] is None, f["rmse"]))

    deb = (g("pagos_debito") / g("ipc")).dropna()
    fecha = "%Y-%m-%d"
    return {
        "a": round(a, 1), "b": round(b, 2), "r2": round(float(z["x"].corr(z["y"]) ** 2), 2), "n": len(z),
        "rmse": round(rmse, 1), "en_banda": int((e.abs() <= rmse).sum()), "n_prueba": len(e),
        "tabla": tabla,
        "historial": [{"trim": t.strftime(fecha), "est": round(float(v), 1),
                       "ofi": round(float(ofi[t]), 1) if t in ofi.index else None}
                      for t, v in ind_q.loc[PRUEBA_DESDE:].items()],
        "empalme": round(_empalmar(deb)[1], 2) if not deb.empty else None,
    }


def diagnostico():
    """Prueba las fuentes desde GitHub Actions: workflow "Descubrir series" con el texto modulo:consumo."""
    for k in ("credito", "debito", "prepagas", "qr", "efectivo", "ecommerce", "super_total", "super_online",
              "super_precios", "automotores", "motovehiculos", "oficial", "oficial_sa", "meli_gmv"):
        try:
            s = serie(k)
            print(f"  OK   {k:15s} {len(s):4d} obs, {s.index.min():%Y-%m} a {s.index.max():%Y-%m}, último {s.iloc[-1]:,.1f}")
        except Exception as e:  # noqa: BLE001
            print(f"  FAIL {k:15s} {type(e).__name__}: {e}")
