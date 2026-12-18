"""
Piezas del RAG que comparten el chat y el benchmark de LLMs (benchmark_llm.py):

  - Retrieval: el ganador del benchmark de embeddings (src/indexacion/benchmark.py):
    embeddinggemma con búsqueda hibrido_codigos (Recall@5 = 0.80), top-5. Empata con
    nemotron3-1b en el total, gana en la wiki y usa la mitad de VRAM (necesita HF_TOKEN).
  - Contexto: los chunks numerados [1]..[5], con su documento y sección, para que el
    LLM pueda citarlos.
  - Prompt: responde solo con los fragmentos, dice ABSTENCION si no está y cita [n].
  - LLM: servidor vLLM con API compatible con OpenAI (LLM_URL del .env).
"""

import os
import re
import sys
import time

import requests

# Las herramientas de indexación están en src/indexacion
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "indexacion"))

from herramientas_indexacion import (  # noqa: E402
    FUENTES, RAIZ, buscar_hibrido_codigos, leer_chunks, nombre_indice, texto_consulta,
)

LLM_URL = os.getenv("LLM_URL", "http://localhost:8000/v1").rstrip("/")
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
# LLM del chat, elegido en el benchmark (datos/benchmark/llm/resultados_llm.md): misma
LLM_CHAT = os.getenv("LLM_MODELO", "turintech/Nemotron-3.5-Bolt-E4B-Artemis-W4A16")

EMBEDDING_CHAT = "embeddinggemma"  # alias de MODELOS en herramientas_indexacion.py
TOP_K_CHAT = 5                     # fragmentos que se pasan al LLM

ABSTENCION = "No aparece en la documentación."

SISTEMA = (
    "Eres el asistente de una planta de impresión 3D. Ayudas a los operarios con la "
    "documentación de la planta. Respondes siempre en español."
)
PROMPT = (
    "Fragmentos de la documentación:\n\n{contexto}\n\n"
    "Pregunta: {pregunta}\n\n"
    "Instrucciones:\n"
    "- Responde usando SOLO la información de los fragmentos. No añadas nada que no esté en ellos.\n"
    "- Cita el fragmento de donde sale cada dato con su número entre corchetes, por ejemplo [2].\n"
    f"- Si la respuesta no está en los fragmentos, responde exactamente: \"{ABSTENCION}\"\n"
    "- Responde de forma breve y directa."
)


# ---------------------------------------------------------------------------
# Retrieval
# ---------------------------------------------------------------------------

_CHUNKS = None


def chunks_por_id() -> dict:
    """chunk_id -> chunk (de los JSONL de datos/chunks), se carga una vez."""
    global _CHUNKS
    if _CHUNKS is None:
        _CHUNKS = {c["chunk_id"]: c for f in FUENTES for c in leer_chunks(f)}
    return _CHUNKS


def recuperar(es, modelo, preguntas: list, k: int = TOP_K_CHAT, detalle: bool = False) -> list:
    """
    Para cada pregunta, la lista de chunk_id recuperados (hibrido_codigos). Con
    detalle=True, cada elemento es un dict con el id, la puntuación RRF y las posiciones
    en cada búsqueda (ver buscar_hibrido_codigos).
    """
    indice = nombre_indice(EMBEDDING_CHAT)
    vectores = modelo.encode([texto_consulta(EMBEDDING_CHAT, p) for p in preguntas],
                             normalize_embeddings=True, convert_to_numpy=True).tolist()
    return [buscar_hibrido_codigos(es, indice, v, p, k, detalle=detalle)
            for p, v in zip(preguntas, vectores)]


def fuente_chunk(c: dict) -> str:
    """'Documento > sección' para que el LLM (y el operario) sepan de dónde sale."""
    titulo = c.get("titulo_doc") or c.get("h1") or c.get("doc_id", "")
    ruta = c.get("ruta") or c.get("seccion") or ""
    return ruta if ruta.startswith(titulo) else f"{titulo} > {ruta}".strip(" >")


def construir_contexto(ids: list) -> str:
    """Los chunks numerados [1]..[k] con su fuente."""
    chunks = chunks_por_id()
    bloques = []
    for n, cid in enumerate(ids, start=1):
        c = chunks.get(cid)
        if c is None:
            continue
        texto = (c.get("texto_completo") or c["texto"]).strip()
        bloques.append(f"[{n}] ({fuente_chunk(c)})\n{texto}")
    return "\n\n".join(bloques)


def mensajes(contexto: str, pregunta: str) -> list:
    return [{"role": "system", "content": SISTEMA},
            {"role": "user", "content": PROMPT.format(contexto=contexto, pregunta=pregunta)}]


# ---------------------------------------------------------------------------
# LLM
# ---------------------------------------------------------------------------

def limpiar_razonamiento(texto: str) -> str:
    """Quita los bloques de 'pensamiento' que algunos modelos meten en la respuesta."""
    texto = re.sub(r"<(ifm\|think|think)>.*?</\1>", "", texto or "", flags=re.S)
    texto = re.sub(r"^.*?</(ifm\|think|think)>", "", texto, flags=re.S)   # sin etiqueta de apertura
    return texto.strip()


def preguntar_llm(modelo: str, mensajes_chat: list, max_tokens: int = 400,
                  temperatura: float = 0.0) -> dict:
    """
    Llama al servidor vLLM. Devuelve la respuesta, el tiempo y los tokens.
    El razonamiento ("thinking") se apaga: solo queremos la respuesta.
    """
    cabeceras = {"Authorization": f"Bearer {LLM_API_KEY}"} if LLM_API_KEY else {}
    t0 = time.perf_counter()
    r = requests.post(
        f"{LLM_URL}/chat/completions", headers=cabeceras, timeout=300,
        json={
            "model": modelo,
            "messages": mensajes_chat,
            "temperature": temperatura,
            "max_tokens": max_tokens,
            "chat_template_kwargs": {"enable_thinking": False},
        },
    )
    segundos = time.perf_counter() - t0
    r.raise_for_status()
    d = r.json()
    uso = d.get("usage") or {}
    return {
        "respuesta": limpiar_razonamiento(d["choices"][0]["message"].get("content")),
        "segundos": round(segundos, 3),
        "tokens_entrada": uso.get("prompt_tokens"),
        "tokens_salida": uso.get("completion_tokens"),
        "fin": d["choices"][0].get("finish_reason"),
    }


def es_abstencion(respuesta: str) -> bool:
    """Si el LLM dice que no está en la documentación (con o sin la frase exacta)."""
    return bool(re.search(r"no aparece en (la|el) document|no (se encuentra|está|figura) en (los|la|el) "
                          r"(fragmento|document)", respuesta or "", re.I))


def cita_fragmento(respuesta: str) -> bool:
    return bool(re.search(r"\[\d\]", respuesta or ""))
