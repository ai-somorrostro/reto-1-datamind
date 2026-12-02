# ==============================================================================
# SCRIPT DE INSPECCIÓN MQTT (espiar_mqtt.py)
# Proyecto: Reto 1 - DataMind (Smartek / NeuroFactory 4.0)
# Descripción: Herramienta de diagnóstico para conectarse al broker MQTT de la
#              planta, suscribirse a todos los topics (#) e imprimir una muestra
#              de los primeros 10 mensajes recibidos para analizar su estructura.
# ==============================================================================

import os
import json
import paho.mqtt.client as mqtt
from dotenv import load_dotenv

# Cargar variables de entorno (MQTT_HOST, MQTT_PORT, MQTT_USER, MQTT_PASSWORD)
# desde el archivo .env ubicado en la carpeta infra/
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, "..", "..", "infra", ".env"))

# Contador global para detener el script automáticamente tras capturar 10 mensajes
contador = 0


# Callback que se ejecuta automáticamente cuando el cliente logra conectar al broker
def on_connect(client, userdata, flags, rc, properties=None):
    print(f"Conectado al broker MQTT (rc={rc}). Suscribiendo a #...")
    # El comodín '#' suscribe al cliente a absolutamente todos los topics del broker
    client.subscribe("#")


# Callback que se ejecuta cada vez que llega un mensaje nuevo a cualquier topic
def on_message(client, userdata, msg):
    global contador
    contador += 1

    print(f"\n--- MENSAJE {contador} ---")
    print(f"Topic: {msg.topic}")

    # Intentamos decodificar el cuerpo del mensaje (payload) como JSON formateado
    try:
        payload = json.loads(msg.payload.decode("utf-8"))
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    except Exception:
        # Si el mensaje no es un JSON válido, lo mostramos como texto plano
        print(f"Raw: {msg.payload.decode('utf-8', errors='replace')}")

    # Al llegar a 10 mensajes de muestra, cerramos la conexión limpiamente
    if contador >= 10:
        client.disconnect()


# --- CONFIGURACIÓN Y ARRANQUE DEL CLIENTE MQTT ---

# Instanciamos el cliente usando la versión 2 de la API de callbacks de paho-mqtt
client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)

# Configuramos credenciales de acceso (solo lectura en el broker de la planta)
client.username_pw_set(os.getenv("MQTT_USER"), os.getenv("MQTT_PASSWORD"))

# Asociamos nuestras funciones callback a los eventos de conexión y recepción
client.on_connect = on_connect
client.on_message = on_message

# Abrimos la conexión con el broker (con keepalive de 60 segundos) y entramos en bucle de escucha
client.connect(os.getenv("MQTT_HOST"), int(os.getenv("MQTT_PORT")), 60)
client.loop_forever()