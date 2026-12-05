"""
Chunking de las incidencias HMS de la wiki de Bambu Lab
(datos/scrapper/wiki_bambu/<IMPRESORA>/**/*.md) con metadata, para indexarlas
en un vector store (RAG).

Las piezas comunes (secciones, bloques, empaquetado, entidades, keywords y las
regex compartidas) están en herramientas_chunks.py. Aquí solo va lo propio de
la wiki:
  1. Dos tipos de fichero (los deja scrapper_wiki_bambu.py):
       <IMPRESORA>/index.md          tabla con todos los códigos HMS de la impresora
       <IMPRESORA>/<modelo>/<x>.md   una incidencia (una página de la wiki)
  2. Índice: cada fila (un código) va en un chunk propio, porque responde sola a
     "¿qué es el código 0300-0100-0001-0007?". La columna con el enlace a la
     página no se vectoriza (es ruido): pasa a la metadata (url_incidencia,
     doc_id_incidencia) para saltar de la fila a su incidencia.
  3. Incidencias: título "HMS_0300-0100-0001-0007: descripción" -> código y
     descripción; los códigos de la página (codigos_hms del frontmatter) valen
     para todos sus chunks.
  4. Texto repetido en todas las páginas de la wiki que no aporta ("Notas
     finales", "envíe un ticket de soporte...") fuera.
  5. Tipo de sección (descripcion, resolucion, herramientas, soluciones...) y
     número de paso ("Paso 2. Comprobar...") para filtrar al recuperar.
  6. Guardar un JSONL: una línea por chunk.

"""

import os
import re

from herramientas_chunks import (
    DIR_CHUNKS, DIR_SCRAPPER, MAX_CARACTERES, TIPO_MAQUINA, calcular_keywords, celdas,
    columna, dividir_bloque, dividir_en_secciones, empaquetar, enlazar_vecinos, extraer_bloques,
    extraer_entidades, ficheros_md, fila, guardar_jsonl, leer_markdown, slug,
    texto_bloque, tipo_contenido,
)


# ---------------------------------------------------------------------------
# Configuración
# ---------------------------------------------------------------------------

ENTRADA = os.path.join(DIR_SCRAPPER, "wiki_bambu")
SALIDA = os.path.join(DIR_CHUNKS, "chunks_wiki.jsonl")

# Secciones que son plantilla de la wiki (contacto con soporte), iguales en todas
SECCIONES_FUERA = {"Notas finales"}

# Columna del índice con el enlace a la página de la incidencia
COLUMNA_INCIDENCIA = "Incidencia"

# Tipo de sección según cómo empiezan las palabras de su título (sin tildes).
# Se mira el título de la sección y, si no encaja, el de sus padres.
TIPOS_SECCION = [
    ("codigos_incidencia", ("codigos hms de esta incidencia",)),
    ("codigos_equivalentes", ("codigos equivalentes",)),
    ("herramientas", ("herramientas",)),
    ("seguridad", ("aviso", "seguridad")),
    ("verificacion", ("verificacion",)),
    ("aislamiento", ("aislamiento",)),
    ("soluciones", ("soluciones", "solucion")),
    ("resolucion", ("resolucion", "como solucionar")),
    ("descripcion", ("descripcion", "que es", "causa", "fenomeno")),
]


# ---------------------------------------------------------------------------
# Regex propias de la wiki (las compartidas están en herramientas_chunks)
# ---------------------------------------------------------------------------

# Título: "HMS_0300-0100-0001-0007: La temperatura..." (a veces sin espacio tras ':' o con
# el código escrito con guiones bajos: "HMS_0700_1000_0001_0003")
RE_TITULO_HMS = re.compile(r"^HMS[\\_\s]*([0-9A-F]{4}(?:[-_][0-9A-F]{4}){3})\s*:?\s*(.*)$")

# Restos de Docling: "{target="*blank"}", "\_"
RE_ATRIBUTOS = re.compile(r"\{target=[^}]*\}\*?")

# Párrafo de plantilla: "Si los pasos anteriores no resuelven su problema... envíe una solicitud de soporte"
RE_SOPORTE = re.compile(r"bambulab\.com/[\w/]*support/tickets")

# Enlaces a otras páginas de la wiki (guías de mantenimiento, manuales...)
RE_ENLACE_WIKI = re.compile(r"\]\((https://wiki\.bambulab\.com/[^)\s]+)\)")

# "Paso 2. Comprobar..." / "Opción 3. Actualización sin conexión" / "2. Inspeccionar la placa"
RE_PASO = re.compile(r"^(?:(?:Paso|Opción)\s+(\d+)|(\d+)\.\s)", re.I)

# Enlace del índice: "[h2/0300_0100_0001_0007.md](https://wiki...)"
RE_ENLACE_MD = re.compile(r"\[([^\]]+\.md)\]\(([^)]+)\)")

# Paso en negrita en vez de cabecera: "**Paso 1: Apague...**" o "**Paso 1.** Consulte..."
RE_PASO_NEGRITA = re.compile(r"^\*\*((?:Paso|Opción)\s+\d+)[.:]?\s*(.*?)\*\*\s*(.*)$", re.I)
RE_CABECERA = re.compile(r"^(#{1,6})\s")


# ---------------------------------------------------------------------------
# Bloques propios de la wiki
# ---------------------------------------------------------------------------

def unir_filas_partidas(lineas: list) -> list:
    """
    Una descripción con salto de línea parte la fila de la tabla del índice en dos:
      '| `1801-2400-0001-0007` | La detección de puerta AMS-HT B es anormal, el '
      'Hall puede estar suelta o desconectada. | [h2/...md](https://...) |'
    Se vuelven a unir. Las líneas que se quitan se añaden en blanco al acabar la
    tabla, para que el resto del fichero conserve sus números de línea.
    """
    salida, abierta, blancas = [], False, 0
    for linea in lineas:
        if abierta:                                  # continuación de la fila partida
            salida[-1] = salida[-1].rstrip() + " " + linea.strip()
            blancas += 1
        else:
            if blancas and not linea.strip().startswith("|"):
                salida += [""] * blancas
                blancas = 0
            salida.append(linea)
        fila_ = salida[-1].strip()
        abierta = fila_.startswith("|") and not fila_.endswith("|")
    return salida + [""] * blancas


def pasos_a_cabeceras(lineas: list) -> list:
    """
    Algunas páginas escriben los pasos en negrita y no como '### Paso 1. ...'.
    Se convierten en cabeceras un nivel por debajo de la sección que los contiene,
    para que cada paso vaya en su chunk con su número, como en el resto de páginas.
      '**Paso 1: Apague la impresora**'  -> '#### Paso 1. Apague la impresora'
      '**Paso 1.** Consulte la guía...'  -> '#### Paso 1' + 'Consulte la guía...'

    Se mantiene el nº de líneas, para que linea_inicio/linea_fin sigan siendo las del fichero.
    """
    salida, nivel_seccion, nivel_paso, en_codigo, comer_blanca = [], 0, None, False, False
    for linea in lineas:
        if comer_blanca and not linea.strip():      # su sitio lo ocupa el texto del paso
            comer_blanca = False
            continue
        comer_blanca = False
        if linea.strip().startswith("```"):
            en_codigo = not en_codigo
        cab = None if en_codigo else RE_CABECERA.match(linea)
        m = None if en_codigo else RE_PASO_NEGRITA.match(linea.strip())
        if cab:
            nivel = len(cab.group(1))
            if nivel_paso is None or nivel < nivel_paso:   # una cabecera de verdad cierra los pasos
                nivel_seccion, nivel_paso = nivel, None
            salida.append(linea)
        elif m:
            nivel_paso = nivel_paso or min(nivel_seccion + 1, 6)
            paso, titulo, resto = m.groups()
            salida.append("#" * nivel_paso + " " + (f"{paso}. {titulo}" if titulo else paso))
            if resto:
                salida.append(resto)
                comer_blanca = True
        else:
            salida.append(linea)
    return salida


def limpiar(lineas: list) -> list:
    """Quita los restos de Docling de las líneas (num, texto) de una sección."""
    return [(n, RE_ATRIBUTOS.sub("", l).replace("\\_", "_")) for n, l in lineas]


def util(b: dict) -> bool:
    """Fuera los párrafos de plantilla que mandan a abrir un ticket de soporte."""
    return not (b["tipo"] == "texto" and RE_SOPORTE.search(texto_bloque(b)))


def sin_columna(b: dict, nombre: str) -> tuple:
    """
    Quita una columna de una tabla. Devuelve (bloque sin ella, valores de la columna).
    En el índice, la columna Incidencia es un enlace: sobra en el texto que se vectoriza.
    """
    if nombre not in b.get("columnas", []):
        return b, []
    idx = b["columnas"].index(nombre)
    valores = columna(b, nombre)
    columnas = [c for i, c in enumerate(b["columnas"]) if i != idx]
    filas = [fila([c for i, c in enumerate(celdas(l)) if i != idx]) for l in b["lineas"]]
    return {**b, "columnas": columnas, "lineas": filas,
            "cabeza": fila(columnas) + "\n|" + "---|" * len(columnas)}, valores


def agrupar(bloques: list) -> list:
    """
    Como empaquetar(), pero cada fila de la tabla del índice va sola en su chunk
    (con los títulos de la tabla). Cada fila lleva su enlace en "incidencia".
    """
    grupos, pendientes = [], []
    for b in bloques:
        b, enlaces = sin_columna(b, COLUMNA_INCIDENCIA)
        if enlaces:
            grupos += empaquetar(pendientes, MAX_CARACTERES) if pendientes else []
            filas = dividir_bloque(b, MAX_CARACTERES, una_por_trozo=True)
            # Si una fila no cupiera se partiría en varios trozos y los enlaces se desalinearían
            assert len(filas) == len(enlaces), "fila del índice más larga que MAX_CARACTERES"
            grupos += [[{**f, "incidencia": e}] for f, e in zip(filas, enlaces)]
            pendientes = []
        else:
            pendientes += dividir_bloque(b, MAX_CARACTERES)
    return grupos + (empaquetar(pendientes, MAX_CARACTERES) if pendientes else [])


def tipo_seccion(titulos: list) -> str:
    """['HMS_...', 'Resolución de problemas', 'Soluciones', 'Paso 1. ...'] -> 'paso'"""
    if RE_PASO.match(titulos[-1]):
        return "paso"
    for titulo in reversed(titulos[1:]):               # de la más concreta al h2; el h1 no cuenta
        texto = " " + slug(titulo).replace("-", " ") + " "     # "¿Qué es?" -> " que es "
        for tipo, claves in TIPOS_SECCION:
            if any(" " + c in texto for c in claves):   # "resolucion" no es "solucion"
                return tipo
    return "otro"


# ---------------------------------------------------------------------------
# Chunks de una página de la wiki
# ---------------------------------------------------------------------------

def chunks_de_pagina(ruta_md: str) -> list:
    """Procesa un markdown (índice o incidencia) y devuelve sus chunks con la metadata."""
    contenido, front, offset = leer_markdown(ruta_md)

    # Ruta relativa sin .md: "H2D/h2/0300_0100_0001_0007" (único aunque haya varias impresoras)
    doc_id = os.path.relpath(ruta_md, ENTRADA)[:-3].replace(os.sep, "/")
    impresora_dir = doc_id.split("/")[0]
    es_indice = os.path.basename(ruta_md) == "index.md"
    secciones = dividir_en_secciones(
        pasos_a_cabeceras(unir_filas_partidas(contenido.splitlines()[offset:])), offset)
    url = front.get("url", "")
    titulo = front.get("titulo", doc_id)
    m = RE_TITULO_HMS.match(titulo)
    codigos_doc = front.get("codigos_hms") or []

    meta_doc = {
        "doc_id": doc_id,
        "fuente": front.get("fuente", "wiki_bambu"),
        "url": url,
        "tipo_doc": "indice_hms" if es_indice else "incidencia_hms",
        "impresora": front.get("impresora", impresora_dir),
        # Modelo de la página en la wiki (h2, x1, h2d...): una H2D reutiliza páginas de la X1
        "modelo_wiki": "" if es_indice else doc_id.split("/")[1],
        "titulo_doc": m.group(2) if m else titulo,
        "codigo_principal": m.group(1).replace("_", "-") if m else "",
        "codigos_alarma_doc": sorted(set(codigos_doc)),
        "n_codigos_doc": len(codigos_doc),
        "imagenes": front.get("imagenes") or [],
        "videos": front.get("videos") or [],
        # El primer párrafo bajo el primer h2 es la descripción del problema
        "resumen_doc": next((texto_bloque(b) for s in secciones if len(s["pila"]) == 2
                             for b in extraer_bloques(limpiar(s["lineas"])) if b["tipo"] == "texto"), ""),
        "fecha_scrapeo": front.get("fecha_scrapeo", ""),
        "hash_contenido": front.get("hash_contenido", ""),
    }

    chunks = []
    for s in secciones:
        titulos = [t for _, t in s["pila"]]
        seccion = titulos[-1]
        if seccion in SECCIONES_FUERA:
            continue
        ruta = " > ".join(titulos)

        grupos = agrupar([b for b in extraer_bloques(limpiar(s["lineas"])) if util(b)])

        for parte, grupo in enumerate(grupos, 1):
            texto = "\n\n".join(texto_bloque(b) for b in grupo)
            tablas = [b for b in grupo if b["tipo"] == "tabla"]
            paso = RE_PASO.match(seccion)

            # Fila del índice: su código y el enlace a la página de la incidencia
            incidencia = grupo[0].get("incidencia", "") if len(grupo) == 1 else ""
            # "(parte 6/1802)" en una fila del índice no dice nada: solo en las incidencias
            sufijo = f" (parte {parte}/{len(grupos)})" if len(grupos) > 1 and not incidencia else ""
            enlace = RE_ENLACE_MD.search(incidencia)
            # Solo se enlaza a la página si está scrapeada (el índice también apunta a
            # páginas de otros modelos: h2, x1, ams...)
            pagina = enlace.group(1)[:-3] if enlace else ""
            if not os.path.exists(os.path.join(ENTRADA, impresora_dir, pagina + ".md")):
                pagina = ""
            alarma = columna(grupo[0], "Código")[0] if incidencia else ""

            # El texto lleva la impresora delante: en el índice la ruta no la nombra en cada fila
            ent = extraer_entidades(ruta + "\n" + texto, grupo)
            ent["enlaces_wiki"] = sorted(set(RE_ENLACE_WIKI.findall(texto)))
            ent["tipos_maquina"] = [TIPO_MAQUINA["bambu"]]          # la wiki es de las impresoras

            chunks.append({
                **meta_doc,
                # --- Estructura ---
                "chunk_id": f"{doc_id}::{len(chunks):04d}::{slug(alarma or seccion)[:60]}",
                "h1": titulos[0],
                "h2": titulos[1] if len(titulos) > 1 else "",
                "h3": titulos[2] if len(titulos) > 2 else "",
                "h4": titulos[3] if len(titulos) > 3 else "",
                "seccion": seccion,
                "ruta": ruta,
                "nivel": s["pila"][-1][0],
                "tipo_seccion": "fila_indice" if incidencia else tipo_seccion(titulos),
                "paso": int(paso.group(1) or paso.group(2)) if paso else None,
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
                # --- Fila del índice (vacío en las incidencias) ---
                "es_fila_alarma": bool(incidencia),
                "alarma": alarma,
                "url_incidencia": enlace.group(2) if enlace else "",
                "modelo_wiki_incidencia": enlace.group(1).split("/")[0] if enlace else "",
                "doc_id_incidencia": f"{impresora_dir}/{pagina}" if pagina else "",
                # --- Entidades ---
                **ent,
                # --- Texto ---
                "texto": texto,
                # Lo que se vectoriza: con la impresora y la ruta delante (que lleva el código HMS)
                "texto_completo": f"[Bambu Lab {meta_doc['impresora']} · {ruta}{sufijo}]\n{texto}",
            })

    enlazar_vecinos(chunks)
    return chunks


# ---------------------------------------------------------------------------
# Programa principal
# ---------------------------------------------------------------------------

def main():
    # Por impresora: primero su index.md, luego las incidencias por orden de código
    ficheros = sorted(ficheros_md(ENTRADA, recursivo=True),
                      key=lambda f: (os.path.relpath(f, ENTRADA).split(os.sep)[0],
                                     os.path.basename(f) != "index.md", os.path.basename(f), f))
    chunks = [c for f in ficheros for c in chunks_de_pagina(f)]
    calcular_keywords(chunks)
    guardar_jsonl(chunks, SALIDA)


if __name__ == "__main__":
    main()
