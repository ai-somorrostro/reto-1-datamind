"""
Benchmark de modelos de embedding sobre Elasticsearch (como la Tabla A del grupo g5).

Para cada modelo:
  1. Lo carga y reindexa todos los chunks de cero, midiendo:
       - Indexado (s): tiempo de calcular los embeddings de todos los chunks.
       - VRAM (GB):    pico de memoria de GPU (pesos + embeddings de los chunks).
  2. Busca cada pregunta de preguntas_generadas.jsonl y mira en qué puesto sale
     el chunk del que se generó:
       - Recall@1/3/5: preguntas con el chunk correcto en el top-k / total.
       - MRR@10:       media de 1/puesto (0 si no está en los 10 primeros).
       - Latencia (ms): media por pregunta (embedding de la pregunta + búsqueda).
     Dos formas de dar un acierto:
       - Estricta: el chunk del que salió la pregunta, o uno con su mismo texto exacto
         (en la wiki hay filas de alarmas repetidas en varias impresoras).
       - Por documento "(doc)": además, cualquier chunk del mismo documento (salvo los
         índices, que juntan cientos de filas sin relación; y en documentos de más de
         30 chunks, solo los de la misma sección) o cualquier chunk cuyos
         codigos_alarma incluyan un código de la pregunta. Así, "¿qué hago con la
         1800-5500-0002-0001?" acierta tanto con la fila del índice como con la página
         de esa incidencia.
  3. Modos de búsqueda: vector (kNN), bm25 (por palabras), hibrido (RRF de los dos) e
     hibrido_codigos (el híbrido + los chunks con el código de alarma exacto que lleve
     la pregunta). bm25 no depende del modelo: sale una sola fila.

Salida (datos/benchmark/):
  - resultados_embedding.csv: una fila por modelo y modo.
  - detalle_embedding.csv:    por pregunta, el puesto del chunk correcto en cada modelo/modo.

Las preguntas marcadas con "descartada" en preguntas_generadas.jsonl no se usan
(ver generar_preguntas.py --marcar-ambiguas).

Uso (sin parámetros: todos los modelos de MODELOS_BENCHMARK y todos los MODOS):
  uv run python src/indexacion/benchmark.py
Si solo han cambiado las preguntas activas (p. ej. al descartar algunas), las
métricas se pueden rehacer con el detalle ya guardado, sin reindexar ni buscar:
  uv run python src/indexacion/benchmark.py --recalcular
"""

import argparse

import gc
import json
import logging
import os
import time
from collections import defaultdict

import polars as pl

from herramientas_indexacion import (
    FUENTES, RAIZ, buscar_bm25, buscar_hibrido, buscar_hibrido_codigos, buscar_vector,
    cargar_modelo, codigos_alarma_en, conectar_es, leer_chunks, nombre_indice,
    texto_consulta,
)
from indexar import indexar_modelo

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("benchmark")

DIR_BENCHMARK = os.path.join(RAIZ, "datos", "benchmark")
PREGUNTAS = os.path.join(DIR_BENCHMARK, "preguntas_generadas.jsonl")
RESULTADOS = os.path.join(DIR_BENCHMARK, "resultados_embedding.csv")
DETALLE = os.path.join(DIR_BENCHMARK, "detalle_embedding.csv")

# Modelos que se comparan (alias de MODELOS en herramientas_indexacion.py).
# embeddinggemma necesita HF_TOKEN en el .env y aceptar su licencia en Hugging Face.
MODELOS_BENCHMARK = [
    "minilm-baseline", "mpnet-multilingual",                 
    "e5-small", "e5-base", "granite-278m", "embeddinggemma", 
    "bge-m3", "qwen3-0.6b", "nemotron3-1b",                  
    "octen-4b", "nemotron3.5-8b",
]

TOP_K = 10           # se recuperan 10 para el MRR; el recall se mira en 1, 3 y 5
# Modos de búsqueda: vector (kNN), bm25 (palabras), hibrido (RRF de los dos) e
# hibrido_codigos (el híbrido + los chunks con el código de alarma exacto de la pregunta)
MODOS = ["vector", "bm25", "hibrido", "hibrido_codigos"]
MAX_CHUNKS_DOC = 30  # en documentos más grandes, el acierto (doc) se limita a la misma sección


# ---------------------------------------------------------------------------
# Datos
# ---------------------------------------------------------------------------

def leer_preguntas() -> list:
    if not os.path.exists(PREGUNTAS):
        raise SystemExit(f"No existe {PREGUNTAS}. Ejecuta antes generar_preguntas.py")
    with open(PREGUNTAS, encoding="utf-8") as f:
        preguntas = [json.loads(l) for l in f if l.strip()]
    return [p for p in preguntas if not p.get("descartada")]


def es_indice(doc_id: str) -> bool:
    return doc_id == "index" or doc_id.endswith("/index")


def relevantes_por_pregunta(preguntas: list) -> tuple:
    """
    Para cada pregunta, dos conjuntos de chunk_id que cuentan como acierto:
    (estrictos, por_documento). Ver el docstring del módulo.
    """
    ids_por_texto, ids_por_doc, ids_por_codigo = defaultdict(set), defaultdict(set), defaultdict(set)
    ids_por_seccion = defaultdict(set)
    chunk_de = {}
    for fuente in FUENTES:
        for c in leer_chunks(fuente):
            cid = c["chunk_id"]
            chunk_de[cid] = c
            ids_por_texto[c["texto"]].add(cid)
            ids_por_doc[c["doc_id"]].add(cid)
            ids_por_seccion[(c["doc_id"], c.get("h2", ""))].add(cid)
            for codigo in c.get("codigos_alarma") or []:
                ids_por_codigo[codigo.upper()].add(cid)

    estrictos, por_doc = [], []
    for p in preguntas:
        c = chunk_de.get(p["chunk_id"])
        if c is None:                        # chunk que ya no existe (se re-chunkeó)
            estrictos.append({p["chunk_id"]})
            por_doc.append({p["chunk_id"]})
            continue
        e = set(ids_por_texto[c["texto"]])
        d = set(e)
        if not es_indice(c["doc_id"]):
            mismo_doc = ids_por_doc[c["doc_id"]]
            # Un documento grande (el capítulo "datos" del manual tiene 58 chunks)
            # sería un acierto demasiado fácil: ahí solo cuenta su misma sección (h2).
            d |= (mismo_doc if len(mismo_doc) <= MAX_CHUNKS_DOC
                  else ids_por_seccion[(c["doc_id"], c.get("h2", ""))])
        for codigo in codigos_alarma_en(p["pregunta"]):
            d |= ids_por_codigo.get(codigo, set())
        estrictos.append(e)
        por_doc.append(d)
    return estrictos, por_doc


# ---------------------------------------------------------------------------
# Métricas
# ---------------------------------------------------------------------------

def puesto(recuperados: list, relevantes: set):
    """Puesto (1..k) del primer chunk relevante, o None si no está."""
    return next((i for i, cid in enumerate(recuperados, 1) if cid in relevantes), None)


def metricas(puestos: list, sufijo: str = "") -> dict:
    n = len(puestos)
    return {
        f"Recall@1{sufijo}": round(sum(1 for p in puestos if p and p <= 1) / n, 4),
        f"Recall@3{sufijo}": round(sum(1 for p in puestos if p and p <= 3) / n, 4),
        f"Recall@5{sufijo}": round(sum(1 for p in puestos if p and p <= 5) / n, 4),
        f"MRR@10{sufijo}": round(sum(1 / p for p in puestos if p) / n, 4),
    }


def recall5_por_fuente(preguntas: list, puestos: list) -> dict:
    por_fuente = defaultdict(list)
    for p, pu in zip(preguntas, puestos):
        por_fuente[p["fuente"]].append(pu)
    return {f"R@5 {f}": round(sum(1 for x in v if x and x <= 5) / len(v), 4)
            for f, v in sorted(por_fuente.items())}


# ---------------------------------------------------------------------------
# GPU
# ---------------------------------------------------------------------------

def reiniciar_vram() -> None:
    import torch
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
        torch.cuda.reset_peak_memory_stats()


def pico_vram_gb() -> float:
    import torch
    return round(torch.cuda.max_memory_allocated() / 1024 ** 3, 2) if torch.cuda.is_available() else 0.0


# ---------------------------------------------------------------------------
# Benchmark de un modelo
# ---------------------------------------------------------------------------

def evaluar_modelo(es, alias: str, preguntas: list, relevantes: tuple,
                   incluir_bm25: bool) -> tuple:
    """Devuelve (filas de resultados, {columna_detalle: puestos})."""
    indice = nombre_indice(alias)
    reiniciar_vram()
    modelo = cargar_modelo(alias)
    parametros = sum(p.numel() for p in modelo.parameters())

    m = indexar_modelo(es, alias, list(FUENTES), recrear=True, borrar=True, modelo=modelo)
    indexado, dimension = round(m["seg_embeddings"], 2), m["dimension"]
    vram = pico_vram_gb()

    # Embeddings de todas las preguntas (con el prefijo de consulta del modelo)
    t0 = time.perf_counter()
    vectores = modelo.encode([texto_consulta(alias, p["pregunta"]) for p in preguntas],
                             normalize_embeddings=True, convert_to_numpy=True).tolist()
    ms_embedding = (time.perf_counter() - t0) * 1000 / len(preguntas)

    comunes = {"Parámetros": f"{parametros / 1e6:.1f}M", "Dimensión": dimension,
               "Indexado (s)": indexado, "VRAM (GB)": vram}
    filas, detalle = [], {}
    modos_a_correr = [m for m in MODOS if m != "bm25" or incluir_bm25]

    estrictos, por_doc = relevantes
    for modo in modos_a_correr:
        puestos, puestos_doc, t_busqueda = [], [], 0.0
        nombre = "bm25 (sin embedding)" if modo == "bm25" else alias
        for p, v, rel, rel_doc in zip(preguntas, vectores, estrictos, por_doc):
            t0 = time.perf_counter()
            if modo == "vector":
                ids = buscar_vector(es, indice, v, TOP_K)
            elif modo == "bm25":
                ids = buscar_bm25(es, indice, p["pregunta"], TOP_K)
            elif modo == "hibrido":
                ids = buscar_hibrido(es, indice, v, p["pregunta"], TOP_K)
            else:                                   # hibrido_codigos
                ids = buscar_hibrido_codigos(es, indice, v, p["pregunta"], TOP_K)
            t_busqueda += time.perf_counter() - t0
            puestos.append(puesto(ids, rel))
            puestos_doc.append(puesto(ids, rel_doc))

        latencia = t_busqueda * 1000 / len(preguntas) + (ms_embedding if modo != "bm25" else 0)
        filas.append({
            "Modelo": nombre, "Modo": modo,
            **({"Parámetros": None, "Dimensión": None, "Indexado (s)": None,
                "VRAM (GB)": None} if modo == "bm25" else comunes),
            **metricas(puestos),
            **metricas(puestos_doc, " (doc)"),
            "Latencia (ms)": round(latencia, 1),
            **recall5_por_fuente(preguntas, puestos),
        })
        columna = f"{nombre} | {modo}" if modo != "bm25" else "bm25"
        detalle[columna] = puestos
        detalle[f"{columna} (doc)"] = puestos_doc
        log.info("  %-22s %-8s R@1=%.3f R@5=%.3f MRR=%.3f | (doc) R@1=%.3f R@5=%.3f",
                 nombre, modo, filas[-1]["Recall@1"], filas[-1]["Recall@5"],
                 filas[-1]["MRR@10"], filas[-1]["Recall@1 (doc)"], filas[-1]["Recall@5 (doc)"])

    del modelo
    reiniciar_vram()
    return filas, detalle


# ---------------------------------------------------------------------------
# Programa principal
# ---------------------------------------------------------------------------

def main() -> None:
    preguntas = leer_preguntas()
    relevantes = relevantes_por_pregunta(preguntas)
    log.info("%d preguntas (%s)", len(preguntas),
             ", ".join(f"{f}: {sum(1 for x in preguntas if x['fuente'] == f)}" for f in FUENTES))
    log.info("Chunks que cuentan como acierto por pregunta: %.1f estricto, %.1f por documento",
             sum(map(len, relevantes[0])) / len(preguntas),
             sum(map(len, relevantes[1])) / len(preguntas))

    es = conectar_es()
    os.makedirs(DIR_BENCHMARK, exist_ok=True)
    fallidos, bm25_hecho = [], False
    for alias in MODELOS_BENCHMARK:
        try:
            filas, detalle = evaluar_modelo(es, alias, preguntas, relevantes,
                                                  incluir_bm25=not bm25_hecho)
            bm25_hecho = True
        except Exception as e:                 # un modelo que falla no tira los demás
            log.error("  %s ha fallado, se salta: %s", alias, str(e).splitlines()[0])
            fallidos.append(alias)
            continue
        guardar(filas, detalle, preguntas)   # se guarda tras cada modelo

    if os.path.exists(RESULTADOS):
        with pl.Config(tbl_rows=-1, tbl_cols=-1, tbl_width_chars=250):
            print(pl.read_csv(RESULTADOS))
    log.info("Guardado en %s", DIR_BENCHMARK)
    if fallidos:
        log.warning("Modelos que han fallado: %s", ", ".join(fallidos))


def recalcular() -> None:
    """
    Rehace resultados_embedding.csv a partir de detalle_embedding.csv (el puesto de
    cada pregunta en cada modelo y modo), quedándose solo con las preguntas activas.
    Indexado, VRAM y latencia no dependen de las preguntas: se conservan.
    """
    preguntas = leer_preguntas()
    ids = [p["id"] for p in preguntas]
    detalle = pl.read_csv(DETALLE)
    detalle = detalle.filter(pl.col("id").is_in(ids))
    if detalle["id"].to_list() != ids:
        raise SystemExit("El detalle no tiene todas las preguntas activas: lanza el benchmark completo")

    filas = []
    for fila in pl.read_csv(RESULTADOS).iter_rows(named=True):
        columna = "bm25" if fila["Modo"] == "bm25" else f"{fila['Modelo']} | {fila['Modo']}"
        if columna not in detalle.columns:
            log.warning("  %s no está en el detalle: se deja como estaba", columna)
            filas.append(fila)
            continue
        puestos, puestos_doc = detalle[columna].to_list(), detalle[f"{columna} (doc)"].to_list()
        filas.append({**fila, **metricas(puestos), **metricas(puestos_doc, " (doc)"),
                      **recall5_por_fuente(preguntas, puestos)})
    pl.DataFrame(filas).sort(["Recall@5", "MRR@10"], descending=True).write_csv(RESULTADOS)
    detalle.write_csv(DETALLE)
    log.info("Recalculado con %d preguntas en %s", len(preguntas), DIR_BENCHMARK)


def guardar(filas: list, detalle: dict, preguntas: list) -> None:
    """
    Añade los resultados de un modelo a los CSV. Si el modelo (o bm25) ya estaba
    de una ejecución anterior, se sustituye; los demás se conservan. Así, si un
    modelo falla, se quedan sus resultados anteriores en vez de desaparecer.
    """
    if os.path.exists(RESULTADOS):
        antes = pl.read_csv(RESULTADOS)
    nuevas = pl.DataFrame(filas)
    if os.path.exists(RESULTADOS):
        # Se sustituyen solo las combinaciones modelo+modo que se han vuelto a medir
        claves = nuevas.select("Modelo", "Modo")
        antes = antes.join(claves, on=["Modelo", "Modo"], how="anti")
        nuevas = pl.concat([antes, nuevas], how="diagonal_relaxed")
    nuevas.sort(["Recall@5", "MRR@10"], descending=True).write_csv(RESULTADOS)

    base = {
        "id": [x["id"] for x in preguntas],
        "fuente": [x["fuente"] for x in preguntas],
        "chunk_id": [x["chunk_id"] for x in preguntas],
        "pregunta": [x["pregunta"] for x in preguntas],
    }
    fusionar_por_pregunta(DETALLE, base, detalle)


def fusionar_por_pregunta(ruta: str, base: dict, nuevas: dict) -> None:
    """CSV con una fila por pregunta: añade (o sustituye) las columnas de este modelo."""
    columnas = {}
    if os.path.exists(ruta):
        antes = pl.read_csv(ruta)
        if antes["id"].to_list() == base["id"]:          # mismas preguntas: se conservan
            columnas = {c: antes[c].to_list() for c in antes.columns if c not in base}
    columnas.update(nuevas)
    pl.DataFrame({**base, **columnas}).write_csv(ruta)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Benchmark de modelos de embedding")
    parser.add_argument("--recalcular", action="store_true",
                        help="rehace las métricas con el detalle guardado, sin reindexar ni buscar")
    if parser.parse_args().recalcular:
        recalcular()
    else:
        main()
