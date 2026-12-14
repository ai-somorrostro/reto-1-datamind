"""Sube los JSON limpios de la planta (manual, documentos y partes) a Elasticsearch.
Usa ES_API_KEY_INGESTA y la URL como _id para actualizar sin duplicar documentos."""

import json
import os
from pathlib import Path

from dotenv import load_dotenv
from elasticsearch import Elasticsearch
from elasticsearch.helpers import bulk
import urllib3

# Busca el .env subiendo carpetas y fija esa carpeta como raíz del proyecto.
RAIZ = Path(__file__).resolve().parent
for carpeta in Path(__file__).resolve().parents:
    env_path = carpeta / ".env"
    if env_path.exists():
        load_dotenv(env_path)
        RAIZ = carpeta
        break

raw_urls = os.getenv("ES_URL", "")
ES_HOSTS = [u.strip() for u in raw_urls.split(",") if u.strip()]
ES_API_KEY = os.getenv("ES_API_KEY_INGESTA")
ES_VERIFY_CERTS = os.getenv("ES_VERIFY_CERTS", "true").strip().lower() == "true"

if not ES_VERIFY_CERTS:
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

if not ES_HOSTS or not ES_API_KEY:
    raise RuntimeError("Faltan ES_URL o ES_API_KEY_INGESTA en el archivo .env")

ruta_datos = Path(os.getenv("SCRAPPER_OUTPUT_DIR", "scrapper/datos"))
DIR_DATOS = ruta_datos if ruta_datos.is_absolute() else RAIZ / ruta_datos

# Relación entre cada archivo JSON generado por el scrapper y su índice en Elasticsearch.
FUENTES = {
    "manual.json": "planta-manual",
    "documentos.json": "planta-documentos",
    "partes.json": "planta-partes",
}

# Campos exactos definidos en planta-plantilla (preparar_elastic.py).
CAMPOS = ("url", "titulo", "contenido", "fuente", "revision", "modo_rapido", "enlaces", "fecha_scrapeo")


def main() -> None:
    """Lee cada JSON y lo indexa por lotes (bulk) usando la URL como _id único."""
    es = Elasticsearch(ES_HOSTS, api_key=ES_API_KEY, verify_certs=ES_VERIFY_CERTS)
    try:
        if not es.ping():
            raise ConnectionError(f"No se pudo conectar a Elasticsearch en {ES_HOSTS}")

        for archivo, indice in FUENTES.items():
            ruta = DIR_DATOS / archivo
            if not ruta.exists():
                print(f"Omitido (no existe): {ruta}")
                continue

            datos = json.loads(ruta.read_text(encoding="utf-8"))
            # Al usar _id=url, re-subir el parte diario de hoy sobrescribe sin duplicar.
            acciones = [
                {
                    "_op_type": "index",
                    "_index": indice,
                    "_id": url,
                    "_source": {k: doc.get(k) for k in CAMPOS if k in doc},
                }
                for url, doc in datos.items()
            ]
            exitos, errores = bulk(es, acciones, raise_on_error=False)
            print(f"{indice}: {exitos} subidos, {len(errores)} errores (desde {archivo})")
            for err in errores[:3]:
                print("  Error:", err)
    finally:
        es.close()


if __name__ == "__main__":
    main()
