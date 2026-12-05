"""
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

"""

import os
import re

from herramientas_chunks import (
    DIR_CHUNKS, DIR_SCRAPPER, MAX_CARACTERES, agrupar, campos_comunes, celdas, dividir_bloque,
    dividir_en_secciones, enlazar_vecinos, extraer_bloques, extraer_entidades, ficheros_md,
    leer_markdown, procesar, slug, texto_bloque,
)


# ---------------------------------------------------------------------------
# Configuración
# ---------------------------------------------------------------------------

ENTRADA = os.path.join(DIR_SCRAPPER, "manual")
SALIDA = os.path.join(DIR_CHUNKS, "chunks_manual.jsonl")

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

        # En un glosario cada bloque va solo, y su tabla, una fila por chunk
        solo = (lambda b: [[t] for t in dividir_bloque(b, MAX_CARACTERES, b["tipo"] == "tabla")]) \
            if glosario else None
        grupos = agrupar(extraer_bloques(s["lineas"]), solo)

        for parte, grupo in enumerate(grupos, 1):
            texto = "\n\n".join(texto_bloque(b) for b in grupo)
            sufijo = f" (parte {parte}/{len(grupos)})" if len(grupos) > 1 else ""
            tablas = [b for b in grupo if b["tipo"] == "tabla"]

            chunks.append({
                **meta_doc,
                "chunk_id": f"{doc_id}::{len(chunks):03d}::{slug(seccion)}",
                # --- Estructura y tipo de contenido ---
                **campos_comunes(titulos, ruta, s["pila"][-1][0], grupo, texto,
                                 parte, len(grupos), url=url, n_titulos=4),
                "tiene_codigo": any(b["tipo"] == "codigo" for b in grupo),
                # --- Glosario ---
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

    ficheros = sorted(ficheros_md(ENTRADA), key=lambda f: capitulos.get(os.path.basename(f)[:-3], 999))
    procesar(ficheros, lambda f: chunks_de_documento(f, capitulos), SALIDA)


if __name__ == "__main__":
    main()
