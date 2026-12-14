"""
Indexa los chunks de datos/chunks/*.jsonl en Elasticsearch, un índice por modelo
de embedding.

Para cada modelo:
  1. Crea el índice si no existe (smartek-rag-<modelo>), con BM25 + vector.
  2. Por cada fuente (manual, documentos, wiki, partes):
       - Lee su JSONL.
       - Mira qué chunks ya están indexados con el mismo texto (hash_texto) y se
         los salta: solo calcula embeddings de los nuevos o cambiados.
       - Los sube con bulk usando chunk_id como _id (reindexar sobrescribe, no duplica).
       - Borra del índice los chunks de esa fuente que ya no están en el JSONL.
  3. Muestra el tiempo de indexado y el tamaño aproximado del índice.

Uso (sin parámetros: los modelos de MODELOS_INDEXAR con todas las FUENTES):
  uv run python src/indexacion/indexar.py
Para indexar con otro modelo, cambia MODELOS_INDEXAR (alias de MODELOS en
herramientas_indexacion.py). Para reindexar de cero, pon RECREAR = True.
"""

import logging
import time

from elasticsearch import helpers

from herramientas_indexacion import (
    BULK_TAMANO, FUENTES, MODELOS, borrar_huerfanos, calcular_embeddings, cargar_modelo,
    conectar_es, crear_indice, dimension_modelo, hashes_indexados, huella, leer_chunks, nombre_indice,
    tamano_indice, texto_documento,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("indexar")

# de embeddings y el que usa el chat para buscar (EMBEDDING_CHAT en src/chat/herramientas_chat.py):
# si se cambia aquí, hay que cambiarlo también allí o el chat no verá lo nuevo.
MODELOS_INDEXAR = ["embeddinggemma"]
RECREAR = False                 # True: borra el índice y recalcula todos los embeddings
BORRAR_HUERFANOS = True         # borra del índice los chunks que ya no están en los JSONL


def acciones_bulk(indice: str, alias: str, chunks: list, hashes: list, vectores: list):
    for chunk, h, v in zip(chunks, hashes, vectores):
        yield {
            "_op_type": "index",
            "_index": indice,
            "_id": chunk["chunk_id"],
            "_source": {**chunk, "hash_texto": h, "modelo_embedding": MODELOS[alias]["hf"],
                        "embedding": v},
        }


def indexar_fuente(es, modelo, alias: str, indice: str, fuente: str, borrar: bool) -> dict:
    chunks = leer_chunks(fuente)
    if not chunks:
        log.warning("  %s: no hay %s, se salta", fuente, FUENTES[fuente])
        return {"nuevos": 0, "sin_cambios": 0, "borrados": 0, "seg_embeddings": 0.0}

    textos = [texto_documento(alias, c) for c in chunks]
    hashes = [huella(t) for t in textos]
    ids = [c["chunk_id"] for c in chunks]

    ya = hashes_indexados(es, indice, ids)
    pendientes = [i for i, (cid, h) in enumerate(zip(ids, hashes)) if ya.get(cid) != h]
    log.info("  %s: %d chunks, %d sin cambios, %d a indexar",
             fuente, len(chunks), len(chunks) - len(pendientes), len(pendientes))

    seg_embeddings = 0.0
    if pendientes:
        t0 = time.perf_counter()
        vectores = calcular_embeddings(modelo, [textos[i] for i in pendientes])
        seg_embeddings = time.perf_counter() - t0
        try:
            ok, _ = helpers.bulk(
                es,
                acciones_bulk(indice, alias, [chunks[i] for i in pendientes],
                              [hashes[i] for i in pendientes], vectores),
                chunk_size=BULK_TAMANO,
            )
        except helpers.BulkIndexError as e:
            for err in e.errors[:5]:
                log.error("  %s", err)
            raise
        log.info("  %s: %d documentos subidos", fuente, ok)

    borrados = borrar_huerfanos(es, indice, fuente, ids) if borrar else 0
    if borrados:
        log.info("  %s: %d chunks huérfanos borrados", fuente, borrados)
    return {"nuevos": len(pendientes), "sin_cambios": len(chunks) - len(pendientes),
            "borrados": borrados, "seg_embeddings": seg_embeddings}


def indexar_modelo(es, alias: str, fuentes: list, recrear: bool, borrar: bool,
                   modelo=None) -> dict:
    """
    Indexa las fuentes con un modelo. Si no se pasa el modelo, lo carga.
    Devuelve las métricas (las usa benchmark.py).
    """
    indice = nombre_indice(alias)
    log.info("=== Modelo %s (%s) -> índice %s ===", alias, MODELOS[alias]["hf"], indice)

    if modelo is None:
        t0 = time.perf_counter()
        modelo = cargar_modelo(alias)
        log.info("Modelo cargado en %.1f s", time.perf_counter() - t0)
    dimension = dimension_modelo(modelo)
    log.info("%d dimensiones, máx. %s tokens", dimension, modelo.max_seq_length)

    crear_indice(es, indice, dimension, recrear)

    t1 = time.perf_counter()
    total = {"nuevos": 0, "sin_cambios": 0, "borrados": 0, "seg_embeddings": 0.0}
    for fuente in fuentes:
        for k, v in indexar_fuente(es, modelo, alias, indice, fuente, borrar).items():
            total[k] += v
    segundos = time.perf_counter() - t1

    docs, mb = tamano_indice(es, indice)
    log.info("Resumen %s: %d indexados, %d sin cambios, %d borrados en %.1f s "
             "(%.1f s de embeddings) | índice: %d documentos, %.1f MB", alias, total["nuevos"],
             total["sin_cambios"], total["borrados"], segundos, total["seg_embeddings"], docs, mb)
    return {**total, "seg_total": segundos, "dimension": dimension, "docs": docs, "mb": mb}


def main() -> None:
    es = conectar_es()
    for alias in MODELOS_INDEXAR:
        indexar_modelo(es, alias, list(FUENTES), RECREAR, BORRAR_HUERFANOS)


if __name__ == "__main__":
    main()
