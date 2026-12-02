
import os
import json
import paho.mqtt.client as mqtt
from dotenv import load_dotenv

load_dotenv(os.path.expanduser("~/reto-1-datamind/infra/.env"))

contador = 0

def on_connect(client, userdata, flags, rc, properties=None):
    print(f"Conectado al broker MQTT (rc={rc}). Suscribiendo a #...")
    client.subscribe("#")

def on_message(client, userdata, msg):
    global contador
    contador += 1
    print(f"\n--- MENSAJE {contador} ---")
    print(f"Topic: {msg.topic}")
    try:
        payload = json.loads(msg.payload.decode("utf-8"))
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    except Exception:
        print(f"Raw: {msg.payload.decode('utf-8', errors='replace')}")

    if contador >= 10:
        client.disconnect()

client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
client.username_pw_set(os.getenv("MQTT_USER"), os.getenv("MQTT_PASSWORD"))
client.on_connect = on_connect
client.on_message = on_message

client.connect(os.getenv("MQTT_HOST"), int(os.getenv("MQTT_PORT")), 60)
client.loop_forever()