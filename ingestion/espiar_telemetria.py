import os, json
import paho.mqtt.client as mqtt
from dotenv import load_dotenv

load_dotenv(os.path.expanduser("~/reto-1-datamind/infra/.env"))
vistos = set()

def on_connect(client, userdata, flags, rc, properties=None):
    print("Escuchando topics distintos de /status y /orders/open...")
    client.subscribe("#")

def on_message(client, userdata, msg):
    if msg.topic.endswith("/status") or msg.topic == "factory/orders/open":
        return
    # Imprimimos 1 ejemplo por cada tipo de topic nuevo que aparezca
    tipo_topic = msg.topic.split("/")[-1]
    if tipo_topic not in vistos:
        vistos.add(tipo_topic)
        print(f"\n=== NUEVO TOPIC DETECTADO: {msg.topic} ===")
        try:
            print(json.dumps(json.loads(msg.payload.decode("utf-8")), indent=2, ensure_ascii=False))
        except Exception:
            print(msg.payload.decode("utf-8", errors="replace"))

client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
client.username_pw_set(os.getenv("MQTT_USER"), os.getenv("MQTT_PASSWORD"))
client.on_connect = on_connect
client.on_message = on_message
client.connect(os.getenv("MQTT_HOST"), int(os.getenv("MQTT_PORT")), 60)
client.loop_forever()
