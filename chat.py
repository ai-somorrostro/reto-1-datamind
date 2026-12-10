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
MAX_TOKENS_CHAT = int(os.getenv("CHAT_MAX_TOKENS", "600"))
MAX_IMAGENES = int(os.getenv("CHAT_MAX_IMAGENES", "6"))   # hay páginas con 50 fotos
HTML = os.path.join(RAIZ, "chat.html")

# Instrucción extra del chat: que devuelva las imágenes de los fragmentos que use
PROMPT_CHAT = PROMPT + (
    "\n- Si un fragmento que usas tiene imágenes y ayudan a entender la respuesta, "
    "incluye sus URLs tal cual, cada una en su propia línea."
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


def contexto_con_imagenes(fragmentos: list) -> str:
    """Como construir_contexto, pero con las URLs de las imágenes de cada fragmento."""
    bloques = []
    for n, c in enumerate(fragmentos, start=1):
        texto = (c.get("texto_completo") or c.get("texto") or "").strip()
        bloque = f"[{n}] ({fuente_chunk(c)})\n{texto}"
        if c.get("imagenes_chunk"):
            bloque += "\nImágenes: " + " ".join(c["imagenes_chunk"])
        bloques.append(bloque)
    return "\n\n".join(bloques)


def responder(pregunta: str) -> dict:
    with BLOQUEO_EMBEDDING:
        ids = recuperar(ES, MODELO, [pregunta], TOP_K_CHAT)[0]
    fragmentos = cargar_fragmentos(ids)
    mensajes_chat = [
        {"role": "system", "content": SISTEMA},
        {"role": "user", "content": PROMPT_CHAT.format(
            contexto=contexto_con_imagenes(fragmentos), pregunta=pregunta)},
    ]
    r = preguntar_llm(LLM_CHAT, mensajes_chat, max_tokens=MAX_TOKENS_CHAT)
    respuesta = r["respuesta"] or ABSTENCION
    fuentes = [{
        "n": n,
        "fuente": fuente_chunk(c),
        "url": c.get("url_seccion") or c.get("url") or "",
        "imagenes": c.get("imagenes_chunk") or [],
    } for n, c in enumerate(fragmentos, start=1)]
    return {"respuesta": respuesta, "fuentes": fuentes,
            "imagenes": imagenes_de_la_respuesta(respuesta, fragmentos),
            "segundos": r["segundos"], "modelo": LLM_CHAT}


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
            pregunta = (json.loads(self.rfile.read(largo) or b"{}").get("pregunta") or "").strip()
        except (ValueError, json.JSONDecodeError):
            return self._json(400, {"error": "Petición no válida"})
        if not pregunta:
            return self._json(400, {"error": "La pregunta está vacía"})
        try:
            log.info("Pregunta: %s", pregunta)
            self._json(200, responder(pregunta))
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
