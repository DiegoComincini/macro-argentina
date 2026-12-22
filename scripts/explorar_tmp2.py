"""Exploración temporal (se borra antes del PR): vuelca los archivos crudos para probar los parsers localmente."""
import base64, gzip, requests
S = requests.Session(); S.headers["User-Agent"] = "Mozilla/5.0 (compatible; economic-data-script/1.0)"
U = {"bcra.xlsx": "https://www.bcra.gob.ar/archivos/Pdfs/PublicacionesEstadisticas/informes/series-informe-mensual-pagos-minoristas-2026-10.xlsx",
     "super.xlsx": "https://www.indec.gob.ar/ftp/cuadros/economia/serie_supermercados.xlsx",
     "oferta.xls": "https://www.indec.gob.ar/ftp/cuadros/economia/sh_oferta_demanda_12_26.xls",
     "oferta_sa.xls": "https://www.indec.gob.ar/ftp/cuadros/economia/sh_oferta_demanda_desest_12_26.xls"}
def diagnostico():
    for n, u in U.items():
        try:
            r = S.get(u, timeout=90); print("ARCHIVO", n, r.status_code, len(r.content), r.headers.get("Last-Modified"))
            if r.status_code != 200: continue
            b = base64.b64encode(gzip.compress(r.content)).decode()
            print(f"<<<{n}")
            for i in range(0, len(b), 4000): print(b[i:i + 4000])
            print(">>>")
        except Exception as e: print(n, type(e).__name__, str(e)[:200])
