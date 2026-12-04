"""
Chunking del manual de la planta (datos/scrapper/manual/*.md) con metadata,
para indexarlo en un vector store (RAG).

Pasos:
  1. Leer el frontmatter de cada markdown (url, título, revisión...).
  2. Partir el documento en secciones por cabeceras (#, ##, ###, ####).
  3. Partir cada sección en bloques: párrafo, lista, tabla o código.
  4. Juntar bloques en chunks de como mucho MAX_CARACTERES, sin cortar nunca
     una tabla a mitad de fila ni un JSON a mitad de línea.
  5. Añadir metadata: documento, estructura, tipo de contenido, entidades del
     dominio (regex) y keywords (TF-IDF sobre todos los chunks).
  6. Guardar un JSONL: una línea por chunk.

Las piezas comunes (bloques, secciones, entidades, keywords...) están en
herramientas_chunks.py; aquí solo va lo propio del manual.

Uso:  python src/chunking/chunks_manual.py
"""

import os
import re

from herramientas_chunks import (
    MAX_CARACTERES, calcular_keywords, celdas, dividir_bloque, dividir_en_secciones,
    empaquetar, enlazar_vecinos, extraer_bloques, extraer_entidades, guardar_jsonl,
    leer_markdown, slug, texto_bloque, tipo_contenido,
)


# ---------------------------------------------------------------------------
# Configuración
# ---------------------------------------------------------------------------

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
ENTRADA = os.path.join(RAIZ, "datos", "scrapper", "manual")
SALIDA = os.path.join(RAIZ, "datos", "chunks", "chunks_manual.jsonl")

# Secciones glosario: cada fila de su tabla va en un chunk propio,
# porque cada fila responde sola a "¿qué es X?". Clave: (doc_id, sección).
GLOSARIOS = {("index", "Vocabulario")}


# ---------------------------------------------------------------------------
# Chunks de un capítulo del manual
# ---------------------------------------------------------------------------

def chunks_de_documento(ruta_md: str, capitulos: dict) -> list:
    """Procesa un markdown y devuelve sus chunks con toda la metadata."""
    contenido, front, offset = leer_markdown(ruta_md)

    doc_id = os.path.basename(ruta_md)[:-3]
    secciones = dividir_en_secciones(contenido.splitlines()[offset:], offset)
    url = front.get("url", "")

    meta_doc = {
        "doc_id": doc_id,
        "fuente": front.get("fuente", "manual"),
        "url": url,
        "titulo_doc": front.get("titulo", doc_id).split(" · ")[0],   # quita "· Manual de la planta"
        "capitulo_num": capitulos.get(doc_id),
        # El primer párrafo bajo el h1 es el subtítulo del capítulo
        "resumen_doc": next((texto_bloque(extraer_bloques(s["lineas"])[0])
                             for s in secciones if len(s["pila"]) == 1), ""),
        "revision": front.get("revision", ""),
        "fecha_scrapeo": front.get("fecha_scrapeo", ""),
        "hash_contenido": front.get("hash_contenido", ""),
    }

    chunks = []
    for s in secciones:
        titulos = [t for _, t in s["pila"]]
        ruta, seccion = " > ".join(titulos), titulos[-1]
        glosario = (doc_id, seccion) in GLOSARIOS

        bloques = [trozo for b in extraer_bloques(s["lineas"])
                   for trozo in dividir_bloque(b, MAX_CARACTERES, glosario and b["tipo"] == "tabla")]
        grupos = [[b] for b in bloques] if glosario else empaquetar(bloques, MAX_CARACTERES)

        for parte, grupo in enumerate(grupos, 1):
            texto = "\n\n".join(texto_bloque(b) for b in grupo)
            sufijo = f" (parte {parte}/{len(grupos)})" if len(grupos) > 1 else ""
            tablas = [b for b in grupo if b["tipo"] == "tabla"]

            chunks.append({
                **meta_doc,
                # --- Estructura ---
                "chunk_id": f"{doc_id}::{len(chunks):03d}::{slug(seccion)}",
                "h1": titulos[0],
                "h2": titulos[1] if len(titulos) > 1 else "",
                "h3": titulos[2] if len(titulos) > 2 else "",
                "h4": titulos[3] if len(titulos) > 3 else "",
                "seccion": seccion,
                "ruta": ruta,
                "nivel": s["pila"][-1][0],
                "anchor": slug(seccion),
                "url_seccion": f"{url}#{slug(seccion)}",
                "parte": parte,
                "total_partes": len(grupos),
                "linea_inicio": grupo[0]["inicio"],
                "linea_fin": grupo[-1]["fin"],
                "n_caracteres": len(texto),
                # --- Tipo de contenido ---
                "tipo_contenido": tipo_contenido(grupo),
                "tiene_tabla": bool(tablas),
                "tiene_codigo": any(b["tipo"] == "codigo" for b in grupo),
                "captions": [b["caption"] for b in grupo if b["caption"]],
                "columnas_tabla": list(dict.fromkeys(c for t in tablas for c in t["columnas"])),
                "es_glosario": glosario,
                "termino": celdas(tablas[0]["lineas"][0])[0] if glosario and tablas else "",
                # --- Entidades ---
                **extraer_entidades(ruta + "\n" + texto, grupo),
                # --- Texto ---
                "texto": texto,
                # Lo que se vectoriza: con la ruta delante, el embedding sabe de dónde viene
                "texto_completo": f"[{ruta}{sufijo}]\n{texto}",
            })

    enlazar_vecinos(chunks)
    return chunks


# ---------------------------------------------------------------------------
# Programa principal
# ---------------------------------------------------------------------------

def main():
    # Número de capítulo según la lista de index.md: "2. [Máquinas...](/manual/maquinas)"
    with open(os.path.join(ENTRADA, "index.md"), encoding="utf-8") as f:
        capitulos = {doc: int(n) for n, doc in re.findall(r"^(\d+)\.\s+\[.*?\]\(/manual/([\w\-]+)\)", f.read(), re.M)}
    capitulos["index"] = 0

    ficheros = sorted((f for f in os.listdir(ENTRADA) if f.endswith(".md")),
                      key=lambda f: capitulos.get(f[:-3], 999))
    chunks = [c for f in ficheros for c in chunks_de_documento(os.path.join(ENTRADA, f), capitulos)]
    calcular_keywords(chunks)
    guardar_jsonl(chunks, SALIDA)


if __name__ == "__main__":
    main()
