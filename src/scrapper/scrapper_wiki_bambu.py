"""Scrapea las incidencias (códigos de error HMS) de la wiki de Bambu Lab y
guarda cada una en Markdown (con Docling).

El índice https://wiki.bambulab.com/es/hms/home se rellena con JavaScript
desde una API JSON (GetHmsWikiList.php), así que se lee la API directamente:
devuelve, por impresora, cada código HMS con su descripción corta y la URL de
su página en la wiki. Varios códigos comparten página, así que se guarda un
.md por página (con todos sus códigos en la cabecera):

    DIR_DATOS/wiki_bambu/H2D/index.md                         <- tabla de códigos
    DIR_DATOS/wiki_bambu/H2D/h2/0300_0100_0001_0007.md        <- una incidencia

La wiki reutiliza páginas entre modelos: un código de la H2D puede estar explicado
en una página de la X1 (/es/x1/...), del AMS (/es/ams/...), etc. Solo se
descargan las páginas de la sección de la propia impresora (H2D -> /es/h2d/...,
H2D Pro -> /es/h2d-pro/...); el índice sigue teniendo todos sus códigos.

Si una página no ha cambiado (mismo hash del texto y mismos códigos) no se
reescribe.

Las imágenes no se pueden meter en el Markdown, pero sí dónde estaban: cada <img>
se cambia por una marca IMGWIKI0000, IMGWIKI0001... (su posición en la lista
`imagenes` del frontmatter). El chunker la usa para saber qué fotos van con
cada chunk (cada paso con las suyas) y la quita del texto.

Uso (desde la raíz del proyecto):
    uv run python src/scrapper/llamada_wikiBambu.py           (H2D, la de la planta)
    uv run python src/scrapper/scrapper_wiki_bambu.py H2D X1C
"""
import argparse, hashlib, json, logging, os, re, time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode, urljoin, urlparse

import requests
from bs4 import BeautifulSoup
from docling.datamodel.base_models import InputFormat
from docling.document_converter import DocumentConverter
from dotenv import load_dotenv

# Config desde .env (así no se suben IPs ni claves a GitHub)
RAIZ = Path(__file__).resolve().parent.parent.parent
load_dotenv(RAIZ / ".env")


def ruta(var_env, defecto):
    """Ruta del .env (relativa a la raíz del proyecto) o una por defecto."""
    valor = os.getenv(var_env, "").strip()
    if not valor:
        return defecto
    p = Path(valor)
    return p if p.is_absolute() else RAIZ / p


DIR_DATOS = ruta("SCRAPPER_OUTPUT_DIR", Path(__file__).parent / "datos")
DIR_LOGS = ruta("SCRAPPER_LOG_DIR", Path(__file__).parent / "logs")


def configurar_logger(nombre):
    """Log diario con formato fijo (Logstash lo leerá con grok)."""
    DIR_LOGS.mkdir(parents=True, exist_ok=True)
    log = logging.getLogger(f"scrapper.{nombre}")
    log.setLevel(logging.INFO)
    if not log.handlers:
        fmt = logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")
        hoy = datetime.now().strftime("%Y-%m-%d")
        for h in (logging.FileHandler(DIR_LOGS / f"{nombre}_{hoy}.log", encoding="utf-8"),
                  logging.StreamHandler()):
            h.setFormatter(fmt)
            log.addHandler(h)
    return log


def descargar(url, log, headers=None):
    """Descarga una página (3 intentos) y apunta estado y tiempo en el log."""
    for intento in range(1, 4):
        inicio = time.perf_counter()
        try:
            r = requests.get(url, headers=headers, timeout=10)
            r.raise_for_status()
            if "charset" not in r.headers.get("Content-Type", "").lower():
                r.encoding = "utf-8"          # evita tildes rotas
            ms = round((time.perf_counter() - inicio) * 1000)
            log.info("url=%s status=%s elapsed_ms=%s ok=true", url, r.status_code, ms)
            return r.text
        except requests.RequestException as e:
            log.error("url=%s intento=%s/3 ok=false error=%s", url, intento, e)
            time.sleep(2)
    return None


def leer_meta(fichero):
    """Cabecera de un .md ya guardado (o {} si no existe)."""
    if not fichero.exists():
        return {}
    lineas = fichero.read_text(encoding="utf-8").split("\n")
    meta = {}
    if lineas and lineas[0] == "---":
        for linea in lineas[1:]:
            if linea == "---":
                break
            k, _, v = linea.partition(": ")
            meta[k] = json.loads(v)
    return meta


WIKI = "https://wiki.bambulab.com"
API = "https://e.bambulab.com/wikijs/GetHmsWikiList.php"
IDIOMA = "es"
HEADERS = {"User-Agent": "DataBot-Scraper/1.0 (proyecto educativo)"}
DIR_SALIDA = DIR_DATOS / "wiki_bambu"
POR_PAGINA = 500

# Valores del desplegable "category" de /es/hms/home
IMPRESORAS = {"X1C": 1, "X1": 2, "P1P": 3, "P1S": 4, "A1 Mini": 5, "A1": 6, "X1E": 7,
              "H2S": 8, "H2D": 9, "H2C": 10, "X2D": 11, "P2S": 12, "H2D Pro": 13,
              "A2L": 14, "H3C": 15, "P3C": 16, "R1": 17}
CAMPOS_META = ("url", "titulo", "impresora", "codigos_hms", "imagenes", "videos", "fuente",
               "fecha_scrapeo", "hash_contenido")

conversor = DocumentConverter(allowed_formats=[InputFormat.HTML])


def formato_hms(ecode):
    """'0300010000010007' -> '0300-0100-0001-0007'"""
    return "-".join(re.findall(".{1,4}", ecode))


def codigos(impresora, log):
    """Todos los códigos HMS de una impresora: [{'ecode', 'intro', 'wiki'}, ...]."""
    registros, pagina = [], 1
    while True:
        params = {"size": POR_PAGINA, "lang": IDIOMA, "id": IMPRESORAS[impresora], "page": pagina}
        texto = descargar(f"{API}?{urlencode(params)}", log, headers=HEADERS)
        if not texto:
            raise RuntimeError(f"No se pudo leer la API HMS (página {pagina})")
        raiz = json.loads(texto)
        if raiz.get("result") != 0:
            raise RuntimeError(f"La API HMS devolvió result={raiz.get('result')}")
        datos = raiz["data"]
        registros += datos["records"]
        if not datos["records"] or len(registros) >= int(datos["total"]):
            return registros
        pagina += 1
        time.sleep(1)


def url_es(wiki):
    """'https://wiki.bambulab.com/h2/...' -> 'https://wiki.bambulab.com/es/h2/...'"""
    return f"{WIKI}/{IDIOMA}{urlparse(wiki).path}"


def modelo_wiki(url):
    """'https://wiki.bambulab.com/es/h2/troubleshooting/...' -> 'h2'"""
    return urlparse(url).path.strip("/").split("/")[1]


def ruta_md(impresora, url):
    """.../es/h2/troubleshooting/hmscode/0300_0100_0001_0007 -> H2D/h2/0300_0100_0001_0007.md"""
    modelo = modelo_wiki(url)
    nombre = re.sub(r"[^\w.-]", "_", urlparse(url).path.strip("/").split("/")[-1])
    return DIR_SALIDA / impresora.replace(" ", "_") / modelo / f"{nombre}.md"


def escribir(destino, meta, markdown):
    """Escribe el .md con la metadata en la cabecera (valores en JSON = YAML válido)."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    cabecera = "\n".join(f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in meta.items())
    destino.write_text(f"---\n{cabecera}\n---\n\n{markdown}\n", encoding="utf-8")


# Marca de imagen en el Markdown: solo letras y números, para que Docling no la escape
MARCA_IMAGEN = "IMGWIKI"


def transformar(url, html, impresora, cods):
    """HTML de una incidencia -> metadata + Markdown."""
    soup = BeautifulSoup(html, "html.parser")
    titulo = soup.title.get_text(strip=True).removesuffix("| Bambu Lab Wiki").strip() \
        if soup.title else url
    # Wiki.js deja el contenido renderizado dentro de <template slot="contents">
    contenido = soup.find("template", attrs={"slot": "contents"}) or soup.body or soup
    for a in contenido.select("a.toc-anchor"):
        a.decompose()                                       # los "¶" de los títulos
    for a in contenido.find_all("a", href=True):
        a["href"] = urljoin(url, a["href"])                 # enlaces absolutos
    imgs = contenido.find_all("img", src=True)
    imagenes = [urljoin(url, i["src"]) for i in imgs]
    for n, img in enumerate(imgs):                          # la imagen deja su marca en su sitio
        img.replace_with(f" {MARCA_IMAGEN}{n:04d} ")
    videos = [urljoin(url, f["src"]) for f in contenido.find_all("iframe", src=True)]
    for t in contenido(["script", "style", "img", "iframe"]):
        t.decompose()
    texto = contenido.get_text("\n", strip=True)

    cuerpo = "".join(str(h) for h in contenido.children)
    md = conversor.convert_string(f"<html><body><h1>{titulo}</h1>{cuerpo}</body></html>",
                                  format=InputFormat.HTML,
                                  name=f"{ruta_md(impresora, url).stem}.html"
                                  ).document.export_to_markdown()
    lista = "\n".join(f"- `{formato_hms(c['ecode'])}`: {una_linea(c['intro'])}" for c in cods)
    meta = {
        "url": url,
        "titulo": titulo,
        "impresora": impresora,
        "codigos_hms": [formato_hms(c["ecode"]) for c in cods],
        "imagenes": imagenes,
        "videos": videos,
        "fuente": "wiki_bambu",
        "fecha_scrapeo": None,
        # Con las imágenes: get_text() no ve las marcas IMGWIKI dentro de <template>,
        # y así una página también se reescribe si cambian sus fotos
        "hash_contenido": hashlib.sha256((texto + "\n" + "\n".join(imagenes)).encode()).hexdigest(),
    }
    return meta, f"{md}\n\n## Códigos HMS de esta incidencia\n\n{lista}"


def una_linea(texto):
    """Algunas descripciones de la wiki traen saltos de línea: partirían la fila de la tabla."""
    return " ".join(texto.split())


def guardar_indice(impresora, registros):
    """index.md: tabla de todos los códigos HMS de la impresora con su descripción corta."""
    filas = "\n".join(
        f"| `{formato_hms(r['ecode'])}` | {una_linea(r['intro']).replace('|', '/')} | "
        f"[{ruta_md(impresora, url_es(r['wiki'])).relative_to(DIR_SALIDA / impresora.replace(' ', '_')).as_posix()}]"
        f"({url_es(r['wiki'])}) |"
        for r in registros if r.get("wiki"))
    md = (f"# Códigos HMS de la Bambu Lab {impresora}\n\n"
          f"| Código | Descripción | Incidencia |\n|---|---|---|\n{filas}")
    meta = {"url": f"{WIKI}/{IDIOMA}/hms/home", "titulo": f"Códigos HMS {impresora}",
            "impresora": impresora, "fuente": "wiki_bambu",
            "fecha_scrapeo": datetime.now().astimezone().isoformat()}
    destino = DIR_SALIDA / impresora.replace(" ", "_") / "index.md"
    escribir(destino, meta, md)
    return destino


def seccion_wiki(impresora):
    """Sección de la wiki de la impresora: 'H2D' -> 'h2d', 'H2D Pro' -> 'h2d-pro'."""
    return impresora.lower().replace(" ", "-")


def scrapear(impresora):
    log = configurar_logger(f"wiki_bambu_{impresora.replace(' ', '_')}")
    registros = codigos(impresora, log)

    # Agrupar los códigos por página de la wiki (solo las de la sección de la impresora)
    modelo = seccion_wiki(impresora)
    paginas = {}
    for r in registros:
        if r.get("wiki") and modelo_wiki(url_es(r["wiki"])) == modelo:
            paginas.setdefault(url_es(r["wiki"]), []).append(r)
    log.info("impresora=%s seccion=%s codigos=%s paginas=%s",
             impresora, modelo, len(registros), len(paginas))
    log.info("Índice guardado: %s", guardar_indice(impresora, registros))

    nuevas = errores = 0
    for url, cods in sorted(paginas.items()):
        html = descargar(url, log, headers=HEADERS)
        time.sleep(1.5)                                     # pausa de cortesía (web externa)
        if not html:
            errores += 1
            continue
        try:
            meta, md = transformar(url, html, impresora, cods)
        except Exception as e:                              # noqa: BLE001
            log.error("url=%s docling_error=%s", url, e)
            errores += 1
            continue

        destino = ruta_md(impresora, url)
        ant = leer_meta(destino)
        if (ant.get("hash_contenido") == meta["hash_contenido"]
                and ant.get("codigos_hms") == meta["codigos_hms"]):
            continue                                        # sin cambios
        meta["fecha_scrapeo"] = datetime.now().astimezone().isoformat()
        escribir(destino, {k: meta[k] for k in CAMPOS_META}, md)
        log.info("Guardada: %s -> %s", url, destino)
        nuevas += 1

    log.info("resumen seccion=wiki_bambu impresora=%s paginas=%s guardadas=%s errores=%s",
             impresora, len(paginas), nuevas, errores)


def main(*impresoras):
    """Scrapea las incidencias HMS de las impresoras dadas (por defecto, de la línea de comandos)."""
    if not impresoras:
        parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
        parser.add_argument("impresoras", nargs="+", metavar="IMPRESORA",
                            help=f"una o varias de: {', '.join(IMPRESORAS)}")
        impresoras = parser.parse_args().impresoras
    for imp in impresoras:
        if imp not in IMPRESORAS:
            raise ValueError(f"impresora desconocida '{imp}'; usa una de: {', '.join(IMPRESORAS)}")
    for imp in impresoras:
        scrapear(imp)


if __name__ == "__main__":
    main()
