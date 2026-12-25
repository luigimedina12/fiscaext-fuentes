"""Descarga las listas publicas de la DIAN y las publica como CSV para FiscaEXT.

Cada fuente se procesa por separado: si una falla, conserva su ultima version buena y las
demas se actualizan. El programa termina con codigo 1 si alguna fallo.
"""
import csv
import datetime as dt
import hashlib
import io
import re
import sys
import unicodedata
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from urllib.parse import quote

import pdfplumber
import requests

from festivos import filas_festivos

DIAN = "https://www.dian.gov.co"
DATOS = Path(__file__).resolve().parent.parent / "datos"
MANIFIESTO = "manifiesto.csv"
COLS_MANIFIESTO = ["ARCHIVO", "SHA256", "REGISTROS", "FUENTE", "PUBLICADO", "ACTUALIZADO"]
CAIDA_MAXIMA = 0.20  # si una lista pierde mas del 20 % de registros, se rechaza


class ErrorFuente(Exception):
    """La fuente no paso la validacion; no se reemplaza la version anterior."""


def norm(texto):
    t = unicodedata.normalize("NFD", str(texto or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Z0-9]+", " ", t.upper()).strip()


def limpio(texto):
    return re.sub(r"\s+", " ", str(texto or "")).strip()


def fecha_iso(texto):
    """d/m/aaaa -> aaaa-mm-dd; si no es una fecha, devuelve el texto tal cual."""
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", limpio(texto))
    if not m:
        return limpio(texto)
    d, mes, a = map(int, m.groups())
    try:
        return dt.date(a, mes, d).isoformat()
    except ValueError:
        return limpio(texto)


def documento(texto):
    return re.sub(r"\D", "", str(texto or "")).lstrip("0")


def tablas(pdf):
    with pdfplumber.open(io.BytesIO(pdf)) as d:
        for pagina in d.pages:
            yield from pagina.extract_tables()


# --- lectura de cada lista -------------------------------------------------

def leer_proveedores(pdf):
    filas, obs, visto, estado = [], None, False, "VIGENTE"
    for tabla in tablas(pdf):
        for f in tabla:
            n = [norm(c) for c in f]
            if "NIT" in n:
                esperado = ["NIT", "NOMBRE O RAZON SOCIAL"]
                if n[1:3] != esperado or "RESOLUCI" not in n[3] or not n[4].startswith("FECHA"):
                    raise ErrorFuente(f"encabezado desconocido: {n}")
                obs = n.index("OBSERVACION") if "OBSERVACION" in n else None
                visto = True
                continue
            llenas = [x for x in n if x]
            if len(llenas) == 1 and len(llenas[0]) > 25:  # titulo de seccion
                estado = "LEVANTADO" if "LEVANTAD" in llenas[0] else "VIGENTE"
                print(f"  proveedores: seccion {estado}: {llenas[0]}")
                continue
            if not llenas:
                continue
            nit = documento(f[1]) if len(f) > 6 else ""
            if not visto or len(nit) < 5:
                raise ErrorFuente(f"fila sin NIT legible: {f}")
            filas.append([nit, limpio(f[2]), limpio(f[3]), fecha_iso(f[4]), limpio(f[0]),
                          limpio(f[5]), fecha_iso(f[6]), limpio(f[obs]) if obs else "", estado])
    if not {"VIGENTE", "LEVANTADO"} <= {x[-1] for x in filas}:
        raise ErrorFuente("no se distinguen vigentes y levantados")
    return filas


def leer_contadores(pdf):
    filas, visto = [], False
    for tabla in tablas(pdf):
        for f in tabla:
            n = [norm(c) for c in f]
            if "CEDULA" in n:
                if len(n) != 9 or n[1] != "NOMBRE" or n[2] != "CEDULA" or "VENCIMIENTO" not in n[7]:
                    raise ErrorFuente(f"encabezado desconocido: {n}")
                visto = True
                continue
            if sum(bool(x) for x in n) < 2:
                continue
            cedula = documento(f[2]) if len(f) == 9 else ""
            if not visto or len(cedula) < 5:
                raise ErrorFuente(f"fila sin cedula legible: {f}")
            filas.append([cedula, limpio(f[1]), limpio(f[3]), limpio(f[4]), limpio(f[5]),
                          fecha_iso(f[6]), fecha_iso(f[7]), limpio(f[8])])
    return filas


def leer_autorretenedores(pdf):
    filas = []
    for tabla in tablas(pdf):
        for f in tabla:
            n = [norm(c) for c in f]
            if not any(n) or n[0].startswith("AUTORRETENEDORES"):
                continue
            if n[0] == "NIT":
                if len(n) != 4 or "RESOLUCION" not in n[2] or "FECHA" not in n[3]:
                    raise ErrorFuente(f"encabezado desconocido: {n}")
                continue
            nit = documento(f[0]) if len(f) == 4 else ""
            if len(nit) < 5:
                raise ErrorFuente(f"fila sin NIT legible: {f}")
            filas.append([nit, limpio(f[1]), limpio(f[2]), fecha_iso(f[3])])
    return filas


TASA_DESDE = 2007
# Fechas mal escritas en el PDF de la DIAN: (desde, hasta) publicado -> corregido
TASA_ERRATAS = {
    ("2008-09-01", "2008-12-31"): ("2008-10-01", "2008-12-31"),
    ("2014-10-01", "2015-12-31"): ("2014-10-01", "2014-12-31"),
    ("2017-07-01", "2017-08-30"): ("2017-07-01", "2017-08-31"),
}
# Tasa transitoria del 50 % (Ley 2277 de 2022, art. 91): convive con la ordinaria
TRANSITORIA = ("2022-12-13", "2023-06-30")


def leer_tasa_mora(pdf):
    filas = []
    for tabla in tablas(pdf):
        for f in tabla:
            if len(f) < 3 or norm(f[0]) == "DESDE" or not any(norm(c) for c in f):
                continue
            desde, hasta = fecha_iso(f[0]), fecha_iso(f[1])
            anios = re.findall(r"\d{4}", f"{f[0]} {f[1]}")
            if anios and max(map(int, anios)) < TASA_DESDE:
                continue  # los periodos viejos traen fechas mal escritas y no se usan
            m = re.fullmatch(r"(\d{1,3}(?:[.,]\d+)?)\s*%?", limpio(f[2]))
            if not (re.match(r"\d{4}-", desde) and re.match(r"\d{4}-", hasta) and m):
                raise ErrorFuente(f"fila de tasa no legible: {f}")
            obs = limpio(f[3]) if len(f) > 3 else ""
            if (desde, hasta) in TASA_ERRATAS:
                nota = f"Fecha corregida; la DIAN publica {desde} a {hasta}"
                desde, hasta = TASA_ERRATAS[desde, hasta]
                obs = f"{obs}. {nota}" if obs else nota
            filas.append([desde, hasta, m.group(1).replace(",", "."), "ORDINARIA", obs])
    # En diciembre de 2022 el PDF trae las dos tasas; de enero a junio de 2023 solo la
    # transitoria. La ordinaria de esos meses es el doble (la transitoria es el 50 %).
    for f in [f for f in filas if TRANSITORIA[0] <= f[0] and f[1] <= TRANSITORIA[1]
              and float(f[2]) < 25]:
        f[3] = "TRANSITORIA"
        if f[0] >= "2023-01-01":
            filas.append([f[0], f[1], f"{float(f[2]) * 2:.2f}", "ORDINARIA",
                          "Calculada: doble de la transitoria que publica la DIAN"])
    filas.sort(key=lambda f: (f[3], f[0]))
    return filas


def validar_tasa(filas):
    """Los periodos deben ser continuos, sin repetir y sin saltos bruscos."""
    if {f[3] for f in filas} != {"ORDINARIA", "TRANSITORIA"}:
        raise ErrorFuente("falta la tasa ordinaria o la transitoria")
    problemas = [f"fuera de rango: {f}" for f in filas if not 10 <= float(f[2]) <= 60]
    ordinarias = [f for f in filas if f[3] == "ORDINARIA"]
    for a, b in zip(ordinarias, ordinarias[1:]):
        sig = dt.date.fromisoformat(a[1]) + dt.timedelta(days=1)
        if b[0] != sig.isoformat():
            problemas.append(f"no continuos: {a} -> {b}")
        elif abs(float(a[2]) - float(b[2])) > 12:
            problemas.append(f"salto: {a} -> {b}")
    if problemas:
        raise ErrorFuente(" | ".join(problemas))


# --- definicion de las fuentes ----------------------------------------------

FUENTES = [
    dict(archivo="proveedores_ficticios.csv", web="", carpeta="/Proveedores_Ficticios",
         nombre=r"proveedores", leer=leer_proveedores, minimo=500,
         cols=["NIT", "RAZON_SOCIAL", "RESOLUCION", "FECHA_RESOLUCION", "SECCIONAL",
               "PUBLICACION", "FECHA_PUBLICACION", "OBSERVACION", "ESTADO"]),
    dict(archivo="contadores_sancionados.csv", web="", carpeta="/Contadores_Sancionados_DIAN",
         nombre=r"contadores", leer=leer_contadores, minimo=10,
         cols=["CEDULA", "NOMBRE", "INSCRIPCION", "RESOLUCION", "SANCION",
               "FECHA_INICIO", "VENCIMIENTO", "AUTORIDAD"]),
    dict(archivo="autorretenedores_renta.csv", web="/impuestos/Autorretenedores",
         carpeta="/impuestos/Autorretenedores/Documents", nombre=r"renta",
         leer=leer_autorretenedores, minimo=2000,
         cols=["NIT", "RAZON_SOCIAL", "RESOLUCION", "FECHA_RESOLUCION"]),
    dict(archivo="tasa_mora.csv", web="/normatividad", carpeta="/normatividad/TIM",
         nombre=r"moratorio|otros documentos", leer=leer_tasa_mora, minimo=120, intentos=6,
         validar=validar_tasa, cols=["DESDE", "HASTA", "TASA_EA", "TIPO", "OBSERVACIONES"]),
]


def pedir(url, **kw):
    ultimo = None
    for _ in range(3):
        try:
            r = requests.get(url, timeout=60, headers={"User-Agent": "fiscaext-fuentes/1.0",
                                                       **kw.get("headers", {})})
            r.raise_for_status()
            return r
        except requests.RequestException as e:
            ultimo = e
    raise ErrorFuente(f"no se pudo descargar {url}: {ultimo}")


def listar(f):
    url = (f"{DIAN}{f['web']}/_api/web/GetFolderByServerRelativeUrl('{f['carpeta']}')/Files"
           "?$select=Name,TimeLastModified,ServerRelativeUrl&$orderby=TimeLastModified desc&$top=60")
    r = pedir(url, headers={"Accept": "application/json;odata=nometadata"})
    return [x for x in r.json()["value"]
            if x["Name"].lower().endswith(".pdf") and re.search(f["nombre"], x["Name"], re.I)]


def texto_csv(cols, filas):
    s = io.StringIO()
    w = csv.writer(s, delimiter=";", lineterminator="\r\n")
    w.writerow(cols)
    w.writerows(filas)
    return ("\ufeff" + s.getvalue()).encode("utf-8")


def procesar(f, previo):
    """Devuelve (contenido o None si no hay cambio, registros, url, publicado)."""
    candidatos = listar(f)[:f.get("intentos", 1)]
    if not candidatos:
        raise ErrorFuente("la carpeta no tiene el PDF esperado")
    error = None
    for c in candidatos:
        url = DIAN + quote(c["ServerRelativeUrl"])
        publicado = c["TimeLastModified"][:10]
        if previo and (previo["FUENTE"], previo["PUBLICADO"]) == (url, publicado):
            return None
        try:
            filas = f["leer"](pedir(url).content)
            if len(filas) < f["minimo"]:
                raise ErrorFuente(f"solo {len(filas)} registros")
            if previo and len(filas) < int(previo["REGISTROS"]) * (1 - CAIDA_MAXIMA):
                raise ErrorFuente(f"bajo de {previo['REGISTROS']} a {len(filas)} registros")
            if "validar" in f:
                f["validar"](filas)
            return texto_csv(f["cols"], filas), len(filas), url, publicado
        except ErrorFuente as e:
            error = e
            print(f"  {f['archivo']}: {c['Name']}: {e}")
    raise error


def intentar(i, previo):
    try:
        return i, procesar(FUENTES[i], previo), None
    except Exception as e:  # una fuente danada no debe frenar a las demas
        return i, None, f"{type(e).__name__}: {e}"


def leer_manifiesto():
    ruta = DATOS / MANIFIESTO
    if not ruta.exists():
        return {}
    with ruta.open(encoding="utf-8-sig", newline="") as h:
        return {r["ARCHIVO"]: r for r in csv.DictReader(h, delimiter=";")}


def main():
    DATOS.mkdir(exist_ok=True)
    man, hoy, fallas, cambios = leer_manifiesto(), dt.date.today().isoformat(), [], []

    def guardar(archivo, contenido, n, url, publicado):
        sha = hashlib.sha256(contenido).hexdigest()
        if man.get(archivo, {}).get("SHA256") != sha:
            (DATOS / archivo).write_bytes(contenido)
            cambios.append(archivo)
            actualizado = hoy
        else:
            actualizado = man[archivo]["ACTUALIZADO"]
        man[archivo] = dict(zip(COLS_MANIFIESTO, [archivo, sha, n, url, publicado, actualizado]))

    with ProcessPoolExecutor() as ex:
        tareas = [ex.submit(intentar, i, man.get(f["archivo"])) for i, f in enumerate(FUENTES)]
        for t in tareas:
            i, res, error = t.result()
            archivo = FUENTES[i]["archivo"]
            if error:
                fallas.append(archivo)
                print(f"FALLA  {archivo}: {error}")
            elif res is None:
                print(f"IGUAL  {archivo}")
            else:
                guardar(archivo, *res)
                print(f"LEIDO  {archivo}: {res[1]} registros de {res[2]}")

    fest = filas_festivos(2024, 2035)
    guardar("festivos.csv", texto_csv(["FECHA", "MOTIVO", "TIPO", "NORMA"], fest), len(fest),
            "Calculado: Ley 51 de 1983, Ley 2578 de 2026 y Decreto 500 de 2024", "")

    # Agregados a mano, aparte de la lista oficial. Se omite el que la DIAN ya publique.
    oficial = DATOS / "proveedores_ficticios.csv"
    publicados = set()
    if oficial.exists():
        with oficial.open(encoding="utf-8-sig", newline="") as h:
            publicados = {r["NIT"] for r in csv.DictReader(h, delimiter=";")}
    with (Path(__file__).parent / "proveedores_complemento.csv").open(encoding="utf-8", newline="") as h:
        cols, *extra = csv.reader(h, delimiter=";")
    extra = [f for f in extra if f[0] not in publicados]
    guardar("proveedores_complemento.csv", texto_csv(cols, extra), len(extra),
            "Agregados a mano; no figuran en el PDF de la DIAN", "")

    # La UVT se agrega a mano en robot/uvt.csv cuando sale la resolucion definitiva.
    with (Path(__file__).parent / "uvt.csv").open(encoding="utf-8", newline="") as h:
        cols, *uvt = csv.reader(h, delimiter=";")
    guardar("uvt.csv", texto_csv(cols, uvt), len(uvt), "Resoluciones de la DIAN", "")

    filas = [[man[a][c] for c in COLS_MANIFIESTO] for a in sorted(man)]
    nuevo = texto_csv(COLS_MANIFIESTO, filas)
    ruta = DATOS / MANIFIESTO
    if not ruta.exists() or ruta.read_bytes() != nuevo:
        ruta.write_bytes(nuevo)
        (DATOS / "version.txt").write_text(
            dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M"), encoding="ascii")
    print("Cambiaron:", ", ".join(cambios) or "ninguna")
    return 1 if fallas else 0


if __name__ == "__main__":
    sys.exit(main())
