"""Planilla mensual de Reservas Internacionales y Liquidez en Moneda Extranjera del BCRA.

Es el formato estándar del FMI (NEDD / SDDS). El BCRA la publica en PDF, un archivo por mes:
https://www.bcra.gob.ar/archivos/Pdfs/PublicacionesEstadisticas/tempMMAA.pdf

De cada planilla se extraen estos datos, en millones de USD al último día del mes.
Los flujos de salida vienen con signo negativo en el PDF; acá se guardan en positivo.

  brutas         I.A    Activos de reserva oficiales (reservas brutas)
  oro, oro_oz    I.A(4) Oro: valor y volumen (millones de onzas troy)
  am_1m          II.1   Salidas del BCRA en moneda extranjera a 1 mes (encajes y otros depósitos a la vista)
  am_1a3m        II.1   ... de 1 a 3 meses
  am_3a12m       II.1   ... de 3 a 12 meses (BOPREAL, préstamos, etc.)
  am_forwards    II.2   Posición vendida a término del BCRA (tramo a término de swaps de monedas: swap con China)
  am_repos       II.3   Recompras (repos) del BCRA que vencen en 12 meses
  gc_1m, gc_1a3m, gc_3a12m  II.1  Vencimientos de deuda en moneda extranjera del Gobierno Central
  gc_capital, gc_intereses  II.1  ... los mismos 12 meses separados en capital e intereses
  fut_cortas, fut_largas    IV.1(b) Futuros y forwards de dólar liquidables en pesos (posición del BCRA)

El primer año que se corre baja todas las planillas desde DESDE; después solo las nuevas
(y revisa los últimos meses por si el BCRA corrige). El resultado queda en docs/data/nedd.csv.
"""
from __future__ import annotations

import io
import re
from functools import lru_cache
from pathlib import Path

import pandas as pd
import requests

URL = "https://www.bcra.gob.ar/archivos/Pdfs/PublicacionesEstadisticas/temp{mm:02d}{yy:02d}.pdf"
CACHE = Path(__file__).resolve().parents[1] / "docs" / "data" / "nedd.csv"
DESDE = "2014-01"
REVISAR_MESES = 3
MAX_DESCARGAS = 70  # por corrida: la historia completa se completa en pocas corridas sin pasar el límite de tiempo

S = requests.Session()
S.headers["User-Agent"] = "macro-argentina-dashboard/1.0"

NUM = re.compile(r"^\(?-?\d{1,3}(?:[.,]\d{3})*[.,]\d{2}\)?$")


def _num(t: str) -> float:
    """Acepta 48.565,45 (formato actual) y 26,969.61 (planillas viejas): el separador decimal es el
    antepenúltimo carácter, porque todos los valores vienen con dos decimales."""
    neg = t.startswith("(") and t.endswith(")")
    t = t.strip("()")
    t = t[:-3].replace(".", "").replace(",", "") + "." + t[-2:]
    v = float(t)
    return -v if neg else v


def _lineas(pdf):
    """Reconstruye las líneas de cada página con la posición horizontal de cada número."""
    out = []
    for n, pg in enumerate(pdf.pages):
        words = sorted(pg.extract_words(), key=lambda w: (round(w["top"], 1), w["x0"]))
        grupos, actual, top = [], [], None
        for w in words:
            if top is not None and abs(w["top"] - top) > 2.5:
                grupos.append(actual)
                actual = []
            if not actual:
                top = w["top"]
            actual.append(w)
        if actual:
            grupos.append(actual)
        for ws in grupos:
            ws = sorted(ws, key=lambda w: w["x0"])
            out.append({
                "pag": n,
                "txt": " ".join(w["text"] for w in ws),
                "nums": [(_num(w["text"]), w["x0"]) for w in ws if NUM.match(w["text"])],
                "words": ws,
            })
    return out


def _parse(content: bytes) -> dict:
    import pdfplumber

    with pdfplumber.open(io.BytesIO(content)) as pdf:
        L = _lineas(pdf)

    def find(pat, ini=0, fin=None):
        for i in range(ini, len(L) if fin is None else min(fin, len(L))):
            if re.search(pat, L[i]["txt"], re.I):
                return i
        return None

    def primero(i):
        return L[i]["nums"][0][0] if i is not None and L[i]["nums"] else None

    r = {}
    m = None
    for ln in L[:15]:
        m = re.search(r"(\d{2})/(\d{2})/(\d{2,4})", ln["txt"])
        if m:
            break
    if m:
        y = int(m.group(3))
        r["fecha_planilla"] = f"{y + 2000 if y < 100 else y}-{m.group(2)}-{m.group(1)}"

    r["brutas"] = primero(find(r"A\.\s*Activos de reserva oficiales"))
    r["oro"] = primero(find(r"\(4\)\s*Oro"))
    r["oro_oz"] = primero(find(r"onzas troy"))

    s2 = find(r"^II\.\s")
    s3 = find(r"^III\.\s", s2 or 0)
    s4 = find(r"^IV\.\s", s3 or 0)
    if s2 is None:
        return r
    # Frontera entre las columnas del BCRA (Autoridades Monetarias) y del Gobierno Central
    h = find(r"Autoridades\s+Monetarias\s+Gobierno\s+Central", s2, s3)
    bnd = None
    if h is not None:
        ws = {w["text"]: w for w in L[h]["words"]}
        try:
            c_am = (ws["Autoridades"]["x0"] + ws["Monetarias"]["x1"]) / 2
            c_gc = (ws["Gobierno"]["x0"] + ws["Central"]["x1"]) / 2
            bnd = (c_am + c_gc) / 2
        except KeyError:
            bnd = None

    def split(i):
        nums = L[i]["nums"] if i is not None else []
        if len(nums) >= 8 or bnd is None:
            return [v for v, _ in nums[:4]], [v for v, _ in nums[4:8]]
        return [v for v, x in nums if x < bnd], [v for v, x in nums if x >= bnd]

    def buckets(prefix, vals):
        # los egresos vienen con signo negativo (a veces con otro carácter de menos): se guardan en positivo
        if len(vals) >= 4:
            r[f"{prefix}_1m"], r[f"{prefix}_1a3m"], r[f"{prefix}_3a12m"] = (abs(v) + 0.0 for v in vals[1:4])

    # II.1: egresos (salidas) de capital e intereses, por plazo
    p = find(r"Préstamos en moneda extranjera", s2, s3)
    cap = find(r"egresos.*Capital", p or s2, s3)
    inte = find(r"^Intereses", cap or s2, s3)
    am_c, gc_c = split(cap)
    am_i, gc_i = split(inte)
    am = [abs(a) + abs(b) for a, b in zip(am_c, am_i)] if am_c and am_i and len(am_c) == len(am_i) else am_c
    gc = [abs(a) + abs(b) for a, b in zip(gc_c, gc_i)] if gc_c and gc_i and len(gc_c) == len(gc_i) else gc_c
    buckets("am", am)
    buckets("gc", gc)
    if gc_c:
        r["gc_capital"] = abs(gc_c[0]) + 0.0
    if gc_i:
        r["gc_intereses"] = abs(gc_i[0]) + 0.0

    # II.2: posiciones a término y futuros (en el BCRA: el tramo a término del swap con China)
    k = find(r"Posiciones agregadas cortas y largas de contratos a t", s2, s3)
    if k is not None:
        for j in range(k, min(k + 4, s3 or len(L))):
            if L[j]["nums"]:
                a, _ = split(j)
                if a:
                    r["am_forwards"] = abs(a[0]) + 0.0
                break
    # II.3: otros (recompras / repos)
    o = find(r"^3\.\s*Otros", s2, s3)
    if o is not None:
        a, _ = split(o)
        if a:
            r["am_repos"] = abs(a[0]) + 0.0

    # IV.1(b): instrumentos en moneda extranjera liquidados en pesos (futuros de dólar)
    if s4 is not None:
        b = find(r"liquidados por otros medios", s4)
        c = find(r"Activos dados en prenda", b or s4)
        if b is not None:
            cor = find(r"Posiciones cortas", b, c)
            lar = find(r"Posiciones largas", b, c)
            v = primero(cor)
            r["fut_cortas"] = abs(v) + 0.0 if v is not None else 0.0
            v = primero(lar)
            r["fut_largas"] = abs(v) + 0.0 if v is not None else 0.0
    return r


@lru_cache(maxsize=1)
def tabla() -> pd.DataFrame:
    """Tabla mensual (índice: último día del mes) con todas las planillas disponibles."""
    old = pd.read_csv(CACHE, parse_dates=["fecha"]).set_index("fecha") if CACHE.exists() else pd.DataFrame()
    hoy = pd.Timestamp.today()
    ult = hoy.to_period("M") - 1
    filas, bajadas = {}, 0
    # de la más nueva a la más vieja, así el último dato siempre está aunque falte historia
    for p in reversed(pd.period_range(DESDE, ult, freq="M")):
        fecha = p.to_timestamp(how="end").normalize()
        reciente = p > ult - REVISAR_MESES
        if not old.empty and fecha in old.index and not reciente:
            continue
        if bajadas >= MAX_DESCARGAS:
            print(f"  NEDD: límite de {MAX_DESCARGAS} planillas por corrida; el resto se baja en las próximas")
            break
        bajadas += 1
        url = URL.format(mm=p.month, yy=p.year % 100)
        try:
            resp = S.get(url, timeout=60)
            if resp.status_code != 200 or not resp.content.startswith(b"%PDF"):
                if not reciente:
                    filas[fecha] = {"ok": 0}
                continue
            vals = _parse(resp.content)
            vals["ok"] = 1 if vals.get("brutas") else 0
            filas[fecha] = vals
            print(f"  NEDD {p}: brutas {vals.get('brutas')}, futuros cortos {vals.get('fut_cortas')}, "
                  f"vencimientos Gob. 12m {sum(vals.get(k) or 0 for k in ('gc_1m', 'gc_1a3m', 'gc_3a12m')):.0f}")
        except Exception as e:  # noqa: BLE001
            print(f"  NEDD {p}: error {str(e)[:100]}")
    new = pd.DataFrame.from_dict(filas, orient="index")
    df = new.combine_first(old) if not old.empty else new
    df.index.name = "fecha"
    df = df.sort_index()
    if not df.empty:
        df.to_csv(CACHE, date_format="%Y-%m-%d", float_format="%.2f")
    return df


def serie(col: str) -> pd.Series:
    df = tabla()
    if df.empty or col not in df.columns:
        return pd.Series(dtype="float64")
    s = df.loc[df.get("ok", 1) == 1, col] if "ok" in df.columns else df[col]
    return pd.to_numeric(s, errors="coerce").dropna()
