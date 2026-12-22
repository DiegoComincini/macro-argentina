"""Herramienta de diagnóstico: busca IDs de series en datos.gob.ar y lista las
variables de la API del BCRA. No es parte de la actualización diaria; se corre a
mano (Actions > "Descubrir series") cuando hay que buscar o reemplazar una serie.
"""
import sys
import requests
import urllib3

urllib3.disable_warnings()
S = requests.Session()
S.headers["User-Agent"] = "macro-argentina-dashboard/1.0"

SEARCH = "https://apis.datos.gob.ar/series/api/search/"
SERIES = "https://apis.datos.gob.ar/series/api/series/"

QUERIES = [
    "indice precios consumidor nivel general nacional",
    "emae desestacionalizado",
    "emae original",
    "resultado primario sector publico nacional",
    "resultado financiero sector publico nacional",
    "M2 privado",
    "base monetaria",
    "indice de salarios total",
    "ripte",
    "exportaciones total",
    "importaciones total",
    "saldo comercial",
    "recaudacion tributaria total",
    "confianza del consumidor",
    "deuda bruta administracion central",
    "tasa de desocupacion",
    "pobreza personas",
    "depositos sector privado",
    "prestamos sector privado",
    "reservas internacionales",
    "riesgo pais",
]

CANDIDATES = [
    "148.3_INIVELNAL_DICI_M_26",
    "143.3_NO_PR_2004_A_31",
    "143.3_NO_PR_2004_A_21",
    "149.1_TL_INDIIOS_OCTU_0_21",
    "158.1_REPTE_0_0_5",
    "45.2_ECTDT_0_T_33",
    "74.3_IET_0_M_16",
    "74.3_IIT_0_M_25",
    "172.3_TL_RECAION_M_0_0_17",
]


def search(q):
    try:
        r = S.get(SEARCH, params={"q": q, "limit": 8}, timeout=60)
        r.raise_for_status()
        print(f"\n### {q}")
        for d in r.json().get("data", []):
            f = d.get("field", {})
            ds = d.get("dataset", {})
            print(
                f"  {f.get('id')} | {f.get('description') or f.get('title')} | "
                f"{f.get('frequency')} | {f.get('time_index_start')}->{f.get('time_index_end')} | "
                f"{f.get('units')} | {ds.get('title')}"
            )
    except Exception as e:
        print(f"\n### {q}: ERROR {e}")


def check(i):
    try:
        r = S.get(SERIES, params={"ids": i, "limit": 1, "sort": "desc", "metadata": "simple"}, timeout=60)
        j = r.json()
        meta = j.get("meta", [{}, {}])
        print(f"  OK {i}: {j.get('data')} | {meta[1].get('field', {}).get('description') if len(meta) > 1 else ''}")
    except Exception as e:
        print(f"  FAIL {i}: {e}")


def bcra():
    for ver in ("v4.0", "v3.0"):
        url = f"https://api.bcra.gob.ar/estadisticas/{ver}/monetarias"
        try:
            r = S.get(url, timeout=60, verify=False)
            print(f"\n### BCRA {ver}: HTTP {r.status_code}")
            res = r.json().get("results", [])
            for v in res:
                print(
                    f"  {v.get('idVariable')} | {v.get('descripcion')} | {v.get('categoria')} | "
                    f"{v.get('ultFechaInformada') or v.get('fecha')} | {v.get('ultValorInformado') or v.get('valor')}"
                )
            if res:
                vid = res[0].get("idVariable")
                r2 = S.get(f"{url}/{vid}", params={"desde": "2025-01-01", "hasta": "2025-01-10"}, timeout=60, verify=False)
                print("  SAMPLE:", r2.text[:600])
                return
        except Exception as e:
            print(f"\n### BCRA {ver}: ERROR {e}")


def other():
    for url in [
        "https://api.argentinadatos.com/v1/finanzas/indices/riesgo-pais/ultimo",
        "https://api.argentinadatos.com/v1/cotizaciones/dolares/blue",
        "https://dolarapi.com/v1/dolares",
        "https://query1.finance.yahoo.com/v8/finance/chart/ZS=F?range=5d&interval=1d",
    ]:
        try:
            r = S.get(url, timeout=60)
            print(f"\n### {url}: HTTP {r.status_code} {r.text[:300]}")
        except Exception as e:
            print(f"\n### {url}: ERROR {e}")


if __name__ == "__main__":
    qs = [x.strip() for a in sys.argv[1:] for x in a.split(";") if x.strip()]
    for q in (qs or QUERIES):
        if q.startswith("modulo:"):
            # modulo:<nombre>: corre diagnostico() de scripts/<nombre>.py (prueba una fuente nueva desde Actions)
            import importlib
            try:
                importlib.import_module(q[7:]).diagnostico()
            except Exception as e:
                print(f"\n### {q}: ERROR {type(e).__name__}: {e}")
        elif q.startswith("url:"):
            try:
                r = S.get(q[4:], timeout=60)
                print(f"\n### {q}: HTTP {r.status_code} {r.text[:700]}")
            except Exception as e:
                print(f"\n### {q}: ERROR {e}")
        elif q.startswith("pdf:"):
            # pdf:<url>|<regex opcional>: imprime el texto (o solo las líneas que coinciden, con contexto)
            import io, re
            import pdfplumber
            url, _, pat = q[4:].partition("|")
            try:
                r = S.get(url, timeout=120)
                print(f"\n### {url}: HTTP {r.status_code} {len(r.content)} bytes")
                with pdfplumber.open(io.BytesIO(r.content)) as pdf:
                    lines = []
                    for n, pg in enumerate(pdf.pages, 1):
                        for ln in (pg.extract_text() or "").splitlines():
                            lines.append(f"p{n}: {ln}")
                print(f"  {len(lines)} líneas")
                if pat:
                    hits = [i for i, ln in enumerate(lines) if re.search(pat, ln, re.I)]
                    shown = set()
                    for i in hits[:40]:
                        for j in range(max(0, i - 2), min(len(lines), i + 12)):
                            if j not in shown:
                                print("  " + lines[j][:220]); shown.add(j)
                        print("  ...")
                else:
                    for ln in lines[:400]:
                        print("  " + ln[:220])
            except Exception as e:
                print(f"\n### {q}: ERROR {e}")
        elif q.startswith("xlsx:"):
            import io
            import pandas as pd
            try:
                r = S.get(q[5:], timeout=120)
                print(f"\n### {q}: HTTP {r.status_code} {len(r.content)} bytes")
                xl = pd.read_excel(io.BytesIO(r.content), sheet_name=None, header=None)
                for name, df in xl.items():
                    print(f"  hoja {name!r}: {df.shape}")
                    print(df.head(15).to_string(max_colwidth=40)[:3000])
                    print(df.tail(5).to_string(max_colwidth=40)[:1500])
            except Exception as e:
                print(f"\n### {q}: ERROR {e}")
        elif q.startswith("find:"):
            # find:<url>|<regex>: muestra las coincidencias del regex en el texto de la respuesta
            import re
            url, _, pat = q[5:].partition("|")
            try:
                r = S.get(url, timeout=120)
                ms = sorted(set(re.findall(pat, r.text)))
                print(f"\n### {url}: HTTP {r.status_code}; {len(ms)} coincidencias")
                for m in ms[:80]:
                    print("  ", m)
            except Exception as e:
                print(f"\n### {q}: ERROR {e}")
        elif q.startswith("csv:"):
            import io
            import pandas as pd
            try:
                r = S.get(q[4:], timeout=120)
                print(f"\n### {q}: HTTP {r.status_code} {len(r.content)} bytes")
                txt = r.content.decode("utf-8", errors="replace") if r.content[:3] != b"\xef\xbb\xbf" else r.content[3:].decode("utf-8")
                rows = txt.splitlines()
                print(f"  {len(rows)} filas")
                for ln in rows[:12] + ["..."] + rows[-6:]:
                    print("  " + ln[:300])
            except Exception as e:
                print(f"\n### {q}: ERROR {e}")
        elif q.startswith("bcra:"):
            vid, desde = (q[5:].split(",") + ["2003-01-01"])[:2]
            try:
                r = S.get(f"https://api.bcra.gob.ar/estadisticas/v4.0/monetarias/{vid}", params={"desde": desde, "limit": 3000}, timeout=60, verify=False)
                det = r.json()["results"][0]["detalle"]
                print(f"\n### {q}: {len(det)} obs; últimos {det[:3]}; primeros {det[-3:]}")
            except Exception as e:
                print(f"\n### {q}: ERROR {e}")
        else:
            search(q)
    if qs:
        sys.exit(0)
    print("\n### Candidatos")
    for c in CANDIDATES:
        check(c)
    bcra()
    other()
