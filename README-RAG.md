# DataMind · Asistente RAG de la planta

Asistente que responde en español preguntas sobre la planta de impresión 3D: qué es cada máquina, qué
significa una alarma, qué hay que hacer cuando salta o qué pasó en un día concreto. Responde **solo con
la documentación de la planta**, cita los fragmentos que usa y, si la respuesta no está, lo dice.

## Cómo funciona

```
Scraping ──► Chunking ──► Indexación (Elasticsearch) ──► Chat (búsqueda + LLM)
```

1. **Scraping** (`src/scrapper/`): descarga el manual, los documentos, los partes diarios y la wiki de
   Bambu Lab (impresora H2D) a `datos/scrapper/`.
2. **Chunking** (`src/chunking/`): trocea cada fuente en fragmentos con su metadata (códigos de alarma,
   máquinas, sección...) en `datos/chunks/chunks_<fuente>.jsonl`.
3. **Indexación** (`src/indexacion/indexar.py`): calcula los embeddings con `embeddinggemma` y sube los
   chunks a Elasticsearch (índice `smartek-rag-embeddinggemma`, con vector + BM25).
4. **Chat** (`chat.py` + `chat.html`): búsqueda híbrida (vector + BM25 + código de alarma exacto), top 5
   fragmentos, y el LLM (servido con vLLM) redacta la respuesta citándolos.

Los partes de hoy cambian durante el día: un flujo de Prefect los vuelve a scrapear, trocear e indexar
cada noche (00:30).

Aparte, la ingesta de datos en vivo (MQTT → Kafka → PostgreSQL) y los paneles de Grafana van en el mismo
`docker-compose.yml`.

## Requisitos

- Docker con Docker Compose y una GPU NVIDIA (para vLLM y los embeddings).
- [uv](https://docs.astral.sh/uv/) para lanzar los scripts en local.
- Un clúster de Elasticsearch accesible (no va en el compose) con una API key.

## Cómo se levanta

**1. Configuración**

```bash
cp .env.example .env
```

Rellena al menos:

| Variable | Para qué |
|---|---|
| `PLANTA_BASE_URL` | Web de la planta (manual, documentos, partes) |
| `ES_URL`, `ES_API_KEY_INDEXACION` | Conexión a Elasticsearch (indexación y búsqueda del chat) |
| `ES_API_KEY_HISTORIAL` | Guardar las conversaciones del chat |
| `LLM_URL`, `LLM_MODELO` | LLM del chat (por defecto, el vLLM del compose) |
| `HF_TOKEN` | Solo para modelos "gated" de Hugging Face |
| `MQTT_*`, `POSTGRES_*`, `KAFKA_*` | Ingesta en vivo |

**2. Dependencias**

```bash
uv sync
```

**3. Datos: scraping, chunking e indexación** (la primera vez, o para actualizarlos)

```bash
uv run python src/scrapper/scrapper.py manual
uv run python src/scrapper/scrapper.py documentos
uv run python src/scrapper/scrapper.py partes
uv run python src/scrapper/llamada_wikiBambu.py

uv run python src/chunking/chunks_manual.py
uv run python src/chunking/chunks_documentos.py
uv run python src/chunking/chunks_partes.py
uv run python src/chunking/chunks_wiki.py

uv run python src/indexacion/indexar.py
```

La indexación es incremental: solo recalcula los chunks nuevos o que han cambiado.

**4. Servicios**

```bash
docker compose up -d
```

La primera vez, vLLM tarda unos minutos en descargar el modelo.

| Servicio | URL |
|---|---|
| Chat | http://localhost:8501 |
| vLLM (API compatible con OpenAI) | http://localhost:8000/v1 |
| Prefect | http://localhost:4200 |
| Grafana | http://localhost:3000 |
| Kafka UI | http://localhost:8080 |

Para levantar solo el RAG: `docker compose up -d vllm chat`.

## Benchmark de embeddings

Para comparar modelos de embedding y modos de búsqueda:

```bash
uv run python src/indexacion/generar_preguntas.py       # preguntas con el LLM (necesita vLLM)
uv run python src/indexacion/benchmark.py               # reindexa y mide cada modelo
uv run python src/indexacion/generar_tablas_benchmark.py
```

Los resultados quedan en `datos/benchmark/` (`resultados_embedding.md`).
