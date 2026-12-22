"""Exploración temporal (se borra antes del PR)."""
import io, re, sys, traceback
import pandas as pd, requests, urllib3
urllib3.disable_warnings()
S = requests.Session(); S.headers["User-Agent"] = "Mozilla/5.0 (compatible; economic-data-script/1.0)"

def oferta():
    r = S.get("https://www.indec.gob.ar/ftp/cuadros/economia/sh_oferta_demanda_12_26.xls", timeout=60)
    xl = pd.read_excel(io.BytesIO(r.content), sheet_name=None, header=None)
    for h, d in xl.items():
        print("HOJA", repr(h), d.shape, "|", " / ".join(str(x) for x in d.iloc[:4, 0].dropna().tolist())[:200])
    for h in list(xl)[:9]:
        d = xl[h]
        for i in range(len(d)):
            t = str(d.iloc[i, 0])
            if re.search(r"(?i)consumo privado|^\s*per[ií]odo|a[ñn]o", t) or i in (2, 3, 4, 5):
                print("  ", h, i, [str(v)[:14] for v in d.iloc[i, :8].tolist()], "...", [str(v)[:14] for v in d.iloc[i, -8:].tolist()])

def meli():
    for u in ("https://investor.mercadolibre.com/", "https://investor.mercadolibre.com/results-center", "https://investor.mercadolibre.com/financials/quarterly-results", "https://investor.mercadolibre.com/financial-information/quarterly-results", "https://investor.mercadolibre.com/news-and-events", "https://investor.mercadolibre.com/sites/mercadolibre/files/2025-10/MELI-Shareholder-Letter-Q3-25.pdf"):
        try:
            r = S.get(u, timeout=40)
            L = sorted(set(re.findall(r'href="([^"]+)"', r.text))) if "html" in r.headers.get("Content-Type", "") else []
            print(u, r.status_code, r.headers.get("Content-Type"), len(r.content), [x for x in L if re.search(r"(?i)letter|result|quarter|\.pdf|\.xls", x)][:25])
        except Exception as e: print(u, type(e).__name__, str(e)[:120])

def diagnostico():
    for f in (oferta, meli):
        print(f"\n######## {f.__name__}")
        try: f()
        except Exception: traceback.print_exc(file=sys.stdout)
