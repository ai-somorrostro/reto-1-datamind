"""
 Aquí solo va lo propio de los partes:
  1. Un parte por día (AAAA-MM-DD.md): fecha, estado (cerrado / en curso),
     horas con anotaciones y ratos sin ellas, y las cifras del Resumen.
  2. Casi todo son tablas: se juntan filas hasta MAX_CARACTERES repitiendo los
     títulos de la tabla, y cada chunk guarda la hora de su primera y última fila.
  3. Partes de mantenimiento: cada orden (OM-xxxxx) va en su propio chunk, como
     ficha + texto escrito por el operario, porque cada una responde sola a
     "¿qué pasó con la bambu-05 a las 02:24?". Si no cabe, se parte por los
     párrafos del texto y la ficha se repite en cada trozo.
  4. Tablas vacías ("No se rechazó ningún pedido..."): una frase, no una fila
     con la frase repetida en cada columna.
  5. Entidades propias: pedidos, órdenes de mantenimiento, piezas (processId),
     cubetas del almacén y documentos citados (PM-IMP-01, /documentos/...).
  6. Guardar un JSONL: una línea por chunk.

"""

import os
import re
from datetime import date

from herramientas_chunks import (
    DIR_CHUNKS, DIR_SCRAPPER, MAX_CARACTERES, agrupar, campos_comunes, celdas, dividir_bloque,
    dividir_en_secciones, enlazar_vecinos, extraer_bloques, extraer_entidades, ficheros_md,
    leer_indice_documentos, leer_markdown, procesar, slug, texto_bloque,
)


# ---------------------------------------------------------------------------
# Configuración
# ---------------------------------------------------------------------------

ENTRADA = os.path.join(DIR_SCRAPPER, "partes")
SALIDA = os.path.join(DIR_CHUNKS, "chunks_partes.jsonl")

# Tabla de partes de mantenimiento: la que tiene esta columna
COLUMNA_OM = "Orden de mantenimiento"
COLUMNA_NOTA = "Parte escrito por el operario"

DIAS_SEMANA = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


# ---------------------------------------------------------------------------
# Regex propias de los partes
# ---------------------------------------------------------------------------

RE_FECHA = re.compile(r"^\d{4}-\d{2}-\d{2}$")
RE_HORA = re.compile(r"^\d{2}:\d{2}(?::\d{2})?$")

# "Anotaciones entre las 00:00:00 y las 23:45:00. Sin anotaciones de 08:40 a 09:06, de 09:54 a 11:05: ..."
RE_ANOTACIONES = re.compile(r"Anotaciones entre las ([\d:]+) y las ([\d:]+)\.")
RE_HUECO = re.compile(r"de (\d{2}:\d{2}) a (\d{2}:\d{2})")

RE_PEDIDO = re.compile(r"\bP-\d{6}-\d{6}\b")
RE_OM = re.compile(r"\bOM-\d{5}\b")
RE_PIEZA = re.compile(r"\b[a-z]+-\d{2}-\d{10,}\b")          # processId: bambu-04-1796088627072
RE_CUBETA = re.compile(r"`(C-\d{2})`")
RE_ENLACE_DOC = re.compile(r"\(/documentos/([\w\-]+)\)")
RE_TAREA = re.compile(r"\(`(\w+)`\)")                       # "Desatascar el extrusor (`desatascar`)"
RE_MAQUINA = re.compile(r"`([a-z]+-\d{2})`")                # "Impresora 5 (`bambu-05`)"

# El texto del operario separa sus párrafos con tres espacios
RE_PARRAFOS = re.compile(r"\s{3,}")


# ---------------------------------------------------------------------------
# Lectura de la cabecera del parte
# ---------------------------------------------------------------------------

def numero(texto: str):
    """'265,8' -> 265.8 ; '63' -> 63 ; lo demás -> None"""
    try:
        valor = float(texto.replace(".", "").replace(",", "."))
    except ValueError:
        return None
    return int(valor) if valor.is_integer() and "," not in texto else valor


def leer_resumen(secciones: list) -> dict:
    """Tabla del Resumen -> {'pedidos_recibidos': 63, 'energia_cogida_de_la_red': 265.8, ...}"""
    for s in secciones:
        if s["pila"][-1][1] == "Resumen":
            for b in extraer_bloques(s["lineas"]):
                if b["tipo"] == "tabla":
                    filas = [celdas(l) for l in b["lineas"]]
                    return {slug(f[0].split("(")[0]).replace("-", "_"): numero(f[1]) for f in filas}
    return {}


def leer_cobertura(contenido: str) -> dict:
    """Horas con anotaciones y ratos sin ellas (la planta o su web estuvieron paradas)."""
    m = re.search(r"^Anotaciones entre.*$", contenido, re.M)
    if not m:
        return {"anotaciones_desde": "", "anotaciones_hasta": "", "huecos_sin_datos": []}
    desde, hasta = RE_ANOTACIONES.match(m.group(0)).groups()
    resto = m.group(0).split("Sin anotaciones", 1)
    huecos = [f"{a}-{b}" for a, b in RE_HUECO.findall(resto[1])] if len(resto) > 1 else []
    return {"anotaciones_desde": desde, "anotaciones_hasta": hasta, "huecos_sin_datos": huecos}


# ---------------------------------------------------------------------------
# Bloques propios de los partes
# ---------------------------------------------------------------------------

def tabla_vacia(b: dict) -> dict:
    """
    Una tabla sin datos lleva una sola fila con el aviso repetido en cada columna:
    se convierte en un párrafo con el aviso una vez.
    """
    if b["tipo"] != "tabla" or len(b["lineas"]) != 1 or len(set(celdas(b["lineas"][0]))) != 1:
        return b
    return {**b, "tipo": "texto", "cabeza": "", "pie": "", "columnas": [],
            "lineas": [celdas(b["lineas"][0])[0]], "sin_datos": True}


def fichas_mantenimiento(b: dict) -> list:
    """
    Tabla de partes de mantenimiento -> un bloque por orden:
      caption = ficha (orden, hora, máquina, tarea, clase, duración)
      lineas  = párrafos del texto del operario
    Así dividir_bloque() puede partir el texto por párrafos repitiendo la ficha.
    """
    cols = b["columnas"]
    fichas = []
    for linea in b["lineas"]:
        f = dict(zip(cols, celdas(linea)))
        nota = f.pop(COLUMNA_NOTA, "")
        tarea = RE_TAREA.search(f.get("Tarea", ""))
        maquina = RE_MAQUINA.search(f.get("Máquina", ""))
        duracion = numero(f.get("Duración (min)", ""))

        fichas.append({
            "tipo": "texto", "cabeza": "", "pie": "", "columnas": [],
            "caption": " · ".join(f"**{k}:** {v}" for k, v in f.items()),
            "lineas": [p.strip() for p in RE_PARRAFOS.split(nota) if p.strip()],
            "inicio": b["inicio"], "fin": b["fin"],
            "om": {
                "orden_mantenimiento": f.get(COLUMNA_OM, "").strip("`"),
                "maquina_om": maquina.group(1) if maquina else "",
                "tarea_om": tarea.group(1) if tarea else "",
                "clase_om": f.get("Clase", ""),
                "duracion_min": duracion,
                "hora": f.get("Hora de fin", ""),
            },
        })
    return fichas


def ordenes_mantenimiento(b: dict):
    """Cada orden de mantenimiento va en su chunk (o en varios si su texto no cabe)."""
    if COLUMNA_OM not in b.get("columnas", []):
        return None
    return [[t] for f in fichas_mantenimiento(b) for t in dividir_bloque(f, MAX_CARACTERES)]


def horas(grupo: list) -> list:
    """
    Horas de la primera columna de las filas del grupo (Hora, Hora de fin, De).
    En la tabla de energía, la primera fila es el cuarto 23:45 -> 00:00 del día
    anterior (la web pone cada cuarto en el día en que acaba): esa fila no cuenta,
    o el chunk de la madrugada saldría con hora_fin 23:45.
    """
    hs = []
    for b in grupo:
        if "om" in b:
            hs.append(b["om"]["hora"])
        elif b["tipo"] == "tabla":
            for l in b["lineas"]:
                cs = celdas(l)
                if "A" in b["columnas"] and cs[0] > cs[b["columnas"].index("A")]:
                    continue                                 # empezó el día anterior
                if RE_HORA.match(cs[0]):
                    hs.append(cs[0])
    return hs


# ---------------------------------------------------------------------------
# Metadata
# ---------------------------------------------------------------------------

def entidades_parte(texto: str, grupo: list, indice_docs: dict) -> dict:
    """Entidades del manual + las propias de los partes."""
    ent = extraer_entidades(texto, grupo)

    # La columna de alarmas de los partes se llama distinto que en el manual
    for b in grupo:
        if b["tipo"] == "tabla" and "Código de la alarma" in b["columnas"]:
            idx = b["columnas"].index("Código de la alarma")
            ent["codigos_alarma"] += [celdas(l)[idx].strip("`") for l in b["lineas"]]

    # Documentos citados: por su código o por su enlace /documentos/pm-imp-01
    ent["documentos_citados"] = ent.pop("codigos_doc_planta") + [
        indice_docs.get(d, d.upper()) for d in RE_ENLACE_DOC.findall(texto)]

    ent["pedidos"] = RE_PEDIDO.findall(texto)
    ent["ordenes_mantenimiento"] = RE_OM.findall(texto)
    ent["piezas"] = RE_PIEZA.findall(texto)
    ent["cubetas"] = RE_CUBETA.findall(texto)
    return {campo: sorted(set(v for v in valores if v != "-")) for campo, valores in ent.items()}


# ---------------------------------------------------------------------------
# Chunks de un parte
# ---------------------------------------------------------------------------

def chunks_de_parte(ruta_md: str, indice_docs: dict) -> list:
    """Procesa un markdown y devuelve sus chunks con toda la metadata."""
    contenido, front, offset = leer_markdown(ruta_md)

    doc_id = os.path.basename(ruta_md)[:-3]
    secciones = dividir_en_secciones(contenido.splitlines()[offset:], offset)
    url = front.get("url", "")
    fecha = doc_id if RE_FECHA.match(doc_id) else ""

    meta_doc = {
        "doc_id": doc_id,
        "fuente": front.get("fuente", "partes"),
        "url": url,
        "tipo_doc": "parte_diario" if fecha else "indice",
        "titulo_doc": front.get("titulo", doc_id).split(" · ")[0],
        "fecha": fecha,
        "dia_semana": DIAS_SEMANA[date.fromisoformat(fecha).weekday()] if fecha else "",
        "estado_parte": front.get("estado", "").replace("null", ""),
        **leer_cobertura(contenido),
        "resumen_dia": leer_resumen(secciones) if fecha else {},
        "revision": front.get("revision", ""),
        "fecha_scrapeo": front.get("fecha_scrapeo", ""),
        "hash_contenido": front.get("hash_contenido", ""),
    }

    chunks = []
    for s in secciones:
        titulos = [t for _, t in s["pila"]]
        seccion = titulos[-1]
        # "Alarmas > Alarmas" -> "Alarmas": sin títulos repetidos seguidos
        ruta = " > ".join(t for i, t in enumerate(titulos) if i == 0 or t != titulos[i - 1])

        grupos = agrupar(map(tabla_vacia, extraer_bloques(s["lineas"])), ordenes_mantenimiento)

        for parte, grupo in enumerate(grupos, 1):
            texto = "\n\n".join(texto_bloque(b) for b in grupo)
            sufijo = f" (parte {parte}/{len(grupos)})" if len(grupos) > 1 else ""
            tablas = [b for b in grupo if b["tipo"] == "tabla"]
            om = grupo[0].get("om", {}) if len(grupo) == 1 else {}
            hs = horas(grupo)

            chunks.append({
                **meta_doc,
                "chunk_id": f"{doc_id}::{len(chunks):03d}::{slug(om.get('orden_mantenimiento') or seccion)}",
                # --- Estructura y tipo de contenido ---
                **campos_comunes(titulos, ruta, s["pila"][-1][0], grupo, texto,
                                 parte, len(grupos), url=url),
                # La ficha de una orden de mantenimiento no es un caption
                "captions": [b["caption"] for b in grupo if b["caption"] and "om" not in b],
                # --- Tiempo: para filtrar por fecha y hora ---
                "hora_inicio": min(hs) if hs else "",
                "hora_fin": max(hs) if hs else "",
                "timestamp_inicio": f"{fecha}T{min(hs)}" if fecha and hs else "",
                "n_filas": sum(len(b["lineas"]) for b in tablas),
                "sin_datos": all(b.get("sin_datos") for b in grupo),
                # --- Parte de mantenimiento (vacío en el resto) ---
                "es_parte_mantenimiento": bool(om),
                "orden_mantenimiento": om.get("orden_mantenimiento", ""),
                "maquina_om": om.get("maquina_om", ""),
                "tarea_om": om.get("tarea_om", ""),
                "clase_om": om.get("clase_om", ""),
                "duracion_min": om.get("duracion_min"),
                # --- Entidades ---
                **entidades_parte(ruta + "\n" + texto, grupo, indice_docs),
                # --- Texto ---
                "texto": texto,
                # Lo que se vectoriza: con la ruta delante (que lleva la fecha), el embedding sabe de qué día es
                "texto_completo": f"[{ruta}{sufijo}]\n{texto}",
            })

    enlazar_vecinos(chunks)
    return chunks


# ---------------------------------------------------------------------------
# Programa principal
# ---------------------------------------------------------------------------

def main():
    # /documentos/pm-imp-01 -> PM-IMP-01
    indice_docs = {d: v["codigo"] for d, v in leer_indice_documentos().items() if v["codigo"]}
    # index.md primero, luego los días en orden
    ficheros = sorted(ficheros_md(ENTRADA), key=lambda f: (os.path.basename(f) != "index.md", f))
    procesar(ficheros, lambda f: chunks_de_parte(f, indice_docs), SALIDA)


if __name__ == "__main__":
    main()
