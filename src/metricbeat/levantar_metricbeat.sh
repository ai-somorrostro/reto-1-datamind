#!/usr/bin/env bash
# Levanta Metricbeat en las 5 VMs y deja una tarea (cron) que lo mantiene siempre en marcha.
# Se ejecuta UNA vez. Para probar con una sola VM:  HOSTS="192.168.136.166" ./levantar_metricbeats.sh

# 1. Las 5 máquinas (si defines HOSTS al ejecutar, usa esas en vez de estas)
HOSTS="${HOSTS:-192.168.136.166 192.168.136.244 192.168.136.152 192.168.136.173 g5-gpu}"

# 2. Recorre cada máquina, una por una
for host in $HOSTS; do
  echo "--- $host ---"

  # 3. Entra por SSH como usuario g5 y ejecuta lo que hay entre EOF y EOF EN ESA máquina
  ssh -o ConnectTimeout=5 -o StrictHostKeyChecking=no g5@$host bash -s <<'EOF'

    # 4. Va a la carpeta de Metricbeat (si no existe, avisa y pasa a la siguiente VM)
    cd ~/metricbeat-9.5.5-linux-x86_64 || { echo "  [ERROR] Metricbeat no está instalado"; exit 1; }

    # 5. Si ya estaba corriendo, lo para para empezar limpio
    pkill -x metricbeat; sleep 2

    # 6. Lo arranca en segundo plano (nohup = sigue vivo aunque cierres la terminal)
    nohup ./metricbeat -c metricbeat.yml > ~/metricbeat.log 2>&1 < /dev/null &
    sleep 2

    # 7. Instala el cron: cada 5 minutos mira si Metricbeat está corriendo y, si no, lo arranca.
    #    (borra antes la línea vieja, para no duplicarla si repites el script)
    (crontab -l 2>/dev/null | grep -v "metricbeat -c"; \
     echo '*/5 * * * * pgrep -x metricbeat >/dev/null || (cd /home/g5/metricbeat-9.5.5-linux-x86_64 && nohup ./metricbeat -c metricbeat.yml >> /home/g5/metricbeat.log 2>&1 < /dev/null &)') | crontab -

    # 8. Comprueba que ha arrancado y lo cuenta
    pgrep -x metricbeat > /dev/null && echo "  [OK] Metricbeat levantado y cron instalado" \
                                    || echo "  [ERROR] No ha arrancado, mira ~/metricbeat.log"
EOF
done