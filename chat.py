"""
Chatbot del RAG para el usuario: servidor web + interfaz (chat.html).

Las URLs no las escribe el LLM: el servidor devuelve aparte las páginas de las
fuentes y las imágenes (las fotos de la wiki de Bambu Lab) de los fragmentos que cita
la respuesta, y la interfaz las enseña debajo.

Solo usa la librería estándar para el servidor web (http.server): no hace falta
instalar nada aparte de las dependencias del proyecto.
"""

import json
import logging
import os
import re
import sys
import threading
import uuid
import warnings
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

RAIZ = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(RAIZ, "src", "chat"))
sys.path.insert(0, os.path.join(RAIZ, "src", "indexacion"))

from herramientas_chat import (  # noqa: E402
    ABSTENCION, EMBEDDING_CHAT, LLM_CHAT, PROMPT, SISTEMA, TOP_K_CHAT, chunks_por_id,
    es_abstencion, fuente_chunk, preguntar_llm, recuperar,
)
from elasticsearch import ApiError, Elasticsearch  # noqa: E402
from herramientas_indexacion import (  # noqa: E402
    ES_CA_CERT, ES_URL, ES_VERIFY_CERTS, cargar_modelo, conectar_es, nombre_indice,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("chat")

HOST = os.getenv("CHAT_HOST", "0.0.0.0")
PUERTO = int(os.getenv("CHAT_PUERTO", "8501"))   # dentro del contenedor; fuera lo fija el compose
MAX_TOKENS_CHAT = int(os.getenv("CHAT_MAX_TOKENS", "1000"))   # una lista de 20 tareas ~ 600
MAX_IMAGENES = int(os.getenv("CHAT_MAX_IMAGENES", "6"))   # hay páginas con 50 fotos
MAX_HISTORIAL = int(os.getenv("CHAT_MAX_HISTORIAL", "6"))   # mensajes previos que ve el LLM (3 turnos)
MAX_CARACTERES_MENSAJE = 2000   # una respuesta larga del historial no se come el contexto
HTML = os.path.join(RAIZ, "chat.html")
INDICE_HISTORIAL = os.getenv("ES_INDICE_HISTORIAL", "historial-chat")   # la key solo vale para historial-chat*
MAX_CONVERSACIONES = int(os.getenv("CHAT_MAX_CONVERSACIONES", "50"))      # las que se listan en la barra lateral

# Instrucción extra del chat: que devuelva las imágenes de los fragmentos que use
PROMPT_CHAT = PROMPT + (
    "\n- No escribas URLs ni enlaces: las fuentes y las imágenes se enseñan aparte; basta con citar [n].\n"
    "- Si la pregunta pide una lista (tareas, órdenes, pedidos...), da todos los elementos "
    "que aparezcan en los fragmentos, uno por línea, sin resumirlos en un número.\n"
    "- Si la pregunta pide un número, un total o un porcentaje, responde con la cifra del "
    "resumen de los partes, no con la lista de elementos. Los porcentajes y totales ya vienen "
    "calculados: cópialos tal cual, no hagas tú las cuentas. Di de qué día o días es la cifra."
)

ES = None
ES_HISTORIAL = None   # otra conexión: la key del historial (ES_API_KEY_HISTORIAL) solo ve historial-chat*
MODELO = None
# El modelo de embeddings no es seguro entre hilos: una búsqueda cada vez
BLOQUEO_EMBEDDING = threading.Lock()


# ---------------------------------------------------------------------------
# RAG
# ---------------------------------------------------------------------------

def cargar_fragmentos(ids: list) -> list:
    """Los chunks recuperados, de los JSONL locales y, si falta alguno, de Elasticsearch."""
    locales = chunks_por_id()
    faltan = [cid for cid in ids if cid not in locales]
    remotos = {}
    if faltan:
        r = ES.mget(index=nombre_indice(EMBEDDING_CHAT), ids=faltan,
                    source_excludes=["embedding"])
        remotos = {d["_id"]: d["_source"] for d in r["docs"] if d.get("found")}
    return [c for cid in ids if (c := locales.get(cid) or remotos.get(cid))]


# ---------------------------------------------------------------------------
# URLs: el LLM no escribe ninguna. Las páginas de las fuentes y las imágenes las
# manda el servidor aparte (fuentes, imagenes), así que en el texto sobran: el LLM
# las copiaba, las cortaba o se las inventaba (https://manual/datos). Se le quitan
# del contexto y, si aun así pone alguna, se borra de la respuesta.
# ---------------------------------------------------------------------------

RE_ENLACE_MD = re.compile(r"!?\[([^\]]*)\]\([^)\s]*\)")    # [texto](url) -> texto
RE_URL = re.compile(r"https?://[^\s<>()\[\]\"'`]+")


def quitar_urls(texto: str) -> str:
    """Quita enlaces y URLs del texto, y lo que queda de una línea que solo era una URL."""
    partes = re.split(r"(```.*?```)", texto, flags=re.S)   # los bloques de código no se tocan
    for i in range(0, len(partes), 2):
        t = RE_URL.sub("", RE_ENLACE_MD.sub(r"\1", partes[i]))
        t = re.sub(r"(?im)^[ \t]*(?:[-*•][ \t]*)?(?:fuente|enlace|url|ver|más información)?[ \t]*:?[ \t]*$", "", t)
        partes[i] = re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+\n", "\n", t))
    return "".join(partes).strip()


def contexto_llm(fragmentos: list) -> str:
    """Los fragmentos numerados [1]..[k] con su fuente, sin URLs (ver arriba)."""
    return "\n\n".join(
        f"[{n}] ({fuente_chunk(c)})\n{quitar_urls(c.get('texto_completo') or c.get('texto') or '')}"
        for n, c in enumerate(fragmentos, start=1))


# ---------------------------------------------------------------------------
# Preguntas de "todas las tareas de un día"
#
# El top-5 no sirve para listar: cada orden de mantenimiento (OM-xxxxx) de un parte
# va en su propio chunk, y un día tiene 20 o más. Si la pregunta lleva una fecha y
# habla de tareas / mantenimiento, se piden a Elasticsearch TODAS las órdenes de ese
# día (campos fecha y es_parte_mantenimiento) y van al LLM como un solo fragmento,
# una línea por orden.
# ---------------------------------------------------------------------------

MESES = {m: i for i, m in enumerate(
    ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
     "septiembre", "octubre", "noviembre", "diciembre"], start=1)}
RE_FECHA_ISO = re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b")
RE_FECHA_BARRAS = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")
RE_FECHA_TEXTO = re.compile(r"\b(\d{1,2}) de (" + "|".join(MESES) + r")(?: de (\d{4}))?", re.I)
RE_PIDE_MANTENIMIENTO = re.compile(
    r"\btareas?\b|mantenimiento|\b[oó]rden(es)?\b|\bOM\b|intervenci|operari|reparaci", re.I)
RE_TAREA = re.compile(r"\*\*Tarea:\*\*\s*(.+?)\s*(?:\(`|·|$)")


def fecha_de_la_pregunta(pregunta: str):
    """'AAAA-MM-DD' de la fecha que nombra la pregunta (ISO, 18/11/2026, 18 de noviembre, hoy, ayer)."""
    hoy = date.today()
    try:
        if m := RE_FECHA_ISO.search(pregunta):
            return date(int(m[1]), int(m[2]), int(m[3])).isoformat()
        if m := RE_FECHA_BARRAS.search(pregunta):
            return date(int(m[3]), int(m[2]), int(m[1])).isoformat()
        if m := RE_FECHA_TEXTO.search(pregunta):
            return date(int(m[3] or hoy.year), MESES[m[2].lower()], int(m[1])).isoformat()
    except ValueError:            # 31 de febrero y similares
        return None
    texto = pregunta.lower()
    for palabra, dias in (("anteayer", 2), ("antes de ayer", 2), ("ayer", 1), ("hoy", 0)):
        if re.search(rf"\b{palabra}\b", texto):
            return (hoy - timedelta(days=dias)).isoformat()
    return None


def mantenimiento_del_dia(fecha: str):
    """Todas las órdenes de mantenimiento del parte de ese día, como un fragmento; None si no hay."""
    r = ES.search(
        index=nombre_indice(EMBEDDING_CHAT), size=1000,
        source=["orden_mantenimiento", "texto", "hora_fin", "maquina_om", "tarea_om", "clase_om",
                "duracion_min", "titulo_doc", "url", "url_seccion", "doc_id"],
        query={"bool": {"filter": [{"term": {"fecha": fecha}},
                                   {"term": {"es_parte_mantenimiento": True}}]}})
    ordenes = {}
    for h in r["hits"]["hits"]:      # una OM larga va en varios chunks: la ficha se repite
        ordenes.setdefault(h["_source"].get("orden_mantenimiento"), h["_source"])
    if not ordenes:
        return None
    lineas = []
    for om, s in sorted(ordenes.items(), key=lambda x: x[1].get("hora_fin") or ""):
        tarea = (m[1] if (m := RE_TAREA.search(s.get("texto") or "")) else s.get("tarea_om")) or "?"
        lineas.append(f"- {s.get('hora_fin', '')} · {om} · {s.get('maquina_om', '')} · {tarea} · "
                      f"{s.get('clase_om', '')} · {s.get('duracion_min', '?')} min")
    s = next(iter(ordenes.values()))
    titulo = s.get("titulo_doc") or f"Parte del {fecha}"
    return {
        "doc_id": s.get("doc_id"), "fecha": fecha, "titulo_doc": titulo,
        "ruta": f"{titulo} > Mantenimiento > Partes de mantenimiento",
        "url_seccion": s.get("url_seccion") or s.get("url"),
        "texto": (f"Órdenes de mantenimiento acabadas por el operario el {fecha} "
                  f"({len(lineas)} en total). Hora de fin · orden · máquina · tarea · clase · "
                  f"duración:\n" + "\n".join(lineas)),
    }


# ---------------------------------------------------------------------------
# Preguntas de cifras: "¿cuántas piezas KO?", "porcentaje de KO", "total de pedidos"...
#
# Las cifras del día están en la sección Resumen de cada parte (piezas impresas, KO,
# pedidos, alarmas, energía...), pero la búsqueda semántica prefiere las tablas de
# detalle (una fila por pieza KO) y el LLM acaba listando IDs. Si la pregunta pide una
# cifra, se mete en el contexto el Resumen del día que nombra; si no nombra ninguno,
# la suma de todos los partes. Los porcentajes los calcula Python: el LLM solo los copia.
# ---------------------------------------------------------------------------

RE_PIDE_CANTIDAD = re.compile(
    r"n[uú]mero|cu[aá]nt[oa]s?\b|porcentaje|%|\btotal|resumen|\bratio|\btasa|\bmedia\b|"
    r"promedio|\bcifras?\b|cantidad|\bsuma", re.I)
RE_TEMA_RESUMEN = re.compile(
    r"pieza|\bko\b|\bok\b|impres|estropead|defectu|fallid|calidad|c[aá]mara|pedido|conjunto|"
    r"alarma|energ[ií]a|\bcoste|kwh|unidades|almac[eé]n|producci|fabricad|tareas?\b|operario", re.I)
RE_FILA_RESUMEN = re.compile(r"^\|\s*([^|]+?)\s*\|\s*([-\d.,]+)\s*\|\s*([^|]*?)\s*\|\s*$", re.M)

# Filas del Resumen que se usan para los porcentajes
KO, MEDIDAS = "Piezas KO en la cámara", "Piezas medidas por la cámara"
IMPRESAS, ESTROPEADAS = "Piezas impresas", "Impresiones estropeadas"
RECIBIDOS, EXPEDIDOS = "Pedidos recibidos", "Pedidos expedidos por el muelle"


def numero_es(texto: str) -> float:
    """'265,8' -> 265.8; '1.234' -> 1234 (punto de miles, coma decimal)."""
    texto = texto.strip()
    if re.fullmatch(r"-?\d{1,3}(\.\d{3})+(,\d+)?", texto):
        texto = texto.replace(".", "")
    return float(texto.replace(",", "."))


def formato_es(valor: float, decimales: int = 2) -> str:
    """1234.5 -> '1.234,5' (sin ceros sobrantes: 265.8 -> '265,8', no '265,80')."""
    if float(valor).is_integer():
        decimales = 0
    t = f"{valor:,.{decimales}f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return t.rstrip("0").rstrip(",") if "," in t else t


def porcentaje(parte: float, total: float) -> str:
    return f"{formato_es(100 * parte / total)} % ({formato_es(parte)} de {formato_es(total)})" if total else "sin datos"


def leer_resumen(texto: str) -> dict:
    """Tabla 'Qué | Cuánto | Unidad' del Resumen -> {qué: (valor, unidad)}."""
    filas = {}
    for que, cuanto, unidad in RE_FILA_RESUMEN.findall(texto or ""):
        try:
            filas[que] = (numero_es(cuanto), unidad)
        except ValueError:
            continue    # la fila de cabecera y las de separación
    return filas


def lineas_porcentajes(filas: dict) -> list:
    v = {k: x[0] for k, x in filas.items()}
    lineas = []
    if MEDIDAS in v and KO in v:
        lineas.append(f"- Porcentaje de piezas KO (KO / medidas por la cámara): {porcentaje(v[KO], v[MEDIDAS])}")
        lineas.append(f"- Porcentaje de piezas OK: {porcentaje(v[MEDIDAS] - v[KO], v[MEDIDAS])}")
    if IMPRESAS in v and ESTROPEADAS in v:
        intentos = v[IMPRESAS] + v[ESTROPEADAS]
        lineas.append(f"- Porcentaje de impresiones estropeadas (estropeadas / (impresas + estropeadas)): "
                      f"{porcentaje(v[ESTROPEADAS], intentos)}")
    if RECIBIDOS in v and EXPEDIDOS in v:
        lineas.append(f"- Pedidos expedidos respecto a los recibidos: {porcentaje(v[EXPEDIDOS], v[RECIBIDOS])}")
    return lineas


def resumen_de_partes(fecha=None):
    """
    El Resumen del parte de ese día, o la suma de los de todos los días si no hay fecha,
    con los porcentajes ya calculados, como un fragmento. None si no hay resúmenes.
    """
    filtros = [{"wildcard": {"ruta.keyword": "Parte del * > Resumen"}}]
    if fecha:
        filtros.append({"term": {"fecha": fecha}})
    r = ES.search(index=nombre_indice(EMBEDDING_CHAT), size=1000, sort=[{"fecha": "asc"}],
                  source=["texto", "fecha", "estado_parte", "titulo_doc", "url", "url_seccion", "doc_id"],
                  query={"bool": {"filter": filtros}})
    dias = {}
    for h in r["hits"]["hits"]:   # un parte por día; si hubiera duplicados, vale el primero
        s = h["_source"]
        if (filas := leer_resumen(s.get("texto"))) and s.get("fecha") not in dias:
            dias[s.get("fecha")] = (s, filas)
    if not dias:
        return None

    if fecha:
        s, filas = dias[fecha]
        titulo = s.get("titulo_doc") or f"Parte del {fecha}"
        abierto = " (parte del día en curso, aún abierto: las cifras pueden cambiar)" \
            if s.get("estado_parte") == "abierto" else ""
        texto = (f"Resumen del {fecha}{abierto}:\n"
                 + "\n".join(f"- {q}: {formato_es(v)} {u}" for q, (v, u) in filas.items())
                 + "\nCalculado a partir del resumen:\n" + "\n".join(lineas_porcentajes(filas)))
        return {"doc_id": s.get("doc_id"), "fecha": fecha, "titulo_doc": titulo,
                "ruta": f"{titulo} > Resumen", "url_seccion": s.get("url_seccion") or s.get("url"),
                "texto": texto, "es_resumen_partes": True}

    # Sin fecha: suma de todos los partes, y una línea por día con lo de calidad
    totales = {}
    for _, filas in dias.values():
        for q, (v, u) in filas.items():
            total, _u = totales.get(q, (0.0, u))
            totales[q] = (total + v, u)
    fechas = sorted(dias)
    abiertos = [f for f in fechas if dias[f][0].get("estado_parte") == "abierto"]
    nota = f" El parte del {', '.join(abiertos)} aún está abierto: sus cifras pueden cambiar." if abiertos else ""
    por_dia = []
    for f in fechas:
        v = {k: x[0] for k, x in dias[f][1].items()}
        por_dia.append(f"- {f}: {formato_es(v.get(IMPRESAS, 0))} impresas, "
                       f"{formato_es(v.get(ESTROPEADAS, 0))} estropeadas, "
                       f"{formato_es(v.get(MEDIDAS, 0))} medidas, {formato_es(v.get(KO, 0))} KO "
                       f"({porcentaje(v.get(KO, 0), v.get(MEDIDAS, 0)).split(' (')[0]} KO)")
    texto = (f"Suma de los resúmenes de todos los partes: {len(fechas)} días, del {fechas[0]} "
             f"al {fechas[-1]}.{nota}\n"
             + "\n".join(f"- {q} (total): {formato_es(v)} {u}" for q, (v, u) in totales.items())
             + "\nCalculado a partir de los totales:\n" + "\n".join(lineas_porcentajes(totales))
             + "\nCalidad por día:\n" + "\n".join(por_dia))
    return {"doc_id": "resumen-partes", "titulo_doc": "Resumen de todos los partes",
            "ruta": f"Partes del {fechas[0]} al {fechas[-1]} > Resumen (suma)",
            "url_seccion": "", "texto": texto, "es_resumen_partes": True}


# ---------------------------------------------------------------------------
# Memoria de la conversación
#
# Las conversaciones se guardan en Elasticsearch (ver "Historial" más abajo) y el
# navegador, con cada pregunta, manda los últimos mensajes de la que tiene abierta. Una pregunta de seguimiento ("¿y cómo se arregla?") no sirve
# para buscar en Elasticsearch: el LLM la reescribe antes como una pregunta autónoma.
# ---------------------------------------------------------------------------

PROMPT_REESCRIBIR = (
    "Conversación hasta ahora:\n\n{historial}\n\n"
    "Nueva pregunta del operario: {pregunta}\n\n"
    "Reescribe la nueva pregunta para que se entienda sola, sin la conversación: "
    "sustituye las referencias (eso, esa máquina, el código anterior, y cómo...) por lo que "
    "nombran, con códigos, máquinas y fechas exactos. Si ya se entiende sola, devuélvela igual. "
    "Responde SOLO con la pregunta reescrita, en español, sin comillas ni explicaciones."
)


def limpiar_historial(historial) -> list:
    """[{rol: usuario|asistente, texto}] del navegador -> los últimos CHAT_MAX_HISTORIAL, validados."""
    if not isinstance(historial, list):
        return []
    limpio = []
    for m in historial:
        if isinstance(m, dict) and m.get("rol") in ("usuario", "asistente") and isinstance(m.get("texto"), str):
            texto = m["texto"].strip()[:MAX_CARACTERES_MENSAJE]
            if texto:
                limpio.append({"rol": m["rol"], "texto": texto})
    return limpio[-MAX_HISTORIAL:]


def sin_citas(texto: str) -> str:
    """Las [n] de respuestas anteriores apuntan a otros fragmentos: fuera, o confunden al LLM."""
    return re.sub(r"\s*\[\d+(?:\s*,\s*\d+)*\]", "", texto)


def reescribir_pregunta(pregunta: str, historial: list) -> tuple:
    """(pregunta autónoma, segundos). Sin historial, o si falla, la pregunta tal cual."""
    if not historial:
        return pregunta, 0.0
    texto = "\n".join(f"{'Operario' if m['rol'] == 'usuario' else 'Asistente'}: {sin_citas(m['texto'])}"
                      for m in historial)
    try:
        r = preguntar_llm(LLM_CHAT, [{"role": "user", "content": PROMPT_REESCRIBIR.format(
            historial=texto, pregunta=pregunta)}], max_tokens=120)
    except Exception:  # noqa: BLE001 - sin reescritura se responde igual
        log.exception("No se pudo reescribir la pregunta")
        return pregunta, 0.0
    nueva = (r["respuesta"] or "").strip().strip('"«»').splitlines()
    nueva = nueva[0].strip() if nueva else ""
    return (nueva if 3 <= len(nueva) <= 500 else pregunta), r["segundos"]


def responder(pregunta: str, historial: list = None) -> dict:
    historial = historial or []
    busqueda, segundos_reescritura = reescribir_pregunta(pregunta, historial)
    if busqueda != pregunta:
        log.info("Pregunta reescrita: %s", busqueda)
    with BLOQUEO_EMBEDDING:
        recuperados = recuperar(ES, MODELO, [busqueda], TOP_K_CHAT, detalle=True)[0]
    puntuaciones = {d["id"]: d for d in recuperados}
    fragmentos = cargar_fragmentos([d["id"] for d in recuperados])

    fecha = fecha_de_la_pregunta(busqueda) if RE_PIDE_MANTENIMIENTO.search(busqueda) else None
    if fecha and (lista := mantenimiento_del_dia(fecha)):
        # La lista va la primera; de los demás, fuera las OM de ese día (ya están en ella)
        otros = [c for c in fragmentos
                 if not (c.get("es_parte_mantenimiento") and c.get("fecha") == fecha)]
        fragmentos = [lista] + otros[:TOP_K_CHAT - 1]
        n_ordenes = lista["texto"].count("\n- ")
        log.info("Mantenimiento del %s: %d órdenes en el contexto", fecha, n_ordenes)
    else:
        n_ordenes = 0

    # Pide una cifra (número, total, porcentaje...): el Resumen del día, o la suma de todos
    if RE_PIDE_CANTIDAD.search(busqueda) and RE_TEMA_RESUMEN.search(busqueda):
        dia = fecha_de_la_pregunta(busqueda)
        if resumen := resumen_de_partes(dia):
            # Sin fecha la suma ya lleva todos los días: fuera los Resumen sueltos
            otros = [c for c in fragmentos if not c.get("es_resumen_partes") and
                     not (c.get("ruta", "").endswith("> Resumen") and (not dia or c.get("fecha") == dia))]
            fragmentos = [resumen] + otros[:TOP_K_CHAT - 1]
            log.info("Cifras: resumen %s en el contexto", dia or "de todos los partes")
    contexto = contexto_llm(fragmentos)
    # La conversación anterior va como turnos previos; los fragmentos, solo en la pregunta actual
    pregunta_llm = pregunta if busqueda == pregunta else f"{pregunta}\n(Es decir: {busqueda})"
    mensajes_chat = [
        {"role": "system", "content": SISTEMA},
        *({"role": "user" if m["rol"] == "usuario" else "assistant", "content": sin_citas(m["texto"])}
          for m in historial),
        {"role": "user", "content": PROMPT_CHAT.format(contexto=contexto, pregunta=pregunta_llm)},
    ]
    # Una lista larga necesita más salida: ~60 tokens por orden (hay días con más de 100)
    max_tokens = max(MAX_TOKENS_CHAT, 200 + 60 * n_ordenes)
    r = preguntar_llm(LLM_CHAT, mensajes_chat, max_tokens=max_tokens)
    respuesta = quitar_urls(r["respuesta"] or "") or ABSTENCION
    fuentes = fuentes_de_la_respuesta(respuesta, fragmentos, puntuaciones)
    return {"respuesta": respuesta, "fuentes": fuentes,
            "imagenes": imagenes_de_la_respuesta(respuesta, fragmentos),
            "segundos": round(r["segundos"] + segundos_reescritura, 3), "modelo": LLM_CHAT,
            "pregunta_busqueda": busqueda}


_PAGINAS = None


def paginas_wiki() -> tuple:
    """(doc_id -> chunks de esa página, código de alarma -> doc_id de su página), una vez."""
    global _PAGINAS
    if _PAGINAS is None:
        por_doc, por_codigo = {}, {}
        for c in chunks_por_id().values():
            por_doc.setdefault(c.get("doc_id"), []).append(c)
            if c.get("codigo_principal"):
                por_codigo.setdefault(c["codigo_principal"].upper(), c.get("doc_id"))
        _PAGINAS = (por_doc, por_codigo)
    return _PAGINAS


def imagenes_de_pagina(c: dict) -> list:
    """
    Las fotos de la página de la wiki de un fragmento. Si es una fila del índice de
    códigos HMS, las de la página de ese código. Las fotos suelen estar en los pasos de
    resolución, no en la descripción, que es lo que más cita el LLM.
    """
    por_doc, por_codigo = paginas_wiki()
    doc_id = c.get("doc_id")
    if c.get("es_fila_alarma") and c.get("alarma"):
        doc_id = c.get("doc_id_incidencia") or por_codigo.get(c["alarma"].upper(), doc_id)
    return [url for p in por_doc.get(doc_id, []) for url in p.get("imagenes_chunk") or []]


# ---------------------------------------------------------------------------
# Explicabilidad: qué fragmento respalda cada cita y por qué se recuperó
#
# Cada fuente lleva a la interfaz un extracto del fragmento (para comprobar la cita sin
# salir del chat), si la respuesta lo cita, y su relevancia: la puntuación RRF relativa
# al mejor fragmento de la pregunta (la RRF en bruto, ~0,03, no le dice nada al
# operario) y la posición que tuvo en la búsqueda semántica, en la de palabras clave
# (BM25) y si entró por un código de alarma exacto. Los fragmentos que monta el propio
# servidor (lista de mantenimiento del día, suma de los partes) no vienen de la
# búsqueda: van como "consulta directa", sin puntuación.
# ---------------------------------------------------------------------------

MAX_EXTRACTO = 700   # caracteres del fragmento que se enseñan en la interfaz


def numeros_citados(respuesta: str) -> set:
    """Los n de las citas [n], [n][m] o [n, m] de la respuesta."""
    return {int(n) for grupo in re.findall(r"\[(\d+(?:\s*,\s*\d+)*)\]", respuesta or "")
            for n in re.split(r"\s*,\s*", grupo)}


def nivel_relevancia(relativa: float) -> str:
    return "alta" if relativa >= 0.75 else "media" if relativa >= 0.5 else "baja"


def extracto(c: dict) -> str:
    texto = quitar_urls(c.get("texto") or c.get("texto_completo") or "")
    return texto if len(texto) <= MAX_EXTRACTO else texto[:MAX_EXTRACTO].rsplit(" ", 1)[0] + "…"


def fuentes_de_la_respuesta(respuesta: str, fragmentos: list, puntuaciones: dict) -> list:
    """Las fuentes [1]..[k] con su extracto, si se citan y por qué se recuperaron."""
    citados = set() if es_abstencion(respuesta) else numeros_citados(respuesta)
    mejor = max((d["rrf"] for d in puntuaciones.values()), default=0) or 1
    fuentes = []
    for n, c in enumerate(fragmentos, start=1):
        f = {
            "n": n,
            "fuente": fuente_chunk(c),
            "url": c.get("url_seccion") or c.get("url") or "",
            "imagenes": c.get("imagenes_chunk") or [],
            "texto": extracto(c),
            "citado": n in citados,
        }
        d = puntuaciones.get(c.get("chunk_id"))
        if d:
            relativa = d["rrf"] / mejor
            f.update(origen="busqueda", rrf=round(d["rrf"], 5), relevancia=round(relativa, 2),
                     nivel=nivel_relevancia(relativa), rank_vector=d["rank_vector"],
                     rank_bm25=d["rank_bm25"], por_codigo=d["por_codigo"])
        else:
            f["origen"] = "consulta_directa"
        fuentes.append(f)
    return fuentes


def imagenes_de_la_respuesta(respuesta: str, fragmentos: list) -> list:
    """
    Las fotos de la wiki de los fragmentos que cita la respuesta ([n]), sin las que el
    LLM ya ha puesto en el texto. No se depende de que el LLM copie bien las URLs: son
    largas, con caracteres codificados (%E7%94...), y un modelo pequeño las corta o las
    omite. Si no cita ninguno, se miran todos los fragmentos; si se abstiene, ninguna.
    Si los fragmentos no tienen fotos, se cogen las de su página de la wiki.
    """
    if es_abstencion(respuesta):
        return []
    citados = numeros_citados(respuesta)
    usados = [c for n, c in enumerate(fragmentos, start=1) if not citados or n in citados]
    urls = [url for c in usados for url in c.get("imagenes_chunk") or []]
    if not urls:
        urls = [url for c in usados for url in imagenes_de_pagina(c)]
    imagenes = []
    for url in urls:
        if url not in imagenes and url not in respuesta:
            imagenes.append(url)
    return imagenes[:MAX_IMAGENES]


# ---------------------------------------------------------------------------
# Historial de conversaciones en Elasticsearch
#
# Índice historial-chat (ES_INDICE_HISTORIAL), solo se añaden documentos (op_type create),
# porque la key ES_API_KEY_HISTORIAL puede tener solo el privilegio create_doc:
#   - tipo "turno":   una pregunta y su respuesta
#       {tipo, conversacion, fecha, pregunta, respuesta, modelo, segundos, datos_json}
#     datos_json es la respuesta completa (fuentes, imágenes...) como texto, para volver
#     a pintarla igual; como texto no le crea campos al índice.
#   - tipo "borrado": marca la conversación como borrada {tipo, conversacion, fecha}
# Una conversación es el conjunto de turnos con el mismo "conversacion", en orden de
# fecha; su título es la primera pregunta. Listar y abrir necesita además "read".
# ---------------------------------------------------------------------------

MAPPING_HISTORIAL = {
    "dynamic": False,
    "properties": {
        "tipo": {"type": "keyword"},
        "conversacion": {"type": "keyword"},
        "fecha": {"type": "date"},
        "pregunta": {"type": "text", "analyzer": "spanish",
                     "fields": {"keyword": {"type": "keyword", "ignore_above": 256}}},
        "respuesta": {"type": "text", "analyzer": "spanish"},
        "modelo": {"type": "keyword"},
        "segundos": {"type": "float"},
        "fuentes": {"type": "keyword"},
        "datos_json": {"type": "keyword", "index": False, "doc_values": False},
    },
}

RE_ID_CONVERSACION = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
CAMPOS_KEYWORD = {"tipo": "tipo", "conversacion": "conversacion"}   # si el índice se autocrea: .keyword


def conectar_historial() -> Elasticsearch:
    clave = os.getenv("ES_API_KEY_HISTORIAL", "")
    if not clave:
        raise RuntimeError("Falta ES_API_KEY_HISTORIAL en el .env")
    opciones = {"api_key": clave, "verify_certs": ES_VERIFY_CERTS, "request_timeout": 30}
    if ES_CA_CERT:
        opciones["ca_certs"] = ES_CA_CERT
    if not ES_VERIFY_CERTS:
        warnings.filterwarnings("ignore", message=r".*verify_certs=False.*")
        warnings.filterwarnings("ignore", message=r"Unverified HTTPS request.*")
    es = Elasticsearch([u.strip() for u in ES_URL.split(",") if u.strip()], **opciones)
    # Si la key puede crear índices, se crea con su mapping; si no, lo crea Elasticsearch
    # al guardar el primer turno (create_doc incluye auto_create) con mapping dinámico.
    try:
        es.indices.create(index=INDICE_HISTORIAL, mappings=MAPPING_HISTORIAL)
        log.info("Creado el índice %s", INDICE_HISTORIAL)
    except ApiError as e:
        # Ya existe, como índice o como alias (historial-chat -> historial-chat-000001, con rollover)
        ya_existe = e.error == "resource_already_exists_exception" or "already exists as alias" in str(e)
        if not ya_existe:
            log.info("No se crea el índice %s (%s): se usará el que haya o se autocreará",
                     INDICE_HISTORIAL, e.error)
    permisos = es.security.has_privileges(
        index=[{"names": [INDICE_HISTORIAL], "privileges": ["create_doc", "read"]}])["index"][INDICE_HISTORIAL]
    if not permisos.get("create_doc"):
        log.warning("ES_API_KEY_HISTORIAL no puede escribir en %s: no se guardarán las conversaciones",
                    INDICE_HISTORIAL)
    if not permisos.get("read"):
        log.warning("ES_API_KEY_HISTORIAL no tiene 'read' sobre %s: se guardan las conversaciones, "
                    "pero la interfaz no podrá listarlas ni abrirlas", INDICE_HISTORIAL)
    return es


def campos_del_indice() -> None:
    """Con mapping dinámico, "conversacion" y "tipo" son text: se filtra por su .keyword."""
    try:
        r = ES_HISTORIAL.indices.get_mapping(index=INDICE_HISTORIAL)
    except ApiError:   # aún no existe
        return
    for mapping in r.body.values():
        props = mapping.get("mappings", {}).get("properties", {})
        for campo in CAMPOS_KEYWORD:
            if props.get(campo, {}).get("type") == "text":
                CAMPOS_KEYWORD[campo] = f"{campo}.keyword"


def id_valido(conversacion) -> bool:
    return isinstance(conversacion, str) and bool(RE_ID_CONVERSACION.match(conversacion))


def ahora_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def añadir_documento(doc: dict) -> None:
    ES_HISTORIAL.create(index=INDICE_HISTORIAL, id=uuid.uuid4().hex, document=doc, refresh="wait_for")


def guardar_turno(conversacion: str, pregunta: str, datos: dict) -> None:
    añadir_documento({
        "tipo": "turno", "conversacion": conversacion, "fecha": ahora_iso(),
        "pregunta": pregunta, "respuesta": datos["respuesta"],
        "modelo": datos.get("modelo"), "segundos": datos.get("segundos"),
        "fuentes": sorted({f["fuente"] for f in datos.get("fuentes", [])}),
        "datos_json": json.dumps(datos, ensure_ascii=False),
    })


def borrar_conversacion(conversacion: str) -> bool:
    añadir_documento({"tipo": "borrado", "conversacion": conversacion, "fecha": ahora_iso()})
    return True


def _filtro(campo: str, valor: str) -> dict:
    return {"term": {CAMPOS_KEYWORD[campo]: valor}}


def listar_conversaciones() -> list:
    """Las últimas conversaciones no borradas: [{id, titulo, actualizada, n_mensajes}]."""
    campos_del_indice()
    r = ES_HISTORIAL.search(index=INDICE_HISTORIAL, size=0, aggs={"conversaciones": {
        "terms": {"field": CAMPOS_KEYWORD["conversacion"], "size": MAX_CONVERSACIONES * 4,
                  "order": {"actualizada": "desc"}},
        "aggs": {
            "actualizada": {"max": {"field": "fecha"}},
            "borrada": {"filter": _filtro("tipo", "borrado")},
            "primera": {"top_hits": {"size": 1, "sort": [{"fecha": "asc"}], "_source": ["pregunta"]}},
        },
    }})
    lista = []
    for b in r["aggregations"]["conversaciones"]["buckets"]:
        if b["borrada"]["doc_count"]:
            continue
        primera = b["primera"]["hits"]["hits"][0]["_source"].get("pregunta") or "Conversación"
        lista.append({"id": b["key"], "titulo": primera[:80],
                      "actualizada": b["actualizada"].get("value_as_string"),
                      "n_mensajes": 2 * b["doc_count"]})
    return lista[:MAX_CONVERSACIONES]


def leer_conversacion(conversacion: str):
    """{id, titulo, mensajes: [{rol, texto, datos?}]}; None si no existe o está borrada."""
    campos_del_indice()
    r = ES_HISTORIAL.search(index=INDICE_HISTORIAL, size=1000, sort=[{"fecha": "asc"}],
                            query={"bool": {"filter": [_filtro("conversacion", conversacion)]}})
    docs = [h["_source"] for h in r["hits"]["hits"]]
    if not docs or any(d.get("tipo") == "borrado" for d in docs):
        return None
    mensajes = []
    for d in docs:
        try:
            datos = json.loads(d.get("datos_json") or "null")
        except json.JSONDecodeError:
            datos = None
        mensajes += [{"rol": "usuario", "texto": d.get("pregunta", "")},
                     {"rol": "asistente", "texto": d.get("respuesta", ""), "datos": datos}]
    return {"id": conversacion, "titulo": (docs[0].get("pregunta") or "")[:80], "mensajes": mensajes}


# ---------------------------------------------------------------------------
# Servidor web
# ---------------------------------------------------------------------------

class Manejador(BaseHTTPRequestHandler):
    def _enviar(self, codigo: int, cuerpo: bytes, tipo: str) -> None:
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def _json(self, codigo: int, datos: dict) -> None:
        self._enviar(codigo, json.dumps(datos, ensure_ascii=False).encode(),
                     "application/json; charset=utf-8")

    def do_GET(self):
        if self.path in ("/", "/index.html", "/chat.html"):
            with open(HTML, "rb") as f:
                self._enviar(200, f.read(), "text/html; charset=utf-8")
        elif self.path == "/api/info":
            self._json(200, {"modelo": LLM_CHAT, "embedding": EMBEDDING_CHAT, "top_k": TOP_K_CHAT})
        elif self.path == "/api/conversaciones":
            self._historial(lambda: {"conversaciones": listar_conversaciones()})
        elif (conv := self._id_conversacion()) is not None:
            self._historial(lambda: leer_conversacion(conv) or (404, {"error": "La conversación no existe"}))
        else:
            self._json(404, {"error": "No encontrado"})

    def do_DELETE(self):
        if (conv := self._id_conversacion()) is None:
            return self._json(404, {"error": "No encontrado"})
        self._historial(lambda: {"borrada": True} if borrar_conversacion(conv)
                        else (404, {"error": "La conversación no existe"}))

    def _id_conversacion(self):
        """El id de /api/conversaciones/<id>, o None si la ruta no es esa o el id no vale."""
        prefijo = "/api/conversaciones/"
        if self.path.startswith(prefijo) and id_valido(conv := self.path[len(prefijo):]):
            return conv
        return None

    def _historial(self, operacion):
        """Ejecuta una operación del historial y responde; los permisos que falten, como 503."""
        try:
            r = operacion()
            codigo, datos = r if isinstance(r, tuple) else (200, r)
            self._json(codigo, datos)
        except ApiError as e:
            log.error("Historial en Elasticsearch: %s", e)
            falta = " (la API key ES_API_KEY_HISTORIAL no tiene permiso)" if e.meta.status == 403 else ""
            self._json(503, {"error": f"No se pudo acceder al historial{falta}"})
        except Exception:  # noqa: BLE001
            log.exception("Error con el historial")
            self._json(503, {"error": "No se pudo acceder al historial"})

    def do_POST(self):
        if self.path != "/api/chat":
            return self._json(404, {"error": "No encontrado"})
        try:
            largo = int(self.headers.get("Content-Length", 0))
            datos = json.loads(self.rfile.read(largo) or b"{}")
            pregunta = (datos.get("pregunta") or "").strip()
            historial = limpiar_historial(datos.get("historial"))
            conversacion = datos.get("conversacion")
        except (ValueError, AttributeError, json.JSONDecodeError):
            return self._json(400, {"error": "Petición no válida"})
        if not pregunta:
            return self._json(400, {"error": "La pregunta está vacía"})
        if not id_valido(conversacion):           # conversación nueva: el id lo pone el servidor
            conversacion = uuid.uuid4().hex
        try:
            log.info("Pregunta: %s (historial: %d mensajes)", pregunta, len(historial))
            respuesta = responder(pregunta, historial)
        except Exception as e:  # noqa: BLE001 - al usuario le llega el error, no un 500 mudo
            log.exception("Error respondiendo")
            return self._json(500, {"error": f"No se pudo responder: {e}"})
        try:
            guardar_turno(conversacion, pregunta, respuesta)
            respuesta["guardada"] = True
        except Exception:  # noqa: BLE001 - la respuesta llega igual, aunque no se guarde
            log.exception("No se pudo guardar la conversación %s en %s", conversacion, INDICE_HISTORIAL)
            respuesta["guardada"] = False
        respuesta["conversacion"] = conversacion
        self._json(200, respuesta)

    def log_message(self, formato, *args):   # sin una línea por cada petición
        pass


def main() -> None:
    global ES, ES_HISTORIAL, MODELO
    log.info("Conectando a Elasticsearch y cargando el embedding %s...", EMBEDDING_CHAT)
    ES = conectar_es()
    ES_HISTORIAL = conectar_historial()
    MODELO = cargar_modelo(EMBEDDING_CHAT)
    chunks_por_id()
    log.info("Chat listo en http://localhost:%d (LLM: %s)", PUERTO, LLM_CHAT)
    ThreadingHTTPServer((HOST, PUERTO), Manejador).serve_forever()


if __name__ == "__main__":
    main()
