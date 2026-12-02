---
url: "http://192.168.136.214:18080/manual/energia"
titulo: "Energía · Manual de la planta"
revision: "20dc8a5ca5"
fuente: "manual"
fecha_scrapeo: "2026-12-02T19:15:17.172672+00:00"
hash_contenido: "5b205dfbbb25add90c0e6eabe9ef894d5fc57a9d09c0a0d7e753a86cb8fd395b"
---

# Energía

Consumo de cada máquina, cuadros eléctricos, fotovoltaica, contador y tarifa

La planta mide su electricidad como una fábrica real: cada máquina da su potencia, cada cuadro tiene su analizador de red y en la acometida hay un contador general. Tiene además una instalación fotovoltaica. La tarifa es ficticia.

## Cómo se reparte

```
meter-main (contador general, en la acometida)
├── meter-printers  → las seis impresoras
├── meter-line      → cubas, brazos, cinta, cámara y almacén
├── meter-charging  → los dos cargadores de los robots (charger-01, charger-02)
├── meter-services  → climatización (hvac-01) e iluminación (lighting-01)
└── resta lo que genera la fotovoltaica (pv-01)
```

Analizadores de red y el cuadro eléctrico que mide cada uno

| Analizador       | Cuadro                         | Qué suma                               | Factor de potencia   |
|------------------|--------------------------------|----------------------------------------|----------------------|
| `meter-printers` | Impresoras                     | Las seis impresoras                    | 0,97                 |
| `meter-line`     | Cubas, brazos, cinta y almacén | Cubas, brazos, cinta, cámara y almacén | 0,9                  |
| `meter-charging` | Carga de los robots móviles    | Los dos cargadores de los robots       | 0,95                 |
| `meter-services` | Climatización e iluminación    | Climatización e iluminación            | 0,88                 |

Cada analizador mide la suma de sus máquinas más un 1,5 % de pérdidas.

## Potencia de cada máquina

Cada máquina publica `power_w`, en vatios, en su telemetría. Depende de lo que hace en cada momento:

- **Impresora:** lo que más consume es la cama mientras calienta (1000 W). En reposo, 25 W.
- **Cuba:** la resistencia (800 W) entra y sale con el termostato.
- **Brazo:** 40 W en reposo y 130 W moviéndose.
- **Almacén:** 60 W en reposo y 450 W más moviéndose.
- **Cargador:** 1000 W con un robot cargando y 10 W en espera.

## Analizadores de red: meter-printers, meter-line, meter-charging y meter-services

Telemetría de un analizador de red, tema factory/meter-XXX/telemetry

| Dato                                           | Unidad   | Qué es                                                |
|------------------------------------------------|----------|-------------------------------------------------------|
| `voltage_l1_v`, `voltage_l2_v`, `voltage_l3_v` | V        | Tensión de cada fase.                                 |
| `current_l1_a`, `current_l2_a`, `current_l3_a` | A        | Corriente de cada fase.                               |
| `frequency_hz`                                 | Hz       | Frecuencia de la red.                                 |
| `voltage_thd_pct`, `current_thd_pct`           | %        | Distorsión armónica de la tensión y de la corriente.  |
| `power_factor`                                 | de 0 a 1 | Factor de potencia.                                   |
| `active_power_kw`                              | kW       | Potencia activa.                                      |
| `reactive_power_kvar`                          | kvar     | Potencia reactiva.                                    |
| `apparent_power_kva`                           | kVA      | Potencia aparente.                                    |
| `active_energy_kwh`                            | kWh      | Energía activa acumulada desde que arrancó la planta. |
| `reactive_energy_kvarh`                        | kvarh    | Energía reactiva acumulada.                           |

Ejemplo real de un mensaje del tema `factory/meter-services/telemetry`:

```json
{
  "id": "063bb3ac-52e5-46a2-bb42-763a8d0ce2b1",
  "type": "telemetry",
  "deviceId": "meter-services",
  "deviceType": "power_meter",
  "timestamp": "2026-11-16T12:18:08.374+00:00",
  "payload": {
    "voltage_l1_v": 231.4,
    "voltage_l2_v": 229.6,
    "voltage_l3_v": 229.9,
    "current_l1_a": 16.25,
    "current_l2_a": 15.49,
    "current_l3_a": 16.71,
    "frequency_hz": 50.021,
    "voltage_thd_pct": 1.96,
    "current_thd_pct": 7.8,
    "power_factor": 0.88,
    "active_power_kw": 10.071,
    "reactive_power_kvar": 5.436,
    "apparent_power_kva": 11.445,
    "active_energy_kwh": 13.946,
    "reactive_energy_kvarh": 7.527
  }
}
```

## Contador general: meter-main

Tiene los mismos datos eléctricos que un analizador y, además:

Telemetría del contador general meter-main, tema factory/meter-main/telemetry

| Dato                                         | Unidad   | Qué es                                                                                            |
|----------------------------------------------|----------|---------------------------------------------------------------------------------------------------|
| `active_power_kw`                            | kW       | Potencia neta: positiva si la planta coge de la red, negativa si le vende.                        |
| `imported_power_kw`, `exported_power_kw`     | kW       | Lo que coge de la red y lo que le vende ahora.                                                    |
| `imported_energy_kwh`, `exported_energy_kwh` | kWh      | Lecturas acumuladas del contador. Empiezan en un valor alto, como un contador con años.           |
| `tariff_period`                              | -        | Periodo de la tarifa: de `P1` (el más caro) a `P6` (el más barato).                               |
| `price_eur_kwh`                              | €/kWh    | Precio de la energía ahora.                                                                       |
| `cost_eur`                                   | €        | Coste acumulado desde que arrancó la planta.                                                      |
| `export_income_eur`                          | €        | Ingresos acumulados por la energía vendida.                                                       |
| `avg_power_15min_kw`                         | kW       | Potencia media del último cuarto de hora cerrado. Vale `null` hasta que cierra el primero entero. |
| `max_demand_kw`                              | kW       | Maxímetro: la mayor media de un cuarto de hora en el mes.                                         |
| `contracted_power_kw`                        | kW       | Potencia contratada en el periodo actual.                                                         |

Ejemplo real de un mensaje del tema `factory/meter-main/telemetry`:

```json
{
  "id": "f73ca5a9-decb-4c9a-8356-38e765b5a553",
  "type": "telemetry",
  "deviceId": "meter-main",
  "deviceType": "main_meter",
  "timestamp": "2026-11-16T12:18:08.374+00:00",
  "payload": {
    "voltage_l1_v": 230.1,
    "voltage_l2_v": 229.7,
    "voltage_l3_v": 230.4,
    "current_l1_a": 16.11,
    "current_l2_a": 15.87,
    "current_l3_a": 15.82,
    "frequency_hz": 49.998,
    "voltage_thd_pct": 1.87,
    "current_thd_pct": 8.21,
    "power_factor": 0.835,
    "active_power_kw": 9.451,
    "reactive_power_kvar": 6.232,
    "apparent_power_kva": 11.321,
    "imported_power_kw": 9.451,
    "exported_power_kw": 0.0,
    "imported_energy_kwh": 184331.924,
    "exported_energy_kwh": 21870.0,
    "reactive_energy_kvarh": 8.215,
    "tariff_period": "P2",
    "price_eur_kwh": 0.18,
    "cost_eur": 2.1464,
    "export_income_eur": 0.0,
    "avg_power_15min_kw": 9.68,
    "max_demand_kw": 9.755,
    "contracted_power_kw": 20.0
  }
}
```

## Tarifa

Tarifa eléctrica de la planta: precio y potencia contratada de cada periodo

| Periodo   | Precio (€/kWh)   |   Potencia contratada (kW) |
|-----------|------------------|----------------------------|
| `P1`      | 0,21             |                         20 |
| `P2`      | 0,18             |                         20 |
| `P3`      | 0,15             |                         20 |
| `P4`      | 0,13             |                         20 |
| `P5`      | 0,11             |                         20 |
| `P6`      | 0,09             |                         25 |

Tarifa ficticia. De lunes a viernes el periodo depende de la hora y del mes; sábados y domingos, todo el día es P6.

- La energía que la planta vende a la red se paga a 0,05 €/kWh.
- Al cerrar cada cuarto de hora del reloj se publica el aviso `load-curve`, con la curva de carga de ese cuarto: `start` y `end` (principio y fin del cuarto, en hora local), `period` (periodo de la tarifa), `imported_energy_kwh` y `exported_energy_kwh` (kWh cogidos de la red y vendidos), `avg_power_kw` (potencia media, kW) y `cost_eur` (coste, €).
- Si la media de un cuarto de hora supera la potencia contratada, se publica además el aviso `power-exceeded`, con `avg_power_kw` (la media, kW), `contracted_power_kw` (la contratada, kW) y `period`.
- La web enseña la tarifa del día hora a hora, en la pestaña «Energía».

## Fotovoltaica, climatización, iluminación y ambiente

Telemetría de la fotovoltaica pv-01, la climatización hvac-01, la iluminación lighting-01 y el ambiente ambient-01

| Equipo                          | Dato                   | Unidad   | Qué es                                                             |
|---------------------------------|------------------------|----------|--------------------------------------------------------------------|
| `pv-01`, fotovoltaica de 20 kWp | `generated_power_kw`   | kW       | Potencia que genera ahora.                                         |
| `pv-01`, fotovoltaica de 20 kWp | `generated_energy_kwh` | kWh      | Energía generada desde que arrancó la planta.                      |
| `pv-01`, fotovoltaica de 20 kWp | `irradiance`           | W/m²     | Sol que llega a los paneles.                                       |
| `hvac-01`, climatización        | `mode`                 | -        | `HEAT` (calienta), `COOL` (enfría) o `VENTILATION` (solo ventila). |
| `hvac-01`, climatización        | `setpoint`             | °C       | Consigna: 19 °C en invierno y 26 °C en verano.                     |
| `hvac-01`, climatización        | `power_w`              | W        | Potencia eléctrica.                                                |
| `lighting-01`, iluminación      | `level`                | %        | Nivel de las luces. Baja con buena luz natural.                    |
| `lighting-01`, iluminación      | `power_w`              | W        | Potencia eléctrica.                                                |
| `ambient-01`, ambiente          | `outdoor_temp`         | °C       | Temperatura de fuera.                                              |
| `ambient-01`, ambiente          | `indoor_temp`          | °C       | Temperatura de la nave.                                            |
| `ambient-01`, ambiente          | `indoor_humidity`      | %        | Humedad de la nave.                                                |
| `ambient-01`, ambiente          | `irradiance`           | W/m²     | Sol.                                                               |
| `ambient-01`, ambiente          | `cloud_cover`          | de 0 a 1 | Nubes: 0 es cielo despejado y 1, cubierto.                         |

Ejemplo real de un mensaje del tema `factory/pv-01/telemetry`:

```json
{
  "id": "db1978c4-f4fe-4982-9c27-4fd5aac03920",
  "type": "telemetry",
  "deviceId": "pv-01",
  "deviceType": "pv",
  "timestamp": "2026-11-16T12:18:08.373+00:00",
  "payload": {
    "generated_power_kw": 2.822,
    "generated_energy_kwh": 3.876,
    "irradiance": 165.0
  }
}
```

Ejemplo real de un mensaje del tema `factory/hvac-01/telemetry`:

```json
{
  "id": "e4d1aae8-9f0e-4af9-ab87-d6cbdce538c2",
  "type": "telemetry",
  "deviceId": "hvac-01",
  "deviceType": "hvac",
  "timestamp": "2026-11-16T12:18:08.373+00:00",
  "payload": {
    "mode": "HEAT",
    "setpoint": 19.0,
    "power_w": 7951.2
  }
}
```

Ejemplo real de un mensaje del tema `factory/lighting-01/telemetry`:

```json
{
  "id": "5f2d7d70-8cf4-4ca7-ae64-c36af6796c2d",
  "type": "telemetry",
  "deviceId": "lighting-01",
  "deviceType": "lighting",
  "timestamp": "2026-11-16T12:18:08.373+00:00",
  "payload": {
    "level": 76.9,
    "power_w": 1845.5
  }
}
```

Ejemplo real de un mensaje del tema `factory/ambient-01/telemetry`:

```json
{
  "id": "54afdcdd-f705-4d80-9e45-cab261d94f25",
  "type": "telemetry",
  "deviceId": "ambient-01",
  "deviceType": "ambient",
  "timestamp": "2026-11-16T12:18:08.373+00:00",
  "payload": {
    "outdoor_temp": 9.83,
    "indoor_temp": 19.07,
    "indoor_humidity": 54.3,
    "irradiance": 165.6,
    "cloud_cover": 0.79
  }
}
```

[← Almacén automático](/manual/almacen)[Acceso a los datos →](/manual/datos)
