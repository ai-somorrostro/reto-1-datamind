"""
Chatbot del RAG para el usuario: servidor web + interfaz (chat.html).

    docker compose up -d chat        # contenedor nf-chat (espera a que vLLM esté listo)
    uv run python chat.py            # o en local, sin Docker
    # y abrir http://<IP de la máquina>:8501

Mismo RAG que el benchmark (src/chat/herramientas_chat.py):
  - Retrieval: nemotron3-1b + hibrido_codigos, top-5, en Elasticsearch.
  - LLM: Nemotron en el servidor vLLM (LLM_URL / LLM_MODELO del .env).

Lo que añade el chat: cada fragmento lleva al LLM las URLs de sus imágenes
(imagenes_chunk, las fotos de la wiki de Bambu Lab), para que las incluya en la
respuesta cuando ayuden. La interfaz convierte esos links de imagen en <img>. Como
el LLM puede omitirlas o cortarlas, el servidor también devuelve las imágenes de los
fragmentos que cita la respuesta, y la interfaz las enseña debajo.

Solo usa la librería estándar para el servidor web (http.server): no hace falta
instalar nada aparte de las dependencias del proyecto.
"""

import json
import logging
import os
import re
import sys
import threading
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

RAIZ = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(RAIZ, "src", "chat"))
sys.path.insert(0, os.path.join(RAIZ, "src", "indexacion"))

from herramientas_chat import (  # noqa: E402
    ABSTENCION, EMBEDDING_CHAT, LLM_CHAT, PROMPT, SISTEMA, TOP_K_CHAT, chunks_por_id,
    es_abstencion, fuente_chunk, preguntar_llm, recuperar,
)
from herramientas_indexacion import cargar_modelo, conectar_es, nombre_indice  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("chat")

HOST = os.getenv("CHAT_HOST", "0.0.0.0")
PUERTO = int(os.getenv("CHAT_PUERTO", "8501"))   # dentro del contenedor; fuera lo fija el compose
MAX_TOKENS_CHAT = int(os.getenv("CHAT_MAX_TOKENS", "1000"))   # una lista de 20 tareas ~ 600
MAX_IMAGENES = int(os.getenv("CHAT_MAX_IMAGENES", "6"))   # hay páginas con 50 fotos
MAX_HISTORIAL = int(os.getenv("CHAT_MAX_HISTORIAL", "6"))   # mensajes previos que ve el LLM (3 turnos)
MAX_CARACTERES_MENSAJE = 2000   # una respuesta larga del historial no se come el contexto
HTML = os.path.join(RAIZ, "chat.html")

# Instrucción extra del chat: que devuelva las imágenes de los fragmentos que use
PROMPT_CHAT = PROMPT + (
    "\n- Si un fragmento que usas tiene imágenes y ayudan a entender la respuesta, "
    "incluye sus URLs tal cual, cada una en su propia línea.\n"
    "- No escribas ninguna URL que no aparezca completa en los fragmentos; no la inventes ni la completes.\n"
    "- Si la pregunta pide una lista (tareas, órdenes, pedidos...), da todos los elementos "
    "que aparezcan en los fragmentos, uno por línea, sin resumirlos en un número."
)

ES = None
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
# URLs: el manual enlaza con rutas relativas ([...](/manual/datos)). Si el LLM las ve
# así se inventa el servidor (https://manual/datos). Se pasan a absolutas antes de
# preguntar y, en la respuesta, solo se dejan las URLs que están en los fragmentos.
# ---------------------------------------------------------------------------

RE_ENLACE_RELATIVO = re.compile(r"\]\((/[^)\s]*)\)")
RE_ENLACE_MD = re.compile(r"(!?)\[([^\]]*)\]\((https?://[^)\s]+)\)")
RE_URL = re.compile(r"https?://[^\s<>()\[\]\"'`]+")


def base_planta(fragmentos: list) -> str:
    """http://servidor:puerto de la planta: del .env o, si no está, de la URL de un fragmento."""
    base = os.getenv("PLANTA_BASE_URL", "").rstrip("/")
    if base:
        return base
    for c in fragmentos:
        m = re.match(r"https?://[^/]+", c.get("url") or "")
        if m:
            return m.group(0)
    return ""


def absolutizar(texto: str, base: str) -> str:
    return RE_ENLACE_RELATIVO.sub(lambda m: f"]({base}{m.group(1)})", texto) if base else texto


def urls_validas(contexto: str, fragmentos: list) -> set:
    urls = {u.rstrip(".,;:") for u in RE_URL.findall(contexto)}
    for c in fragmentos:
        urls.update(u for u in [c.get("url"), c.get("url_seccion"), *(c.get("imagenes_chunk") or [])] if u)
    return urls | {u.split("#")[0] for u in urls}


def corregir_urls(respuesta: str, validas: set, base: str) -> str:
    """Deja las URLs reales, arregla las que el LLM ha montado mal y quita las inventadas."""
    def arreglar(url: str):
        if url in validas or url.split("#")[0] in validas:
            return url
        # https://manual/datos -> http://servidor:18080/manual/datos
        resto = re.sub(r"^https?://", "", url)
        for candidata in (f"{base}/{resto}", f"{base}/{resto.split('/', 1)[-1]}"):
            if base and (candidata in validas or candidata.split("#")[0] in validas):
                return candidata
        log.warning("URL inventada por el LLM, se quita: %s", url)
        return None

    def enlace_md(m):
        imagen, texto, url = m.groups()
        bien = arreglar(url)
        return f"{imagen}[{texto}]({bien})" if bien else texto

    def url_suelta(m):
        url = m.group(0)
        limpia = url.rstrip(".,;:")
        bien = arreglar(limpia)
        return (bien + url[len(limpia):]) if bien else url[len(limpia):]

    partes = re.split(r"(```.*?```)", respuesta, flags=re.S)   # los bloques de código no se tocan
    for i in range(0, len(partes), 2):
        guardados = []
        t = RE_ENLACE_MD.sub(lambda m: f"\0{guardados.append(enlace_md(m)) or len(guardados) - 1}\0", partes[i])
        t = RE_URL.sub(url_suelta, t)
        partes[i] = re.sub(r"\0(\d+)\0", lambda m: guardados[int(m.group(1))], t)
    return "".join(partes)


def contexto_con_imagenes(fragmentos: list) -> str:
    """Como construir_contexto, pero con las URLs de las imágenes de cada fragmento."""
    base = base_planta(fragmentos)
    bloques = []
    for n, c in enumerate(fragmentos, start=1):
        texto = absolutizar((c.get("texto_completo") or c.get("texto") or "").strip(), base)
        bloque = f"[{n}] ({fuente_chunk(c)})\n{texto}"
        if c.get("imagenes_chunk"):
            bloque += "\nImágenes: " + " ".join(c["imagenes_chunk"])
        bloques.append(bloque)
    return "\n\n".join(bloques)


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
# Memoria de la conversación
#
# Las conversaciones las guarda el navegador (localStorage) y con cada pregunta manda
# los últimos mensajes. Una pregunta de seguimiento ("¿y cómo se arregla?") no sirve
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
        ids = recuperar(ES, MODELO, [busqueda], TOP_K_CHAT)[0]
    fragmentos = cargar_fragmentos(ids)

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
    contexto = contexto_con_imagenes(fragmentos)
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
    respuesta = corregir_urls(r["respuesta"] or ABSTENCION,
                              urls_validas(contexto, fragmentos), base_planta(fragmentos))
    fuentes = [{
        "n": n,
        "fuente": fuente_chunk(c),
        "url": c.get("url_seccion") or c.get("url") or "",
        "imagenes": c.get("imagenes_chunk") or [],
    } for n, c in enumerate(fragmentos, start=1)]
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
    citados = {int(n) for grupo in re.findall(r"\[(\d+(?:\s*,\s*\d+)*)\]", respuesta)
               for n in re.split(r"\s*,\s*", grupo)}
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
        else:
            self._json(404, {"error": "No encontrado"})

    def do_POST(self):
        if self.path != "/api/chat":
            return self._json(404, {"error": "No encontrado"})
        try:
            largo = int(self.headers.get("Content-Length", 0))
            datos = json.loads(self.rfile.read(largo) or b"{}")
            pregunta = (datos.get("pregunta") or "").strip()
            historial = limpiar_historial(datos.get("historial"))
        except (ValueError, AttributeError, json.JSONDecodeError):
            return self._json(400, {"error": "Petición no válida"})
        if not pregunta:
            return self._json(400, {"error": "La pregunta está vacía"})
        try:
            log.info("Pregunta: %s (historial: %d mensajes)", pregunta, len(historial))
            self._json(200, responder(pregunta, historial))
        except Exception as e:  # noqa: BLE001 - al usuario le llega el error, no un 500 mudo
            log.exception("Error respondiendo")
            self._json(500, {"error": f"No se pudo responder: {e}"})

    def log_message(self, formato, *args):   # sin una línea por cada petición
        pass


def main() -> None:
    global ES, MODELO
    log.info("Conectando a Elasticsearch y cargando el embedding %s...", EMBEDDING_CHAT)
    ES = conectar_es()
    MODELO = cargar_modelo(EMBEDDING_CHAT)
    chunks_por_id()
    log.info("Chat listo en http://localhost:%d (LLM: %s)", PUERTO, LLM_CHAT)
    ThreadingHTTPServer((HOST, PUERTO), Manejador).serve_forever()


if __name__ == "__main__":
    main()
