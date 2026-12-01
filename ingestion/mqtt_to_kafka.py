import os
import json
import paho.mqtt.client as mqtt
from confluent_kafka import Producer
from dotenv import load_dotenv

load_dotenv(os.path.expanduser("~/reto-1-datamind/infra/.env"))

producer = Producer({
    "bootstrap.servers": os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092"),
    "client.id": "smartek-mqtt-bridge"
})

demand_mode = "auto"

def delivery_report(err, msg):
    if err is not None:
        print(f"[ERROR Kafka] {err}")

def on_connect(client, userdata, flags, rc, properties=None):
    print(f"[MQTT] Conectado a Smartek (rc={rc}). Suscribiendo a #...")
    client.subscribe("#")

def on_message(client, userdata, msg):
    global demand_mode
    topic = msg.topic
    try:
        data = json.loads(msg.payload.decode("utf-8"))
    except Exception:
        return

    # 1. Control del modo de demanda (descartar modo rápido si se activa)
    if topic == "factory/demand/status" and isinstance(data, dict):
        demand_mode = data.get("mode", "auto")
        return

    if demand_mode in ("fast", "rapido"):
        return

    # Añadimos el topic original dentro del envoltorio para trazabilidad
    envelope = {
        "mqtt_topic": topic,
        "data": data
    }
    raw_bytes = json.dumps(envelope, ensure_ascii=False).encode("utf-8")

    # 2. Enrutamiento a topics de Kafka
    if topic.endswith("/telemetry") or topic.endswith("/status") or topic.endswith("/state"):
        # Si una Bambu reporta códigos HMS activos, los mandamos también a alarmas
        if isinstance(data, dict) and isinstance(data.get("payload"), dict):
            hms_list = data["payload"].get("hms", [])
            if hms_list:
                producer.produce("smartek.alarmas", key=topic.encode(), value=raw_bytes, callback=delivery_report)
        producer.produce("smartek.telemetria", key=topic.encode(), value=raw_bytes, callback=delivery_report)

    elif topic.startswith("factory/orders/") or topic in ("factory/events/quality-checked", "factory/events/object-delivered"):
        producer.produce("smartek.produccion", key=topic.encode(), value=raw_bytes, callback=delivery_report)

    elif "error" in topic or "alarm" in topic:
        producer.produce("smartek.alarmas", key=topic.encode(), value=raw_bytes, callback=delivery_report)

    producer.poll(0)

client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
client.username_pw_set(os.getenv("MQTT_USER"), os.getenv("MQTT_PASSWORD"))
client.on_connect = on_connect
client.on_message = on_message

client.connect(os.getenv("MQTT_HOST"), int(os.getenv("MQTT_PORT")), 60)
try:
    client.loop_forever()
except KeyboardInterrupt:
    print("\nCerrando puente y vaciando cola de Kafka...")
    producer.flush()
