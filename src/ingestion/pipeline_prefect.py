# ==============================================================================
# PIPELINE BATCH ORQUESTADO: PREFECT 3 + POLARS + POSTGRESQL (pipeline_prefect.py)
# Proyecto: Reto 1 - DataMind (Smartek / NeuroFactory 4.0)
# Descripción: Flujo programado cada hora en punto (cron "0 * * * *") que:
#              1. Extrae lecturas crudas pendientes de horas ya cerradas.
#              2. Limpia, agrega métricas usando deltas reales de tiempo y cruza
#                 piezas OK/KO usando Polars.
#              3. Guarda los resúmenes horarios en 'indicadores_resumen' (UPSERT),
#                 marca las lecturas como procesadas y purga datos > 48 horas.
# ==============================================================================

import os
import polars as pl
import psycopg2
from dotenv import load_dotenv
import sys
from pathlib import Path
from prefect import flow, task, get_run_logger, serve
from prefect.client.schemas.schedules import CronSchedule

# Permite importar el flow del scraper desde src/scrapper
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scrapper"))
from pipeline_scrapper import flow_scrapper_partes

# --- CONFIGURACIÓN Y CONEXIÓN A BASE DE DATOS ---
# Resuelve la ruta relativa al .env de la raíz para que funcione igual en desarrollo (julen) y producción (g5)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, "..", "..", ".env"))

DB_HOST = os.getenv("POSTGRES_HOST", "localhost")
DB_PORT = os.getenv("POSTGRES_PORT", "5432")
DB_USER = os.getenv("POSTGRES_USER", "USUARIO_POSTGRES")
DB_PASS = os.getenv("POSTGRES_PASSWORD", "CONTRASENA_POSTGRES")
DB_NAME = os.getenv("POSTGRES_DB", "smartek")

# URI de conexión empleada por ConnectorX + PyArrow para leer directamente hacia DataFrames de Polars
PG_URI = f"postgresql://{DB_USER}:{DB_PASS}@{DB_HOST}:{DB_PORT}/{DB_NAME}"


# ==============================================================================
# TAREA 1: EXTRACCIÓN DE DATOS CRUDOS (Con reintentos automáticos)
# ==============================================================================
@task(name="1-Extraer-Datos", retries=2, retry_delay_seconds=5)
def extraer_datos() -> tuple[pl.DataFrame, pl.DataFrame]:
    """
    Consulta PostgreSQL para obtener:
    - Telemetría cruda no procesada de horas completas ya finalizadas (< inicio de hora actual).
    - Piezas fabricadas (OK/KO) dentro del mismo rango temporal.
    """
    logger = get_run_logger()

    # Seleccionamos solo horas ya cerradas (date_trunc('hour', NOW())) para no generar resúmenes parciales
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

    # Extraemos la producción de piezas de las últimas 48h en horas ya cerradas para cruzar calidad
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


# ==============================================================================
# TAREA 2: LIMPIEZA, AGREGACIÓN Y CRUCE DE CALIDAD CON POLARS
# ==============================================================================
@task(name="2-Transformar-Con-Polars")
def transformar_con_polars(df_tel: pl.DataFrame, df_piezas: pl.DataFrame) -> pl.DataFrame:
    """
    Transforma los registros en bloques horarios consolidados por máquina:
    - Calcula el delta real en segundos (dt_seg) entre muestras consecutivas.
    - Trunca los timestamps a la hora exacta (ventana_inicio).
    - Calcula medias, máximos, energía en kWh (W * dt_seg / 3.6e6) y segundos activos/en error.
    - Cruza (LEFT JOIN) el conteo de piezas OK y KO producidas en esa misma ventana.
    """
    logger = get_run_logger()

    # Log de calidad de datos antes de transformar
    total_inicial = df_tel.height
    nulos_maquina = df_tel.filter(pl.col("maquina_id").is_null()).height
    nulos_consumo = df_tel.filter(pl.col("consumo_watts").is_null()).height
    logger.info(
        f"Calidad telemetría entrada -> Total: {total_inicial} | "
        f"maquina_id nulos: {nulos_maquina} | consumo_watts nulos: {nulos_consumo}"
    )

    # 1. Normalización temporal, limpieza de nulos y cálculo del delta real en segundos
    df_tel_limpio = (
        df_tel
        .filter(pl.col("maquina_id").is_not_null())
        .sort(["maquina_id", "timestamp"])
        .with_columns([
            pl.col("timestamp").dt.truncate("1h").alias("ventana_inicio"),
            pl.col("estado_maquina").fill_null("UNKNOWN").str.to_uppercase(),
            # Diferencia real en segundos respecto a la muestra anterior de la misma máquina.
            # Rellenamos la primera muestra con 1.0s y acotamos saltos > 60s (cortes de red/apagados).
            (
                pl.col("timestamp")
                .diff()
                .over("maquina_id")
                .dt.total_seconds()
                .fill_null(1.0)
                .clip(0.0, 60.0)
            ).alias("dt_seg"),
        ])
    )

    logger.info(
        f"Telemetría tras limpieza -> Válidas: {df_tel_limpio.height} | "
        f"Descartadas: {total_inicial - df_tel_limpio.height}"
    )

    # 2. Agregación vectorizada por máquina y ventana horaria
    df_resumen = (
        df_tel_limpio.group_by(["maquina_id", "ventana_inicio"])
        .agg([
            pl.len().alias("muestras_count"),
            pl.col("temperatura_extrusor").mean().round(2).alias("temp_extrusor_media"),
            pl.col("temperatura_extrusor").max().round(2).alias("temp_extrusor_max"),
            # Conversión energética real: sum(Watts * dt_seg) / 3.600.000
            (
                (pl.col("consumo_watts").fill_null(0.0) * pl.col("dt_seg")).sum() / 3_600_000.0
            ).round(4).alias("consumo_kwh_total"),
            # Tiempo real activo y en error sumando dt_seg en lugar de contar filas
            pl.col("dt_seg")
                .filter(pl.col("estado_maquina").is_in(["PRINTING", "RUNNING", "ACTIVE"]))
                .sum()
                .round(0)
                .cast(pl.Int64)
                .alias("tiempo_activa_seg"),
            pl.col("dt_seg")
                .filter(pl.col("estado_maquina") == "ERROR")
                .sum()
                .round(0)
                .cast(pl.Int64)
                .alias("tiempo_error_seg"),
        ])
    )

    # 3. Cruce con control de calidad (piezas OK vs KO)
    if not df_piezas.is_empty():
        df_piezas_agg = (
            df_piezas.with_columns(pl.col("timestamp").dt.truncate("1h").alias("ventana_inicio"))
            .group_by(["maquina_id", "ventana_inicio"])
            .agg([
                pl.col("resultado").filter(pl.col("resultado") == "OK").len().alias("piezas_ok"),
                pl.col("resultado").filter(pl.col("resultado") == "KO").len().alias("piezas_ko"),
            ])
        )
        # LEFT JOIN para conservar las horas en las que hubo telemetría aunque no terminara ninguna pieza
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

    # 4. Completamos las columnas de control de ventana requeridas por 'indicadores_resumen'
    df_resumen = df_resumen.with_columns([
        (pl.col("ventana_inicio") + pl.duration(hours=1)).alias("ventana_fin"),
        pl.lit("HORARIO").alias("granularidad"),
    ])

    logger.info(f"Bloques horarios generados: {df_resumen.height}")
    return df_resumen


# ==============================================================================
# TAREA 3: CARGA IDEMPOTENTE, MARCADO DE PROCESADOS Y RETENCIÓN 48H
# ==============================================================================
@task(name="3-Guardar-Y-Purgar-48h", retries=2)
def guardar_y_limpiar(df_resumen: pl.DataFrame, ids_procesados: list[int]):
    """
    Ejecuta en una única transacción atómica:
      A) Inserta o actualiza los indicadores horarios (ON CONFLICT DO UPDATE).
      B) Marca las lecturas crudas originales como procesadas (procesado_resumen = TRUE).
      C) Elimina telemetría cruda ya procesada con más de 48 horas de antigüedad.
    """
    logger = get_run_logger()
    conn = psycopg2.connect(dbname=DB_NAME, user=DB_USER, password=DB_PASS, host=DB_HOST, port=int(DB_PORT))

    try:
        with conn.cursor() as cur:
            # 3A. Carga idempotente (si se reejecuta el flujo sobre la misma hora, actualiza sin duplicar)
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

            # 3B. Actualización de estado para no volver a procesar estas filas en la siguiente ejecución
            if ids_procesados:
                cur.execute(
                    "UPDATE telemetria_cruda SET procesado_resumen = TRUE WHERE id = ANY(%s);",
                    (ids_procesados,)
                )

            # 3C. Política de retención: libera espacio en disco borrando datos crudos ya resumidos (> 48h)
            cur.execute("""
                DELETE FROM telemetria_cruda
                WHERE procesado_resumen = TRUE
                  AND timestamp < NOW() - INTERVAL '48 hours';
            """)
            logger.info(f"Retención 48h: {cur.rowcount} filas antiguas eliminadas.")

        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ==============================================================================
# FLOW PRINCIPAL DE PREFECT (Orquestador)
# ==============================================================================
@flow(name="Smartek-Pipeline-Horarios")
def pipeline_smartek():
    """Coordina el ciclo ETL completo de métricas horarias y mantenimiento de tabla cruda."""
    df_tel, df_piezas = extraer_datos()

    if not df_tel.is_empty():
        ids = df_tel["id"].to_list()
        df_resumen = transformar_con_polars(df_tel, df_piezas)
        guardar_y_limpiar(df_resumen, ids)
    else:
        # Si no hubo lecturas nuevas en la última hora, ejecuta igualmente la limpieza de retención 48h
        guardar_y_limpiar(pl.DataFrame(), [])


if __name__ == "__main__":
    # Deployment 1: Métricas horarias cada hora en punto
    deploy_horarios = pipeline_smartek.to_deployment(
        name="resumen-horario-smartek",
        schedules=[CronSchedule(cron="0 * * * *", timezone="Europe/Madrid")],
    )

    # Deployment 2: Scrapeo incremental de partes cada día a las 00:30 (hora española)
    deploy_scrapper_partes = flow_scrapper_partes.to_deployment(
        name="scrapper-partes-diario",
        schedules=[CronSchedule(cron="30 0 * * *", timezone="Europe/Madrid")],
    )

    # Mantiene ambos despliegues activos simultáneamente en el contenedor
    serve(deploy_horarios, deploy_scrapper_partes)