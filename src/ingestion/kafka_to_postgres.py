# ==============================================================================
# CONSUMIDOR EN TIEMPO REAL: KAFKA -> POLARS -> POSTGRESQL (kafka_to_postgres.py)
# Proyecto: Reto 1 - DataMind (Smartek / NeuroFactory 4.0)
# Descripción: Lee mensajes de los topics de Kafka en micro-lotes (cada 50 msgs
#              o 5 segundos), normaliza tipos con Polars, garantiza integridad
#              referencial (upserts en maquinas y pedidos) e inserta en lote
#              en PostgreSQL 16 con commit manual de offsets (at-least-once).
# ==============================================================================

import os
import json
import time
from datetime import datetime, timezone
import polars as pl
import psycopg2
from psycopg2.extras import execute_values
from confluent_kafka import Consumer
from dotenv import load_dotenv

# Cargar credenciales y configuración desde el .env de la raíz del proyecto
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, "..", "..", ".env"))


def get_db_conn():
    """Abre y devuelve una nueva conexión contra la base de datos PostgreSQL."""
    return psycopg2.connect(
        host=os.getenv("POSTGRES_HOST", "localhost"),
        port=int(os.getenv("POSTGRES_PORT", "5433")),
        dbname=os.getenv("POSTGRES_DB", "smartek"),
        user=os.getenv("POSTGRES_USER", "USUARIO_POSTGRES"),
        password=os.getenv("POSTGRES_PASSWORD", "CONTRASENA_POSTGRES")
    )


# --- CONFIGURACIÓN DEL CONSUMIDOR KAFKA ---
consumer = Consumer({
    "bootstrap.servers": os.getenv("KAFKA_BOOTSTRAP_SERVERS", "192.168.136.211:9092"),
    "group.id": "smartek-test-consumer",
    "auto.offset.reset": "latest",
    "enable.auto.commit": False  # Commit manual: solo confirmamos tras guardar en PostgreSQL
})

# Suscripción a los tres canales principales de datos en Kafka
consumer.subscribe(["smartek.telemetria", "smartek.produccion", "smartek.alarmas"])


def asegurar_maquina(cur, maquina_id, tipo="desconocido"):
    """
    Garantiza que la máquina exista en la tabla maestra 'maquinas' antes de insertar
    telemetría o alarmas (evita errores de clave foránea / Foreign Key).
    """
    if not maquina_id:
        return
    cur.execute("""
        INSERT INTO maquinas (maquina_id, tipo, activa)
        VALUES (%s, %s, TRUE)
        ON CONFLICT (maquina_id) DO NOTHING;
    """, (maquina_id, tipo))


def asegurar_pedido(cur, process_id, modelo=None, cantidad=None, estado="EN_CURSO", ts=None):
    """
    Inserta un pedido nuevo o actualiza su estado/datos si ya existía (Operación UPSERT).
    COALESCE mantiene los valores previos si el nuevo mensaje trae campos nulos.
    """
    if not process_id:
        return
    cur.execute("""
        INSERT INTO pedidos (process_id, modelo_pieza, cantidad_objetivo, estado, fecha_inicio)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (process_id) DO UPDATE SET
            estado = EXCLUDED.estado,
            modelo_pieza = COALESCE(EXCLUDED.modelo_pieza, pedidos.modelo_pieza),
            cantidad_objetivo = COALESCE(EXCLUDED.cantidad_objetivo, pedidos.cantidad_objetivo);
    """, (process_id, str(modelo) if modelo is not None else None, cantidad, estado, ts))


def procesar_lote(mensajes):
    """
    Procesa un micro-lote de mensajes de Kafka dentro de una única transacción SQL.
    Devuelve True si se guardó correctamente en PostgreSQL, o False si falló
    (para evitar vaciar el lote y evitar confirmar los offsets en Kafka).
    """
    if not mensajes:
        return True

    filas_telemetria = []
    conn = None
    cur = None

    try:
        conn = get_db_conn()
        cur = conn.cursor()

        for topic_kafka, env in mensajes:
            mqtt_topic = env.get("mqtt_topic", "")
            data = env.get("data", {})
            if not isinstance(data, dict):
                continue

            # Usamos el timestamp del mensaje o la hora UTC actual como respaldo
            ts = data.get("timestamp") or datetime.now(timezone.utc).isoformat()

            # ==================================================================
            # 1. TELEMETRÍA Y ESTADOS (smartek.telemetria)
            # ==================================================================
            if topic_kafka == "smartek.telemetria":
                # Caso A: Impresoras Bambu y brazo Dobot (rutas factory/<id>/...)
                if mqtt_topic.startswith("factory/"):
                    maq_id = data.get("deviceId")
                    tipo = data.get("deviceType", "maquina")
                    payload = data.get("payload", {}) if isinstance(data.get("payload"), dict) else {}
                    asegurar_maquina(cur, maq_id, tipo)

                    # Métricas continuas de sensores (temperaturas, vatios, progreso)
                    if mqtt_topic.endswith("/telemetry"):
                        filas_telemetria.append({
                            "maquina_id": maq_id,
                            "timestamp": ts,
                            "estado_maquina": payload.get("print_status", "UNKNOWN"),
                            "temperatura_extrusor": payload.get("nozzle_temp"),
                            "temperatura_cama": payload.get("bed_temp"),
                            "consumo_watts": payload.get("power_w"),
                            "velocidad_porcentaje": payload.get("progress")
                        })
                    # Cambios discretos de estado operativo
                    elif mqtt_topic.endswith("/status"):
                        filas_telemetria.append({
                            "maquina_id": maq_id,
                            "timestamp": ts,
                            "estado_maquina": payload.get("status", "UNKNOWN").upper(),
                            "temperatura_extrusor": None,
                            "temperatura_cama": None,
                            "consumo_watts": None,
                            "velocidad_porcentaje": None
                        })

                # Caso B: Robots móviles autónomos MiR (estándar VDA5050)
                elif mqtt_topic.startswith("vda5050/v3/MiR/") and mqtt_topic.endswith("/state"):
                    maq_id = data.get("serialNumber")
                    asegurar_maquina(cur, maq_id, "mir")

                    # Traducción de banderas booleanas VDA5050 a un estado unificado
                    estado = (
                        "ERROR" if data.get("errors")
                        else ("PAUSED" if data.get("paused")
                        else ("MOVING" if data.get("driving") else "IDLE"))
                    )
                    bateria = data.get("powerSupply", {}).get("stateOfCharge")

                    filas_telemetria.append({
                        "maquina_id": maq_id,
                        "timestamp": ts,
                        "estado_maquina": estado,
                        "temperatura_extrusor": None,
                        "temperatura_cama": None,
                        "consumo_watts": None,
                        "velocidad_porcentaje": int(bateria) if bateria is not None else None
                    })

            # ==================================================================
            # 2. PRODUCCIÓN: PEDIDOS Y CONTROL DE CALIDAD OK/KO (smartek.produccion)
            # ==================================================================
            elif topic_kafka == "smartek.produccion":
                # Alta de un nuevo pedido en planta
                if mqtt_topic == "factory/orders/new":
                    asegurar_pedido(
                        cur,
                        data.get("orderId"),
                        modelo=data.get("product"),
                        cantidad=data.get("quantity"),
                        estado="ABIERTO",
                        ts=ts
                    )
                # Instantánea periódica con la lista de pedidos abiertos
                elif mqtt_topic == "factory/orders/open":
                    for ord_item in data.get("orders", []):
                        asegurar_pedido(
                            cur,
                            ord_item.get("orderId"),
                            modelo=ord_item.get("product"),
                            cantidad=ord_item.get("quantity"),
                            estado="ABIERTO",
                            ts=ts
                        )
                # Resultado de inspección final de pieza fabricada (OK o KO)
                elif mqtt_topic == "factory/events/quality-checked":
                    payload = data.get("payload", {})
                    proc_id = payload.get("processId")

                    # El processId contiene el ID de la máquina al inicio (ej. "bambu-04-1796118640423")
                    maq_id = "-".join(proc_id.split("-")[:2]) if proc_id and "-" in proc_id else "bambu-01"
                    asegurar_maquina(cur, maq_id, "bambu")
                    asegurar_pedido(cur, proc_id, estado="COMPLETADO", ts=ts)

                    resultado = payload.get("result", "OK")
                    # Si la pieza es defectuosa (KO), guardamos las mediciones como motivo del defecto
                    mediciones = json.dumps(payload.get("measurements", {})) if resultado == "KO" else None

                    cur.execute("""
                        INSERT INTO produccion_piezas (process_id, maquina_id, resultado, motivo_defecto, timestamp)
                        VALUES (%s, %s, %s, %s, %s);
                    """, (proc_id, maq_id, resultado, mediciones, ts))

            # ==================================================================
            # 3. ALARMAS E INCIDENCIAS TÉCNICAS (smartek.alarmas)
            # ==================================================================
            elif topic_kafka == "smartek.alarmas":
                maq_id = data.get("deviceId") or data.get("serialNumber") or "planta"
                asegurar_maquina(cur, maq_id, data.get("deviceType", "sistema"))

                payload = data.get("payload", {}) if isinstance(data.get("payload"), dict) else {}
                hms_list = payload.get("hms", [])
                proc_id = payload.get("processId")
                if proc_id:
                    asegurar_pedido(cur, proc_id, ts=ts)

                # Códigos de fallo HMS (Health Management System) de Bambu Lab
                if hms_list:
                    for hms in hms_list:
                        codigo = str(hms.get("code", hms)) if isinstance(hms, dict) else str(hms)
                        cur.execute("""
                            INSERT INTO alarmas (maquina_id, process_id, codigo_hms, severidad, descripcion, fecha_inicio)
                            VALUES (%s, %s, %s, %s, %s, %s);
                        """, (maq_id, proc_id, codigo, "ERROR", json.dumps(hms), ts))
                # Errores generales de comandos o dispositivos
                elif payload.get("error"):
                    cur.execute("""
                        INSERT INTO alarmas (maquina_id, process_id, codigo_hms, severidad, descripcion, fecha_inicio)
                        VALUES (%s, %s, %s, %s, %s, %s);
                    """, (maq_id, proc_id, "ERR_CMD", "WARNING", str(payload.get("error")), ts))

        # ======================================================================
        # 4. LIMPIEZA CON POLARS E INSERCIÓN MASIVA EN TELEMETRIA_CRUDA
        # ======================================================================
        descartados = 0
        if filas_telemetria:
            df = pl.DataFrame(filas_telemetria)
            total_antes = df.height

            # Casteo seguro de tipos (strict=False convierte valores corruptos en null sin romper)
            # y normalización de estado_maquina a mayúsculas
            df = df.with_columns([
                pl.col("maquina_id").cast(pl.Utf8),
                pl.col("estado_maquina").cast(pl.Utf8).str.to_uppercase(),
                pl.col("temperatura_extrusor").cast(pl.Float64, strict=False),
                pl.col("temperatura_cama").cast(pl.Float64, strict=False),
                pl.col("consumo_watts").cast(pl.Float64, strict=False),
                pl.col("velocidad_porcentaje").cast(pl.Int32, strict=False)
            ]).filter(pl.col("maquina_id").is_not_null())

            descartados = total_antes - df.height

            registros = [
                (
                    r["maquina_id"],
                    r["timestamp"],
                    r["estado_maquina"],
                    r["temperatura_extrusor"],
                    r["temperatura_cama"],
                    r["consumo_watts"],
                    r["velocidad_porcentaje"]
                )
                for r in df.to_dicts()
            ]

            # execute_values realiza un único INSERT multi-fila de alto rendimiento
            if registros:
                execute_values(cur, """
                    INSERT INTO telemetria_cruda
                    (maquina_id, timestamp, estado_maquina, temperatura_extrusor, temperatura_cama, consumo_watts, velocidad_porcentaje)
                    VALUES %s;
                """, registros)

        # Confirmamos toda la transacción en base de datos
        conn.commit()
        print(
            f"[OK] Lote guardado en PostgreSQL "
            f"({len(mensajes)} msgs | {len(filas_telemetria)} telemetría | {descartados} descartados)"
        )
        return True

    except Exception as e:
        if conn:
            conn.rollback()
        print(f"[ERROR DB] Fallo al guardar lote en PostgreSQL: {e}. Se mantiene el lote para reintento.")
        return False

    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()


# --- BUCLE PRINCIPAL DE CONSUMO POR MICRO-LOTES ---
print("Iniciando consumidor Kafka -> Polars -> PostgreSQL (commit manual activado)...")
lote = []
ultimo_envio = time.time()
REINTENTO_SEG = 5

try:
    while True:
        # Espera hasta 0.5 segundos por un mensaje nuevo sin bloquear la CPU
        msg = consumer.poll(0.5)
        if msg is not None and not msg.error():
            try:
                env = json.loads(msg.value().decode("utf-8"))
                lote.append((msg.topic(), env))
            except Exception as e:
                print(f"[WARN JSON] Mensaje malformado descartado en {msg.topic()}: {e}")

        # Volcamos a PostgreSQL al acumular 50 mensajes o tras pasar 5 segundos (flush por tiempo)
        if len(lote) >= 50 or (lote and time.time() - ultimo_envio >= 5):
            exito = procesar_lote(lote)

            if exito:
                # Confirmamos offsets en Kafka SOLO después de que PostgreSQL confirmó el commit
                consumer.commit(asynchronous=False)
                lote = []
                ultimo_envio = time.time()
            else:
                # No vaciamos 'lote' ni hacemos commit en Kafka; esperamos antes de reintentar
                print(f"[RETRY] Reintentando envío del lote ({len(lote)} msgs) en {REINTENTO_SEG}s...")
                time.sleep(REINTENTO_SEG)

except KeyboardInterrupt:
    print("\nDeteniendo consumidor...")
finally:
    # Vacía los mensajes pendientes en memoria solo si se guardan correctamente
    if lote:
        if procesar_lote(lote):
            consumer.commit(asynchronous=False)
        else:
            print("[WARN] Lote pendiente NO confirmado en Kafka; se recuperará en el próximo arranque.")
    consumer.close()