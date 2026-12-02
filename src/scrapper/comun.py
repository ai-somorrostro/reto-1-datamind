"""Funciones comunes de los scrapers de la planta."""
import json, logging, os, time
from datetime import datetime
from pathlib import Path
from urllib.parse import urldefrag, urljoin

import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv

# Config desde .env (así no se suben IPs ni claves a GitHub)
RAIZ = Path(__file__).resolve().parent.parent.parent
load_dotenv(RAIZ / ".env")
BASE = (os.getenv("PLANTA_BASE_URL") or os.getenv("BASE") or "").strip().rstrip("/")
def ruta(var_env, defecto):
    """Ruta del .env (relativa a la raíz del proyecto) o una por defecto."""
    valor = os.getenv(var_env, "").strip()
    if not valor:
        return defecto
    p = Path(valor)
    return p if p.is_absolute() else RAIZ / p

DIR_DATOS = ruta("SCRAPPER_OUTPUT_DIR", Path(__file__).parent / "datos")
DIR_LOGS = ruta("SCRAPPER_LOG_DIR", Path(__file__).parent / "logs")


def configurar_logger(nombre):
    """Log diario con formato fijo (Logstash lo leerá con grok)."""
    DIR_LOGS.mkdir(parents=True, exist_ok=True)
    log = logging.getLogger(f"scrapper.{nombre}")
    log.setLevel(logging.INFO)
    if not log.handlers:
        fmt = logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")
        hoy = datetime.now().strftime("%Y-%m-%d")
        for h in (logging.FileHandler(DIR_LOGS / f"{nombre}_{hoy}.log", encoding="utf-8"),
                  logging.StreamHandler()):
            h.setFormatter(fmt)
            log.addHandler(h)
    return log


def descargar(url, log, headers=None):
    """Descarga una página (3 intentos) y apunta estado y tiempo en el log."""
    for intento in range(1, 4):
        inicio = time.perf_counter()
        try:
            r = requests.get(url, headers=headers, timeout=10)
            r.raise_for_status()
            if "charset" not in r.headers.get("Content-Type", "").lower():
                r.encoding = "utf-8"          # evita tildes rotas
            ms = round((time.perf_counter() - inicio) * 1000)
            log.info("url=%s status=%s elapsed_ms=%s ok=true", url, r.status_code, ms)
            return r.text
        except requests.RequestException as e:
            log.error("url=%s intento=%s/3 ok=false error=%s", url, intento, e)
            time.sleep(2)
    return None


def limpiar(url, html):
    """Saca título, texto limpio y enlaces de una página."""
    soup = BeautifulSoup(html, "html.parser")
    meta = soup.find("meta", attrs={"name": "revision"})   # cambia si la web cambia
    enlaces = sorted({urldefrag(urljoin(url, a["href"]))[0]
                      for a in soup.find_all("a", href=True)})  # antes de borrar <nav>
    for t in soup(["script", "style", "nav"]):
        t.decompose()                                       # fuera código y menús
    texto = soup.get_text("\n", strip=True)                 # "\n" conserva los párrafos
    return {
        "url": url,
        "titulo": soup.title.get_text(strip=True) if soup.title else "",
        "revision": meta.get("content") if meta else None,
        "modo_rapido": "modo rápido" in texto.lower() or "modo rapido" in texto.lower(),
        "contenido": texto,
        "enlaces": enlaces,
    }


def rascar(seccion, ignorar_modo_rapido=False):
    """Recorre una sección (/manual, /documentos, /partes) y guarda lo nuevo."""
    if not BASE:
        raise ValueError("Falta PLANTA_BASE_URL en el .env")
    log = configurar_logger(seccion)
    DIR_DATOS.mkdir(parents=True, exist_ok=True)
    fichero = DIR_DATOS / f"{seccion}.json"
    guardado = json.loads(fichero.read_text(encoding="utf-8")) if fichero.exists() else {}

    raiz = f"{BASE}/{seccion.strip('/')}"
    pendientes, vistas, nuevas, errores = [raiz], set(), 0, 0
    cambiadas = []                                          # URLs para el .ndjson

    while pendientes:
        url = pendientes.pop()
        if url in vistas:
            continue
        vistas.add(url)

        html = descargar(url, log)
        time.sleep(1)                                       # pausa de cortesía
        if not html:
            errores += 1
            continue

        p = limpiar(url, html)
        # solo seguimos enlaces de la misma sección
        pendientes += [e for e in p["enlaces"] if e == raiz or e.startswith(raiz + "/")]

        if ignorar_modo_rapido and p["modo_rapido"]:
            log.warning("url=%s omitida (modo rápido)", url)
            continue

        # ¿Ha cambiado? Se compara por revision, o por contenido si no la tiene
        ant = guardado.get(url)
        clave = "revision" if p["revision"] is not None else "contenido"
        if ant and ant.get(clave) == p[clave]:
            continue

        p["fuente"] = seccion
        p["fecha_scrapeo"] = datetime.now().astimezone().isoformat()
        guardado[url] = p
        cambiadas.append(url)
        nuevas += 1
        log.info("Guardada: %s", url)

    if nuevas:
        fichero.write_text(json.dumps(guardado, ensure_ascii=False, indent=2), encoding="utf-8")
    exportar_ndjson(seccion, guardado, cambiadas, log)
    # Línea resumen de la ejecución (alimentará el índice scraping-log)
    log.info("resumen seccion=%s vistas=%s guardadas=%s errores=%s",
             seccion, len(vistas), nuevas, errores)


def exportar_ndjson(seccion, guardado, cambiadas, log):
    """Añade al .ndjson una línea por página nueva o cambiada (lo lee Logstash).

    El .json de estado se reescribe entero cada vez y Logstash no puede seguirlo;
    el .ndjson solo crece (append) y Logstash va leyendo las líneas nuevas.
    Si el .ndjson no existe, se vuelcan todas las páginas ya guardadas.
    """
    fichero = DIR_DATOS / f"{seccion}.ndjson"
    urls = list(guardado) if not fichero.exists() else cambiadas
    if not urls:
        return
    with fichero.open("a", encoding="utf-8") as f:
        for url in urls:
            f.write(json.dumps(guardado[url], ensure_ascii=False) + "\n")
    log.info("ndjson=%s documentos=%s", fichero.name, len(urls))
