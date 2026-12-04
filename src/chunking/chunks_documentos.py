"""
Chunking de los documentos de la planta (datos/scrapper/documentos/*.md) con
metadata, para indexarlos en un vector store (RAG).

Las piezas comunes (secciones, bloques, empaquetado, entidades y keywords)
están en herramientas_chunks.py. Aquí solo va lo propio de los documentos:
  1. Índice (index.md): código, categoría y orden de cada documento.
  2. Tipo de documento por su código: PM procedimiento, GA guía de averías,
     FT ficha técnica, FM ficha de material, NS norma, OR organización.
  3. Ficha de cabecera de los procedimientos:
     **Tipo:** procedimiento · **Equipos:** ... · **Tarea del operario:** `desatascar` · ...
  4. Tablas de alarmas de las GA: cada fila (una alarma) va en un chunk propio,
     porque cada fila responde sola a "¿qué es la alarma X?".
  5. Secciones de las GA que empiezan por el código de alarma
     ('2063 a 2068 · El par...', '0700-2x00-0002-0001 y ...') -> sus códigos.
  6. Documentos citados: los enlaces /documentos/ga-impresoras se traducen a GA-01.
  7. Guardar un JSONL: una línea por chunk.

Uso:  python src/chunking/chunks_documentos.py
"""

import os
import re

from herramientas_chunks import (
    ENTIDADES, MAX_CARACTERES, TIPO_MAQUINA, calcular_keywords, celdas, dividir_bloque,
    dividir_en_secciones, empaquetar, enlazar_vecinos, extraer_bloques, extraer_entidades,
    guardar_jsonl, leer_markdown, slug, texto_bloque, tipo_contenido,
)


# ---------------------------------------------------------------------------
# Configuración
# ---------------------------------------------------------------------------

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
ENTRADA = os.path.join(RAIZ, "datos", "scrapper", "documentos")
SALIDA = os.path.join(RAIZ, "datos", "chunks", "chunks_documentos.jsonl")

TIPO_DOC = {
    "PM": "procedimiento", "GA": "guia_averias", "FT": "ficha_tecnica",
    "FM": "ficha_material", "NS": "norma_seguridad", "OR": "organizacion",
}

# Tabla de alarmas: la que tiene esta columna (GA-01 y GA-03)
COLUMNA_ALARMA = "Código (code)"


# ---------------------------------------------------------------------------
# Regex propias de los documentos
# ---------------------------------------------------------------------------

# Línea del índice: "- [PM-IMP-01 · Desatasco del extrusor](/documentos/pm-imp-01): Qué hacer..."
RE_INDICE = re.compile(r"^- \[(.+?) · (.+?)\]\(/documentos/([\w\-]+)\):\s*(.*)$")

# Ficha de los procedimientos: "**Clave:** valor · **Clave:** valor"
RE_FICHA = re.compile(r"\*\*([^*:]+):\*\*\s*(.*?)\s*(?=·\s*\*\*|$)")

# Enlaces a otras secciones de la web
RE_ENLACE_DOC = re.compile(r"\(/documentos/([\w\-]+)\)")
RE_ENLACE_MANUAL = re.compile(r"\(/manual(?:/([\w\-]+))?\)")
RE_ENLACE_PARTES = re.compile(r"\(/partes(?:/([\w\-]+))?\)")

# "bambu-01 ... bambu-06" (el manual solo expande "bambu-01 a bambu-06")
RE_RANGO_PUNTOS = re.compile(r"\b([a-z]+)-(\d{2})\s*(?:\.\.\.|…)\s*\1-(\d{2})\b")

# Códigos HMS con el hueco del AMS genérico: 0700-2x00-0002-0001 (x = hueco 0..3)
RE_HMS_X = re.compile(r"\b([0-9A-F]{4})-([0-9A-F])x([0-9A-F]{2})-([0-9A-F]{4})-([0-9A-F]{4})\b")

# Alarmas numéricas de los Dobot: 29056, o rangos "2063 a 2068" / "2063 ... 2068"
RE_NUM_RANGO = re.compile(r"\b(\d{4,5})\s*(?:a|\.\.\.|…)\s*(\d{4,5})\b")
RE_NUM = re.compile(r"\b\d{4,5}\b")


# ---------------------------------------------------------------------------
# Índice y códigos de alarma
# ---------------------------------------------------------------------------

def leer_indice() -> dict:
    """index.md -> {doc_id: {codigo, titulo, categoria, descripcion, orden}}"""
    indice, categoria = {"index": {"codigo": "", "categoria": "", "orden": 0}}, ""
    with open(os.path.join(ENTRADA, "index.md"), encoding="utf-8") as f:
        for linea in f:
            if linea.startswith("## "):
                categoria = linea[3:].strip()
            elif m := RE_INDICE.match(linea.strip()):
                codigo, titulo, doc_id, descripcion = m.groups()
                indice[doc_id] = {"codigo": codigo, "titulo": titulo, "categoria": categoria,
                                  "descripcion": descripcion, "orden": len(indice)}
    return indice


def codigos_alarma(texto: str) -> list:
    """
    Códigos de alarma de un texto corto (título de sección o campo Alarmas de la ficha).
    Además de los del manual, entiende 0700-2x00-... y los numéricos de los Dobot.
    """
    codigos = ENTIDADES["codigos_alarma"].findall(texto)
    for a, b, c, d, e in RE_HMS_X.findall(texto):
        codigos += [f"{a}-{b}{hueco}{c}-{d}-{e}" for hueco in range(4)]

    # Lo numérico, una vez quitados los códigos HMS (si no, "0700" saldría como alarma)
    resto = ENTIDADES["codigos_alarma"].sub("", RE_HMS_X.sub("", texto))
    for desde, hasta in RE_NUM_RANGO.findall(resto):
        if 0 < int(hasta) - int(desde) <= 20:
            codigos += [str(n) for n in range(int(desde), int(hasta) + 1)]
    return codigos + RE_NUM.findall(resto)


def leer_ficha(contenido: str) -> dict:
    """'**Tipo:** procedimiento · **Tarea del operario:** `desatascar`' -> {'tipo': ..., 'tarea_del_operario': ...}"""
    m = re.search(r"^\*\*Tipo:\*\*.*$", contenido, re.M)
    if not m:
        return {}
    return {slug(k).replace("-", "_"): v.strip("`") for k, v in RE_FICHA.findall(m.group(0))}


# ---------------------------------------------------------------------------
# Metadata
# ---------------------------------------------------------------------------

def entidades_documento(texto: str, grupo: list, indice: dict, codigo_doc: str, alarmas_seccion: list) -> dict:
    """Entidades del manual + las propias de los documentos."""
    ent = extraer_entidades(texto, grupo)

    for prefijo, desde, hasta in RE_RANGO_PUNTOS.findall(texto):
        ent["maquinas"] += [f"{prefijo}-{n:02d}" for n in range(int(desde), int(hasta) + 1)]
    ent["codigos_alarma"] += alarmas_seccion   # los de las tablas ya los saca extraer_entidades()

    # Documentos citados: por su código en el texto o por su enlace; sin contarse a sí mismo
    citados = ent.pop("codigos_doc_planta") + [indice[d]["codigo"] for d in RE_ENLACE_DOC.findall(texto) if d in indice]
    ent["documentos_citados"] = [c for c in citados if c and c != codigo_doc]

    ent.pop("enlaces_internos")                         # en el manual son /manual/...; aquí, separados
    ent["enlaces_manual"] = [p or "index" for p in RE_ENLACE_MANUAL.findall(texto)]
    ent["enlaces_partes"] = [p or "index" for p in RE_ENLACE_PARTES.findall(texto)]
    ent["tipos_maquina"] = [TIPO_MAQUINA[m.split("-")[0]] for m in ent["maquinas"]]

    return {campo: sorted(set(valores)) for campo, valores in ent.items()}


def columna_alarma(b: dict) -> list:
    """Valores de la columna de códigos si el bloque es una tabla de alarmas."""
    if COLUMNA_ALARMA not in b.get("columnas", []):
        return []
    idx = b["columnas"].index(COLUMNA_ALARMA)
    return [celdas(l)[idx].strip("`") for l in b["lineas"]]


def agrupar(bloques: list) -> list:
    """
    Como empaquetar() del manual, pero cada fila de una tabla de alarmas va sola
    en su chunk (con su caption y los títulos de la tabla).
    """
    grupos, pendientes = [], []
    for b in bloques:
        if columna_alarma(b):
            grupos += empaquetar(pendientes, MAX_CARACTERES) if pendientes else []
            grupos += [[fila] for fila in dividir_bloque(b, MAX_CARACTERES, una_por_trozo=True)]
            pendientes = []
        else:
            pendientes += dividir_bloque(b, MAX_CARACTERES)
    return grupos + (empaquetar(pendientes, MAX_CARACTERES) if pendientes else [])


def chunks_de_documento(ruta_md: str, indice: dict) -> list:
    """Procesa un markdown y devuelve sus chunks con toda la metadata."""
    contenido, front, offset = leer_markdown(ruta_md)

    doc_id = os.path.basename(ruta_md)[:-3]
    secciones = dividir_en_secciones(contenido.splitlines()[offset:], offset)
    url = front.get("url", "")
    info = indice.get(doc_id, {})
    ficha = leer_ficha(contenido)

    # "PM-IMP-01 · Desatasco del extrusor · Documentos de la planta"
    partes_titulo = front.get("titulo", doc_id).split(" · ")
    codigo_doc = info.get("codigo") or (partes_titulo[0] if len(partes_titulo) > 2 else "")
    tiempo = re.search(r"(\d+)\s*min", ficha.get("tiempo_de_referencia", ""))

    meta_doc = {
        "doc_id": doc_id,
        "fuente": front.get("fuente", "documentos"),
        "url": url,
        "codigo_doc": codigo_doc,
        "tipo_doc": TIPO_DOC.get(codigo_doc.split("-")[0], "indice" if doc_id == "index" else "otro"),
        "titulo_doc": info.get("titulo") or partes_titulo[-2 if len(partes_titulo) > 1 else 0],
        "categoria": info.get("categoria", ""),
        "orden": info.get("orden"),
        # El primer párrafo bajo el h1 es el subtítulo del documento
        "resumen_doc": next((texto_bloque(extraer_bloques(s["lineas"])[0])
                             for s in secciones if len(s["pila"]) == 1), ""),
        # --- Ficha de los procedimientos (vacía en el resto) ---
        "equipos_ficha": ficha.get("equipos", ""),
        "tarea_operario": ficha.get("tarea_del_operario", ""),
        "alarmas_procedimiento": sorted(set(codigos_alarma(ficha.get("alarmas", "")))),
        "tiempo_referencia_min": int(tiempo.group(1)) if tiempo else None,
        "revision": front.get("revision", ""),
        "fecha_scrapeo": front.get("fecha_scrapeo", ""),
        "hash_contenido": front.get("hash_contenido", ""),
    }

    chunks = []
    for s in secciones:
        titulos = [t for _, t in s["pila"]]
        ruta, seccion = " > ".join(titulos), titulos[-1]

        # En las GA, "2063 a 2068 · El par..." -> la sección habla de esas alarmas
        alarmas_seccion = (codigos_alarma(seccion.split(" · ")[0])
                           if meta_doc["tipo_doc"] == "guia_averias" and len(titulos) > 1 and " · " in seccion
                           else [])

        grupos = agrupar(extraer_bloques(s["lineas"]))

        for parte, grupo in enumerate(grupos, 1):
            texto = "\n\n".join(texto_bloque(b) for b in grupo)
            sufijo = f" (parte {parte}/{len(grupos)})" if len(grupos) > 1 else ""
            tablas = [b for b in grupo if b["tipo"] == "tabla"]
            fila_alarma = len(grupo) == 1 and len(columna_alarma(grupo[0])) == 1

            chunks.append({
                **meta_doc,
                # --- Estructura ---
                "chunk_id": f"{doc_id}::{len(chunks):03d}::{slug(seccion)}",
                "h1": titulos[0],
                "h2": titulos[1] if len(titulos) > 1 else "",
                "h3": titulos[2] if len(titulos) > 2 else "",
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
                "captions": [b["caption"] for b in grupo if b["caption"]],
                "columnas_tabla": list(dict.fromkeys(c for t in tablas for c in t["columnas"])),
                "es_fila_alarma": fila_alarma,
                "alarma": columna_alarma(grupo[0])[0] if fila_alarma else "",
                # --- Entidades ---
                **entidades_documento(ruta + "\n" + texto, grupo, indice, codigo_doc, alarmas_seccion),
                # --- Texto ---
                "texto": texto,
                # Lo que se vectoriza: con el título y la ruta delante, el embedding sabe de dónde viene
                "texto_completo": f"[{ruta}{sufijo}]\n{texto}",
            })

    # Entidades de todo el documento: un chunk de "Pasos" no nombra la máquina,
    # pero el procedimiento entero es de las impresoras.
    maquinas_doc = sorted({m for c in chunks for m in c["maquinas"]})
    alarmas_doc = sorted({a for c in chunks for a in c["codigos_alarma"]} | set(meta_doc["alarmas_procedimiento"]))

    for c in chunks:
        c["maquinas_doc"] = maquinas_doc
        c["codigos_alarma_doc"] = alarmas_doc
    enlazar_vecinos(chunks)
    return chunks


# ---------------------------------------------------------------------------
# Programa principal
# ---------------------------------------------------------------------------

def main():
    indice = leer_indice()
    ficheros = sorted((f for f in os.listdir(ENTRADA) if f.endswith(".md")),
                      key=lambda f: (indice.get(f[:-3], {}).get("orden", 999), f))
    chunks = [c for f in ficheros for c in chunks_de_documento(os.path.join(ENTRADA, f), indice)]
    calcular_keywords(chunks)
    guardar_jsonl(chunks, SALIDA)


if __name__ == "__main__":
    main()
