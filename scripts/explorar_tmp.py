"""Exploración temporal (se borra antes del PR)."""
import base64, html, io, re, sys, traceback
import pdfplumber, requests
S = requests.Session(); S.headers["User-Agent"] = "Mozilla/5.0 (compatible; economic-data-script/1.0)"

def enlaces(u):
    r = S.get(u, timeout=40); out = []
    for f in re.findall(r'file=([A-Za-z0-9+/=_\-]+)', html.unescape(r.text)):
        f += "=" * (-len(f) % 4)
        try: d = base64.b64decode(f).decode("utf8", "replace")
        except Exception: continue
        if d.startswith("http") and d not in out: out.append(d)
    return r.status_code, out

def meli():
    vistos = []
    for u in ("https://investor.mercadolibre.com/", "https://investor.mercadolibre.com/news-and-events", "https://investor.mercadolibre.com/financials", "https://investor.mercadolibre.com/results", "https://investor.mercadolibre.com/financial-information", "https://investor.mercadolibre.com/quarterly-results"):
        try:
            c, L = enlaces(u); print(u, c, len(L)); vistos += [x for x in L if x not in vistos]
        except Exception as e: print(u, type(e).__name__, str(e)[:100])
    home = S.get("https://investor.mercadolibre.com/", timeout=40).text
    print("rutas internas:", sorted(set(re.findall(r'href="(/[^"#?]{2,80})', home)))[:60])
    for x in vistos:
        n = x.rsplit("/", 1)[-1]
        if re.search(r"(?i)press_release|financial-results|shareholder|letter|earnings", n) and not re.search(r"(?i)to_report|pricing", n):
            print("\n---", n, x)
            try:
                b = S.get(x, timeout=60); print(b.status_code, len(b.content))
                with pdfplumber.open(io.BytesIO(b.content)) as pdf:
                    print("páginas", len(pdf.pages))
                    for i, pg in enumerate(pdf.pages):
                        for l in (pg.extract_text() or "").split("\n"):
                            if re.search(r"(?i)argentina", l) and re.search(r"(?i)gmv|gross merch|%|items|fx", l): print("  p", i + 1, "|", l[:220])
            except Exception as e: print(type(e).__name__, str(e)[:150])

def diagnostico():
    for f in (meli,):
        print(f"\n######## {f.__name__}")
        try: f()
        except Exception: traceback.print_exc(file=sys.stdout)
