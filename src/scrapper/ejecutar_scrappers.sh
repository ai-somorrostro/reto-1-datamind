#!/usr/bin/env bash
# Lanza los cuatro scrappers uno detrás de otro. Pensado para cron, separado de Logstash:
#   - Los scrappers escriben en src/scrapper/datos/*.ndjson, datos/wiki_bambu_detalle/*.json y src/scrapper/logs/*.log
#   - Logstash solo lee esos ficheros (infra/logstash/pipeline/scrapper.conf)
#
# Ejemplo de crontab (crontab -e), cada hora en el minuto 5:
#   5 * * * * /ruta/al/repo/src/scrapper/ejecutar_scrappers.sh >> /tmp/scrappers_cron.log 2>&1
#
# Si usas un entorno virtual, exporta PYTHON con su ruta, p. ej.:
#   PYTHON=/ruta/al/repo/.venv/bin/python3 /ruta/al/repo/src/scrapper/ejecutar_scrappers.sh

set -u
cd "$(dirname "$0")"
PYTHON="${PYTHON:-python3}"

fallos=0
for script in manual-de-la-planta.py procedimiento-de-mantenimiento.py partes-diarios.py scrapper_wiki_bambu.py; do
    echo "[$(date '+%F %T')] Ejecutando $script"
    if ! "$PYTHON" "$script"; then
        echo "[$(date '+%F %T')] ERROR en $script" >&2
        fallos=$((fallos + 1))
    fi
done

exit "$fallos"
