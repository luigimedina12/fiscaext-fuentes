"""Exploracion temporal: que listas publica la DIAN y con que estructura."""
import io, requests, pdfplumber
B = "https://www.dian.gov.co"
S = requests.Session()
S.headers["User-Agent"] = "fiscaext-fuentes/1.0"
CARPETAS = [("", "Proveedores_Ficticios"), ("", "Contadores_Sancionados_DIAN"),
            ("/impuestos/Autorretenedores", "impuestos/Autorretenedores/Documents"),
            ("/normatividad", "normatividad/TIM")]
for web, c in CARPETAS:
    u = f"{B}{web}/_api/web/GetFolderByServerRelativeUrl('/{c}')/Files?$select=Name,TimeLastModified,ServerRelativeUrl&$orderby=TimeLastModified desc&$top=8"
    try:
        r = S.get(u, headers={"Accept": "application/json;odata=nometadata"}, timeout=60)
        print("\n###", web or "/", c, r.status_code, r.headers.get("Content-Type"))
        if r.status_code != 200:
            print(r.text[:300]); continue
        fs = r.json()["value"]
        for f in fs: print("  ", f["TimeLastModified"], f["ServerRelativeUrl"])
        for f in [x for x in fs if x["Name"].lower().endswith(".pdf")][:2 if "TIM" in c else 1]:
            p = S.get(B + f["ServerRelativeUrl"], timeout=120)
            print("  PDF", f["Name"], p.status_code, len(p.content))
            with pdfplumber.open(io.BytesIO(p.content)) as d:
                print("  paginas", len(d.pages))
                for n in sorted({0, len(d.pages) - 1}):
                    for t in d.pages[n].extract_tables()[:2]:
                        for fila in t[:6]: print("    ", n + 1, fila)
    except Exception as e:
        print("  ERROR", type(e).__name__, str(e)[:300])
