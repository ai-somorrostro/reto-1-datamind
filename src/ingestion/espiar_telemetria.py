# ==============================================================================
# SCRIPT DE DESCUBRIMIENTO DE EVENTOS MQTT (espiar_telemetria.py)
# Proyecto: Reto 1 - DataMind (Smartek / NeuroFactory 4.0)
# Descripción: Herramienta exploratoria que ignora los topics de alta frecuencia
#              ya conocidos (/status y /orders/open) y captura un único ejemplo
#              de cada nuevo tipo de topic (alarmas, piezas, mantenimiento, etc.)
#              para analizar su esquema JSON antes de integrarlo en PostgreSQL.
# ==============================================================================

import os
import json
import paho.mqtt.client as mqtt
from dotenv import load_dotenv

# Cargar credenciales y parámetros de conexión desde infra/.env
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, "..", "..", "infra", ".env"))

# Conjunto (set) en memoria para recordar qué tipos de topic ya hemos mostrado
# y evitar imprimir mensajes repetidos del mismo tipo
vistos = set()


# Callback al establecer conexión con el broker MQTT
def on_connect(client, userdata, flags, rc, properties=None):
    print("Escuchando topics distintos de /status y /orders/open...")
    # Suscripción global a todos los canales del broker
    client.subscribe("#")


# Callback ejecutado con cada mensaje entrante en el broker
def on_message(client, userdata, msg):
    # 1. Filtrado de ruido: descartamos los topics periódicos de estado y pedidos abiertos
    #    que inundan la consola cada segundo
    if msg.topic.endswith("/status") or msg.topic == "factory/orders/open":
        return

    # 2. Extraemos el último segmento de la ruta del topic como identificador de categoría
    #    (ej. de 'factory/bambu-01/alarm' extrae 'alarm')
    tipo_topic = msg.topic.split("/")[-1]

    # 3. Si es la primera vez que vemos esta categoría de topic, la registramos e imprimimos
    if tipo_topic not in vistos:
        vistos.add(tipo_topic)
        print(f"\n=== NUEVO TOPIC DETECTADO: {msg.topic} ===")
        try:
            # Formateamos el JSON con sangría para inspeccionar sus claves y tipos de dato
            payload = json.loads(msg.payload.decode("utf-8"))
            print(json.dumps(payload, indent=2, ensure_ascii=False))
        except Exception:
            # Respaldo en texto plano por si algún evento puntual no viene en formato JSON
            print(msg.payload.decode("utf-8", errors="replace"))


# --- CONFIGURACIÓN Y BUCLE DE ESCUCHA ---

client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
client.username_pw_set(os.getenv("MQTT_USER"), os.getenv("MQTT_PASSWORD"))
client.on_connect = on_connect
client.on_message = on_message

client.connect(os.getenv("MQTT_HOST"), int(os.getenv("MQTT_PORT")), 60)
# Mantiene el proceso activo indefinidamente a la espera de eventos esporádicos (ej. fallos o fin de pieza)
client.loop_forever()