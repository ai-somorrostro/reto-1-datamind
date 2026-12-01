"""Scrapper de códigos de error HMS en la wiki pública de Bambu Lab."""

import datetime
import json
import time
from urllib.parse import urljoin

from bs4 import BeautifulSoup

import comun

BASE = "https://wiki.bambulab.com"
INDICE = f"{BASE}/es/hms/home"
HEADERS = {"User-Agent": "DataBot-Scraper/1.0 (proyecto educativo)"}
DIR_SALIDA = comun.resolver_dir("WIKI_BAMBU_OUTPUT_DIR", comun.DIR_DATOS / "wiki_bambu_detalle")


def urls_detalle(logger) -> list[str]:
    """Paso 1: obtiene del índice todos los enlaces a páginas de códigos /hmscode/."""
    html = comun.descargar(INDICE, logger, headers=HEADERS)
    if not html:
        return []
    soup = BeautifulSoup(html, "html.parser")
    return sorted({urljoin(BASE, a["href"]) for a in soup.find_all("a", href=True) if "/hmscode/" in a["href"]})


def extraer(url: str, logger) -> dict | None:
    """Paso 2: extrae texto limpio y URLs de fotos/vídeos (sin descargar archivos pesados)."""
    html = comun.descargar(url, logger, headers=HEADERS)
    if not html:
        return None
    soup = BeautifulSoup(html, "html.parser")
    fotos = [urljoin(BASE, i["src"]) for i in soup.find_all("img", src=True)]
    videos = [v["src"] for v in soup.find_all("iframe", src=True)]

    for tag in soup(["script", "style", "nav", "footer", "img", "iframe"]):
        tag.decompose()  # Dejamos solo texto útil para el buscador y el RAG.

    return {
        "fuente": "wiki_bambu_detalle",
        "url": url,
        "titulo": soup.h1.get_text(strip=True) if soup.h1 else url,
        "contenido": soup.get_text("\n", strip=True),
        "fotos": fotos,
        "videos": videos,
        "fecha_scrapeo": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }


def main() -> None:
    """Paso 3: guarda un JSON por línea (NDJSON) para que Logstash lo lea con sincedb."""
    logger = comun.configurar_logger("wiki_bambu")
    DIR_SALIDA.mkdir(parents=True, exist_ok=True)
    fichero = DIR_SALIDA / f"{datetime.date.today()}.json"

    urls = urls_detalle(logger)
    guardados = 0
    with fichero.open("w", encoding="utf-8") as f:
        for url in urls:
            registro = extraer(url, logger)
            if registro:
                f.write(json.dumps(registro, ensure_ascii=False) + "\n")
                guardados += 1
            time.sleep(1.5)  # Pausa de cortesía para respetar la web externa.

    logger.info("Finalizado wiki_bambu: %s/%s páginas guardadas en %s", guardados, len(urls), fichero)


if __name__ == "__main__":
    main()
