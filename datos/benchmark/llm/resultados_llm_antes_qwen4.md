# Benchmark de LLMs para el chat

369 preguntas con respuesta y 15 sin respuesta. Mismas condiciones para
todos los modelos: embedding `embeddinggemma` con búsqueda `hibrido_codigos`, top-5
(el chunk correcto está en el top-5 en 275 de 369 preguntas), mismo prompt,
temperatura 0 y 400 tokens de salida como máximo. Servidos con vLLM (parámetros al final).

Juez: `Qwen/Qwen3-14B-AWQ` (no está entre los modelos evaluados). Generado con `src/chat/generar_tablas_llm.py`.

## Tabla B. LLMs: calidad

| Modelo | Tamaño | Precisión | Corrección media (0–2) | Corrección con retrieval OK | Respuestas fieles (%) | Abstención correcta | Falsas abstenciones | Formato e idioma (%) | Sin nota del juez |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| Ornith-1.5-35B-A3B-AWQ | 35B (3B activos, INT4) | BF16 | 1.67 | 1.88 | 93.6 | 15 de 15 | 11 | 98.8 | 0 |
| Ornith-1.5-9B | 9B | BF16 | 1.71 | 1.92 | 93.3 | 15 de 15 | 5 | 99.1 | 0 |
| Nemotron-3.5-4B-W4A16 | 4B (INT4) | W4A16 (MLP en INT4, resto BF16) | 1.72 | 1.95 | 90.8 | 15 de 15 | 0 | 87.8 | 0 |

- **Corrección media:** nota del juez (0-2) en las preguntas con respuesta; abstenerse en una de ellas cuenta 0.
- **Corrección con retrieval OK:** solo las preguntas cuyo chunk correcto llegó al LLM.
- **Respuestas fieles** y **Formato e idioma:** sin contar las abstenciones. Formato = en español y citando un fragmento [n].
- **Falsas abstenciones:** dice que no aparece cuando el chunk correcto sí estaba en los fragmentos.

## Tabla C. LLMs: coste

| Modelo | Tamaño | Memoria pesos (GiB) | Tiempo total (s) | Latencia media (s) | Latencia p95 (s) | Tokens de salida/s | Tokens de entrada (media) | Respuestas cortadas | Errores |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Nemotron-3.5-4B-W4A16 | 4B (INT4) | 10.61 | 246.0 | 0.64 | 1.99 | 111.6 | 1791 | 9 | 0 |
| Ornith-1.5-35B-A3B-AWQ | 35B (3B activos, INT4) | 22.8 | 284.9 | 0.74 | 1.82 | 116.5 | 1819 | 6 | 0 |
| Ornith-1.5-9B | 9B | 17.57 | 661.3 | 1.72 | 5.26 | 64.0 | 1819 | 16 | 0 |

- **Memoria pesos:** lo que ocupa el modelo en la GPU según vLLM (sin la caché KV).
- **Tiempo total** y **latencias:** solo la generación del LLM, una pregunta cada vez (sin el retrieval, la carga del modelo ni el juez).
- **Respuestas cortadas:** llegaron al límite de 400 tokens.
- **Errores:** vLLM no respondió (p. ej. el prompt no cabía en la ventana de contexto).

## Validación del juez

_Pendiente: puntúa a mano las 10 respuestas de `revision_manual.csv` (columnas humano_correccion 0-2 y humano_fiel true/false) y vuelve a generar las tablas._

## Parámetros de vLLM

Todos con la misma imagen y los mismos argumentos, uno cada vez en la GPU:

- **Imagen:** `docker.io/vllm/vllm-openai:v0.34.0`
- **Argumentos:** `--model <repo> --max-model-len ? --gpu-memory-utilization 0.85` (dtype automático: BF16)
- **Generación:** temperatura 0, como mucho 400 tokens de salida, top-5 fragmentos en el prompt
- **GPU:** NVIDIA A800 40GB (Ampere, compute capability 8.0)

| Modelo | Repo de Hugging Face | Precisión | Memoria pesos (GiB) |
|---|---|---|---:|
| Nemotron-3.5-4B-W4A16 | `turintech/Nemotron-3.5-Bolt-E4B-Artemis-W4A16` | W4A16 (MLP en INT4, resto BF16) | 10.61 |
| Ornith-1.5-9B | `ornith-ai/Ornith-1.5-9B` | BF16 | 17.57 |
| Ornith-1.5-35B-A3B-AWQ | `ulkaa/Ornith-1.5-35B-A3B-AWQ-INT4` | BF16 | 22.8 |
| Juez | `Qwen/Qwen3-14B-AWQ` | AWQ INT4 | – |
