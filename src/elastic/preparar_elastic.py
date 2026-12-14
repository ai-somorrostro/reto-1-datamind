"""Prepara Elasticsearch: políticas ILM, templates e índice inicial con alias.

Se puede ejecutar varias veces sin problema (idempotente).
"""

import os
from pathlib import Path

from dotenv import load_dotenv
from elasticsearch import Elasticsearch
import urllib3

# Busca el .env subiendo carpetas para funcionar desde cualquier directorio.
for carpeta in Path(__file__).resolve().parents:
    env_path = carpeta / ".env"
    if env_path.exists():
        load_dotenv(env_path)
        break

raw_urls = os.getenv("ES_URL", "")
ES_HOSTS = [u.strip() for u in raw_urls.split(",") if u.strip()]
ES_API_KEY_ADMIN = os.getenv("ES_API_KEY_ADMIN", "")
ES_VERIFY_CERTS = os.getenv("ES_VERIFY_CERTS", "false").strip().lower() == "true"

if not ES_VERIFY_CERTS:
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

if not ES_HOSTS or not ES_API_KEY_ADMIN:
    raise RuntimeError("Faltan ES_URL o ES_API_KEY_ADMIN en el archivo .env")

TEXTO_ES = {"type": "text", "analyzer": "spanish"}
KEYWORD = {"type": "keyword"}

# ── 1. POLÍTICAS ILM (Ciclo de vida de índices temporales) ────
# Los datos fijos del RAG (manual, documentos, partes, wiki) NO llevan delete ni rollover.
ILM_POLICIES = {
    "ilm_planta_logs": {
        "phases": {
            "delete": {"min_age": "90d", "actions": {"delete": {}}},
        }
    },
    # Logs del scrapper: rota cada día o al llegar a 10 GB y borra los de más de 60 días
    # para no llenar el disco de las VMs con logs técnicos antiguos.
    "ilm_scraping_logs": {
        "phases": {
            "hot": {
                "actions": {
                    "rollover": {"max_age": "1d", "max_primary_shard_size": "10gb"}
                }
            },
            "delete": {"min_age": "60d", "actions": {"delete": {}}},
        }
    },
    # Historial del chatbot: rota cada 30 días o 30 GB para mantener búsquedas rápidas
    # y borra a los 180 días por espacio y cumplimiento de retención mínima (RGPD).
    "ilm_chatbot_historial": {
        "phases": {
            "hot": {
                "actions": {
                    "rollover": {"max_age": "30d", "max_primary_shard_size": "30gb"}
                }
            },
            "delete": {"min_age": "180d", "actions": {"delete": {}}},
        }
    },
}

# ── 2. PLANTILLAS DE ÍNDICES (2 réplicas = copia en los 3 nodos) ──
TEMPLATES = {
    "template_planta": {
        "index_patterns": ["planta-manual", "planta-documentos", "planta-partes"],
        "priority": 200,
        "template": {
            "settings": {
                "number_of_shards": 1,
                "number_of_replicas": 2,
            },
            "mappings": {
                "properties": {
                    "url": KEYWORD,
                    "titulo": TEXTO_ES,
                    "contenido": TEXTO_ES,
                    "fuente": KEYWORD,
                    "revision": KEYWORD,
                    "modo_rapido": {"type": "boolean"},
                    "enlaces": {"type": "keyword", "index": False},
                    "fecha_scrapeo": {"type": "date"},
                }
            },
        },
    },
    "template_planta_wiki": {
        "index_patterns": ["planta-wiki-*"],
        "priority": 200,
        "template": {
            "settings": {
                "number_of_shards": 1,
                "number_of_replicas": 2,
            },
            "mappings": {
                "properties": {
                    "url": KEYWORD,
                    "titulo": TEXTO_ES,
                    "contenido": TEXTO_ES,
                    "fuente": KEYWORD,
                    "codigo": KEYWORD,
                    "fotos": {"type": "keyword", "index": False},
                    "videos": {"type": "keyword", "index": False},
                    "fecha_scrapeo": {"type": "date"},
                }
            },
        },
    },
    "template_scraping_log": {
        "index_patterns": ["scraping-log-*"],
        "priority": 200,
        "template": {
            "settings": {
                "number_of_shards": 1,
                "number_of_replicas": 2,
                "index.lifecycle.name": "ilm_scraping_logs",
                # Indica a ILM qué alias debe mover a -000002, -000003... cuando salte el rollover.
                # Logstash debe escribir siempre en el alias "scraping-log" (con ilm_enabled => false).
                "index.lifecycle.rollover_alias": "scraping-log",
            },
            "mappings": {
                "properties": {
                    "@timestamp": {"type": "date"},
                    "nivel": KEYWORD,
                    "scraper": KEYWORD,
                    "url": KEYWORD,
                    "status": KEYWORD,
                    "elapsed_ms": {"type": "float"},
                    "ok": {"type": "boolean"},
                    "detalle": {"type": "text"},
                }
            },
        },
    },
    "template_chatbot_historial": {
        "index_patterns": ["chatbot-historial-*"],
        "priority": 200,
        "template": {
            "settings": {
                "number_of_shards": 1,
                "number_of_replicas": 2,
                "index.lifecycle.name": "ilm_chatbot_historial",
                # La API del chatbot debe leer y escribir usando el alias "chatbot-historial",
                # nunca -000001 fijo, para que funcione igual cuando salte el rollover.
                "index.lifecycle.rollover_alias": "chatbot-historial",
            },
            "mappings": {
                "properties": {
                    "@timestamp": {"type": "date"},
                    "sesion_id": KEYWORD,
                    "usuario": KEYWORD,
                    "rol": KEYWORD,
                    "mensaje": TEXTO_ES,
                    "pregunta": TEXTO_ES,
                    "respuesta": TEXTO_ES,
                    "fuentes": KEYWORD,
                    "tiempo_ms": {"type": "float"},
                }
            },
        },
    },
}


# ── 3. ÍNDICES INICIALES CON ALIAS (necesarios para que ILM haga rollover) ──
# El primer índice termina en -000001 y recibe is_write_index=True; luego ILM crea -000002...
INDICES_INICIALES = {
    "scraping-log-000001": "scraping-log",
    "chatbot-historial-000001": "chatbot-historial",
}


def main() -> None:
    """Aplica políticas ILM, index templates e índices iniciales con alias."""
    es = Elasticsearch(ES_HOSTS, api_key=ES_API_KEY_ADMIN, verify_certs=ES_VERIFY_CERTS)
    try:
        try:
            info = es.info()
            print(f"Conectado al clúster: {info['cluster_name']} (Elasticsearch {info['version']['number']})")
        except Exception as exc:
            raise ConnectionError(f"No se pudo conectar a {ES_HOSTS}: {exc}") from exc

        for name, policy in ILM_POLICIES.items():
            es.ilm.put_lifecycle(name=name, policy=policy)
            print(f"ILM ok: {name}")

        for name, cfg in TEMPLATES.items():
            es.indices.put_index_template(
                name=name,
                index_patterns=cfg["index_patterns"],
                priority=cfg["priority"],
                template=cfg["template"],
            )
            print(f"Template ok: {name}")

        for initial_index, alias in INDICES_INICIALES.items():
            # No se puede crear un alias si ya existe un índice físico con ese mismo nombre.
            if es.indices.exists(index=alias) and not es.indices.exists_alias(name=alias):
                print(
                    f"AVISO: ya existe un índice físico '{alias}' sin alias. "
                    f"Bórralo en DevTools (DELETE /{alias}) y vuelve a ejecutar este script."
                )
                continue

            if not es.indices.exists(index=initial_index):
                es.indices.create(
                    index=initial_index,
                    aliases={alias: {"is_write_index": True}},
                )
                print(f"Índice inicial creado: {initial_index} con alias '{alias}'")
            else:
                print(f"El índice {initial_index} ya existía.")

        print("¡Configuración de Elasticsearch completada!")
    finally:
        es.close()


if __name__ == "__main__":
    main()
