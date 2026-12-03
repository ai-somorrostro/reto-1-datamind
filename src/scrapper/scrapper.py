"""Scrapea una sección de la planta (manual, documentos o partes) y guarda cada
página en Markdown (con Docling).

Un fichero .md por página, con la metadata en la cabecera (front matter),
listo para trocearlo (chunking) e indexarlo en una base de datos vectorial:

    DIR_DATOS/manual/index.md       <- /manual
    DIR_DATOS/manual/alarmas.md     <- /manual/alarmas
    DIR_DATOS/documentos/index.md   <- /documentos
    DIR_DATOS/documentos/ns-01.md   <- /documentos/ns-01
    DIR_DATOS/partes/2026-12-02.md  <- /partes/2026-12-02

Partes diarios: cada parte lleva <meta name="estado"> ("en-curso" o "cerrado").
Los cerrados ya no cambian, así que si ya están guardados ni se descargan;
solo se vuelve a bajar el de hoy (y los días que falten).

Uso (desde la raíz del proyecto):
    uv run python src/scrapper/scrapper.py manual
    uv run python src/scrapper/scrapper.py documentos
    uv run python src/scrapper/scrapper.py partes
    (también vale la URL: .../scrapper.py http://<host>/documentos/)
"""
import argparse, hashlib, json, re, time
from datetime import datetime
from urllib.parse import urldefrag, urljoin, urlparse

from bs4 import BeautifulSoup
from docling.datamodel.base_models import InputFormat
from docling.document_converter import DocumentConverter

from comun import BASE, DIR_DATOS, configurar_logger, descargar

SECCIONES = ("manual", "documentos", "partes")
CAMPOS_META = ("url", "titulo", "revision", "estado", "fuente", "fecha_scrapeo",
               "hash_contenido")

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


def transformar(url, html, seccion):
    """HTML -> metadata + Markdown. Devuelve (pagina, enlaces)."""
    soup = BeautifulSoup(html, "html.parser")
    meta = lambda n: (m.get("content") if (m := soup.find("meta", attrs={"name": n})) else None)
    enlaces = sorted({urldefrag(urljoin(url, a["href"]))[0]
                      for a in soup.find_all("a", href=True)})  # antes de borrar <nav>
    for t in soup(["script", "style", "nav", "form"]):
        t.decompose()                                       # fuera código, menús y formularios
    texto = soup.get_text("\n", strip=True)

    nombre = ruta_md(url).stem
    md = conversor.convert_string(str(soup), format=InputFormat.HTML,
                                  name=f"{nombre}.html").document.export_to_markdown()
    pagina = {
        "url": url,
        "titulo": soup.title.get_text(strip=True) if soup.title else "",
        "revision": meta("revision"),
        "estado": meta("estado"),                           # solo partes: en-curso | cerrado
        "fuente": seccion,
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


def leer_seccion():
    """Sección pedida por línea de comandos: 'manual', 'documentos', 'partes' o su URL."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("seccion", help="manual | documentos | partes (o la URL de la sección)")
    arg = parser.parse_args().seccion
    seccion = urlparse(arg).path.strip("/").split("/")[0] if "://" in arg else arg.strip("/")
    if seccion not in SECCIONES:
        parser.error(f"sección desconocida '{arg}'; usa una de: {', '.join(SECCIONES)}")
    return seccion


def main(seccion=None):
    """Scrapea 'manual', 'documentos' o 'partes'. Sin argumento, la lee de la línea de comandos."""
    if seccion is None:
        seccion = leer_seccion()
    elif seccion not in SECCIONES:
        raise ValueError(f"sección desconocida '{seccion}'; usa una de: {', '.join(SECCIONES)}")
    if not BASE:
        raise ValueError("Falta PLANTA_BASE_URL en el .env")
    log = configurar_logger(f"{seccion}_md")
    raiz = f"{BASE}/{seccion}"
    pendientes, vistas, nuevas, errores, cerrados = [raiz], set(), 0, 0, 0

    while pendientes:
        url = pendientes.pop()
        if url in vistas:
            continue
        vistas.add(url)

        # Parte cerrado ya guardado: no va a cambiar, ni se descarga
        if url != raiz and leer_meta(ruta_md(url)).get("estado") == "cerrado":
            cerrados += 1
            continue

        html = descargar(url, log)
        time.sleep(1)                                       # pausa de cortesía
        if not html:
            errores += 1
            continue

        try:
            pagina, enlaces = transformar(url, html, seccion)
        except Exception as e:                              # noqa: BLE001
            log.error("url=%s docling_error=%s", url, e)
            errores += 1
            continue
        # solo seguimos enlaces de la sección
        pendientes += [e for e in enlaces if e == raiz or e.startswith(raiz + "/")]

        # ¿Ha cambiado? Por revision, o por hash del texto si no la tiene
        ant = leer_meta(ruta_md(url))
        clave = "revision" if pagina["revision"] is not None else "hash_contenido"
        if ant and ant.get(clave) == pagina[clave] and ant.get("estado") == pagina["estado"]:
            continue

        pagina["fecha_scrapeo"] = datetime.now().astimezone().isoformat()
        log.info("Guardada: %s -> %s", url, guardar(pagina))
        nuevas += 1

    log.info("resumen seccion=%s_md vistas=%s guardadas=%s ya_cerradas=%s errores=%s",
             seccion, len(vistas), nuevas, cerrados, errores)


if __name__ == "__main__":
    main()
