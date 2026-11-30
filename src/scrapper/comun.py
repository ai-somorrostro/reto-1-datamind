"""Utilidades compartidas y cortas para los scrappers de la planta."""

from datetime import datetime
import json
import logging
import os
from pathlib import Path
import time
from urllib.parse import urldefrag, urljoin

from bs4 import BeautifulSoup
from dotenv import load_dotenv
import requests

DIR_SCRAPPER = Path(__file__).resolve().parent
DIR_RAIZ = DIR_SCRAPPER.parent

# Carga las variables del archivo .env sin subir la IP ni credenciales a GitHub.
load_dotenv(DIR_RAIZ / ".env")
BASE = (os.getenv("PLANTA_BASE_URL") or os.environ["BASE"]).strip().rstrip("/")
TIMEOUT = int(os.getenv("SCRAPPER_TIMEOUT", "10"))
REINTENTOS = int(os.getenv("SCRAPPER_REINTENTOS", "3"))


def _resolver_dir(var_env: str, defecto: Path) -> Path:
    valor = os.getenv(var_env, "").strip()
    if not valor:
        return defecto
    ruta = Path(valor)
    return ruta if ruta.is_absolute() else DIR_RAIZ / ruta


DIR_DATOS = _resolver_dir("SCRAPPER_OUTPUT_DIR", DIR_SCRAPPER / "datos")
DIR_LOGS = _resolver_dir("SCRAPPER_LOG_DIR", DIR_SCRAPPER / "logs")


def configurar_logger(nombre: str) -> logging.Logger:
    """Crea un logger a consola y a archivo diario para Logstash."""
    DIR_LOGS.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger(f"scrapper.{nombre}")
    logger.setLevel(logging.INFO)
    if logger.handlers:
        return logger

    formato = logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")
    hoy = datetime.now().strftime("%Y-%m-%d")

    archivo = logging.FileHandler(DIR_LOGS / f"{nombre}_{hoy}.log", encoding="utf-8")
    archivo.setFormatter(formato)
    consola = logging.StreamHandler()
    consola.setFormatter(formato)

    logger.addHandler(archivo)
    logger.addHandler(consola)
    return logger


def descargar(url: str, logger: logging.Logger) -> str | None:
    """Pide la página con reintentos, registrando estado HTTP, tiempo y errores."""
    for intento in range(1, REINTENTOS + 1):
        inicio = time.perf_counter()
        try:
            r = requests.get(url, timeout=TIMEOUT)
            ms = round((time.perf_counter() - inicio) * 1000, 2)
            r.raise_for_status()
            r.encoding = r.encoding or "utf-8"
            logger.info("url=%s status=%s elapsed_ms=%s ok=true", url, r.status_code, ms)
            return r.text
        except requests.RequestException as e:
            ms = round((time.perf_counter() - inicio) * 1000, 2)
            status = e.response.status_code if getattr(e, "response", None) is not None else "none"
            logger.error(
                "url=%s status=%s elapsed_ms=%s intento=%s/%s ok=false error=%s",
                url,
                status,
                ms,
                intento,
                REINTENTOS,
                e,
            )
            time.sleep(2)
    return None


def limpiar(url: str, html: str) -> dict:
    """Del HTML saca título, revisión, aviso de modo rápido, enlaces y texto limpio."""
    soup = BeautifulSoup(html, "html.parser")

    # La revisión cambia cuando cambia el contenido: sirve para detectar cambios.
    meta = soup.find("meta", attrs={"name": "revision"})

    # Los enlaces los guardamos ANTES de borrar el menú, para poder seguirlos.
    enlaces = {
        urldefrag(urljoin(url, a["href"]))[0]
        for a in soup.find_all("a", href=True)
    }

    # Quitamos lo que no es contenido (scripts, estilos, menú).
    for t in soup(["script", "style", "nav"]):
        t.decompose()

    texto = soup.get_text(" ", strip=True)
    texto_min = texto.lower()

    return {
        "url": url,
        "titulo": soup.title.get_text(strip=True) if soup.title else "",
        "revision": meta.get("content") if meta else None,
        "modo_rapido": "modo rápido" in texto_min or "modo rapido" in texto_min,
        "texto": texto,
        "enlaces": sorted(enlaces),
    }


def rascar(
    seccion: str,
    nombre_archivo: str | None = None,
    ignorar_modo_rapido: bool = False,
) -> None:
    """Recorre una sección entera (manual, documentos o partes) y guarda el JSON."""
    nombre = nombre_archivo or seccion
    logger = configurar_logger(nombre)
    DIR_DATOS.mkdir(parents=True, exist_ok=True)
    fichero = DIR_DATOS / f"{nombre}.json"

    guardado: dict = {}
    if fichero.exists():
        with fichero.open(encoding="utf-8") as f:
            guardado = json.load(f)

    url_raiz = f"{BASE}/{seccion.strip('/')}"
    pendientes = [url_raiz]
    vistas: set[str] = set()
    hubo_cambios = False

    while pendientes:
        url = pendientes.pop()
        if url in vistas:
            continue
        vistas.add(url)

        html = descargar(url, logger)
        time.sleep(1)  # Pausa corta para no saturar el servidor.
        if not html:
            continue

        pagina = limpiar(url, html)

        # Seguimos solo enlaces dentro de esta sección.
        for enlace in pagina["enlaces"]:
            if enlace == url_raiz or enlace.startswith(f"{url_raiz}/"):
                pendientes.append(enlace)

        if ignorar_modo_rapido and pagina["modo_rapido"]:
            logger.warning("url=%s omitida por estar en modo rápido", url)
            continue

        rev = pagina["revision"]
        if rev is not None and url in guardado and guardado[url].get("revision") == rev:
            continue

        guardado[url] = pagina
        hubo_cambios = True
        logger.info("Guardada: %s (revision=%s)", url, rev)

    if hubo_cambios:
        with fichero.open("w", encoding="utf-8") as f:
            json.dump(guardado, f, ensure_ascii=False, indent=2)
