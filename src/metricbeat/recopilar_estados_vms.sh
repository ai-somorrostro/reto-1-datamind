#!/usr/bin/env bash
# Muestra CPU y RAM de cada VM en los últimos 5 minutos

# 1. Lee la clave del .env
source "$(dirname "$0")/../../.env"
KEY=$(printf '%s' "$ES_API_KEY_METRICBEAT" | tr -d '\r\n "')
case "$KEY" in *:*) KEY=$(printf '%s' "$KEY" | base64 -w0) ;; esac

# 2. Pregunta a Elasticsearch con SQL y escribe la tabla en pantalla
curl -s -k -X POST "https://192.168.136.166:9200/_sql?format=txt" \
  -H "Authorization: ApiKey $KEY" -H "Content-Type: application/json" \
  -d '{"query": "SELECT host.name AS maquina, COUNT(*) AS eventos, ROUND(AVG(system.cpu.total.norm.pct)*100,1) AS cpu_pct, ROUND(AVG(system.memory.used.pct)*100,1) AS ram_pct FROM \"metricbeat-*\" WHERE \"@timestamp\" > NOW() - INTERVAL 5 MINUTES GROUP BY host.name"}'