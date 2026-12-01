--
-- PostgreSQL database dump
--

\restrict ZmQsWRVFlmLGFqW5O21ULwg0UzH98w3xJyGfuUGUadNPWqATPgeh3g3krudZ1Ju

-- Dumped from database version 16.16
-- Dumped by pg_dump version 16.16

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: alarmas; Type: TABLE; Schema: public; Owner: USUARIO_POSTGRES
--

CREATE TABLE public.alarmas (
    alarma_id bigint NOT NULL,
    maquina_id character varying(50),
    process_id character varying(64),
    codigo_hms character varying(50) NOT NULL,
    severidad character varying(20),
    descripcion text,
    fecha_inicio timestamp with time zone NOT NULL,
    fecha_resolucion timestamp with time zone
);


ALTER TABLE public.alarmas OWNER TO USUARIO_POSTGRES;

--
-- Name: alarmas_alarma_id_seq; Type: SEQUENCE; Schema: public; Owner: USUARIO_POSTGRES
--

CREATE SEQUENCE public.alarmas_alarma_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.alarmas_alarma_id_seq OWNER TO USUARIO_POSTGRES;

--
-- Name: alarmas_alarma_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: USUARIO_POSTGRES
--

ALTER SEQUENCE public.alarmas_alarma_id_seq OWNED BY public.alarmas.alarma_id;


--
-- Name: indicadores_resumen; Type: TABLE; Schema: public; Owner: USUARIO_POSTGRES
--

CREATE TABLE public.indicadores_resumen (
    resumen_id bigint NOT NULL,
    maquina_id character varying(50),
    granularidad character varying(10) NOT NULL,
    ventana_inicio timestamp with time zone NOT NULL,
    ventana_fin timestamp with time zone NOT NULL,
    muestras_count integer NOT NULL,
    temp_extrusor_media numeric(5,2),
    temp_extrusor_max numeric(5,2),
    consumo_kwh_total numeric(8,4),
    tiempo_activa_seg integer DEFAULT 0,
    tiempo_error_seg integer DEFAULT 0,
    piezas_ok integer DEFAULT 0,
    piezas_ko integer DEFAULT 0,
    CONSTRAINT indicadores_resumen_granularidad_check CHECK (((granularidad)::text = ANY ((ARRAY['HORARIO'::character varying, 'DIARIO'::character varying])::text[])))
);


ALTER TABLE public.indicadores_resumen OWNER TO USUARIO_POSTGRES;

--
-- Name: indicadores_resumen_resumen_id_seq; Type: SEQUENCE; Schema: public; Owner: USUARIO_POSTGRES
--

CREATE SEQUENCE public.indicadores_resumen_resumen_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.indicadores_resumen_resumen_id_seq OWNER TO USUARIO_POSTGRES;

--
-- Name: indicadores_resumen_resumen_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: USUARIO_POSTGRES
--

ALTER SEQUENCE public.indicadores_resumen_resumen_id_seq OWNED BY public.indicadores_resumen.resumen_id;


--
-- Name: maquinas; Type: TABLE; Schema: public; Owner: USUARIO_POSTGRES
--

CREATE TABLE public.maquinas (
    maquina_id character varying(50) NOT NULL,
    tipo character varying(30) NOT NULL,
    ubicacion character varying(50),
    activa boolean DEFAULT true
);


ALTER TABLE public.maquinas OWNER TO USUARIO_POSTGRES;

--
-- Name: pedidos; Type: TABLE; Schema: public; Owner: USUARIO_POSTGRES
--

CREATE TABLE public.pedidos (
    process_id character varying(64) NOT NULL,
    modelo_pieza character varying(100),
    cantidad_objetivo integer,
    estado character varying(20),
    fecha_inicio timestamp with time zone,
    fecha_fin timestamp with time zone
);


ALTER TABLE public.pedidos OWNER TO USUARIO_POSTGRES;

--
-- Name: produccion_piezas; Type: TABLE; Schema: public; Owner: USUARIO_POSTGRES
--

CREATE TABLE public.produccion_piezas (
    pieza_id bigint NOT NULL,
    process_id character varying(64),
    maquina_id character varying(50),
    resultado character varying(10) NOT NULL,
    motivo_defecto character varying(100),
    "timestamp" timestamp with time zone NOT NULL,
    CONSTRAINT produccion_piezas_resultado_check CHECK (((resultado)::text = ANY ((ARRAY['OK'::character varying, 'KO'::character varying])::text[])))
);


ALTER TABLE public.produccion_piezas OWNER TO USUARIO_POSTGRES;

--
-- Name: produccion_piezas_pieza_id_seq; Type: SEQUENCE; Schema: public; Owner: USUARIO_POSTGRES
--

CREATE SEQUENCE public.produccion_piezas_pieza_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.produccion_piezas_pieza_id_seq OWNER TO USUARIO_POSTGRES;

--
-- Name: produccion_piezas_pieza_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: USUARIO_POSTGRES
--

ALTER SEQUENCE public.produccion_piezas_pieza_id_seq OWNED BY public.produccion_piezas.pieza_id;


--
-- Name: telemetria_cruda; Type: TABLE; Schema: public; Owner: USUARIO_POSTGRES
--

CREATE TABLE public.telemetria_cruda (
    id bigint NOT NULL,
    maquina_id character varying(50),
    "timestamp" timestamp with time zone NOT NULL,
    estado_maquina character varying(20),
    temperatura_extrusor numeric(5,2),
    temperatura_cama numeric(5,2),
    consumo_watts numeric(7,2),
    velocidad_porcentaje integer,
    procesado_resumen boolean DEFAULT false
);


ALTER TABLE public.telemetria_cruda OWNER TO USUARIO_POSTGRES;

--
-- Name: telemetria_cruda_id_seq; Type: SEQUENCE; Schema: public; Owner: USUARIO_POSTGRES
--

CREATE SEQUENCE public.telemetria_cruda_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.telemetria_cruda_id_seq OWNER TO USUARIO_POSTGRES;

--
-- Name: telemetria_cruda_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: USUARIO_POSTGRES
--

ALTER SEQUENCE public.telemetria_cruda_id_seq OWNED BY public.telemetria_cruda.id;


--
-- Name: alarmas alarma_id; Type: DEFAULT; Schema: public; Owner: USUARIO_POSTGRES
--

ALTER TABLE ONLY public.alarmas ALTER COLUMN alarma_id SET DEFAULT nextval('public.alarmas_alarma_id_seq'::regclass);


--
-- Name: indicadores_resumen resumen_id; Type: DEFAULT; Schema: public; Owner: USUARIO_POSTGRES
--

ALTER TABLE ONLY public.indicadores_resumen ALTER COLUMN resumen_id SET DEFAULT nextval('public.indicadores_resumen_resumen_id_seq'::regclass);


--
-- Name: produccion_piezas pieza_id; Type: DEFAULT; Schema: public; Owner: USUARIO_POSTGRES
--

ALTER TABLE ONLY public.produccion_piezas ALTER COLUMN pieza_id SET DEFAULT nextval('public.produccion_piezas_pieza_id_seq'::regclass);


--
-- Name: telemetria_cruda id; Type: DEFAULT; Schema: public; Owner: USUARIO_POSTGRES
--

ALTER TABLE ONLY public.telemetria_cruda ALTER COLUMN id SET DEFAULT nextval('public.telemetria_cruda_id_seq'::regclass);


--
-- Name: alarmas alarmas_pkey; Type: CONSTRAINT; Schema: public; Owner: USUARIO_POSTGRES
--

ALTER TABLE ONLY public.alarmas
    ADD CONSTRAINT alarmas_pkey PRIMARY KEY (alarma_id);


--
-- Name: indicadores_resumen indicadores_resumen_maquina_id_granularidad_ventana_inicio_key; Type: CONSTRAINT; Schema: public; Owner: USUARIO_POSTGRES
--

ALTER TABLE ONLY public.indicadores_resumen
    ADD CONSTRAINT indicadores_resumen_maquina_id_granularidad_ventana_inicio_key UNIQUE (maquina_id, granularidad, ventana_inicio);


--
-- Name: indicadores_resumen indicadores_resumen_pkey; Type: CONSTRAINT; Schema: public; Owner: USUARIO_POSTGRES
--

ALTER TABLE ONLY public.indicadores_resumen
    ADD CONSTRAINT indicadores_resumen_pkey PRIMARY KEY (resumen_id);


--
-- Name: maquinas maquinas_pkey; Type: CONSTRAINT; Schema: public; Owner: USUARIO_POSTGRES
--

ALTER TABLE ONLY public.maquinas
    ADD CONSTRAINT maquinas_pkey PRIMARY KEY (maquina_id);


--
-- Name: pedidos pedidos_pkey; Type: CONSTRAINT; Schema: public; Owner: USUARIO_POSTGRES
--

ALTER TABLE ONLY public.pedidos
    ADD CONSTRAINT pedidos_pkey PRIMARY KEY (process_id);


--
-- Name: produccion_piezas produccion_piezas_pkey; Type: CONSTRAINT; Schema: public; Owner: USUARIO_POSTGRES
--

ALTER TABLE ONLY public.produccion_piezas
    ADD CONSTRAINT produccion_piezas_pkey PRIMARY KEY (pieza_id);


--
-- Name: telemetria_cruda telemetria_cruda_pkey; Type: CONSTRAINT; Schema: public; Owner: USUARIO_POSTGRES
--

ALTER TABLE ONLY public.telemetria_cruda
    ADD CONSTRAINT telemetria_cruda_pkey PRIMARY KEY (id);


--
-- Name: idx_indicadores_ventana; Type: INDEX; Schema: public; Owner: USUARIO_POSTGRES
--

CREATE INDEX idx_indicadores_ventana ON public.indicadores_resumen USING btree (granularidad, ventana_inicio);


--
-- Name: idx_telemetria_ts; Type: INDEX; Schema: public; Owner: USUARIO_POSTGRES
--

CREATE INDEX idx_telemetria_ts ON public.telemetria_cruda USING btree ("timestamp", procesado_resumen);


--
-- Name: alarmas alarmas_maquina_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: USUARIO_POSTGRES
--

ALTER TABLE ONLY public.alarmas
    ADD CONSTRAINT alarmas_maquina_id_fkey FOREIGN KEY (maquina_id) REFERENCES public.maquinas(maquina_id) ON DELETE CASCADE;


--
-- Name: alarmas alarmas_process_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: USUARIO_POSTGRES
--

ALTER TABLE ONLY public.alarmas
    ADD CONSTRAINT alarmas_process_id_fkey FOREIGN KEY (process_id) REFERENCES public.pedidos(process_id) ON DELETE SET NULL;


--
-- Name: indicadores_resumen indicadores_resumen_maquina_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: USUARIO_POSTGRES
--

ALTER TABLE ONLY public.indicadores_resumen
    ADD CONSTRAINT indicadores_resumen_maquina_id_fkey FOREIGN KEY (maquina_id) REFERENCES public.maquinas(maquina_id) ON DELETE CASCADE;


--
-- Name: produccion_piezas produccion_piezas_maquina_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: USUARIO_POSTGRES
--

ALTER TABLE ONLY public.produccion_piezas
    ADD CONSTRAINT produccion_piezas_maquina_id_fkey FOREIGN KEY (maquina_id) REFERENCES public.maquinas(maquina_id) ON DELETE CASCADE;


--
-- Name: produccion_piezas produccion_piezas_process_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: USUARIO_POSTGRES
--

ALTER TABLE ONLY public.produccion_piezas
    ADD CONSTRAINT produccion_piezas_process_id_fkey FOREIGN KEY (process_id) REFERENCES public.pedidos(process_id) ON DELETE SET NULL;


--
-- Name: telemetria_cruda telemetria_cruda_maquina_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: USUARIO_POSTGRES
--

ALTER TABLE ONLY public.telemetria_cruda
    ADD CONSTRAINT telemetria_cruda_maquina_id_fkey FOREIGN KEY (maquina_id) REFERENCES public.maquinas(maquina_id) ON DELETE CASCADE;


--
-- PostgreSQL database dump complete
--

\unrestrict ZmQsWRVFlmLGFqW5O21ULwg0UzH98w3xJyGfuUGUadNPWqATPgeh3g3krudZ1Ju

