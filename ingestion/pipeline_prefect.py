import os
import polars as pl
import psycopg2
from dotenv import load_dotenv
from prefect import flow, task, get_run_logger

# 1. Cargar credenciales desde infra/.env (ruta relativa para que funcione en julen y en g5)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, "..", "infra", ".env"))

DB_USER = os.getenv("POSTGRES_USER", "USUARIO_POSTGRES")
DB_PASS = os.getenv("POSTGRES_PASSWORD", "CONTRASENA_POSTGRES")
DB_NAME = os.getenv("POSTGRES_DB", "smartek")
PG_URI = f"postgresql://{DB_USER}:{DB_PASS}@localhost:5432/{DB_NAME}"


# TAREA 1: Leer de PostgreSQL las lecturas crudas pendientes de horas ya cerradas
@task(name="1-Extraer-Datos", retries=2, retry_delay_seconds=5)
def extraer_datos() -> tuple[pl.DataFrame, pl.DataFrame]:
    logger = get_run_logger()

    # Telemetría no procesada anterior al inicio de la hora actual en curso
    sql_telemetria = """
        SELECT 
            id,
            maquina_id,
            timestamp,
            estado_maquina,
            temperatura_extrusor,
            consumo_watts
        FROM telemetria_cruda
        WHERE procesado_resumen = FALSE
          AND timestamp < date_trunc('hour', NOW())
    """
    df_tel = pl.read_database_uri(query=sql_telemetria, uri=PG_URI)

    # Piezas producidas en el mismo rango de horas cerradas para sumar OK/KO
    sql_piezas = """
        SELECT 
            maquina_id,
            timestamp,
            resultado
        FROM produccion_piezas
        WHERE timestamp < date_trunc('hour', NOW())
          AND timestamp >= NOW() - INTERVAL '48 hours'
    """
    df_piezas = pl.read_database_uri(query=sql_piezas, uri=PG_URI)

    logger.info(f"Lecturas extraídas: {df_tel.height} | Piezas leídas: {df_piezas.height}")
    return df_tel, df_piezas


# TAREA 2: Limpiar, agregar por máquina y hora con Polars y cruzar piezas OK/KO
@task(name="2-Transformar-Con-Polars")
def transformar_con_polars(df_tel: pl.DataFrame, df_piezas: pl.DataFrame) -> pl.DataFrame:
    logger = get_run_logger()

    # Redondeamos timestamps a bloques de 1 hora (ej. 10:42:18 -> 10:00:00)
    df_tel_limpio = df_tel.with_columns([
        pl.col("timestamp").dt.truncate("1h").alias("ventana_inicio"),
        pl.col("estado_maquina").fill_null("UNKNOWN").str.to_uppercase(),
    ])

    # Agregación principal de telemetría por máquina y hora
    df_resumen = (
        df_tel_limpio.group_by(["maquina_id", "ventana_inicio"])
        .agg([
            pl.len().alias("muestras_count"),
            pl.col("temperatura_extrusor").mean().round(2).alias("temp_extrusor_media"),
            pl.col("temperatura_extrusor").max().round(2).alias("temp_extrusor_max"),
            # De Watts-segundo a kWh dividiendo entre 3.600.000
            (pl.col("consumo_watts").sum() / 3_600_000.0).round(4).alias("consumo_kwh_total"),
            pl.col("estado_maquina").filter(pl.col("estado_maquina").is_in(["PRINTING", "RUNNING", "ACTIVE"])).len().alias("tiempo_activa_seg"),
            pl.col("estado_maquina").filter(pl.col("estado_maquina") == "ERROR").len().alias("tiempo_error_seg"),
        ])
    )

    # Si hay piezas registradas, las agrupamos por máquina/hora y las unimos al resumen
    if not df_piezas.is_empty():
        df_piezas_agg = (
            df_piezas.with_columns(pl.col("timestamp").dt.truncate("1h").alias("ventana_inicio"))
            .group_by(["maquina_id", "ventana_inicio"])
            .agg([
                pl.col("resultado").filter(pl.col("resultado") == "OK").len().alias("piezas_ok"),
                pl.col("resultado").filter(pl.col("resultado") == "KO").len().alias("piezas_ko"),
            ])
        )
        df_resumen = df_resumen.join(
            df_piezas_agg, on=["maquina_id", "ventana_inicio"], how="left"
        ).with_columns([
            pl.col("piezas_ok").fill_null(0),
            pl.col("piezas_ko").fill_null(0),
        ])
    else:
        df_resumen = df_resumen.with_columns([
            pl.lit(0).alias("piezas_ok"),
            pl.lit(0).alias("piezas_ko"),
        ])

    # Añadimos ventana_fin y granularidad para cuadrar con indicadores_resumen
    df_resumen = df_resumen.with_columns([
        (pl.col("ventana_inicio") + pl.duration(hours=1)).alias("ventana_fin"),
        pl.lit("HORARIO").alias("granularidad"),
    ])

    logger.info(f"Bloques horarios generados: {df_resumen.height}")
    return df_resumen


# TAREA 3: Guardar resúmenes, marcar lecturas como procesadas y borrar > 48 horas
@task(name="3-Guardar-Y-Purgar-48h", retries=2)
def guardar_y_limpiar(df_resumen: pl.DataFrame, ids_procesados: list[int]):
    logger = get_run_logger()
    conn = psycopg2.connect(dbname=DB_NAME, user=DB_USER, password=DB_PASS, host="localhost")

    try:
        with conn.cursor() as cur:
            # 3A. Insertar resúmenes respetando la restricción UNIQUE (maquina_id, granularidad, ventana_inicio)
            if not df_resumen.is_empty():
                sql_insert = """
                    INSERT INTO indicadores_resumen (
                        maquina_id, granularidad, ventana_inicio, ventana_fin,
                        muestras_count, temp_extrusor_media, temp_extrusor_max,
                        consumo_kwh_total, tiempo_activa_seg, tiempo_error_seg,
                        piezas_ok, piezas_ko
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (maquina_id, granularidad, ventana_inicio)
                    DO UPDATE SET
                        muestras_count = EXCLUDED.muestras_count,
                        temp_extrusor_media = EXCLUDED.temp_extrusor_media,
                        temp_extrusor_max = EXCLUDED.temp_extrusor_max,
                        consumo_kwh_total = EXCLUDED.consumo_kwh_total,
                        tiempo_activa_seg = EXCLUDED.tiempo_activa_seg,
                        tiempo_error_seg = EXCLUDED.tiempo_error_seg,
                        piezas_ok = EXCLUDED.piezas_ok,
                        piezas_ko = EXCLUDED.piezas_ko;
                """
                for fila in df_resumen.to_dicts():
                    cur.execute(sql_insert, (
                        fila["maquina_id"],
                        fila["granularidad"],
                        fila["ventana_inicio"],
                        fila["ventana_fin"],
                        fila["muestras_count"],
                        fila["temp_extrusor_media"],
                        fila["temp_extrusor_max"],
                        fila["consumo_kwh_total"],
                        fila["tiempo_activa_seg"],
                        fila["tiempo_error_seg"],
                        fila["piezas_ok"],
                        fila["piezas_ko"],
                    ))
                logger.info(f"Guardados {df_resumen.height} resúmenes horarios en PostgreSQL.")

            # 3B. Marcar filas crudas como procesadas
            if ids_procesados:
                cur.execute(
                    "UPDATE telemetria_cruda SET procesado_resumen = TRUE WHERE id = ANY(%s);",
                    (ids_procesados,)
                )

            # 3C. Política de retención: borrar telemetría cruda ya procesada con > 48 horas
            cur.execute("""
                DELETE FROM telemetria_cruda
                WHERE procesado_resumen = TRUE
                  AND timestamp < NOW() - INTERVAL '48 hours';
            """)
            logger.info(f"Retención 48h: {cur.rowcount} filas antiguas eliminadas.")

        conn.commit()
    finally:
        conn.close()


# FLOW PRINCIPAL DE PREFECT
@flow(name="Smartek-Pipeline-Horarios")
def pipeline_smartek():
    df_tel, df_piezas = extraer_datos()

    if not df_tel.is_empty():
        ids = df_tel["id"].to_list()
        df_resumen = transformar_con_polars(df_tel, df_piezas)
        guardar_y_limpiar(df_resumen, ids)
    else:
        # Aunque no haya horas nuevas cerradas, ejecutamos la limpieza de 48h
        guardar_y_limpiar(pl.DataFrame(), [])


if __name__ == "__main__":
    # Programa el flujo para ejecutarse automáticamente cada hora en punto
    pipeline_smartek.serve(name="resumen-horario-smartek", cron="0 * * * *")