# Configuración del stack Elastic (`smartek`)

> Por seguridad, los tokens, API keys y claves de cifrado están sustituidos por `"<REDACTADO>"`.

## Qué hay en cada carpeta

- `elasticsearch/`: configuración de los 3 nodos del clúster (`elasticsearch-node1.yml`, `elasticsearch-node2.yml`, `elasticsearch-node3.yml`) con seguridad y SSL entre nodos (`192.168.136.166`, `192.168.136.244`, `192.168.136.152`).
- `kibana/`: configuración de Kibana (`kibana.yml`) y dashboards exportados (`dashboards_kibana.ndjson`).
- `metricbeat/`: configuración base (`metricbeat.yml`) y módulo Prometheus (`modules.d/prometheus.yml`) para recoger métricas de GPU en `g5-gpu` desde `nvidia_gpu_exporter` (`127.0.0.1:9835`).
- `../infra/logstash/`: configuración de Logstash (`pipelines.yml`, `scrapper_datos.conf` y `scrapper_logs.conf`).

## Cómo llegan los logs de `g5-gpu` a Logstash

Los scrappers se ejecutan en `g5-gpu` y escriben sus logs diarios en `scrapper/logs/*.log`.
Una tarea `cron` en `g5-gpu` ejecuta `rsync` cada 5 minutos mediante clave SSH hacia la VM `g5-logstash-kibana` (`g5@192.168.136.173`), donde Logstash los lee con `sincedb` y los procesa con `grok` hacia índices diarios `scraping-log-YYYY.MM.DD`.
