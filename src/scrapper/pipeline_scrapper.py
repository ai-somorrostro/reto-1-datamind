import sys
from pathlib import Path
from prefect import flow, task, get_run_logger

# Asegura que el directorio actual, src/chunking y src/indexacion estén en sys.path
SCRAPPER_DIR = Path(__file__).resolve().parent
SRC_DIR = SCRAPPER_DIR.parent
for ruta in (SCRAPPER_DIR, SRC_DIR / "chunking", SRC_DIR / "indexacion"):
    if str(ruta) not in sys.path:
        sys.path.insert(0, str(ruta))

import scrapper
import chunks_partes
import indexar
from herramientas_indexacion import conectar_es


@task(name="1-Scrappear-Partes-Nuevos", retries=2, retry_delay_seconds=30)
def ejecutar_scrapper_partes():
    """Ejecuta el scrapeo incremental de partes (ignora los ya marcados como 'cerrado')."""
    logger = get_run_logger()
    logger.info("Iniciando scrapeo diario de sección 'partes'...")
    scrapper.main("partes")
    logger.info("Scrapeo de 'partes' finalizado correctamente.")


@task(name="2-Chunkear-Partes", retries=1, retry_delay_seconds=10)
def ejecutar_chunking_partes():
    """Trocea los partes diarios en markdown y actualiza datos/chunks/chunks_partes.jsonl."""
    logger = get_run_logger()
    logger.info("Iniciando chunking de 'partes'...")
    chunks_partes.main()
    logger.info("Chunking de 'partes' finalizado correctamente.")


@task(name="3-Indexar-Partes-ES", retries=2, retry_delay_seconds=30)
def ejecutar_indexacion_partes():
    """Calcula embeddings nuevos e indexa la fuente 'partes' en Elasticsearch."""
    logger = get_run_logger()
    logger.info("Iniciando indexación incremental de 'partes' en Elasticsearch...")
    es = conectar_es()
    for alias in indexar.MODELOS_INDEXAR:
        res = indexar.indexar_modelo(
            es, alias, ["partes"], indexar.RECREAR, indexar.BORRAR_HUERFANOS
        )
        logger.info(
            f"Modelo {alias}: {res['nuevos']} nuevos, {res['sin_cambios']} sin cambios, "
            f"{res['borrados']} borrados (total índice: {res['docs']} docs)."
        )


@flow(name="Smartek-Scrapper-Partes-Diario")
def flow_scrapper_partes():
    """Orquesta la extracción, chunking e indexación diaria de partes a las 00:30 (hora española)."""
    ejecutar_scrapper_partes()
    ejecutar_chunking_partes()
    ejecutar_indexacion_partes()


if __name__ == "__main__":
    flow_scrapper_partes()
