# ==============================================================================
# PUENTE DE INGESTA EN TIEMPO REAL: MQTT -> APACHE KAFKA (mqtt_to_kafka.py)
# Proyecto: Reto 1 - DataMind (Smartek / NeuroFactory 4.0)
# Descripción: Actúa como pasarela (bridge) entre el broker MQTT de la planta
#              y Apache Kafka. Filtra los datos de simulación acelerada ("modo
#              rápido"), envuelve los mensajes con su topic original para
#              trazabilidad y los enruta a topics especializados en Kafka.
# ==============================================================================

import os
import json
import paho.mqtt.client as mqtt
from confluent_kafka import Producer
from dotenv import load_dotenv

# Cargar variables de entorno (MQTT_HOST, MQTT_PORT, MQTT_USER, MQTT_PASSWORD, KAFKA_BOOTSTRAP_SERVERS)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, "..", "..", "infra", ".env"))

# --- CONFIGURACIÓN DEL PRODUCTOR KAFKA ---
producer = Producer({
    "bootstrap.servers": os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092"),
    "client.id": "smartek-mqtt-bridge"
})

# Variable de estado global que rastrea el modo de funcionamiento actual de la planta
demand_mode = "auto"


def delivery_report(err, msg):
    """Callback asíncrono ejecutado por Kafka para confirmar o reportar errores de entrega."""
    if err is not None:
        print(f"[ERROR Kafka] {err}")


def on_connect(client, userdata, flags, rc, properties=None):
    """Callback al conectar al broker MQTT de Smartek."""
    print(f"[MQTT] Conectado a Smartek (rc={rc}). Suscribiendo a #...")
    # Suscripción global a todos los topics de la fábrica
    client.subscribe("#")


def on_message(client, userdata, msg):
    """Procesa cada mensaje MQTT recibido, aplica reglas de filtrado y lo publica en Kafka."""
    global demand_mode
    topic = msg.topic

    # Decodificación segura del payload JSON (descarta mensajes malformados o binarios)
    try:
        data = json.loads(msg.payload.decode("utf-8"))
    except Exception:
        return

    # ==========================================================================
    # 1. CONTROL DEL MODO DE DEMANDA (Filtro de "Modo Rápido")
    # ==========================================================================
    # Actualiza el estado global cuando la planta publica cambios en su velocidad de simulación
    if topic == "factory/demand/status" and isinstance(data, dict):
        demand_mode = data.get("mode", "auto")
        return

    # Regla del negocio: los datos generados en modo acelerado ("fast" / "rapido")
    # son de prueba y no deben contaminar las métricas reales de producción
    if demand_mode in ("fast", "rapido"):
        return

    # ==========================================================================
    # 2. EMPAQUETADO (ENVELOPE) PARA TRAZABILIDAD
    # ==========================================================================
    # Conservamos el topic MQTT original junto con el payload para que los consumidores
    # posteriores (PostgreSQL / Logstash) sepan exactamente de qué máquina o evento proviene
    envelope = {
        "mqtt_topic": topic,
        "data": data
    }
    raw_bytes = json.dumps(envelope, ensure_ascii=False).encode("utf-8")

    # ==========================================================================
    # 3. ENRUTAMIENTO POR DOMINIO A TOPICS DE KAFKA
    # ==========================================================================
    # Rama A: Telemetría continua y estados de máquinas (Bambu, Dobot, MiR)
    if topic.endswith("/telemetry") or topic.endswith("/status") or topic.endswith("/state"):
        # Doble publicación: si una impresora Bambu reporta códigos de fallo HMS activos
        # dentro de su telemetría, enviamos una copia directa al canal de alarmas
        if isinstance(data, dict) and isinstance(data.get("payload"), dict):
            hms_list = data["payload"].get("hms", [])
            if hms_list:
                producer.produce("smartek.alarmas", key=topic.encode(), value=raw_bytes, callback=delivery_report)

        producer.produce("smartek.telemetria", key=topic.encode(), value=raw_bytes, callback=delivery_report)

    # Rama B: Eventos de producción (alta de pedidos, control de calidad OK/KO y entregas)
    elif topic.startswith("factory/orders/") or topic in ("factory/events/quality-checked", "factory/events/object-delivered"):
        producer.produce("smartek.produccion", key=topic.encode(), value=raw_bytes, callback=delivery_report)

    # Rama C: Alarmas e incidencias explícitas reportadas en cualquier subtopic
    elif "error" in topic or "alarm" in topic:
        producer.produce("smartek.alarmas", key=topic.encode(), value=raw_bytes, callback=delivery_report)

    # Procesa callbacks pendientes del productor de forma no bloqueante
    producer.poll(0)


# --- INICIALIZACIÓN Y BUCLE PRINCIPAL ---
client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
client.username_pw_set(os.getenv("MQTT_USER"), os.getenv("MQTT_PASSWORD"))
client.on_connect = on_connect
client.on_message = on_message

client.connect(os.getenv("MQTT_HOST"), int(os.getenv("MQTT_PORT")), 60)

try:
    client.loop_forever()
except KeyboardInterrupt:
    print("\nCerrando puente y vaciando cola de Kafka...")
    # Garantiza que todos los mensajes en búfer se envíen a Kafka antes de salir
    producer.flush()