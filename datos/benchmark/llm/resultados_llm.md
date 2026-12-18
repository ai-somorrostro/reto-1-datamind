# Benchmark de LLMs para el chat

369 preguntas con respuesta y 15 sin respuesta. Mismas condiciones para
todos los modelos: embedding `embeddinggemma` con búsqueda `hibrido_codigos`, top-5
(el chunk correcto está en el top-5 en 275 de 369 preguntas), mismo prompt,
temperatura 0 y 400 tokens de salida como máximo. Servidos con vLLM o llama.cpp (parámetros al final).

Juez: `Qwen/Qwen3-14B-AWQ` (no está entre los modelos evaluados). Generado con `src/chat/generar_tablas_llm.py`.

## Tabla B. LLMs: calidad

| Modelo | Tamaño | Precisión | Corrección media (0–2) | Corrección con retrieval OK | Respuestas fieles (%) | Abstención correcta | Falsas abstenciones | Formato e idioma (%) | Sin nota del juez |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| Qwen4-35B-A3B-GGUF-Q4 | 35B (3B activos, Q4_K_M) | GGUF UD-Q4_K_M | 1.8 | 1.96 | 95.5 | 15 de 15 | 1 | 99.7 | 0 |
| Qwen4-35B-A3B-AWQ | 35B (3B activos, INT4) | AWQ INT4 | 1.81 | 1.96 | 94.7 | 15 de 15 | 0 | 98.6 | 0 |
| Ornith-1.5-35B-A3B-AWQ | 35B (3B activos, INT4) | BF16 | 1.7 | 1.92 | 93.5 | 15 de 15 | 5 | 98.8 | 0 |
| Ornith-1.5-9B | 9B | BF16 | 1.72 | 1.93 | 93.3 | 15 de 15 | 3 | 99.1 | 0 |
| Nemotron-3.5-4B-W4A16 | 4B (INT4) | W4A16 (MLP en INT4, resto BF16) | 1.72 | 1.95 | 90.8 | 15 de 15 | 0 | 87.8 | 0 |

- **Corrección media:** nota del juez (0-2) en las preguntas con respuesta; abstenerse en una de ellas cuenta 0.
- **Corrección con retrieval OK:** solo las preguntas cuyo chunk correcto llegó al LLM.
- **Respuestas fieles** y **Formato e idioma:** sin contar las abstenciones. Formato = en español y citando un fragmento [n].
- **Falsas abstenciones:** empieza diciendo que no aparece cuando el chunk correcto sí estaba en los fragmentos.

## Tabla C. LLMs: coste

| Modelo | Motor | Tamaño | Memoria pesos (GiB) | Tiempo total (s) | Latencia media (s) | Latencia p95 (s) | Tokens de salida/s | Tokens de entrada (media) | Respuestas cortadas | Errores |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Nemotron-3.5-4B-W4A16 | vLLM | 4B (INT4) | 10.61 | 246.0 | 0.64 | 1.99 | 111.6 | 1791 | 9 | 0 |
| Ornith-1.5-35B-A3B-AWQ | vLLM | 35B (3B activos, INT4) | 22.8 | 284.9 | 0.74 | 1.82 | 116.5 | 1819 | 6 | 0 |
| Ornith-1.5-9B | vLLM | 9B | 17.57 | 661.3 | 1.72 | 5.26 | 64.0 | 1819 | 16 | 0 |
| Qwen4-35B-A3B-GGUF-Q4 | llama.cpp | 35B (3B activos, Q4_K_M) | 21.15 | 923.3 | 2.4 | 4.69 | 70.7 | 1831 | 36 | 0 |
| Qwen4-35B-A3B-AWQ | vLLM | 35B (3B activos, INT4) | 22.37 | 2160.4 | 5.63 | 17.43 | 32.5 | 1831 | 36 | 0 |

- **Memoria pesos:** lo que ocupa el modelo en la GPU según el motor (sin la caché KV).
- **Tiempo total** y **latencias:** solo la generación del LLM, una pregunta cada vez (sin el retrieval, la carga del modelo ni el juez). Entre motores distintos no son del todo comparables.
- **Respuestas cortadas:** llegaron al límite de 400 tokens.
- **Errores:** el servidor no respondió (p. ej. el prompt no cabía en la ventana de contexto).

## Validación del juez

_Pendiente: puntúa a mano las 10 respuestas de `revision_manual.csv` (columnas humano_correccion 0-2 y humano_fiel true/false) y vuelve a generar las tablas._

## Parámetros de los servidores

Uno cada vez en la GPU. Los de vLLM, todos con los mismos argumentos base (los que necesitan
alguno más lo indican en la tabla); los GGUF, con llama.cpp:

- **Imagen de vLLM:** `docker.io/vllm/vllm-openai:v0.34.0`
- **Imagen de llama.cpp:** `ghcr.io/ggml-org/llama.cpp:server-cuda-v1.2.0` (argumentos en el servicio `llamacpp` del docker-compose.yml)
- **Argumentos de vLLM:** `--model <repo> --max-model-len ? --gpu-memory-utilization 0.85` (dtype automático: BF16)
- **Generación:** temperatura 0, como mucho 400 tokens de salida, top-5 fragmentos en el prompt
- **GPU:** NVIDIA A800 40GB (Ampere, compute capability 8.0)

| Modelo | Motor | Repo de Hugging Face | Precisión | Memoria pesos (GiB) | Argumentos extra |
|---|---|---|---|---:|---|
| Nemotron-3.5-4B-W4A16 | vLLM | `turintech/Nemotron-3.5-Bolt-E4B-Artemis-W4A16` | W4A16 (MLP en INT4, resto BF16) | 10.61 | – |
| Ornith-1.5-9B | vLLM | `ornith-ai/Ornith-1.5-9B` | BF16 | 17.57 | – |
| Ornith-1.5-35B-A3B-AWQ | vLLM | `ulkaa/Ornith-1.5-35B-A3B-AWQ-INT4` | BF16 | 22.8 | – |
| Qwen4-35B-A3B-AWQ | vLLM | `Brian6145/Qwen4-35B-A3B-AWQ-INT4` | AWQ INT4 | 22.37 | `--revision 0263a46e68b020fc4b6f2ebe6699a3ff3c9571e0 --code-revision 0263a46e68b020fc4b6f2ebe6699a3ff3c9571e0 --tokenizer-revision 0263a46e68b020fc4b6f2ebe6699a3ff3c9571e0 --trust-remote-code --language-model-only --chat-template /root/.cache/huggingface/hub/models--Brian6145--Qwen4-35B-A3B-AWQ-INT4/snapshots/0263a46e68b020fc4b6f2ebe6699a3ff3c9571e0/tokenizer-compat/chat_template.jinja --engram-config '{"disk_offload":true}'` |
| Qwen4-35B-A3B-GGUF-Q4 | llama.cpp | `unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M` | GGUF UD-Q4_K_M | 21.15 | – |
| Juez | vLLM | `Qwen/Qwen3-14B-AWQ` | AWQ INT4 | – | – |
