"""
Genera las tablas del benchmark de LLMs (como la Tabla B de g5, más la Tabla C de coste)
a partir de lo que deja benchmark_llm.py en datos/benchmark/llm/.

Tabla B. Calidad (orden del README: primero fidelidad, después corrección):
  - Corrección media (0-2): nota del juez en las preguntas con respuesta. Si el modelo
    se abstiene en una pregunta que sí tiene respuesta, cuenta 0.
  - Corrección con retrieval OK: lo mismo, solo cuando el chunk correcto estaba en el
    top-5. Si aquí acierta y en general no, el fallo es del retrieval, no del LLM.
  - Respuestas fieles (%): respuestas (sin contar abstenciones) en las que el juez dice
    que todo lo que afirma está en los fragmentos.
  - Abstención correcta: preguntas sin respuesta en las que dice que no aparece.
  - Falsas abstenciones: dice que no aparece cuando el chunk correcto sí estaba en el top-5.
  - Formato e idioma (%): en español (juez) y citando un fragmento [n] (sin abstenciones).

Tabla C. Coste: memoria de los pesos, latencia y velocidad de generación.

Además crea revision_manual.csv con 10 respuestas al azar para puntuarlas a mano (el README
pide validar al menos 10 notas del juez). No se sobrescribe: si ya tiene notas, se usan
para calcular cuántas coinciden con el juez.

"""

import json
import os
import random
import re

import polars as pl

from benchmark_llm import (
    CONTEXTOS, DIR_SALIDA, EVALUACIONES, JUEZ, MAX_TOKENS, MODELOS_INFO, MODELOS_LLM, RESPUESTAS,
    VLLM_GPU_MEMORIA, leer_jsonl, precision_de,
)
from herramientas_chat import EMBEDDING_CHAT, RAIZ, TOP_K_CHAT, cita_fragmento, es_abstencion

REVISION = os.path.join(DIR_SALIDA, "revision_manual.csv")
SALIDA_MD = os.path.join(DIR_SALIDA, "resultados_llm.md")
N_REVISION = 10
SEMILLA = 42


def pct(parte: int, total: int):
    return round(100 * parte / total, 1) if total else None


def media(valores: list):
    valores = [v for v in valores if v is not None]
    return round(sum(valores) / len(valores), 2) if valores else None


def modelos(respuestas: list, info: dict) -> dict:
    """
    Todos los modelos con respuestas guardadas, estén o no activos en MODELOS_LLM.
    nombre -> (repo, tamaño, precisión), primero de MODELOS_LLM y si no de modelos.json.
    """
    datos = {}
    for nombre in dict.fromkeys(r["modelo"] for r in respuestas):
        if nombre in MODELOS_LLM:
            datos[nombre] = (MODELOS_LLM[nombre][0], MODELOS_LLM[nombre][1], precision_de(nombre))
        else:
            i = info.get(nombre, {})
            datos[nombre] = (i.get("repo", "?"), i.get("tamano", "?"), i.get("precision", "BF16"))
    return datos


def tablas(contextos: dict, respuestas: list, notas: dict, info: dict) -> tuple:
    calidad, coste = [], []
    for nombre, (repo, tamano, precision) in modelos(respuestas, info).items():
        rs = [r for r in respuestas if r["modelo"] == nombre]
        if not rs:
            continue
        con = [r for r in rs if contextos[r["id"]]["tiene_respuesta"]]
        sin = [r for r in rs if not contextos[r["id"]]["tiene_respuesta"]]
        no_abst = [r for r in rs if not es_abstencion(r["respuesta"])]

        def correccion(r):
            if es_abstencion(r["respuesta"]):
                return 0
            return notas.get((r["id"], nombre), {}).get("correccion")

        fieles = [notas.get((r["id"], nombre), {}).get("fiel") for r in no_abst]
        espanol = [notas.get((r["id"], nombre), {}).get("espanol") for r in no_abst]
        formato = [bool(e) and cita_fragmento(r["respuesta"]) for e, r in zip(espanol, no_abst)
                   if e is not None]
        retrieval_ok = [r for r in con if contextos[r["id"]]["recuperado_correcto"]]

        calidad.append({
            "Modelo": nombre,
            "Tamaño": tamano,
            "Precisión": precision,
            "Corrección media (0–2)": media([correccion(r) for r in con]),
            "Corrección con retrieval OK": media([correccion(r) for r in retrieval_ok]),
            "Respuestas fieles (%)": pct(sum(1 for f in fieles if f), sum(1 for f in fieles if f is not None)),
            "Abstención correcta": f"{sum(es_abstencion(r['respuesta']) for r in sin)} de {len(sin)}",
            "Falsas abstenciones": sum(es_abstencion(r["respuesta"]) for r in retrieval_ok),
            "Formato e idioma (%)": pct(sum(formato), len(formato)),
            "Sin nota del juez": sum(1 for r in rs if notas.get((r["id"], nombre), {}).get("correccion") is None),
        })

        ok = [r for r in rs if r.get("fin") != "error"]
        segundos = sorted(r["segundos"] for r in ok) or [0.0]
        tokens = sum(r["tokens_salida"] or 0 for r in ok)
        coste.append({
            "Modelo": nombre,
            "Tamaño": tamano,
            "Memoria pesos (GiB)": info.get(nombre, {}).get("memoria_pesos_gib"),
            "Tiempo total (s)": round(sum(segundos), 1),
            "Latencia media (s)": round(sum(segundos) / len(segundos), 2),
            "Latencia p95 (s)": round(segundos[int(0.95 * (len(segundos) - 1))], 2),
            "Tokens de salida/s": round(tokens / sum(segundos), 1) if sum(segundos) else None,
            "Tokens de entrada (media)": round(sum(r["tokens_entrada"] or 0 for r in ok) / max(len(ok), 1)),
            "Respuestas cortadas": sum(1 for r in rs if r.get("fin") == "length"),
            "Errores": len(rs) - len(ok),
        })

    calidad = pl.DataFrame(calidad).sort(["Respuestas fieles (%)", "Corrección media (0–2)"],
                                         descending=True, nulls_last=True)
    return calidad, pl.DataFrame(coste).sort("Latencia media (s)")


def preparar_revision(contextos: dict, respuestas: list, notas: dict) -> None:
    """10 respuestas al azar (no abstenciones) para puntuar a mano. Solo la primera vez."""
    if os.path.exists(REVISION):
        return
    candidatas = [r for r in respuestas if not es_abstencion(r["respuesta"])
                  and (r["id"], r["modelo"]) in notas]
    elegidas = random.Random(SEMILLA).sample(candidatas, min(N_REVISION, len(candidatas)))
    pl.DataFrame([{
        "id": r["id"], "modelo": r["modelo"], "pregunta": contextos[r["id"]]["pregunta"],
        "esperada": contextos[r["id"]]["esperada"] or "", "respuesta": r["respuesta"],
        "juez_correccion": notas[(r["id"], r["modelo"])]["correccion"],
        "juez_fiel": notas[(r["id"], r["modelo"])]["fiel"],
        "humano_correccion": None, "humano_fiel": None,
    } for r in elegidas]).write_csv(REVISION)


def concordancia() -> str:
    if not os.path.exists(REVISION):
        return "_Todavía no hay respuestas para revisar._"
    rev = pl.read_csv(REVISION, infer_schema_length=0)
    hechas = rev.filter(pl.col("humano_correccion").is_not_null() & (pl.col("humano_correccion") != ""))
    if hechas.height == 0:
        return (f"_Pendiente: puntúa a mano las {rev.height} respuestas de `revision_manual.csv` "
                "(columnas humano_correccion 0-2 y humano_fiel true/false) y vuelve a generar las tablas._")
    corr = sum(a == b for a, b in zip(hechas["humano_correccion"], hechas["juez_correccion"]))
    fiel = sum(str(a).lower()[:1] in ("t", "s") and str(b).lower()[:1] == "t"
               or str(a).lower()[:1] in ("f", "n") and str(b).lower()[:1] == "f"
               for a, b in zip(hechas["humano_fiel"], hechas["juez_fiel"]))
    return (f"De {hechas.height} respuestas revisadas a mano, el juez coincide en la corrección "
            f"en {corr} y en la fidelidad en {fiel}.")


def parametros_vllm(respuestas: list, info: dict) -> str:
    """Cómo se sirvió cada modelo: repo, precisión y los argumentos de vLLM (docker-compose.yml)."""
    compose = open(os.path.join(RAIZ, "docker-compose.yml"), encoding="utf-8").read()
    imagen = re.search(r"image:\s*(\S*vllm-openai\S*)", compose)
    longitud = re.search(r"--max-model-len\s+(\d+)", compose)
    filas = [{"Modelo": nombre, "Repo de Hugging Face": f"`{repo}`", "Precisión": precision,
              "Memoria pesos (GiB)": info.get(nombre, {}).get("memoria_pesos_gib")}
             for nombre, (repo, _, precision) in modelos(respuestas, info).items()]
    filas.append({"Modelo": "Juez", "Repo de Hugging Face": f"`{JUEZ}`", "Precisión": "AWQ INT4",
                  "Memoria pesos (GiB)": None})
    return f"""Todos con la misma imagen y los mismos argumentos, uno cada vez en la GPU:

- **Imagen:** `{imagen.group(1) if imagen else "?"}`
- **Argumentos:** `--model <repo> --max-model-len {longitud.group(1) if longitud else "?"} --gpu-memory-utilization {VLLM_GPU_MEMORIA}` (dtype automático: BF16)
- **Generación:** temperatura 0, como mucho {MAX_TOKENS} tokens de salida, top-{TOP_K_CHAT} fragmentos en el prompt
- **GPU:** NVIDIA A800 40GB (Ampere, compute capability 8.0)

{a_markdown(pl.DataFrame(filas))}"""


def a_markdown(df: pl.DataFrame) -> str:
    def celda(v):
        return "–" if v is None or v == "" else str(v)
    lineas = ["| " + " | ".join(df.columns) + " |",
              "|" + "|".join("---" if c in ("Modelo", "Tamaño", "Precisión", "Repo de Hugging Face") else "---:"
                             for c in df.columns) + "|"]
    lineas += ["| " + " | ".join(celda(v) for v in fila) + " |" for fila in df.iter_rows()]
    return "\n".join(lineas)


def main() -> None:
    contextos = {c["id"]: c for c in leer_jsonl(CONTEXTOS)}
    respuestas = leer_jsonl(RESPUESTAS)
    notas = {(e["id"], e["modelo"]): e for e in leer_jsonl(EVALUACIONES)}
    info = json.load(open(MODELOS_INFO, encoding="utf-8")) if os.path.exists(MODELOS_INFO) else {}
    if not respuestas:
        print("No hay respuestas: lanza antes src/chat/benchmark_llm.py")
        return

    calidad, coste = tablas(contextos, respuestas, notas, info)
    preparar_revision(contextos, respuestas, notas)

    n_con = sum(c["tiene_respuesta"] for c in contextos.values())
    n_ok = sum(bool(c["recuperado_correcto"]) for c in contextos.values())
    md = f"""# Benchmark de LLMs para el chat

{n_con} preguntas con respuesta y {len(contextos) - n_con} sin respuesta. Mismas condiciones para
todos los modelos: embedding `{EMBEDDING_CHAT}` con búsqueda `hibrido_codigos`, top-{TOP_K_CHAT}
(el chunk correcto está en el top-{TOP_K_CHAT} en {n_ok} de {n_con} preguntas), mismo prompt,
temperatura 0 y {MAX_TOKENS} tokens de salida como máximo. Servidos con vLLM (parámetros al final).

Juez: `{JUEZ}` (no está entre los modelos evaluados). Generado con `src/chat/generar_tablas_llm.py`.

## Tabla B. LLMs: calidad

{a_markdown(calidad)}

- **Corrección media:** nota del juez (0-2) en las preguntas con respuesta; abstenerse en una de ellas cuenta 0.
- **Corrección con retrieval OK:** solo las preguntas cuyo chunk correcto llegó al LLM.
- **Respuestas fieles** y **Formato e idioma:** sin contar las abstenciones. Formato = en español y citando un fragmento [n].
- **Falsas abstenciones:** dice que no aparece cuando el chunk correcto sí estaba en los fragmentos.

## Tabla C. LLMs: coste

{a_markdown(coste)}

- **Memoria pesos:** lo que ocupa el modelo en la GPU según vLLM (sin la caché KV).
- **Tiempo total** y **latencias:** solo la generación del LLM, una pregunta cada vez (sin el retrieval, la carga del modelo ni el juez).
- **Respuestas cortadas:** llegaron al límite de {MAX_TOKENS} tokens.
- **Errores:** vLLM no respondió (p. ej. el prompt no cabía en la ventana de contexto).

## Validación del juez

{concordancia()}

## Parámetros de vLLM

{parametros_vllm(respuestas, info)}
"""
    with open(SALIDA_MD, "w", encoding="utf-8") as f:
        f.write(md)
    with pl.Config(tbl_rows=-1, tbl_cols=-1, tbl_width_chars=220):
        print(calidad)
        print(coste)
    print(f"Guardado en {SALIDA_MD}")


if __name__ == "__main__":
    main()
