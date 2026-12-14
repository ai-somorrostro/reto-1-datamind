"""
Herramientas comunes del chunking (las usan chunks_manual, chunks_documentos,
chunks_partes y chunks_wiki).

  - Rutas de entrada (datos/scrapper) y salida (datos/chunks).
  - Lectura del markdown del scrapper (frontmatter + contenido) y del índice de documentos.
  - Secciones por cabeceras y bloques (párrafo, lista, tabla, código).
  - Partir bloques grandes y juntar bloques en chunks sin pasar del límite
    (agrupar: con bloques que van en sus propios chunks, como las filas de alarmas).
  - Campos comunes de todos los chunks (estructura y tipo de contenido).
  - Entidades del dominio (regex) y tipo de contenido.
  - Keywords (TF-IDF sobre todos los chunks).
  - Vecinos (prev/next), guardado en JSONL y procesar() para el main de cada chunker.
"""

import json
import math
import os
import re
import unicodedata
from collections import Counter


# ---------------------------------------------------------------------------
# Configuración
# ---------------------------------------------------------------------------

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
DIR_SCRAPPER = os.path.join(RAIZ, "datos", "scrapper")
DIR_CHUNKS = os.path.join(RAIZ, "datos", "chunks")

MAX_CARACTERES = 1500
MAX_CAPTION = 300   # un párrafo de hasta este tamaño antes de una tabla/código es su "caption"
N_KEYWORDS = 8


# ---------------------------------------------------------------------------
# Entidades del dominio: nombre del campo de metadata -> regex
# Regex : Son patrones de texto que siguen un patron, de esta manera busca patrones y no palabras exactas
# ---------------------------------------------------------------------------

ENTIDADES = {
    # Identificadores de máquinas tal y como salen por MQTT
    "maquinas": re.compile(
        r"\b(?:bambu|dobot|tank|cinta|vision|changer|charger|almacen|pv|hvac|"
        r"lighting|ambient|operario)-\d{2}\b"
        r"|\bmeter-(?:main|printers|line|charging|services)\b|\bmir-\d\b"
    ),
    # Temas MQTT: factory/bambu-06/telemetry
    "temas_mqtt": re.compile(r"\bfactory/[\w\-{}/]+"),
    # Avisos: lo que va detrás de factory/events/
    "eventos": re.compile(r"factory/events/([a-z][a-z\-]+)"),
    # Alarmas: HMS de Bambu (0700-2000-0002-0001) y propias (CINTA-E01, CUBA-W01)
    "codigos_alarma": re.compile(r"\b[0-9A-F]{4}(?:-[0-9A-F]{4}){3}\b|\b[A-Z]{2,6}-[EW]\d{2}\b"),
    "materiales": re.compile(r"\b(?:PLA|PETG|PVA)\b"),
    # Lotes de bobina: PLA-AZU-001
    "lotes": re.compile(r"\b(?:PLA|PETG|PVA)-[A-Z]{3}-\d{3,4}\b"),
    # Documentos de la planta: PM-IMP-05, OR-01...
    "codigos_doc_planta": re.compile(r"\b(?:PM|GA|FT|FM|NS|OR)-(?:[A-Z]+-)?\d{2,}\b"),
    # Puntos del plano: H2D1-VL, celdas V4-N2, ESPERA1, CARGA2
    "ubicaciones": re.compile(r"\bH2D\d-VL\b|\bV\d+-N\d+\b|\bESPERA\d\b|\bCARGA\d\b"),
    # Enlaces a otros capítulos del manual: (/manual/maquinas)
    "enlaces_internos": re.compile(r"\(/manual/([\w\-]+)\)"),
}

# "bambu-01 a bambu-06" -> se expande a las seis máquinas
RE_RANGO = re.compile(r"\b([a-z]+)-(\d{2}) a \1-(\d{2})\b")

# Campo de datos entre backticks: snake_case (nozzle_temp) o camelCase (processId)
RE_CAMPO = re.compile(r"`([a-z][a-z0-9]*(?:_[a-z0-9]+)+|[a-z]+[A-Z][A-Za-z0-9]*)`")

RE_LISTA = re.compile(r"^\s*(?:[-*+]|\d+\.)\s+")
# [La planta →](/manual/planta), o los dos seguidos: [← Anterior](...)[Siguiente →](...)
RE_NAVEGACION = re.compile(r"^(?:\[[^\]]*[→←][^\]]*\]\([^)]*\))+$")

TIPO_MAQUINA = {
    "bambu": "impresora", "dobot": "brazo", "tank": "cuba", "cinta": "cinta",
    "vision": "camara", "changer": "cambiador_herramientas", "charger": "cargador",
    "almacen": "almacen", "pv": "fotovoltaica", "hvac": "climatizacion",
    "lighting": "iluminacion", "ambient": "ambiente", "operario": "operario",
    "meter": "analizador_red", "mir": "robot_movil",
}

# Palabras vacías para las keywords. Sin ellas, en chunks cortos el TF-IDF
# saca "para", "cuando", "cada"... La última línea son palabras genéricas de
# la planta que salen en casi todos los ejemplos MQTT.
STOPWORDS = set("""
a al algo alguna algunas alguno algunos ante antes aqui asi aun bajo bien cada
casi como con contra cual cuales cuando cuanto de del desde donde dos el ella
ellas ello ellos en entre era eran es esa esas ese eso esos esta estan estas
este esto estos fue fueron ha han hasta hay la las le les lo los mas me mi
mientras mismo muy nada ni no nos o otra otras otro otros para pero poco por
porque puede pueden que quien se sea segun ser si sido siempre sin sino sobre
solo son su sus tambien tanto te tiene tienen todo todos toda todas tras un una
unas uno unos ya y vez veces hace hacer lleva llevan cuenta dan da dar sale
salen estado ver menos ahora luego entonces despues queda quedan sigue dice
dato datos ejemplo real mensaje tema caso factory events aviso avisos
""".split())


# ---------------------------------------------------------------------------
# Pequeñas funciones que usamos continuamente
# ---------------------------------------------------------------------------

def sin_tildes(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))


def slug(texto: str) -> str:
    """'Impresoras: bambu-01' -> 'impresoras-bambu-01'. Convertimos un titulo en id"""
    return re.sub(r"[^a-z0-9]+", "-", sin_tildes(texto).lower()).strip("-")


# Funciones para el tratado de tablas
def celdas(fila: str) -> list:
    """'| a | b |' -> ['a', 'b']"""
    return [c.strip() for c in fila.strip().strip("|").split("|")]


def fila(cs: list) -> str:
    """['a', 'b'] -> '| a | b |'. Sin el relleno de espacios del scrapper, que gasta mucho límite."""
    return "| " + " | ".join(cs) + " |"


# ---------------------------------------------------------------------------
# Lectura del markdown del scrapper
# ---------------------------------------------------------------------------

def leer_markdown(ruta_md: str) -> tuple:
    """
    Devuelve (contenido, front, offset):
      - front:  frontmatter YAML plano (clave: "valor"), leído con regex, sin PyYAML.
                Las listas (["a", "b"]) se devuelven como list.
      - offset: nº de líneas del frontmatter, para que los números de línea sean los del fichero.
    """
    with open(ruta_md, encoding="utf-8") as f:
        contenido = f.read()
    m = re.match(r"^---\n(.*?)\n---\n", contenido, re.S)
    front = {}
    for clave, valor in (re.findall(r"^(\w+):\s*(.*?)\s*$", m.group(1), re.M) if m else []):
        if valor.startswith("["):                    # lista JSON: codigos_hms, imagenes (wiki)
            try:
                front[clave] = json.loads(valor)
                continue
            except json.JSONDecodeError:
                pass
        front[clave] = valor[1:-1] if len(valor) > 1 and valor[0] == valor[-1] == '"' else valor
    offset = m.group(0).count("\n") if m else 0
    return contenido, front, offset


def ficheros_md(carpeta: str, recursivo: bool = False) -> list:
    """Rutas de los .md de una carpeta (y sus subcarpetas si recursivo=True)."""
    if not recursivo:
        return [os.path.join(carpeta, f) for f in os.listdir(carpeta) if f.endswith(".md")]
    return [os.path.join(d, f) for d, _, fs in os.walk(carpeta) for f in fs if f.endswith(".md")]


# Línea del índice de documentos: "- [PM-IMP-01 · Desatasco del extrusor](/documentos/pm-imp-01): Qué hacer..."
RE_INDICE_DOCUMENTOS = re.compile(r"^- \[(.+?) · (.+?)\]\(/documentos/([\w\-]+)\):\s*(.*)$")


def leer_indice_documentos() -> dict:
    """
    documentos/index.md -> {doc_id: {codigo, titulo, categoria, descripcion, orden}}.
    Lo usan los documentos (su metadata) y los partes (/documentos/pm-imp-01 -> PM-IMP-01).
    Si aún no se han scrapeado los documentos, solo lleva el propio índice.
    """
    indice, categoria = {"index": {"codigo": "", "categoria": "", "orden": 0}}, ""
    ruta = os.path.join(DIR_SCRAPPER, "documentos", "index.md")
    if not os.path.exists(ruta):
        return indice
    with open(ruta, encoding="utf-8") as f:
        for linea in f:
            if linea.startswith("## "):
                categoria = linea[3:].strip()
            elif m := RE_INDICE_DOCUMENTOS.match(linea.strip()):
                codigo, titulo, doc_id, descripcion = m.groups()
                indice[doc_id] = {"codigo": codigo, "titulo": titulo, "categoria": categoria,
                                  "descripcion": descripcion, "orden": len(indice)}
    return indice


# ---------------------------------------------------------------------------
# Bloques
#
# Todos los bloques tienen la misma forma:  caption + cabeza + lineas + pie
#   - texto/lista: cabeza y pie vacíos, lineas = líneas del párrafo
#   - tabla:       cabeza = fila de títulos + separador, lineas = filas
#   - codigo:      cabeza = "```json", lineas = líneas del código, pie = "```"
# Así, para partir un bloque grande basta con repartir sus `lineas` en grupos
# y repetir caption + cabeza + pie en cada trozo.
# ---------------------------------------------------------------------------

def texto_bloque(b: dict, lineas: list = None) -> str:
    """Texto del bloque (opcionalmente con otras líneas, para probar si caben)."""
    lineas = b["lineas"] if lineas is None else lineas
    cuerpo = "\n".join(x for x in [b["cabeza"], *lineas, b["pie"]] if x)
    return f"{b['caption']}\n\n{cuerpo}" if b["caption"] else cuerpo


def extraer_bloques(lineas: list) -> list:
    """Convierte las líneas (num, texto) de una sección en bloques."""
    bloques, i, n = [], 0, len(lineas)

    while i < n:
        num, linea = lineas[i]
        limpia = linea.strip()
        inicio = i

        if not limpia:                                   # línea vacía: separador
            i += 1
            continue

        if limpia.startswith("```"):                     # código: hasta el ``` de cierre
            i += 1
            while i < n and not lineas[i][1].strip().startswith("```"):
                i += 1
            b = {"tipo": "codigo", "cabeza": limpia, "pie": "```",
                 "lineas": [x for _, x in lineas[inicio + 1:i]]}
            i += 1

        elif limpia.startswith("|"):                     # tabla: líneas seguidas con '|'
            while i < n and lineas[i][1].strip().startswith("|"):
                i += 1
            filas = [celdas(x) for _, x in lineas[inicio:i]]
            columnas = filas[0]                          # filas[1] es el separador |---|
            b = {"tipo": "tabla", "columnas": columnas, "pie": "",
                 "cabeza": fila(columnas) + "\n|" + "---|" * len(columnas),
                 "lineas": [fila(f) for f in filas[2:]]}

        else:                                            # párrafo o lista
            while i < n and lineas[i][1].strip() and not lineas[i][1].strip().startswith(("|", "```")):
                i += 1
            texto = [x.rstrip() for _, x in lineas[inicio:i]]
            if all(RE_NAVEGACION.match(x.strip()) for x in texto):
                continue                                 # enlace "siguiente capítulo →": fuera
            b = {"tipo": "lista" if RE_LISTA.match(texto[0]) else "texto",
                 "cabeza": "", "pie": "", "lineas": texto}

        b.update(caption="", inicio=num, fin=lineas[min(i, n) - 1][0])
        bloques.append(b)

    return pegar_captions(bloques)


def pegar_captions(bloques: list) -> list:
    """
    Los párrafos cortos justo antes de una tabla o un código son su caption
    ('Telemetría de las impresoras...', 'Ejemplo real de un mensaje del tema...:').
    Se pegan al bloque para que no acaben en otro chunk y se repitan en cada
    trozo si la tabla se parte.
    """
    salida = []
    for b in bloques:
        if b["tipo"] in ("tabla", "codigo"):
            while (salida and salida[-1]["tipo"] == "texto"
                   and len(texto_bloque(salida[-1])) + len(b["caption"]) <= MAX_CAPTION):
                previo = salida.pop()
                b["caption"] = (texto_bloque(previo) + "\n\n" + b["caption"]).strip()
                b["inicio"] = previo["inicio"]
        salida.append(b)
    return salida


def dividir_bloque(b: dict, max_chars: int, una_por_trozo: bool = False) -> list:
    """
    Si el bloque no cabe, reparte sus líneas en trozos que sí quepan.
    Cada trozo conserva caption + cabeza + pie (una tabla repite sus títulos;
    un código vuelve a abrir y cerrar el ```).
    una_por_trozo=True pone una sola línea por trozo (glosarios, tablas de alarmas).
    """
    if not una_por_trozo and len(texto_bloque(b)) <= max_chars:
        return [b]

    # Una línea que ella sola no cabe (p. ej. un "text" muy largo de un JSON)
    # se corta a pelo, para respetar siempre el límite.
    ancho = max_chars - len(texto_bloque(b, [])) - 1
    lineas = [l[i:i + ancho] for l in b["lineas"] for i in range(0, max(len(l), 1), ancho)]

    trozos = [[]]
    for linea in lineas:
        if trozos[-1] and (una_por_trozo or len(texto_bloque(b, trozos[-1] + [linea])) > max_chars):
            trozos.append([])
        trozos[-1].append(linea)
    return [{**b, "lineas": t} for t in trozos]


def empaquetar(bloques: list, max_chars: int) -> list:
    """Junta bloques consecutivos en chunks (listas de bloques) sin pasar del límite."""
    chunks, tam = [[]], 0
    for b in bloques:
        largo = len(texto_bloque(b)) + 2                 # +2 por el '\n\n' que los une
        if chunks[-1] and tam + largo > max_chars:
            chunks.append([])
            tam = 0
        chunks[-1].append(b)
        tam += largo
    return chunks


def agrupar(bloques, aparte=None, max_chars: int = MAX_CARACTERES) -> list:
    """
    Como empaquetar(), pero hay bloques que van en sus propios chunks (una fila de
    alarma, una orden de mantenimiento...). aparte(b) devuelve los grupos de ese
    bloque, o None si se empaqueta con los demás.
    """
    grupos, pendientes = [], []
    for b in bloques:
        propios = aparte(b) if aparte else None
        if propios is None:
            pendientes += dividir_bloque(b, max_chars)
        else:
            grupos += empaquetar(pendientes, max_chars) if pendientes else []
            grupos += propios
            pendientes = []
    return grupos + (empaquetar(pendientes, max_chars) if pendientes else [])


# ---------------------------------------------------------------------------
# Secciones (por cabeceras markdown)
# ---------------------------------------------------------------------------

def dividir_en_secciones(lineas: list, offset: int) -> list:
    """
    Abre una sección en cada cabecera '#' (las de dentro de ``` no cuentan).
    Cada sección: pila de (nivel, título) desde el h1 y sus líneas (num, texto).
    """
    secciones, pila, actual, en_codigo = [], [], [], False

    for i, linea in enumerate(lineas, start=offset + 1):
        if linea.strip().startswith("```"):
            en_codigo = not en_codigo
        m = None if en_codigo else re.match(r"^(#{1,6})\s+(.*)$", linea)

        if not m:
            actual.append((i, linea))
            continue

        if pila and any(t.strip() for _, t in actual):
            secciones.append({"pila": list(pila), "lineas": actual})
        actual = []

        nivel = len(m.group(1))
        titulo = m.group(2).split("{")[0].strip().replace("\\_", "_")
        while pila and pila[-1][0] >= nivel:            # quitar niveles iguales o más profundos
            pila.pop()
        pila.append((nivel, titulo))

    if pila and any(t.strip() for _, t in actual):
        secciones.append({"pila": list(pila), "lineas": actual})
    return secciones


# ---------------------------------------------------------------------------
# Metadata
# ---------------------------------------------------------------------------

def campos_comunes(titulos: list, ruta: str, nivel: int, grupo: list, texto: str,
                   parte: int, total_partes: int, url: str = None, n_titulos: int = 3) -> dict:
    """
    Campos que llevan los chunks de todas las fuentes: estructura (h1..hN, sección,
    ruta, parte, líneas) y tipo de contenido. Con url, también el anchor de la sección.
    Cada chunker añade luego los suyos.
    """
    seccion = titulos[-1]
    tablas = [b for b in grupo if b["tipo"] == "tabla"]
    campos = {f"h{i}": titulos[i - 1] if len(titulos) >= i else "" for i in range(1, n_titulos + 1)}
    campos.update(seccion=seccion, ruta=ruta, nivel=nivel)
    if url is not None:
        campos.update(anchor=slug(seccion), url_seccion=f"{url}#{slug(seccion)}")
    campos.update({
        "parte": parte,
        "total_partes": total_partes,
        "linea_inicio": grupo[0]["inicio"],
        "linea_fin": grupo[-1]["fin"],
        "n_caracteres": len(texto),
        "tipo_contenido": tipo_contenido(grupo),
        "tiene_tabla": bool(tablas),
        "captions": [b["caption"] for b in grupo if b["caption"]],
        "columnas_tabla": list(dict.fromkeys(c for t in tablas for c in t["columnas"])),
    })
    return campos


def columna(b: dict, nombre: str) -> list:
    """Valores de la columna de una tabla cuyo título empieza por `nombre`."""
    for idx, col in enumerate(b.get("columnas", [])):
        if col.startswith(nombre):
            return [celdas(l)[idx].strip("`") for l in b["lineas"]]
    return []


def extraer_entidades(texto: str, bloques: list) -> dict:
    """
    Entidades por regex. `texto` incluye la ruta de cabeceras, así que un chunk
    bajo 'Impresoras: bambu-01 a bambu-06' queda etiquetado con las seis.
    """
    ent = {campo: re_.findall(texto) for campo, re_ in ENTIDADES.items()}

    for prefijo, desde, hasta in RE_RANGO.findall(texto):
        ent["maquinas"] += [f"{prefijo}-{n:02d}" for n in range(int(desde), int(hasta) + 1)]

    # Columnas concretas de las tablas de alarmas y de telemetría
    tablas = [b for b in bloques if b["tipo"] == "tabla"]
    ent["codigos_alarma"] += [c for t in tablas for c in columna(t, "Código (code)")]
    ent["claves_alarma"] = [c for t in tablas for c in columna(t, "Clave (alarm)")]
    ent["unidades"] = [u for t in tablas for u in columna(t, "Unidad") if u != "-"]
    ent["campos_datos"] = [c for c in RE_CAMPO.findall(texto) if c not in ent["claves_alarma"]]
    ent["tipos_maquina"] = [TIPO_MAQUINA[m.split("-")[0]] for m in ent["maquinas"]]

    return {campo: sorted(set(valores)) for campo, valores in ent.items()}


def tipo_contenido(bloques: list) -> str:
    """texto | lista | tabla | json_ejemplo | codigo | mixto"""
    tipos = {("json_ejemplo" if b["cabeza"] == "```json" else "codigo") if b["tipo"] == "codigo"
             else b["tipo"] for b in bloques}
    return tipos.pop() if len(tipos) == 1 else "mixto"


def enlazar_vecinos(chunks: list) -> None:
    """Vecinos dentro del documento (prev_id / next_id), para ampliar contexto al recuperar."""
    for i, c in enumerate(chunks):
        c["prev_id"] = chunks[i - 1]["chunk_id"] if i > 0 else None
        c["next_id"] = chunks[i + 1]["chunk_id"] if i + 1 < len(chunks) else None


# ---------------------------------------------------------------------------
# Keywords: las palabras que mejor distinguen a cada chunk.
# Puntúa más si se repite mucho en el chunk, y menos si aparece en muchos chunks.
# ---------------------------------------------------------------------------

def tokenizar(texto: str) -> list:
    """Minúsculas, sin tildes, 4+ letras, sin stopwords. Mantiene identificadores (nozzle_2_temp)."""
    palabras = re.findall(r"[a-zñ][a-zñ0-9_]{3,}", sin_tildes(texto.lower()))
    return [p.strip("_") for p in palabras if p.strip("_") not in STOPWORDS]


def calcular_keywords(chunks: list) -> None:
    """
    TF  = frecuencia de la palabra en el chunk / palabras del chunk
    IDF = log(nº chunks / nº chunks donde aparece) + 1
    Salen las palabras propias de cada chunk, no las que están en todos.
    Los bloques de código no cuentan (UUIDs y fechas meten ruido) y el título
    de la sección cuenta doble.
    """
    docs = [Counter(tokenizar(re.sub(r"```.*?```", "", c["texto_completo"], flags=re.S))
                    + tokenizar(c["seccion"])) for c in chunks]
    df = Counter(w for d in docs for w in d)

    for c, d in zip(chunks, docs):
        total = sum(d.values()) or 1
        puntos = {w: n / total * (math.log(len(docs) / df[w]) + 1) for w, n in d.items()}
        c["keywords"] = [w for w, _ in sorted(puntos.items(), key=lambda x: (-x[1], x[0]))[:N_KEYWORDS]]


# ---------------------------------------------------------------------------
# Salida
# ---------------------------------------------------------------------------

def guardar_jsonl(chunks: list, salida: str) -> None:
    """Una línea JSON por chunk, y un resumen por pantalla."""
    os.makedirs(os.path.dirname(salida), exist_ok=True)
    with open(salida, "w", encoding="utf-8") as f:
        f.writelines(json.dumps(c, ensure_ascii=False) + "\n" for c in chunks)

    print(f"{len(chunks)} chunks -> {salida}")
    for c in chunks:
        print(f"- {c['ruta']} [{c['parte']}/{c['total_partes']}] "
              f"({c['n_caracteres']} car., {c['tipo_contenido']}) kw={c['keywords'][:4]}")


def procesar(ficheros: list, chunks_de, salida: str) -> list:
    """El main de cada chunker: chunks de cada fichero (en orden), keywords y JSONL."""
    chunks = [c for f in ficheros for c in chunks_de(f)]
    calcular_keywords(chunks)
    guardar_jsonl(chunks, salida)
    return chunks
