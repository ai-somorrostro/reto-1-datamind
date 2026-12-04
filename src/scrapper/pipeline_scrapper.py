import sys
from pathlib import Path
from prefect import flow, task, get_run_logger

# Asegura que el directorio actual esté en sys.path para importar scrapper.py
SCRAPPER_DIR = Path(__file__).resolve().parent
if str(SCRAPPER_DIR) not in sys.path:
    sys.path.insert(0, str(SCRAPPER_DIR))

import scrapper


@task(name="1-Scrappear-Partes-Nuevos", retries=2, retry_delay_seconds=30)
def ejecutar_scrapper_partes():
    """Ejecuta el scrapeo incremental de partes (ignora los ya marcados como 'cerrado')."""
    logger = get_run_logger()
    logger.info("Iniciando scrapeo diario de sección 'partes'...")
    scrapper.main("partes")
    logger.info("Scrapeo de 'partes' finalizado correctamente.")


@flow(name="Smartek-Scrapper-Partes-Diario")
def flow_scrapper_partes():
    """Orquesta la extracción diaria de partes de planta a las 00:30 (hora española)."""
    ejecutar_scrapper_partes()


if __name__ == "__main__":
    flow_scrapper_partes()
