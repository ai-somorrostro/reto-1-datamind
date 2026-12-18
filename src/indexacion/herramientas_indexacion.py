"""
Herramientas comunes de la indexación en Elasticsearch (las usa indexar.py y,
más adelante, la parte de búsqueda del RAG).

  - Rutas de los chunks (datos/chunks) y fuentes disponibles.
  - Catálogo de modelos de embedding (id de Hugging Face y prefijos de cada uno).
  - Conexión a Elasticsearch con la API key del .env.
  - Mapping del índice: texto (BM25), metadatos (keyword) y vector (kNN).
  - Lectura de los JSONL, huella de cada chunk y cálculo de embeddings.
  - Comprobación de lo que ya está indexado y borrado de chunks huérfanos.

Un índice por modelo (smartek-rag-e5-small, smartek-rag-bge-m3...), así se
pueden comparar modelos en el benchmark sin mezclar vectores.
"""

import hashlib
import json
import logging
import os
import re
import warnings
from datetime import date, timedelta

from dotenv import load_dotenv
from elasticsearch import AuthorizationException, Elasticsearch


# ---------------------------------------------------------------------------
# Configuración
# ---------------------------------------------------------------------------

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
DIR_CHUNKS = os.path.join(RAIZ, "datos", "chunks")

load_dotenv(os.path.join(RAIZ, ".env"))

# Hugging Face y Elasticsearch escriben una línea por cada petición HTTP: solo avisos y errores
for _ruidoso in ("httpx", "httpx2", "httpcore", "huggingface_hub", "elastic_transport"):
    logging.getLogger(_ruidoso).setLevel(logging.WARNING)

ES_URL = os.getenv("ES_URL", "https://localhost:9200")
# Key con permisos sobre los índices <ES_INDICE_PREFIJO>-* (create_index, delete_index,
# read, write, view_index_metadata, monitor, maintenance). Si no hay, prueba con la de ingesta.
ES_API_KEY = os.getenv("ES_API_KEY_INDEXACION") or os.getenv("ES_API_KEY_INGESTA", "")
ES_CA_CERT = os.getenv("ES_CA_CERT", "")                       # ruta al http_ca.crt (opcional)
ES_VERIFY_CERTS = os.getenv("ES_VERIFY_CERTS", "true").lower() == "true"
INDICE_PREFIJO = os.getenv("ES_INDICE_PREFIJO", "smartek-rag")

EMBEDDING_BATCH = int(os.getenv("EMBEDDING_BATCH", "32"))
BULK_TAMANO = 500                                              # documentos por petición bulk

# fuente -> fichero de datos/chunks
FUENTES = {
    "manual": "chunks_manual.jsonl",
    "documentos": "chunks_documentos.jsonl",
    "wiki": "chunks_wiki.jsonl",
    "partes": "chunks_partes.jsonl",
}

# Campo de cada chunk que se vectoriza (lleva la ruta/título delante del texto)
CAMPO_TEXTO = "texto_completo"


# ---------------------------------------------------------------------------
# Modelos de embedding
#
#   alias -> id de Hugging Face y prefijos:
#     - doc:      lo que va delante de cada chunk al indexar
#     - consulta: lo que va delante de la pregunta al buscar
#   Si un modelo pide prefijos y no se ponen, el recall baja bastante.
# ---------------------------------------------------------------------------

TAREA = "Given a question about a 3D printing factory, retrieve the passages that answer it"

MODELOS = {
    # Línea base débil: corta a 128 tokens, así que trunca los chunks largos
    "minilm-baseline": {"hf": "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
                        "doc": "", "consulta": ""},
    # También corta a 128 tokens (misma familia que el MiniLM, pero más grande)
    "mpnet-multilingual": {"hf": "sentence-transformers/paraphrase-multilingual-mpnet-base-v2",
                           "doc": "", "consulta": ""},
    "e5-small": {"hf": "intfloat/multilingual-e5-small",
                 "doc": "passage: ", "consulta": "query: "},
    "e5-base": {"hf": "intfloat/multilingual-e5-base",
                "doc": "passage: ", "consulta": "query: "},
    "e5-large-instruct": {"hf": "intfloat/multilingual-e5-large-instruct",
                          "doc": "", "consulta": f"Instruct: {TAREA}\nQuery: "},
    "bge-m3": {"hf": "BAAI/bge-m3", "doc": "", "consulta": ""},
    "gte-multilingual": {"hf": "Alibaba-NLP/gte-multilingual-base",
                         "doc": "", "consulta": "", "trust_remote_code": True},
    "granite-278m": {"hf": "ibm-granite/granite-embedding-278m-multilingual",
                     "doc": "", "consulta": ""},
    "qwen3-0.6b": {"hf": "Qwen/Qwen3-Embedding-0.6B",
                   "doc": "", "consulta": f"Instruct: {TAREA}\nQuery:"},
    # Afinado a partir de Qwen3-Embedding-4B: usa el mismo formato de consulta
    "octen-4b": {"hf": "Octen/Octen-Embedding-4B",
                 "doc": "", "consulta": f"Instruct: {TAREA}\nQuery:", "bf16": True},
    # Estilo E5: entrenado siempre con prefijo
    "nemotron3-1b": {"hf": "nvidia/Nemotron-3-Embed-1B-BF16",
                     "doc": "passage: ", "consulta": "query: ", "bf16": True},
    # Modelo "gated": hay que aceptar la licencia en HF y tener un token (HF_TOKEN)
    "embeddinggemma": {"hf": "google/embeddinggemma-300m",
                       "doc": "title: none | text: ", "consulta": "task: search result | query: "},
    "nemotron3.5-8b": {"hf": "nvidia/Nemotron-3.5-Embed-8B-BF16",
                       "doc": "passage: ", "consulta": "query: ", "bf16": True},
}


def nombre_indice(alias: str) -> str:
    """'e5-small' -> 'smartek-rag-e5-small'"""
    return f"{INDICE_PREFIJO}-{alias}"


def texto_consulta(alias: str, pregunta: str) -> str:
    """Pregunta con el prefijo de su modelo (para la parte de búsqueda del RAG)."""
    return MODELOS[alias]["consulta"] + pregunta


# ---------------------------------------------------------------------------
# Conexión
# ---------------------------------------------------------------------------

def conectar_es() -> Elasticsearch:
    if not ES_API_KEY:
        raise RuntimeError("Falta ES_API_KEY_INDEXACION en el .env")
    opciones = {"api_key": ES_API_KEY, "verify_certs": ES_VERIFY_CERTS, "request_timeout": 120}
    if ES_CA_CERT:
        opciones["ca_certs"] = ES_CA_CERT
    # ES_URL puede traer varios nodos del clúster separados por comas:
    # https://nodo1:9200,https://nodo2:9200 -> el cliente reparte las peticiones entre ellos
    nodos = [u.strip() for u in ES_URL.split(",") if u.strip()]
    if not ES_VERIFY_CERTS:
        # Ya se ha decidido no verificar el certificado: que no avise en cada petición
        warnings.filterwarnings("ignore", message=r".*verify_certs=False.*")
        warnings.filterwarnings("ignore", message=r"Unverified HTTPS request.*")
    es = Elasticsearch(nodos, **opciones)
    # Comprueba la URL y la API key. _authenticate no pide ningún permiso
    # (es.info() pide el privilegio de clúster "monitor", que la key puede no tener).
    yo = es.security.authenticate()
    log_conexion = yo.get("api_key", {}).get("name") or yo.get("username")
    print(f"Conectado a Elasticsearch ({len(nodos)} nodos) con la API key '{log_conexion}'")
    return es


# ---------------------------------------------------------------------------
# Mapping
#
#   - texto / texto_completo: BM25 con analizador español (búsqueda híbrida).
#   - títulos y rutas: text + subcampo .keyword.
#   - Resto de strings (listas de entidades, ids, tipos...): keyword, para filtrar.
#   - embedding: dense_vector con similitud coseno (los vectores van normalizados).
#   - Fechas con ignore_malformed: en los partes "fecha" puede venir vacía.
# ---------------------------------------------------------------------------

TEXTO_CON_KEYWORD = {"type": "text", "analyzer": "spanish",
                     "fields": {"keyword": {"type": "keyword", "ignore_above": 512}}}
FECHA = {"type": "date", "ignore_malformed": True}


def mapping(dimension: int) -> dict:
    return {
        "date_detection": False,
        "dynamic_templates": [
            {"strings_como_keyword": {"match_mapping_type": "string",
                                      "mapping": {"type": "keyword", "ignore_above": 1024}}},
        ],
        "properties": {
            # Texto para BM25
            "texto": {"type": "text", "analyzer": "spanish"},
            "texto_completo": {"type": "text", "analyzer": "spanish"},
            "resumen_doc": {"type": "text", "analyzer": "spanish"},
            "titulo_doc": TEXTO_CON_KEYWORD,
            "seccion": TEXTO_CON_KEYWORD,
            "ruta": TEXTO_CON_KEYWORD,
            # Identificación
            "chunk_id": {"type": "keyword"},
            "doc_id": {"type": "keyword"},
            "fuente": {"type": "keyword"},
            "prev_id": {"type": "keyword"},
            "next_id": {"type": "keyword"},
            # Fechas
            "fecha": FECHA,
            "fecha_scrapeo": FECHA,
            "timestamp_inicio": FECHA,
            # URLs: se guardan pero no se buscan
            "url": {"type": "keyword", "index": False},
            "url_seccion": {"type": "keyword", "index": False},
            "imagenes": {"type": "keyword", "index": False},
            "imagenes_chunk": {"type": "keyword", "index": False},
            # Control de la indexación
            "hash_texto": {"type": "keyword"},
            "modelo_embedding": {"type": "keyword"},
            # Vector
            "embedding": {
                "type": "dense_vector",
                "dims": dimension,
                "index": True,
                "similarity": "cosine",
                # Fijado a mano para que el benchmark sea reproducible entre versiones de ES
                "index_options": {"type": "int8_hnsw"},
            },
        },
    }


def crear_indice(es: Elasticsearch, indice: str, dimension: int, recrear: bool = False) -> None:
    try:
        _crear_indice(es, indice, dimension, recrear)
    except AuthorizationException as e:
        raise SystemExit(
            f"\nLa API key no tiene permisos sobre el índice '{indice}' ({e.meta.status}).\n"
            f"Necesita, sobre '{INDICE_PREFIJO}-*': create_index, delete_index, read, write,\n"
            f"view_index_metadata, monitor y maintenance. Ponla en ES_API_KEY_INDEXACION del .env."
        ) from None


def dimension_modelo(modelo) -> int:
    """Dimensión de los vectores (el nombre del método cambió en sentence-transformers 6)."""
    f = getattr(modelo, "get_embedding_dimension", None) or modelo.get_sentence_embedding_dimension
    return f()


def _crear_indice(es: Elasticsearch, indice: str, dimension: int, recrear: bool) -> None:
    if es.indices.exists(index=indice):
        if not recrear:
            dims = (es.indices.get_mapping(index=indice)[indice]["mappings"]
                    ["properties"]["embedding"]["dims"])
            if dims != dimension:
                raise RuntimeError(f"{indice} tiene vectores de {dims} dimensiones y el modelo da "
                                   f"{dimension}. Pon RECREAR = True en indexar.py.")
            return
        es.indices.delete(index=indice)
    es.indices.create(index=indice, mappings=mapping(dimension),
                      settings={"number_of_shards": 1, "number_of_replicas": 0})


# ---------------------------------------------------------------------------
# Chunks
# ---------------------------------------------------------------------------

def leer_chunks(fuente: str) -> list:
    """Chunks de una fuente; lista vacía si aún no se ha generado su JSONL."""
    ruta = os.path.join(DIR_CHUNKS, FUENTES[fuente])
    if not os.path.exists(ruta):
        return []
    with open(ruta, encoding="utf-8") as f:
        return [json.loads(linea) for linea in f if linea.strip()]


def texto_documento(alias: str, chunk: dict) -> str:
    """Lo que se vectoriza: texto_completo con el prefijo de documento del modelo."""
    return MODELOS[alias]["doc"] + chunk[CAMPO_TEXTO]


# Códigos que identifican algo concreto en una pregunta o un chunk:
#   - HMS de Bambu: 0700-2000-0002-0001 (también HMS_0700_2000_0002_0001)
#   - Alarmas propias, documentos, lotes: CUBA-W02, CINTA-E01, PM-IMP-05, GA-03, PLA-AZU-001
#   - Máquinas: bambu-03, dobot-01, mir-1
RE_HMS = re.compile(r"\b[0-9A-F]{4}(?:-[0-9A-F]{4}){3}\b", re.I)
RE_PREFIJO_HMS = re.compile(r"\bHMS-", re.I)
RE_CODIGO = re.compile(r"\b[A-Z]{2,6}-(?:[A-Z]+-)?[A-Z]?\d{2,4}\b|\b[a-z]+-\d{1,2}\b")


def codigos_en(texto: str) -> set:
    """
    Códigos de un texto (HMS, alarmas, documentos, máquinas), en mayúsculas y con
    guiones: 'HMS_0700_2000_0002_0001' -> {'0700-2000-0002-0001'}.
    """
    t = texto.replace("_", "-")
    hms = {c.upper() for c in RE_HMS.findall(t)}
    resto = RE_PREFIJO_HMS.sub(" ", RE_HMS.sub(" ", t))      # que "HMS-" no se lea como código
    return hms | {c.upper() for c in RE_CODIGO.findall(resto)}


def codigos_alarma_en(texto: str) -> set:
    """Solo los códigos de alarma (HMS y propios como CUBA-W02), para el acierto por documento."""
    return {c for c in codigos_en(texto) if RE_HMS.fullmatch(c) or re.fullmatch(r"[A-Z]+-[EW]\d{2}", c)}


# Fechas en las preguntas, para buscar solo en los partes de ese día:
#   "28 de noviembre", "28 de noviembre de 2026", "28/11", "28/11/2026", "2026-11-28",
#   "hoy", "ayer", "anteayer".
MESES = {m: i for i, m in enumerate(
    "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre"
    .split(), start=1)}
RE_FECHA_TEXTO = re.compile(r"\b(\d{1,2}) de (" + "|".join(MESES) + r")(?: de(?:l)? (\d{4}))?\b", re.I)
RE_FECHA_BARRA = re.compile(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2}|\d{4}))?\b")
RE_FECHA_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
RE_FECHA_RELATIVA = re.compile(r"\b(hoy|ayer|anteayer)\b", re.I)


def fechas_en(texto: str, hoy: date = None) -> list:
    """
    Fechas de un texto en ISO ('2026-11-28'). Sin año, la más reciente que no sea
    futura: el 28/11 preguntado en enero es el del año anterior.
    """
    hoy = hoy or date.today()
    encontradas = []

    def anadir(anio, mes, dia):
        try:
            if anio is None:
                f = date(hoy.year, mes, dia)
                if f > hoy:
                    f = date(hoy.year - 1, mes, dia)
            else:
                f = date(anio + 2000 if anio < 100 else anio, mes, dia)
        except ValueError:                     # 31/02, 7/15 (no es una fecha)...
            return
        encontradas.append(f.isoformat())

    for d, mes, a in RE_FECHA_TEXTO.findall(texto):
        anadir(int(a) if a else None, MESES[mes.lower()], int(d))
    for d, m, a in RE_FECHA_BARRA.findall(texto):
        anadir(int(a) if a else None, int(m), int(d))
    for a, m, d in RE_FECHA_ISO.findall(texto):
        anadir(int(a), int(m), int(d))
    for palabra in RE_FECHA_RELATIVA.findall(texto):
        dias = {"hoy": 0, "ayer": 1, "anteayer": 2}[palabra.lower()]
        encontradas.append((hoy - timedelta(days=dias)).isoformat())
    return sorted(set(encontradas))


def filtro_fecha(pregunta: str, hoy: date = None):
    """
    Filtro de Elasticsearch si la pregunta lleva una fecha: de los partes, solo los
    chunks de ese día. Los chunks sin fecha (manual, documentos, wiki y el índice de
    los partes) se quedan, para no perder lo que no es un parte. None si no hay fecha.
    """
    fechas = fechas_en(pregunta, hoy)
    if not fechas:
        return None
    return {"bool": {"should": [{"terms": {"fecha": fechas}},
                                {"bool": {"must_not": {"exists": {"field": "fecha"}}}}],
                     "minimum_should_match": 1}}


def huella(texto: str) -> str:
    """sha256 del texto que se vectoriza: si no cambia, no hace falta recalcular el embedding."""
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def hashes_indexados(es: Elasticsearch, indice: str, ids: list) -> dict:
    """{chunk_id: hash_texto} de los chunks que ya están en el índice."""
    hashes = {}
    for i in range(0, len(ids), 1000):
        r = es.mget(index=indice, ids=ids[i:i + 1000], source_includes=["hash_texto"])
        for d in r["docs"]:
            if d.get("found"):
                hashes[d["_id"]] = d["_source"].get("hash_texto")
    return hashes


def borrar_huerfanos(es: Elasticsearch, indice: str, fuente: str, ids_actuales: list) -> int:
    """
    Borra los chunks de la fuente que ya no están en su JSONL (p. ej. al re-chunkear
    cambian los chunk_id). Devuelve cuántos se han borrado.
    """
    r = es.delete_by_query(
        index=indice, conflicts="proceed", refresh=True,
        query={"bool": {"filter": [{"term": {"fuente": fuente}}],
                        "must_not": [{"ids": {"values": ids_actuales}}]}},
    )
    return r.get("deleted", 0)


# ---------------------------------------------------------------------------
# Embeddings
# ---------------------------------------------------------------------------

def cargar_modelo(alias: str):
    """
    Carga el modelo con sentence-transformers. La primera vez lo descarga de
    Hugging Face a ~/.cache/huggingface (de ~470 MB a más de 2 GB según el modelo).
    """
    from sentence_transformers import SentenceTransformer   # import aquí: pesa (torch)
    cfg = MODELOS[alias]
    # La precisión se fija siempre: transformers 5 carga cada modelo en la que se publicó
    # (granite viene en bfloat16 y e5 en float32) y el benchmark no sería comparable.
    #   - "bf16": True -> bfloat16 (la mitad de VRAM). Para los modelos grandes, que además
    #     se publican en bf16: en float32 un 4B ocupa ~16 GB.
    #   - El resto -> float32.
    dtype = "bfloat16" if cfg.get("bf16") else "float32"
    return SentenceTransformer(cfg["hf"], trust_remote_code=cfg.get("trust_remote_code", False),
                               model_kwargs={"dtype": dtype})


def calcular_embeddings(modelo, textos: list) -> list:
    return modelo.encode(textos, batch_size=EMBEDDING_BATCH, normalize_embeddings=True,
                         show_progress_bar=True, convert_to_numpy=True).tolist()


# ---------------------------------------------------------------------------
# Búsqueda (benchmark y, después, el RAG)
#   - vector:  kNN sobre el embedding de la pregunta (con su prefijo).
#   - bm25:    por palabras sobre texto_completo (no depende del modelo).
#   - hibrido: fusión RRF de las dos listas. Se hace aquí en Python para no
#              depender de la licencia de Elasticsearch (el retriever rrf es de pago).
#   - hibrido e hibrido_codigos: si la pregunta lleva una fecha ("el 28 de noviembre",
#     "ayer"), de los partes solo se buscan los de ese día (filtro_fecha). vector y bm25
#     solos no filtran: son la referencia del benchmark.
# ---------------------------------------------------------------------------

def buscar_vector(es: Elasticsearch, indice: str, vector: list, k: int = 10,
                  filtro: dict = None) -> list:
    knn = {"field": "embedding", "query_vector": vector, "k": k,
           "num_candidates": max(100, k * 10)}
    if filtro:
        knn["filter"] = filtro        # se aplica antes del kNN: los k vecinos ya cumplen el filtro
    r = es.search(index=indice, size=k, source=False, knn=knn)
    return [h["_id"] for h in r["hits"]["hits"]]


def buscar_bm25(es: Elasticsearch, indice: str, pregunta: str, k: int = 10,
                filtro: dict = None) -> list:
    r = es.search(index=indice, size=k, source=False, query={"bool": {
        "must": [{"multi_match": {"query": pregunta, "fields": ["texto_completo"]}}],
        "filter": [filtro] if filtro else [],
    }})
    return [h["_id"] for h in r["hits"]["hits"]]


def fusion_rrf(listas: list, k: int = 10, constante: int = 60, pesos: list = None,
               detalle: bool = False) -> list:
    """
    Reciprocal Rank Fusion: puntuación = suma de peso / (constante + posición).
    Sin pesos, todas las listas cuentan igual.

    Con detalle=True, en vez de los chunk_id devuelve, por cada uno, su puntuación RRF
    y la posición que tenía en cada lista (None si no estaba): es lo que enseña el chat
    para explicar por qué se ha recuperado cada fragmento.
    """
    pesos = pesos or [1.0] * len(listas)
    puntos = {}
    for lista, peso in zip(listas, pesos):
        for pos, cid in enumerate(lista, start=1):
            puntos[cid] = puntos.get(cid, 0.0) + peso / (constante + pos)
    orden = sorted(puntos, key=puntos.get, reverse=True)[:k]
    if not detalle:
        return orden
    posiciones = [{cid: pos for pos, cid in enumerate(lista, start=1)} for lista in listas]
    return [{"id": cid, "rrf": puntos[cid],
             "posiciones": [p.get(cid) for p in posiciones]} for cid in orden]


CANDIDATOS_RRF = 50   # cuántos de cada lista entran en la fusión híbrida
PESO_CODIGOS = 2.0    # peso de la lista "por código" en la fusión (vector y bm25 pesan 1)


def buscar_hibrido(es: Elasticsearch, indice: str, vector: list, pregunta: str,
                   k: int = 10) -> list:
    """Vector + BM25 fusionados con RRF. Si la pregunta lleva fecha, filtro_fecha."""
    filtro = filtro_fecha(pregunta)
    return fusion_rrf([buscar_vector(es, indice, vector, CANDIDATOS_RRF, filtro),
                       buscar_bm25(es, indice, pregunta, CANDIDATOS_RRF, filtro)], k)


def buscar_por_codigos(es: Elasticsearch, indice: str, pregunta: str, codigos: set,
                       k: int = 50, filtro: dict = None) -> list:
    """
    Chunks que llevan alguno de los códigos (coincidencia exacta), en su texto
    (codigos_alarma) o como código de su página (codigo_principal). Hace falta el
    segundo: en la wiki el código de la incidencia solo va en el título, así que las
    secciones de esa página (causas, resolución...) tienen codigos_alarma vacío.
    Entre ellos, primero los que más se parecen a la pregunta por palabras.
    """
    codigos = sorted(codigos)
    r = es.search(index=indice, size=k, source=False, query={"bool": {
        "filter": [{"bool": {"should": [{"terms": {"codigos_alarma": codigos}},
                                        {"terms": {"codigo_principal": codigos}}],
                             "minimum_should_match": 1}}] + ([filtro] if filtro else []),
        "should": [{"multi_match": {"query": pregunta, "fields": ["texto_completo"]}}],
    }})
    return [h["_id"] for h in r["hits"]["hits"]]


def buscar_hibrido_codigos(es: Elasticsearch, indice: str, vector: list, pregunta: str,
                           k: int = 10, detalle: bool = False) -> list:
    """
    Como buscar_hibrido, pero si la pregunta lleva códigos de alarma (HMS o propios,
    como CUBA-W02) añade a la fusión los chunks que tienen ese código exacto, con más
    peso. Sirve para la wiki, donde cientos de chunks casi iguales solo se diferencian
    en el código y el embedding no los distingue. Sin códigos, es igual que el híbrido.

    Con detalle=True devuelve, por cada chunk, la puntuación RRF y su posición en la
    búsqueda semántica (rank_vector), en BM25 (rank_bm25) y si entró por código exacto.
    """
    filtro = filtro_fecha(pregunta)
    listas = [buscar_vector(es, indice, vector, CANDIDATOS_RRF, filtro),
              buscar_bm25(es, indice, pregunta, CANDIDATOS_RRF, filtro)]
    pesos = [1.0, 1.0]
    codigos = codigos_alarma_en(pregunta)
    if codigos:
        listas.append(buscar_por_codigos(es, indice, pregunta, codigos, CANDIDATOS_RRF, filtro))
        pesos.append(PESO_CODIGOS)
    fusion = fusion_rrf(listas, k, pesos=pesos, detalle=detalle)
    if not detalle:
        return fusion
    return [{"id": d["id"], "rrf": d["rrf"],
             "rank_vector": d["posiciones"][0], "rank_bm25": d["posiciones"][1],
             "por_codigo": len(d["posiciones"]) > 2 and d["posiciones"][2] is not None}
            for d in fusion]


# ---------------------------------------------------------------------------
# Estadísticas (solo para el log de indexar.py)
# ---------------------------------------------------------------------------

def tamano_indice(es: Elasticsearch, indice: str) -> tuple:
    """
    (nº de documentos, MB en disco). El tamaño es orientativo: justo después de indexar
    Elasticsearch sigue fusionando segmentos y el clúster puede dar un valor que no es el
    final. Por eso no se usa en el benchmark.
    """
    es.indices.refresh(index=indice)
    st = es.indices.stats(index=indice, metric=["docs", "store"])["_all"]["primaries"]
    return st["docs"]["count"], st["store"]["size_in_bytes"] / 1024 ** 2
