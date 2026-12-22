"""Exploración temporal de fuentes de consumo (se borra antes del PR)."""
import io, re, sys, html, traceback
import pandas as pd, requests, urllib3
urllib3.disable_warnings()
S = requests.Session()
S.headers["User-Agent"] = "Mozilla/5.0 (compatible; economic-data-script/1.0)"

def g(url, **k):
    r = S.get(url, timeout=90, **k)
    return r

def txt(h):
    h = re.sub(r"(?is)<(script|style).*?</\1>", " ", h)
    h = re.sub(r"(?i)</(tr|p|div|li|h\d)>|<br[^>]*>", "\n", h)
    h = re.sub(r"(?s)<[^>]+>", " | ", h)
    h = html.unescape(h).replace("\xa0", " ")
    out = []
    for ln in h.splitlines():
        ln = re.sub(r"(\s*\|\s*)+", " | ", ln).strip(" |")
        ln = re.sub(r"\s+", " ", ln)
        if ln: out.append(ln)
    return out

def sec():
    r = g("https://data.sec.gov/submissions/CIK0001099590.json")
    print("SEC submissions", r.status_code, len(r.content))
    j = r.json()
    rec = pd.DataFrame(j["filings"]["recent"])
    print(rec.columns.tolist()); print([f["name"] for f in j["filings"]["files"]])
    k = rec[(rec.form == "8-K") & rec["items"].str.contains("2.02", regex=False)]
    print(k[["accessionNumber", "filingDate", "reportDate", "primaryDocument", "items"]].head(40).to_csv(index=False))
    for i, row in enumerate(k.head(3).itertuples()):
        acc = row.accessionNumber.replace("-", "")
        ix = g(f"https://www.sec.gov/Archives/edgar/data/1099590/{acc}/index.json")
        items = ix.json()["directory"]["item"]
        print(row.filingDate, acc, [(x["name"], x["size"]) for x in items if x["name"].endswith((".htm", ".html", ".pdf", ".xlsx"))])
        for x in items:
            if not x["name"].endswith((".htm", ".html")) or "index" in x["name"]: continue
            d = g(f"https://www.sec.gov/Archives/edgar/data/1099590/{acc}/{x['name']}")
            L = txt(d.text)
            hits = [n for n, ln in enumerate(L) if "Argentin" in ln]
            print("  DOC", x["name"], len(L), "líneas;", len(hits), "con Argentina")
            shown = set()
            for n in hits[:25]:
                for m in range(max(0, n - 6), min(len(L), n + 8)):
                    if m not in shown:
                        shown.add(m); print("    ", m, L[m][:260])
                print("     ..")

def bcra():
    for u in ("https://www.bcra.gob.ar/informe-de-pagos-minoristas/", "https://www.bcra.gob.ar/pagos-minoristas/", "https://www.bcra.gob.ar/informe-pagos-minoristas/", "https://www.bcra.gob.ar/medios-de-pago/", "https://www.bcra.gob.ar/en/retail-payments-report/"):
        try:
            r = g(u, verify=False); ls = sorted(set(re.findall(r'https?://[^"\']+\.xlsx?', r.text)))
            print(u, r.status_code, len(r.text), ls[:6], sorted(set(re.findall(r'href="([^"]*pagos-minoristas[^"]*)"', r.text)))[:8])
        except Exception as e: print(u, e)
    r = g("https://www.bcra.gob.ar/archivos/Pdfs/PublicacionesEstadisticas/informes/series-informe-mensual-pagos-minoristas-2026-10.xlsx", verify=False)
    print("BCRA", r.status_code, r.headers.get("Last-Modified"))
    xl = pd.read_excel(io.BytesIO(r.content), sheet_name=None, header=None)
    for h, cols in (("Tarjetas", None), ("Transferencias de fondos", [0, 7, 8, 9, 10]), ("Tarjeta de credito por canal", None), ("TC Modalidad de pago", None), ("Resto", [0, 5, 6, 7, 8, 9, 10, 11, 12]), ("Cuentas de pago y fondos invert", None)):
        d = xl[h]; d = d if cols is None else d[cols]
        print(f"<<<{h}"); print(d.dropna(how="all").to_csv(index=False, header=False)); print(">>>")
    for h, d in xl.items():
        for v in d[0].dropna():
            if isinstance(v, str) and len(v) > 12: print("NOTA", h, v)

def indec():
    r = g("https://www.indec.gob.ar/ftp/cuadros/economia/serie_supermercados.xlsx")
    print("INDEC", r.status_code, r.headers.get("Last-Modified"))
    xl = pd.read_excel(io.BytesIO(r.content), sheet_name=None, header=None)
    for h in ("Cuadro 1", "Cuadro 2", "Cuadro 4."):
        print(f"<<<{h}"); print(xl[h].dropna(how="all").dropna(how="all", axis=1).to_csv(index=False, header=False)); print(">>>")

def dg(ids, nom):
    r = g("https://apis.datos.gob.ar/series/api/series/", params={"ids": ids, "limit": 5000, "start_date": "2004-01-01", "format": "json", "metadata": "none"})
    if r.status_code != 200: print(nom, ids, "HTTP", r.status_code, r.text[:150]); return
    d = r.json()["data"]; print(f"<<<{nom}"); print("\n".join(f"{a},{b}" for a, b in d)); print(">>>")

def datos():
    for q in ("Oferta y Demanda Globales consumo privado trimestral 2004", "consumo privado millones de pesos de 2004 trimestral", "importaciones bienes de consumo", "importaciones resto courier", "servicios postales courier importaciones", "ventas electrodomesticos articulos para el hogar", "indice de ventas minoristas", "patentamiento vehiculos", "recaudacion iva dgi neto", "tarjeta consumos no residentes viajes"):
        r = g("https://apis.datos.gob.ar/series/api/search/", params={"q": q, "limit": 12}); print("###", q)
        for d in r.json().get("data", []):
            f, ds = d["field"], d["dataset"]; print("  ", f["id"], "|", f.get("description"), "|", f["frequency"], "|", f.get("time_index_end"), "|", f.get("units"), "|", ds.get("title"))
    for i, n in (("4.2_DGCP_2004_T_17", "a"), ("3.2_DGCP_D_2004_T_27", "consumo_sa"), ("4.4_DGCP_2004_T_17", "b"), ("4.2_DGCP_2004_T_16", "c"), ("142.3_IVA_D_2001_M_7", "iva_dgi"), ("142.3_IVA_DA_2001_M_7", "iva_dga"), ("458.1_VENTAS_TOTTES_ABRI_M_33_40", "shoppings_const")):
        try: dg(i, n)
        except Exception as e: print(n, e)

def dnrpa():
    for u in ("https://datos.jus.gob.ar/api/3/action/package_search?q=inscripciones+iniciales&rows=10", "https://datos.jus.gob.ar/api/3/action/package_search?q=automotores&rows=20"):
        try:
            r = g(u); print(u, r.status_code)
            for p in r.json()["result"]["results"]:
                print("  ", p["name"], p.get("metadata_modified"), [(x["name"][:60], x["url"]) for x in p["resources"]][:4])
        except Exception as e: print(u, e)


def sec2():
    r = g("https://data.sec.gov/submissions/CIK0001099590.json"); j = r.json()
    rec = pd.DataFrame(j["filings"]["recent"])
    k = rec[(rec.form == "8-K") & rec["items"].str.contains("2.02", regex=False)]
    for i, row in enumerate(k.itertuples()):
        acc = row.accessionNumber.replace("-", "")
        base = f"https://www.sec.gov/Archives/edgar/data/1099590/{acc}/"
        if i == 0:
            for u in (base + "index.json", base, base + row.primaryDocument, base + row.accessionNumber + ".txt", base + row.accessionNumber + "-index.htm"):
                x = g(u); print(u, x.status_code, len(x.content), repr(re.sub(r"\s+", " ", x.text[:300])))
        try:
            x = g(base + row.accessionNumber + ".txt")
        except Exception as e:
            print(row.filingDate, e); continue
        if x.status_code != 200:
            print(row.filingDate, "HTTP", x.status_code); 
            if i > 2: break
            continue
        docs = re.findall(r"(?s)<DOCUMENT>\s*<TYPE>([^\n<]+).*?<FILENAME>([^\n<]+).*?<TEXT>(.*?)</TEXT>", x.text)
        print("=====", row.filingDate, [(a.strip(), b.strip(), len(c)) for a, b, c in docs if b.strip().endswith((".htm", ".html"))])
        for a, b, c in docs:
            if not a.strip().startswith("EX-99"): continue
            L = txt(c)
            hits = [n for n, ln in enumerate(L) if re.search(r"Argentin", ln)]
            keep = set()
            for n in hits:
                ctx = " ".join(L[max(0, n - 3):n + 6])
                if re.search(r"(?i)items|GMV|volume|FX.?neutral|growth", ctx):
                    keep |= set(range(max(0, n - 2), min(len(L), n + 4)))
            prev = None
            for m in sorted(keep):
                if prev is not None and m > prev + 1: print("     ..")
                print("    ", m, L[m][:230]); prev = m

def autos():
    j = g("https://datos.jus.gob.ar/api/3/action/package_search?q=estadistica+tramites&rows=20").json()["result"]["results"]
    for p in j:
        if p["name"] not in ("estadistica-de-tramites-de-automotores", "estadistica-de-tramites-de-motovehiculos"): continue
        for x in p["resources"]:
            if "iniciales" in x["url"] and x["url"].endswith(".csv"):
                r = g(x["url"]); print(p["name"], x["url"], r.status_code, len(r.content), r.headers.get("Last-Modified"))
                d = pd.read_csv(io.BytesIO(r.content), low_memory=False); print(d.head(3).to_csv(index=False)); print(d.columns.tolist())
                a = [c for c in d.columns if "anio" in c][0]; m = [c for c in d.columns if "mes" in c][0]; q = [c for c in d.columns if "cantidad" in c][0]
                t = d.groupby([a, m])[q].sum().reset_index(); t = t[t[a] >= 2010]
                print("<<<" + p["name"]); print(t.to_csv(index=False, header=False)); print(">>>")

def cons():
    for i, n in (("4.2_MGCP_2004_T_25", "consumo_orig"), ("74.3_IIBCO_0_M_32", "impo_consumo"), ("74.3_IIR_0_M_23", "impo_resto"), ("81.2_IICIBC_0_T_48", "impo_bc_cant"), ("458.1_VENTAS_TOTADA_0_M_52_56", "shoppings_sa")):
        try: dg(i, n)
        except Exception as e: print(n, e)
    for u in ("https://www.indec.gob.ar/ftp/cuadros/economia/sh_oferta_demanda_12_26.xls", "https://www.indec.gob.ar/ftp/cuadros/economia/sh_oferta_demanda_desest_12_26.xls", "https://www.indec.gob.ar/ftp/cuadros/economia/sh_oferta_demanda_09_26.xls", "https://www.indec.gob.ar/Nivel4/Tema/3/9/47"):
        r = g(u); print(u, r.status_code, len(r.content), r.headers.get("Last-Modified"), sorted(set(re.findall(r"ftp/cuadros/economia/[^\"' >]+", r.text)))[:20] if "Nivel4" in u else "")

def meses():
    for y, m in [(2025, 6), (2025, 9), (2025, 10), (2025, 11), (2025, 12)] + [(2026, k) for k in range(1, 13)]:
        ok = []
        for pat in ("informes/series-informe-mensual-pagos-minoristas-", "informes/series-informe-pagos-minoristas-", "Informes/series-informe-mensual-pagos-minoristas-", "informes/series-pagos-minoristas-"):
            u = f"https://www.bcra.gob.ar/archivos/Pdfs/PublicacionesEstadisticas/{pat}{y}-{m:02d}.xlsx"
            try:
                r = S.head(u, timeout=40, verify=False, allow_redirects=True)
                if r.status_code == 200: ok.append((pat, r.headers.get("Last-Modified"), r.headers.get("Content-Length")))
            except Exception as e: ok.append(str(e)[:60])
        print(y, m, ok)
    r = g("https://www.bcra.gob.ar/listado-informe-de-pagos-minoristas/", verify=False)
    print(r.status_code, len(r.text), sorted(set(re.findall(r'href="([^"]*(?:pagos-minoristas|xlsx)[^"]*)"', r.text)))[:40])

def diagnostico():
    for f in (sec2, autos, cons, meses):
        print(f"\n######## {f.__name__}")
        try: f()
        except Exception: traceback.print_exc(file=sys.stdout)
