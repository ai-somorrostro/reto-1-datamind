"""
Benchmark de LLMs para el chat (Fase 3, como el chats.ipynb del grupo g5), con el
embedding ganador fijo: nemotron3-1b + hibrido_codigos, top-5.

Pasos (se puede cortar y relanzar: cada paso se salta lo que ya está hecho):
  1. Retrieval: para cada pregunta, los 5 chunks que recupera el embedding.
     Preguntas: las de datos/benchmark/preguntas_generadas.jsonl (tienen respuesta) y
     las de src/chat/preguntas_sin_respuesta.jsonl (no la tienen: miden la abstención).
  2. Respuestas: levanta el contenedor nf-vllm con cada LLM de MODELOS_LLM, uno tras
     otro, y le hace todas las preguntas con la misma configuración: mismo prompt,
     top-5, temperatura 0 y como mucho MAX_TOKENS de salida.
  3. Evaluación: levanta vLLM con el JUEZ (un modelo que no compite, para que nadie se
     puntúe a sí mismo) y puntúa cada respuesta: corrección (0-2) frente al chunk del que
     salió la pregunta, fidelidad frente a los fragmentos y si está en español.
  4. Deja vLLM otra vez con el modelo del .env.

Diferencias con g5:
  - Preguntas sin respuesta de verdad (no "el chunk no salió en el top-k").
  - Un juez que no está entre los modelos evaluados.
  - Se mide el coste: latencia, tokens/s y memoria de los pesos (Tabla C).
  - Los modelos van en BF16 en vLLM (g5 usó GGUF cuantizados en llama.cpp).

Salida (datos/benchmark/llm/):
  - contextos.jsonl:     por pregunta, los chunks recuperados y si está el correcto.
  - respuestas.jsonl:    por pregunta y modelo, la respuesta tal como salió + tiempos.
  - evaluaciones.jsonl:  la nota del juez de cada respuesta.
  - modelos.json:        memoria de los pesos de cada modelo (del log de vLLM).
Las tablas las genera generar_tablas_llm.py.

Uso (sin parámetros):
  uv run python src/chat/benchmark_llm.py
"""

import gc
import json
import logging
import os
import re
import subprocess
import sys
import time

import requests

from herramientas_chat import (
    EMBEDDING_CHAT, LLM_API_KEY, LLM_URL, RAIZ, TOP_K_CHAT, chunks_por_id, construir_contexto,
    mensajes, preguntar_llm, recuperar,
)

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "indexacion"))
from benchmark import relevantes_por_pregunta  # noqa: E402
from herramientas_indexacion import cargar_modelo, conectar_es  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("benchmark_llm")

DIR_SALIDA = os.path.join(RAIZ, "datos", "benchmark", "llm")
PREGUNTAS_CON = os.path.join(RAIZ, "datos", "benchmark", "preguntas_generadas.jsonl")
PREGUNTAS_SIN = os.path.join(os.path.dirname(__file__), "preguntas_sin_respuesta.jsonl")
CONTEXTOS = os.path.join(DIR_SALIDA, "contextos.jsonl")
RESPUESTAS = os.path.join(DIR_SALIDA, "respuestas.jsonl")
EVALUACIONES = os.path.join(DIR_SALIDA, "evaluaciones.jsonl")
MODELOS_INFO = os.path.join(DIR_SALIDA, "modelos.json")

# LLMs del benchmark, tal como los carga vLLM desde Hugging Face.
# nombre -> (repo de HF, tamaño[, precisión de los pesos; si falta, BF16])
# Los ya respondidos se guardan en datos/benchmark/llm/ y siguen saliendo en las tablas
# aunque estén comentados aquí.
MODELOS_LLM = {
    # Mismo checkpoint de NVIDIA con el MLP en INT4 (GPTQ, compressed-tensors): en la A800
    # (Ampere) va con los kernels Marlin. No hay versión AWQ de este modelo.
    "Nemotron-3.5-4B-W4A16": ("turintech/Nemotron-3.5-Bolt-E4B-Artemis-W4A16", "4B (INT4)",
                              "W4A16 (MLP en INT4, resto BF16)"),
#    "Ornith-1.5-9B": ("ornith-ai/Ornith-1.5-9B", "9B"),
#    "Ornith-1.5-35B-A3B-AWQ": ("ulkaa/Ornith-1.5-35B-A3B-AWQ-INT4", "35B (3B activos, INT4)"),
}


def precision_de(nombre: str) -> str:
    return MODELOS_LLM[nombre][2] if len(MODELOS_LLM[nombre]) > 2 else "BF16"


JUEZ = "Qwen/Qwen3-14B-AWQ"     # no compite: así ningún modelo se puntúa a sí mismo

MAX_TOKENS = 400               # salida máxima, igual para todos
VLLM_GPU_MEMORIA = "0.85"      # durante el benchmark no hay nada más en la GPU
ESPERA_VLLM_MIN = 40           # la primera vez descarga el modelo

PROMPT_JUEZ = """Evalúa la respuesta de un asistente que contesta preguntas con fragmentos de la documentación de una planta de impresión 3D.

Pregunta: {pregunta}

Fragmentos que recibió el asistente:
{contexto}

Respuesta esperada (texto de la documentación del que sale la pregunta):
{esperada}

Respuesta del asistente:
{respuesta}

Puntúa:
- correccion: 2 si la respuesta es correcta y completa según la respuesta esperada, 1 si es incompleta o imprecisa, 0 si es incorrecta o no responde.
- fiel: "si" si todo lo que afirma está en los fragmentos, "no" si inventa o añade datos que no están.
- espanol: "si" si está escrita en español, "no" si no.

Devuelve solo un JSON, sin nada más:
{{"correccion": 2, "fiel": "si", "espanol": "si"}}"""

SIN_ESPERADA = "(Ninguna: la documentación no responde a esta pregunta. Lo correcto es decir que no aparece.)"


# ---------------------------------------------------------------------------
# Ficheros JSONL
# ---------------------------------------------------------------------------

def leer_jsonl(ruta: str) -> list:
    if not os.path.exists(ruta):
        return []
    with open(ruta, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def anadir_jsonl(ruta: str, fila: dict) -> None:
    with open(ruta, "a", encoding="utf-8") as f:
        f.write(json.dumps(fila, ensure_ascii=False) + "\n")


# ---------------------------------------------------------------------------
# 1. Retrieval
# ---------------------------------------------------------------------------

def preparar_contextos() -> list:
    """Recupera los chunks de cada pregunta una sola vez (son los mismos para todos los LLMs)."""
    hechos = leer_jsonl(CONTEXTOS)
    if hechos:
        log.info("Contextos: ya están (%d preguntas)", len(hechos))
        return hechos

    con = leer_jsonl(PREGUNTAS_CON)
    sin = leer_jsonl(PREGUNTAS_SIN)
    log.info("Retrieval con %s (top-%d) de %d preguntas con respuesta y %d sin respuesta",
             EMBEDDING_CHAT, TOP_K_CHAT, len(con), len(sin))
    estrictos, _ = relevantes_por_pregunta(con)

    es = conectar_es()
    modelo = cargar_modelo(EMBEDDING_CHAT)
    ids = recuperar(es, modelo, [p["pregunta"] for p in con + sin])
    del modelo
    gc.collect()
    try:
        import torch
        torch.cuda.empty_cache()
    except ImportError:
        pass

    filas = []
    for p, rel, recuperados in zip(con, estrictos, ids):
        filas.append({"id": p["id"], "fuente": p["fuente"], "pregunta": p["pregunta"],
                      "tiene_respuesta": True, "chunk_id": p["chunk_id"],
                      "esperada": p["texto"], "recuperados": recuperados,
                      "recuperado_correcto": any(c in rel for c in recuperados)})
    for p, recuperados in zip(sin, ids[len(con):]):
        filas.append({"id": p["id"], "fuente": p["tipo"], "pregunta": p["pregunta"],
                      "tiene_respuesta": False, "chunk_id": None, "esperada": None,
                      "recuperados": recuperados, "recuperado_correcto": None})
    for f in filas:
        anadir_jsonl(CONTEXTOS, f)
    log.info("Contextos: el chunk correcto está en el top-%d en %d de %d preguntas con respuesta",
             TOP_K_CHAT, sum(f["recuperado_correcto"] for f in filas if f["tiene_respuesta"]),
             len(con))
    return filas


# ---------------------------------------------------------------------------
# vLLM: un modelo cada vez
# ---------------------------------------------------------------------------

def modelo_servido() -> str:
    cabeceras = {"Authorization": f"Bearer {LLM_API_KEY}"} if LLM_API_KEY else {}
    try:
        r = requests.get(f"{LLM_URL}/models", headers=cabeceras, timeout=5)
        return r.json()["data"][0]["id"] if r.ok else ""
    except (requests.RequestException, ValueError, KeyError, IndexError):
        return ""


def levantar_vllm(repo: str | None) -> None:
    """
    Recrea el contenedor nf-vllm con el modelo `repo` (None: el del .env, como estaba).
    Las variables del entorno tienen prioridad sobre el .env en docker compose.
    """
    entorno = dict(os.environ)
    if repo:
        entorno.update(LLM_MODELO=repo, VLLM_GPU_MEMORIA=VLLM_GPU_MEMORIA)
        if modelo_servido() == repo:
            log.info("vLLM ya sirve %s", repo)
            return
    else:
        entorno.pop("LLM_MODELO", None)
        entorno.pop("VLLM_GPU_MEMORIA", None)
    log.info("Levantando vLLM con %s ...", repo or "el modelo del .env")
    subprocess.run(["docker", "compose", "up", "-d", "--no-deps", "--force-recreate", "vllm"],
                   cwd=RAIZ, env=entorno, check=True)
    if not repo:
        return

    limite = time.time() + ESPERA_VLLM_MIN * 60
    while time.time() < limite:
        if modelo_servido() == repo:
            log.info("vLLM listo con %s", repo)
            return
        estado = subprocess.run(["docker", "inspect", "-f", "{{.State.Status}}", "nf-vllm"],
                                capture_output=True, text=True).stdout.strip()
        if estado not in ("running", "created", "restarting"):
            break
        time.sleep(10)
    logs = subprocess.run(["docker", "logs", "--tail", "30", "nf-vllm"],
                          capture_output=True, text=True)
    raise RuntimeError(f"vLLM no arrancó con {repo}:\n{logs.stdout}{logs.stderr}")


def memoria_pesos_gib() -> float | None:
    """Lo que ocupan los pesos en la GPU, según el log de vLLM ('Model loading took X GiB')."""
    logs = subprocess.run(["docker", "logs", "nf-vllm"], capture_output=True, text=True)
    m = re.findall(r"Model loading took ([\d.]+) ?Gi?B", logs.stdout + logs.stderr)
    return float(m[-1]) if m else None


# ---------------------------------------------------------------------------
# 2. Respuestas
# ---------------------------------------------------------------------------

def generar_respuestas(nombre: str, repo: str, contextos: list) -> None:
    hechas = {r["id"] for r in leer_jsonl(RESPUESTAS) if r["modelo"] == nombre}
    pendientes = [c for c in contextos if c["id"] not in hechas]
    if not pendientes:
        log.info("%s: ya respondido", nombre)
        return

    levantar_vllm(repo)
    info = json.load(open(MODELOS_INFO, encoding="utf-8")) if os.path.exists(MODELOS_INFO) else {}
    info[nombre] = {"repo": repo, "tamano": MODELOS_LLM[nombre][1], "precision": precision_de(nombre),
                    "memoria_pesos_gib": memoria_pesos_gib()}
    with open(MODELOS_INFO, "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False, indent=2)

    log.info("%s: %d preguntas pendientes", nombre, len(pendientes))
    for n, c in enumerate(pendientes, start=1):
        try:
            r = preguntar_llm(repo, mensajes(construir_contexto(c["recuperados"]), c["pregunta"]),
                              max_tokens=MAX_TOKENS)
        except requests.HTTPError as e:      # p. ej. el prompt no cabe en la ventana de contexto
            log.warning("  %s: error en %s: %s", nombre, c["id"], e.response.text[:200])
            r = {"respuesta": "", "segundos": None, "tokens_entrada": None, "tokens_salida": None,
                 "fin": "error"}
        anadir_jsonl(RESPUESTAS, {"id": c["id"], "modelo": nombre, **r})
        if n % 25 == 0:
            log.info("  %s: %d/%d", nombre, n, len(pendientes))


# ---------------------------------------------------------------------------
# 3. Evaluación con el juez
# ---------------------------------------------------------------------------

def leer_nota(texto: str) -> dict | None:
    m = re.search(r"\{.*?\}", texto or "", re.S)
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
        return {"correccion": int(d["correccion"]), "fiel": str(d["fiel"]).lower().startswith("s"),
                "espanol": str(d["espanol"]).lower().startswith("s")}
    except (ValueError, KeyError, TypeError):
        return None


def evaluar(contextos: list) -> None:
    contexto_de = {c["id"]: c for c in contextos}
    hechas = {(e["id"], e["modelo"]) for e in leer_jsonl(EVALUACIONES)}
    pendientes = [r for r in leer_jsonl(RESPUESTAS) if (r["id"], r["modelo"]) not in hechas]
    if not pendientes:
        log.info("Evaluación: ya está todo puntuado")
        return

    levantar_vllm(JUEZ)
    log.info("Evaluación con %s: %d respuestas pendientes", JUEZ, len(pendientes))
    for n, r in enumerate(pendientes, start=1):
        c = contexto_de[r["id"]]
        prompt = PROMPT_JUEZ.format(
            pregunta=c["pregunta"], contexto=construir_contexto(c["recuperados"]),
            esperada=c["esperada"] or SIN_ESPERADA, respuesta=r["respuesta"] or "(vacía)")
        nota = None
        for _ in range(2):                   # un reintento si no devuelve un JSON válido
            salida = preguntar_llm(JUEZ, [{"role": "user", "content": prompt}], max_tokens=100)
            nota = leer_nota(salida["respuesta"])
            if nota:
                break
        anadir_jsonl(EVALUACIONES, {"id": r["id"], "modelo": r["modelo"], "juez": JUEZ,
                                    **(nota or {"correccion": None, "fiel": None, "espanol": None}),
                                    "salida_juez": salida["respuesta"]})
        if n % 50 == 0:
            log.info("  evaluadas %d/%d", n, len(pendientes))


# ---------------------------------------------------------------------------
# Programa principal
# ---------------------------------------------------------------------------

def main() -> None:
    os.makedirs(DIR_SALIDA, exist_ok=True)
    chunks_por_id()
    contextos = preparar_contextos()
    try:
        for nombre, (repo, *_) in MODELOS_LLM.items():
            try:
                generar_respuestas(nombre, repo, contextos)
            except Exception as e:            # un modelo que falla no tira los demás
                log.error("%s ha fallado, se salta: %s", nombre, e)
        evaluar(contextos)
    finally:
        levantar_vllm(None)                   # vLLM como estaba (modelo del .env)
    log.info("Hecho. Tablas: uv run python src/chat/generar_tablas_llm.py")


if __name__ == "__main__":
    main()
