"""
Genera la "Tabla A. Embeddings" con el mismo formato que la del grupo g5
(Benchmarks/resultados_benchmark_embedding.csv), a partir de los resultados de benchmark.py.
Solo escribe el Markdown: los datos en CSV están en resultados_embedding.csv.

  Modelo,Parámetros,Dimensión,Recall@1,Recall@3,Recall@5,MRR,Indexado (s),VRAM (GB)

Para que se pueda comparar con la de g5:
  - Modo de búsqueda: "vector" . La búsqueda
    híbrida sale en otra tabla con el mismo formato.
  - Parámetros: todos en miles de millones (B) para compararlos: 0.12B, 1.14B...
  - Orden: Recall@5 y MRR de mayor a menor y, a igualdad, menos VRAM primero.
"""

import argparse
import os

import polars as pl

from herramientas_indexacion import FUENTES, RAIZ, leer_chunks

DIR_BENCHMARK = os.path.join(RAIZ, "datos", "benchmark")
RESULTADOS = os.path.join(DIR_BENCHMARK, "resultados_embedding.csv")
DETALLE = os.path.join(DIR_BENCHMARK, "detalle_embedding.csv")


def parametros_g5(texto: str) -> str:
    """Todos en B para compararlos: '1140.9M' -> '1.14B', '117.7M' -> '0.12B'."""
    millones = float(str(texto).rstrip("M"))
    return f"{millones / 1000:.2f}B"


def mrr_a_5(puestos: pl.Series) -> float:
    """MRR@5: 1/puesto si el chunk correcto está entre los 5 primeros, 0 si no."""
    return round(sum(1 / p for p in puestos.to_list() if p is not None and p <= 5) / len(puestos), 4)


def tabla_modo(resultados: pl.DataFrame, detalle: pl.DataFrame, modo: str) -> pl.DataFrame:
    """Tabla con el formato de g5 para un modo de búsqueda (vector o hibrido)."""
    filas = []
    for r in resultados.filter(pl.col("Modo") == modo).iter_rows(named=True):
        columna = f"{r['Modelo']} | {modo}"
        filas.append({
            "Modelo": r["Modelo"],
            "Parámetros": parametros_g5(r["Parámetros"]),
            "Dimensión": r["Dimensión"],
            "Recall@1": r["Recall@1"],
            "Recall@3": r["Recall@3"],
            "Recall@5": r["Recall@5"],
            "MRR": mrr_a_5(detalle[columna]) if columna in detalle.columns else r["MRR@10"],
            "Indexado (s)": r["Indexado (s)"],
            "VRAM (GB)": r["VRAM (GB)"],
        })
    if not filas:                       # modo que todavía no se ha medido
        return pl.DataFrame()
    return pl.DataFrame(filas).sort(["Recall@5", "MRR", "VRAM (GB)"], descending=[True, True, False])


def a_markdown(df: pl.DataFrame) -> str:
    """Tabla de Markdown (GitHub / VS Code). Los vacíos salen como '–'."""
    def celda(v):
        return "–" if v is None or v == "" else str(v)
    lineas = ["| " + " | ".join(df.columns) + " |",
              "|" + "|".join("---" if c in ("Modelo", "Modo") else "---:" for c in df.columns) + "|"]
    lineas += ["| " + " | ".join(celda(v) for v in fila) + " |" for fila in df.iter_rows()]
    return "\n".join(lineas)


def main() -> None:
    argparse.ArgumentParser(description="Tablas del benchmark de embeddings (formato g5)").parse_args()

    resultados = pl.read_csv(RESULTADOS)
    detalle = pl.read_csv(DETALLE)
    n_chunks = sum(len(leer_chunks(f)) for f in FUENTES)

    vector = tabla_modo(resultados, detalle, "vector")
    hibrido = tabla_modo(resultados, detalle, "hibrido")
    codigos = tabla_modo(resultados, detalle, "hibrido_codigos")

    bm25 = resultados.filter(pl.col("Modo") == "bm25").select(
        "Modelo", "Recall@1", "Recall@3", "Recall@5", "MRR@10", "Recall@5 (doc)", "Latencia (ms)")
    por_fuente = [c for c in resultados.columns if c.startswith("R@5 ")]
    completos = resultados.select(
        "Modelo", "Modo", "Recall@1", "Recall@5", "MRR@10", "Recall@1 (doc)", "Recall@5 (doc)",
        *por_fuente, "Latencia (ms)")

    md = f"""# Benchmark de embeddings

{detalle.height} preguntas generadas con un LLM sobre {n_chunks} chunks
(manual, documentos, wiki y partes). Generado con `src/indexacion/generar_tablas_benchmark.py`.

## Tabla A. Embeddings: búsqueda por vector (formato g5)

{a_markdown(vector)}

- **MRR** es MRR@5, como en g5.

## Tabla A. Embeddings: búsqueda híbrida (vector + BM25 con RRF)

{a_markdown(hibrido)}

## Tabla A. Embeddings: búsqueda híbrida con prioridad por código

Como la híbrida, pero si la pregunta lleva un código de alarma (HMS o propio, como
CUBA-W02) se añaden a la fusión los chunks que tienen ese código exacto, con doble peso.

{a_markdown(codigos) if codigos.height else "_Todavía sin resultados: lanza benchmark.py con el modo hibrido_codigos._"}

## Referencia: BM25 (por palabras, sin embeddings)

{a_markdown(bm25)}

## Resultados completos

Todas las combinaciones de modelo y modo, ordenadas por Recall@5.

- **(doc):** también cuenta como acierto un chunk del mismo documento o con el mismo código de alarma.
- **R@5 &lt;fuente&gt;:** Recall@5 de las preguntas de cada fuente.

{a_markdown(completos)}
"""
    salida_md = os.path.join(DIR_BENCHMARK, "resultados_embedding.md")
    with open(salida_md, "w", encoding="utf-8") as f:
        f.write(md)

    with pl.Config(tbl_rows=-1, tbl_cols=-1, tbl_width_chars=200):
        print("Búsqueda por vector (formato g5):")
        print(vector)
    print(f"Guardado en {salida_md}")

if __name__ == "__main__":
    main()
