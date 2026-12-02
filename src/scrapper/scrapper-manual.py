"""Scrapea el manual de la planta y guarda cada página en Markdown (con Docling).

Un fichero .md por página, con la metadata en la cabecera (front matter),
listo para trocearlo (chunking) e indexarlo en una base de datos vectorial:

    DIR_DATOS/manual/index.md       <- /manual
    DIR_DATOS/manual/alarmas.md     <- /manual/alarmas

Uso (desde la raíz del proyecto):
    uv run python src/scrapper/transformacion.py
"""
import hashlib, json, re, time
from datetime import datetime
from urllib.parse import urldefrag, urljoin, urlparse

from bs4 import BeautifulSoup
from docling.datamodel.base_models import InputFormat
from docling.document_converter import DocumentConverter

from comun import BASE, DIR_DATOS, configurar_logger, descargar

SECCION = "manual"
CAMPOS_META = ("url", "titulo", "revision", "fuente", "fecha_scrapeo", "hash_contenido")

conversor = DocumentConverter(allowed_formats=[InputFormat.HTML])


def ruta_md(url):
    """/manual/alarmas -> DIR_DATOS/manual/alarmas.md"""
    partes = [re.sub(r"[^\w.-]", "_", t) for t in urlparse(url).path.strip("/").split("/") if t]
    if len(partes) <= 1:                                    # portada de la sección
        partes.append("index")
    return DIR_DATOS.joinpath(*partes[:-1], partes[-1] + ".md")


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


def transformar(url, html):
    """HTML -> metadata + Markdown. Devuelve (pagina, enlaces)."""
    soup = BeautifulSoup(html, "html.parser")
    meta = soup.find("meta", attrs={"name": "revision"})
    enlaces = sorted({urldefrag(urljoin(url, a["href"]))[0]
                      for a in soup.find_all("a", href=True)})  # antes de borrar <nav>
    for t in soup(["script", "style", "nav"]):
        t.decompose()                                       # fuera código y menús
    texto = soup.get_text("\n", strip=True)

    nombre = ruta_md(url).stem
    md = conversor.convert_string(str(soup), format=InputFormat.HTML,
                                  name=f"{nombre}.html").document.export_to_markdown()
    pagina = {
        "url": url,
        "titulo": soup.title.get_text(strip=True) if soup.title else "",
        "revision": meta.get("content") if meta else None,
        "fuente": SECCION,
        "hash_contenido": hashlib.sha256(texto.encode()).hexdigest(),
        "markdown": md,
    }
    return pagina, enlaces


def guardar(pagina):
    """Escribe el .md con la metadata en la cabecera (valores en JSON = YAML válido)."""
    destino = ruta_md(pagina["url"])
    destino.parent.mkdir(parents=True, exist_ok=True)
    cabecera = "\n".join(f"{k}: {json.dumps(pagina.get(k), ensure_ascii=False)}"
                         for k in CAMPOS_META)
    destino.write_text(f"---\n{cabecera}\n---\n\n{pagina['markdown']}\n", encoding="utf-8")
    return destino


def main():
    if not BASE:
        raise ValueError("Falta PLANTA_BASE_URL en el .env")
    log = configurar_logger(f"{SECCION}_md")
    raiz = f"{BASE}/{SECCION}"
    pendientes, vistas, nuevas, errores = [raiz], set(), 0, 0

    while pendientes:
        url = pendientes.pop()
        if url in vistas:
            continue
        vistas.add(url)

        html = descargar(url, log)
        time.sleep(1)                                       # pausa de cortesía
        if not html:
            errores += 1
            continue

        try:
            pagina, enlaces = transformar(url, html)
        except Exception as e:                              # noqa: BLE001
            log.error("url=%s docling_error=%s", url, e)
            errores += 1
            continue
        # solo seguimos enlaces del manual
        pendientes += [e for e in enlaces if e == raiz or e.startswith(raiz + "/")]

        # ¿Ha cambiado? Por revision, o por hash del texto si no la tiene
        ant = leer_meta(ruta_md(url))
        clave = "revision" if pagina["revision"] is not None else "hash_contenido"
        if ant and ant.get(clave) == pagina[clave]:
            continue

        pagina["fecha_scrapeo"] = datetime.now().astimezone().isoformat()
        log.info("Guardada: %s -> %s", url, guardar(pagina))
        nuevas += 1

    log.info("resumen seccion=%s_md vistas=%s guardadas=%s errores=%s",
             SECCION, len(vistas), nuevas, errores)


if __name__ == "__main__":
    main()
