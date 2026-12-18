# ==============================================================================
# PUENTE DE INGESTA EN TIEMPO REAL: MQTT -> APACHE KAFKA (mqtt_to_kafka.py)
# Proyecto: Reto 1 - DataMind (Smartek / NeuroFactory 4.0)
# Descripción: Actúa como pasarela (bridge) entre el broker MQTT de la planta
#              y Apache Kafka. Filtra los datos de simulación acelerada ("modo
#              rápido"), envuelve los mensajes con su topic original para
#              trazabilidad y los enruta a topics especializados en Kafka con
#              reintentos e idempotencia.
# ==============================================================================

import os
import json
import time
import paho.mqtt.client as mqtt
from confluent_kafka import Producer
from dotenv import load_dotenv

# Cargar variables de entorno desde el .env de la raíz del proyecto
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, "..", "..", ".env"))

# --- CONFIGURACIÓN DEL PRODUCTOR KAFKA (CON REINTENTOS E IDEMPOTENCIA) ---
producer = Producer({
    "bootstrap.servers": os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092"),
    "client.id": "smartek-mqtt-bridge",
    "acks": "all",
    "enable.idempotence": True,
    "retries": 5,
    "retry.backoff.ms": 1000,
    "message.timeout.ms": 30000,
})

# Variable de estado global que rastrea el modo de funcionamiento actual de la planta
demand_mode = "auto"


def delivery_report(err, msg):
    """Callback asíncrono ejecutado por Kafka para confirmar o reportar errores de entrega."""
    if err is not None:
        print(f"[ERROR Kafka] No se pudo entregar mensaje en {msg.topic()}: {err}")


def publicar_con_reintento(kafka_topic: str, key: bytes, value: bytes, max_reintentos: int = 3):
    """
    Publica un mensaje en Kafka manejando saturación de búfer (BufferError)
    con reintentos controlados para evitar la caída del puente MQTT.
    """
    for intento in range(1, max_reintentos + 1):
        try:
            producer.produce(
                kafka_topic,
                key=key,
                value=value,
                callback=delivery_report
            )
            return True
        except BufferError:
            print(f"[WARN Kafka] Cola local llena al enviar a {kafka_topic} (intento {intento}/{max_reintentos}). Esperando...")
            producer.poll(0.5)
            time.sleep(0.5 * intento)
        except Exception as e:
            print(f"[ERROR Kafka] Fallo inesperado al publicar en {kafka_topic} (intento {intento}/{max_reintentos}): {e}")
            time.sleep(0.5 * intento)

    print(f"[CRITICAL Kafka] Mensaje descartado en {kafka_topic} tras {max_reintentos} reintentos.")
    return False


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
    except Exception as e:
        print(f"[WARN MQTT] Payload inválido descartado en {topic}: {e}")
        return

    # ==========================================================================
    # 1. CONTROL DEL MODO DE DEMANDA (Filtro de "Modo Rápido")
    # ==========================================================================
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
    envelope = {
        "mqtt_topic": topic,
        "data": data
    }
    raw_bytes = json.dumps(envelope, ensure_ascii=False).encode("utf-8")
    key_bytes = topic.encode("utf-8")

    # ==========================================================================
    # 3. ENRUTAMIENTO POR DOMINIO A TOPICS DE KAFKA
    # ==========================================================================
    # Rama A: Telemetría continua y estados de máquinas (Bambu, Dobot, MiR)
    if topic.endswith("/telemetry") or topic.endswith("/status") or topic.endswith("/state"):
        if isinstance(data, dict) and isinstance(data.get("payload"), dict):
            hms_list = data["payload"].get("hms", [])
            if hms_list:
                publicar_con_reintento("smartek.alarmas", key_bytes, raw_bytes)

        publicar_con_reintento("smartek.telemetria", key_bytes, raw_bytes)

    # Rama B: Eventos de producción (alta de pedidos, control de calidad OK/KO y entregas)
    elif topic.startswith("factory/orders/") or topic in ("factory/events/quality-checked", "factory/events/object-delivered"):
        publicar_con_reintento("smartek.produccion", key_bytes, raw_bytes)

    # Rama C: Alarmas e incidencias explícitas reportadas en cualquier subtopic
    elif "error" in topic or "alarm" in topic:
        publicar_con_reintento("smartek.alarmas", key_bytes, raw_bytes)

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
    producer.flush(timeout=10)