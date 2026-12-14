-- ==============================================================================
-- ESQUEMA DE BASE DE DATOS: SMARTEK / NEUROFACTORY 4.0 (PostgreSQL 16)
-- Proyecto: Reto 1 - DataMind (DataBot Solutions)
-- Descripción: Modelo relacional para almacenar telemetría IoT en tiempo real,
--              trazabilidad de producción, alarmas y agregaciones horarias/diarias.
-- ==============================================================================

SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SET client_min_messages = warning;

-- ==============================================================================
-- 1. TABLAS MAESTRAS (Catálogo de planta y órdenes de fabricación)
-- ==============================================================================

-- Catálogo de equipos físicos de la fábrica (Impresoras Bambu, robots MiR, brazo Dobot)
CREATE TABLE public.maquinas (
    maquina_id character varying(50) PRIMARY KEY, -- Identificador único de máquina (ej. 'BAMBU-01', 'MIR-01')
    tipo character varying(30) NOT NULL,          -- Categoría del equipo ('IMPRESORA_3D', 'AGV', 'BRAZO_ROBOTICO')
    ubicacion character varying(50),              -- Zona o celda de trabajo dentro de la planta
    activa boolean DEFAULT true                   -- Estado operativo de alta en el sistema
);

-- Registro de órdenes de fabricación / lotes solicitados en la planta
CREATE TABLE public.pedidos (
    process_id character varying(64) PRIMARY KEY, -- Identificador único del lote/proceso enviado por MQTT
    modelo_pieza character varying(100),          -- Referencia o nombre de la pieza a fabricar
    cantidad_objetivo integer,                    -- Número total de unidades solicitadas en el pedido
    estado character varying(20),                 -- Estado del lote ('PENDIENTE', 'EN_CURSO', 'COMPLETADO', 'CANCELADO')
    fecha_inicio timestamp with time zone,        -- Marca temporal de arranque del pedido
    fecha_fin timestamp with time zone            -- Marca temporal de finalización del pedido
);


-- ==============================================================================
-- 2. TABLAS TRANSACCIONALES Y DE INGESTA EN TIEMPO REAL (Desde Kafka)
-- ==============================================================================

-- Lecturas de sensores enviadas cada segundo por las máquinas vía MQTT -> Kafka.
-- Nota: Sujeta a política de retención de 48h tras ser procesada por Prefect.
CREATE TABLE public.telemetria_cruda (
    id bigserial PRIMARY KEY,                                   -- Clave primaria autoincremental de 64 bits (soporta millones de lecturas)
    maquina_id character varying(50) REFERENCES public.maquinas(maquina_id) ON DELETE CASCADE,
    "timestamp" timestamp with time zone NOT NULL,              -- Instante exacto de captura del sensor (con zona horaria)
    estado_maquina character varying(20),                       -- Estado instantáneo ('IDLE', 'PRINTING', 'RUNNING', 'ERROR')
    temperatura_extrusor numeric(5,2),                          -- Temperatura de boquilla en °C (hasta 999.99 °C)
    temperatura_cama numeric(5,2),                              -- Temperatura de cama caliente en °C
    consumo_watts numeric(7,2),                                 -- Potencia eléctrica instantánea consumida en Vatios (W)
    velocidad_porcentaje integer,                               -- Factor de velocidad de operación (%)
    procesado_resumen boolean DEFAULT false                     -- Flag de control: FALSE = pendiente de agregar por Prefect; TRUE = ya resumido
);

-- Registro unitario de control de calidad por cada pieza terminada
CREATE TABLE public.produccion_piezas (
    pieza_id bigserial PRIMARY KEY,                             -- Identificador único de pieza fabricada
    process_id character varying(64) REFERENCES public.pedidos(process_id) ON DELETE SET NULL, -- Si se borra el pedido, se conserva el historial de la pieza
    maquina_id character varying(50) REFERENCES public.maquinas(maquina_id) ON DELETE CASCADE,
    resultado character varying(10) NOT NULL,                   -- Veredicto de calidad ('OK' o 'KO')
    motivo_defecto character varying(100),                      -- Causa del fallo en caso de pieza 'KO' (ej. 'WARPING', 'SPAGHETTI')
    "timestamp" timestamp with time zone NOT NULL,              -- Momento en que finalizó la inspección de la pieza
    
    -- Garantiza integridad de dominio: solo admite valores 'OK' o 'KO'
    CONSTRAINT produccion_piezas_resultado_check CHECK (resultado IN ('OK', 'KO'))
);

-- Histórico de fallos, paradas e incidencias técnicas reportadas por los equipos
CREATE TABLE public.alarmas (
    alarma_id bigserial PRIMARY KEY,                            -- Identificador único del evento de alarma
    maquina_id character varying(50) REFERENCES public.maquinas(maquina_id) ON DELETE CASCADE,
    process_id character varying(64) REFERENCES public.pedidos(process_id) ON DELETE SET NULL,
    codigo_hms character varying(50) NOT NULL,                  -- Código de error estándar (ej. códigos HMS de Bambu Lab)
    severidad character varying(20),                            -- Nivel de criticidad ('INFO', 'WARNING', 'CRITICAL')
    descripcion text,                                           -- Mensaje detallado de la incidencia
    fecha_inicio timestamp with time zone NOT NULL,             -- Momento en que saltó la alarma
    fecha_resolucion timestamp with time zone                   -- Momento en que se subsanó (NULL si sigue activa)
);


-- ==============================================================================
-- 3. TABLA ANALÍTICA / AGREGADA (Alimentada por Prefect + Polars)
-- ==============================================================================

-- Métricas consolidadas por ventanas de tiempo (horarias y diarias) para analítica rápida
CREATE TABLE public.indicadores_resumen (
    resumen_id bigserial PRIMARY KEY,                           -- Identificador único del registro agregado
    maquina_id character varying(50) REFERENCES public.maquinas(maquina_id) ON DELETE CASCADE,
    granularidad character varying(10) NOT NULL,                -- Tipo de ventana temporal ('HORARIO' o 'DIARIO')
    ventana_inicio timestamp with time zone NOT NULL,           -- Inicio del bloque temporal (ej. 10:00:00)
    ventana_fin timestamp with time zone NOT NULL,              -- Fin del bloque temporal (ej. 11:00:00)
    muestras_count integer NOT NULL,                            -- Total de lecturas crudas agregadas en esta ventana
    temp_extrusor_media numeric(5,2),                           -- Temperatura media del extrusor en el periodo (°C)
    temp_extrusor_max numeric(5,2),                             -- Pico máximo de temperatura alcanzado (°C)
    consumo_kwh_total numeric(8,4),                             -- Energía total consumida convertida a kilovatios-hora (kWh)
    tiempo_activa_seg integer DEFAULT 0,                        -- Segundos totales que la máquina estuvo produciendo
    tiempo_error_seg integer DEFAULT 0,                         -- Segundos totales que la máquina estuvo parada por error
    piezas_ok integer DEFAULT 0,                                -- Total de piezas válidas fabricadas en la ventana
    piezas_ko integer DEFAULT 0,                                -- Total de piezas defectuosas fabricadas en la ventana

    -- Solo permite granularidades 'HORARIO' o 'DIARIO'
    CONSTRAINT indicadores_resumen_granularidad_check CHECK (granularidad IN ('HORARIO', 'DIARIO')),
    
    -- Evita duplicados: solo puede existir un resumen por máquina, granularidad y ventana de inicio
    -- Permite hacer operaciones idempotentes (ON CONFLICT DO UPDATE) desde Prefect
    CONSTRAINT indicadores_resumen_unico_ventana UNIQUE (maquina_id, granularidad, ventana_inicio)
);


-- ==============================================================================
-- 4. ÍNDICES DE RENDIMIENTO (Optimización de consultas batch y dashboards)
-- ==============================================================================

-- Acelera la extracción de filas pendientes (procesado_resumen = FALSE) y el borrado de retención (> 48h)
CREATE INDEX idx_telemetria_ts ON public.telemetria_cruda USING btree ("timestamp", procesado_resumen);

-- Acelera las consultas analíticas filtradas por tipo de resumen (HORARIO/DIARIO) y rango de fechas
CREATE INDEX idx_indicadores_ventana ON public.indicadores_resumen USING btree (granularidad, ventana_inicio);
-- Acelera las consultas de última lectura por máquina en tiempo real (Grafana Operarios)
CREATE INDEX IF NOT EXISTS idx_telemetria_maquina_ts ON public.telemetria_cruda USING btree (maquina_id, "timestamp" DESC);
