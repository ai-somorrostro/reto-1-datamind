import os
import json
import time
from datetime import datetime, timezone
import polars as pl
import psycopg2
from psycopg2.extras import execute_values
from confluent_kafka import Consumer
from dotenv import load_dotenv

load_dotenv(os.path.expanduser("~/reto-1-datamind/infra/.env"))

def get_db_conn():
    return psycopg2.connect(
        host="localhost",
        port=5432,
        dbname=os.getenv("POSTGRES_DB", "smartek"),
        user=os.getenv("POSTGRES_USER", "USUARIO_POSTGRES"),
        password=os.getenv("POSTGRES_PASSWORD", "CONTRASENA_POSTGRES")
    )

consumer = Consumer({
    "bootstrap.servers": os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092"),
    "group.id": "smartek-postgres-consumer",
    "auto.offset.reset": "latest"
})
consumer.subscribe(["smartek.telemetria", "smartek.produccion", "smartek.alarmas"])

def asegurar_maquina(cur, maquina_id, tipo="desconocido"):
    if not maquina_id:
        return
    cur.execute("""
        INSERT INTO maquinas (maquina_id, tipo, activa)
        VALUES (%s, %s, TRUE)
        ON CONFLICT (maquina_id) DO NOTHING;
    """, (maquina_id, tipo))

def asegurar_pedido(cur, process_id, modelo=None, cantidad=None, estado="EN_CURSO", ts=None):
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
    if not mensajes:
        return

    filas_telemetria = []
    conn = get_db_conn()
    cur = conn.cursor()

    try:
        for topic_kafka, env in mensajes:
            mqtt_topic = env.get("mqtt_topic", "")
            data = env.get("data", {})
            if not isinstance(data, dict):
                continue

            ts = data.get("timestamp") or datetime.now(timezone.utc).isoformat()

            # --- 1. TELEMETRÍA Y ESTADOS ---
            if topic_kafka == "smartek.telemetria":
                # Caso A: Impresoras Bambu y Dobot (factory/<id>/telemetry o /status)
                if mqtt_topic.startswith("factory/"):
                    maq_id = data.get("deviceId")
                    tipo = data.get("deviceType", "maquina")
                    payload = data.get("payload", {}) if isinstance(data.get("payload"), dict) else {}
                    asegurar_maquina(cur, maq_id, tipo)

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

                # Caso B: Robots móviles MiR (vda5050/v3/MiR/<id>/state)
                elif mqtt_topic.startswith("vda5050/v3/MiR/") and mqtt_topic.endswith("/state"):
                    maq_id = data.get("serialNumber")
                    asegurar_maquina(cur, maq_id, "mir")
                    estado = "ERROR" if data.get("errors") else ("PAUSED" if data.get("paused") else ("MOVING" if data.get("driving") else "IDLE"))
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

            # --- 2. PRODUCCIÓN (PEDIDOS Y PIEZAS OK/KO) ---
            elif topic_kafka == "smartek.produccion":
                if mqtt_topic == "factory/orders/new":
                    asegurar_pedido(
                        cur,
                        data.get("orderId"),
                        modelo=data.get("product"),
                        cantidad=data.get("quantity"),
                        estado="ABIERTO",
                        ts=ts
                    )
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
                elif mqtt_topic == "factory/events/quality-checked":
                    payload = data.get("payload", {})
                    proc_id = payload.get("processId")
                    # El processId empieza por el ID de la máquina (ej. "bambu-04-1796118640423")
                    maq_id = "-".join(proc_id.split("-")[:2]) if proc_id and "-" in proc_id else "bambu-01"
                    asegurar_maquina(cur, maq_id, "bambu")
                    asegurar_pedido(cur, proc_id, estado="COMPLETADO", ts=ts)

                    resultado = payload.get("result", "OK")
                    mediciones = json.dumps(payload.get("measurements", {})) if resultado == "KO" else None
                    cur.execute("""
                        INSERT INTO produccion_piezas (process_id, maquina_id, resultado, motivo_defecto, timestamp)
                        VALUES (%s, %s, %s, %s, %s);
                    """, (proc_id, maq_id, resultado, mediciones, ts))

            # --- 3. ALARMAS E INCIDENCIAS ---
            elif topic_kafka == "smartek.alarmas":
                maq_id = data.get("deviceId") or data.get("serialNumber") or "planta"
                asegurar_maquina(cur, maq_id, data.get("deviceType", "sistema"))
                payload = data.get("payload", {}) if isinstance(data.get("payload"), dict) else {}
                hms_list = payload.get("hms", [])
                proc_id = payload.get("processId")
                if proc_id:
                    asegurar_pedido(cur, proc_id, ts=ts)

                if hms_list:
                    for hms in hms_list:
                        codigo = str(hms.get("code", hms)) if isinstance(hms, dict) else str(hms)
                        cur.execute("""
                            INSERT INTO alarmas (maquina_id, process_id, codigo_hms, severidad, descripcion, fecha_inicio)
                            VALUES (%s, %s, %s, %s, %s, %s);
                        """, (maq_id, proc_id, codigo, "ERROR", json.dumps(hms), ts))
                elif payload.get("error"):
                    cur.execute("""
                        INSERT INTO alarmas (maquina_id, process_id, codigo_hms, severidad, descripcion, fecha_inicio)
                        VALUES (%s, %s, %s, %s, %s, %s);
                    """, (maq_id, proc_id, "ERR_CMD", "WARNING", str(payload.get("error")), ts))

        # --- LIMPIEZA CON POLARS E INSERCIÓN EN LOTE DE TELEMETRÍA ---
        if filas_telemetria:
            df = pl.DataFrame(filas_telemetria)
            # Normalización de tipos con Polars antes de insertar
            df = df.with_columns([
                pl.col("maquina_id").cast(pl.Utf8),
                pl.col("estado_maquina").cast(pl.Utf8).str.to_uppercase(),
                pl.col("temperatura_extrusor").cast(pl.Float64, strict=False),
                pl.col("temperatura_cama").cast(pl.Float64, strict=False),
                pl.col("consumo_watts").cast(pl.Float64, strict=False),
                pl.col("velocidad_porcentaje").cast(pl.Int32, strict=False)
            ]).filter(pl.col("maquina_id").is_not_null())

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

            execute_values(cur, """
                INSERT INTO telemetria_cruda
                (maquina_id, timestamp, estado_maquina, temperatura_extrusor, temperatura_cama, consumo_watts, velocidad_porcentaje)
                VALUES %s;
            """, registros)

        conn.commit()
        print(f"[OK] Lote guardado en PostgreSQL ({len(mensajes)} msgs | {len(filas_telemetria)} telemetría)")

    except Exception as e:
        conn.rollback()
        print(f"[ERROR DB] {e}")
    finally:
        cur.close()
        conn.close()

print("Iniciando consumidor Kafka -> Polars -> PostgreSQL...")
lote = []
ultimo_envio = time.time()

try:
    while True:
        msg = consumer.poll(0.5)
        if msg is not None and not msg.error():
            try:
                env = json.loads(msg.value().decode("utf-8"))
                lote.append((msg.topic(), env))
            except Exception:
                pass

        # Volcamos a Postgres cada 50 mensajes o cada 5 segundos
        if len(lote) >= 50 or (lote and time.time() - ultimo_envio >= 5):
            procesar_lote(lote)
            lote = []
            ultimo_envio = time.time()

except KeyboardInterrupt:
    print("\nDeteniendo consumidor...")
finally:
    procesar_lote(lote)
    consumer.close()
