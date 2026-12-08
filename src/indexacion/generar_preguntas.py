"""
Genera las preguntas del benchmark de embeddings con un LLM (como el notebook
del grupo g5): una pregunta por chunk, guardando el chunk_id del que sale.

  - Elige los chunks por fuente (manual, documentos, wiki, partes) y, dentro de
    cada fuente, repartidos por tipo de sección. Si se escogieran al azar, el
    84% de la wiki serían filas del índice de códigos HMS.
  - Se salta chunks muy cortos (<= 80 caracteres), como hace g5.
  - Descarta las preguntas con códigos (de alarma, documento, máquina) que no estén
    en el chunk: el LLM a veces se los inventa. Reintenta una vez antes de descartar.
  - El LLM se sirve con vLLM, que da una API compatible con OpenAI
    (/v1/chat/completions). Es el contenedor nf-vllm del docker-compose:
        docker compose up -d vllm
    y se configura en el .env:
        LLM_URL=http://localhost:8000/v1
        LLM_MODELO=Qwen/Qwen3-14B-AWQ   (el mismo nombre que en vllm serve)
        LLM_API_KEY=                              (solo si se arrancó con --api-key)
    No hace falta pararlo antes de benchmark.py: la VRAM que mide el benchmark es
    solo la de su propio proceso.
  - Se puede cortar y relanzar: añade al fichero y se salta los chunks que ya
    tienen pregunta.
  - Semilla fija: con los mismos chunks salen siempre los mismos elegidos.

Salida: datos/benchmark/preguntas_generadas.jsonl
  {"id", "fuente", "chunk_id", "tipo", "pregunta", "texto", "modelo_llm"}

Uso (sin parámetros: PREGUNTAS_POR_FUENTE preguntas de cada una de las FUENTES):
  uv run python src/indexacion/generar_preguntas.py
"""

import json
import logging
import os
import random
import re
from collections import defaultdict

import requests

from herramientas_indexacion import FUENTES, RAIZ, codigos_en, leer_chunks

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("generar_preguntas")

LLM_URL = os.getenv("LLM_URL", "http://localhost:8000/v1").rstrip("/")
LLM_MODELO = os.getenv("LLM_MODELO", "Qwen/Qwen3-14B-AWQ")
LLM_API_KEY = os.getenv("LLM_API_KEY", "")

DIR_BENCHMARK = os.path.join(RAIZ, "datos", "benchmark")
SALIDA = os.path.join(DIR_BENCHMARK, "preguntas_generadas.jsonl")

PREGUNTAS_POR_FUENTE = 75   # cuántas preguntas por fuente
MIN_CARACTERES = 80         # los chunks más cortos no se usan
SEMILLA = 42                # qué chunks se eligen; cambiarla da otras preguntas

SISTEMA = (
    "Eres un operario de una fábrica de impresión 3D que consulta la documentación "
    "de la planta. Escribes preguntas cortas y naturales en español."
)
PROMPT = (
    "Fragmento de la documentación:\n\"\"\"\n{texto}\n\"\"\"\n\n"
    "Escribe UNA sola pregunta que un operario haría y que se responda con este fragmento.\n"
    "- No menciones \"el texto\", \"el fragmento\" ni \"el documento\".\n"
    "- Usa tus propias palabras; no copies frases enteras.\n"
    "- La pregunta NO puede contener la respuesta: no incluyas la causa, la solución, "
    "los valores ni los límites que da el fragmento.\n"
    "- Si usas un código (de alarma, de máquina, de documento), cópialo exactamente como "
    "aparece en el fragmento. No inventes códigos que no estén en él.\n"
    "Responde solo con la pregunta, en una línea, empezando por ¿ y terminando en ?"
)


def tipo_chunk(c: dict) -> str:
    return c.get("tipo_seccion") or c.get("tipo_doc") or c.get("tipo_contenido") or "otro"


def elegir_chunks(chunks: list, n: int, rng: random.Random) -> list:
    """n chunks repartidos por tipo: se va cogiendo uno de cada tipo por turnos."""
    grupos = defaultdict(list)
    for c in chunks:
        if len(c["texto"].strip()) > MIN_CARACTERES:
            grupos[tipo_chunk(c)].append(c)
    for g in grupos.values():
        rng.shuffle(g)
    elegidos, tipos = [], sorted(grupos)
    while len(elegidos) < n and any(grupos.values()):
        for t in tipos:
            if grupos[t] and len(elegidos) < n:
                elegidos.append(grupos[t].pop())
    return elegidos


def preguntar_llm(texto: str, temperatura: float = 0.2) -> str:
    cabeceras = {"Authorization": f"Bearer {LLM_API_KEY}"} if LLM_API_KEY else {}
    r = requests.post(
        f"{LLM_URL}/chat/completions", headers=cabeceras, timeout=120,
        json={
            "model": LLM_MODELO,
            "temperature": temperatura,
            "max_tokens": 100,
            # Qwen3 "piensa" antes de responder: lo apagamos, solo queremos la pregunta.
            # Los modelos que no lo usan ignoran este campo.
            "chat_template_kwargs": {"enable_thinking": False},
            "messages": [{"role": "system", "content": SISTEMA},
                         {"role": "user", "content": PROMPT.format(texto=texto)}],
        },
    )
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]


def limpiar_pregunta(respuesta: str) -> str:
    """Primera línea que parezca una pregunta; '' si no vale."""
    respuesta = re.sub(r"<think>.*?</think>", "", respuesta, flags=re.S)   # modelos que razonan
    for linea in respuesta.splitlines():
        p = linea.strip().strip('"*').strip()
        p = re.sub(r"^(?:pregunta\s*:\s*)", "", p, flags=re.I)
        if p.endswith("?") and 15 <= len(p) <= 300 and not re.search(
                r"\b(?:el|este|del) (?:texto|fragmento)\b", p, re.I):
            return p if p.startswith("¿") else "¿" + p
    return ""


def codigos_inventados(pregunta: str, texto_completo: str) -> set:
    """Códigos de la pregunta que no están en el chunk (p. ej. un 'GA-03' que se inventa el LLM)."""
    return codigos_en(pregunta) - codigos_en(texto_completo)


def generar_pregunta(chunk: dict) -> str:
    """
    Pide la pregunta al LLM y la valida. Si no vale (formato o códigos inventados),
    lo reintenta una vez con más temperatura. Devuelve '' si tampoco vale.
    """
    for temperatura in (0.2, 0.7):
        pregunta = limpiar_pregunta(preguntar_llm(chunk["texto_completo"], temperatura))
        if not pregunta:
            log.warning("  %s: respuesta sin pregunta válida", chunk["chunk_id"])
            continue
        inventados = codigos_inventados(pregunta, chunk["texto_completo"])
        if inventados:
            log.warning("  %s: códigos que no están en el chunk %s -> %s",
                        chunk["chunk_id"], sorted(inventados), pregunta)
            continue
        return pregunta
    return ""


def main() -> None:
    os.makedirs(DIR_BENCHMARK, exist_ok=True)
    hechas = set()
    if os.path.exists(SALIDA):
        with open(SALIDA, encoding="utf-8") as f:
            hechas = {json.loads(l)["chunk_id"] for l in f if l.strip()}
    log.info("LLM: %s en %s | ya hay %d preguntas", LLM_MODELO, LLM_URL, len(hechas))

    rng = random.Random(SEMILLA)
    with open(SALIDA, "a", encoding="utf-8") as f:
        for fuente in FUENTES:
            chunks = leer_chunks(fuente)
            if not chunks:
                log.warning("%s: no hay %s, se salta", fuente, FUENTES[fuente])
                continue
            elegidos = elegir_chunks(chunks, PREGUNTAS_POR_FUENTE, rng)
            nuevas = 0
            for c in elegidos:
                if c["chunk_id"] in hechas:
                    continue
                pregunta = generar_pregunta(c)
                if not pregunta:
                    log.warning("  %s: descartado tras dos intentos", c["chunk_id"])
                    continue
                f.write(json.dumps({
                    "id": f"{fuente}-{len(hechas) + 1:04d}",
                    "fuente": fuente,
                    "chunk_id": c["chunk_id"],
                    "tipo": tipo_chunk(c),
                    "pregunta": pregunta,
                    "texto": c["texto"],
                    "modelo_llm": LLM_MODELO,
                }, ensure_ascii=False) + "\n")
                f.flush()
                hechas.add(c["chunk_id"])
                nuevas += 1
            log.info("%s: %d preguntas nuevas", fuente, nuevas)
    log.info("Total: %d preguntas en %s", len(hechas), SALIDA)


if __name__ == "__main__":
    main()
