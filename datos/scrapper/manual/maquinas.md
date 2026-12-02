---
url: "http://192.168.136.214:18080/manual/maquinas"
titulo: "Máquinas y sus datos · Manual de la planta"
revision: "20dc8a5ca5"
fuente: "manual"
fecha_scrapeo: "2026-12-02T19:15:15.004210+00:00"
hash_contenido: "66828c279f55d9a7ff1029af747cc3a7ffe5a7179142a7de8edaeaeb6a7b6ccc"
---

# Máquinas y sus datos

Qué hace cada máquina, sus estados y cada dato que publica, con su unidad

Cada máquina publica dos cosas: su **telemetría**, una vez por segundo, y su **estado**, cuando cambia y cada 10 segundos. Los nombres de los temas y el sobre común de los mensajes están en [Acceso a los datos](/manual/datos).

## El estado común

Todas las máquinas dan su estado con las mismas palabras, en el tema `factory/{máquina}/status`:

| Estado (status)   | Qué significa                                                             |
|-------------------|---------------------------------------------------------------------------|
| `idle`            | Libre: no está haciendo nada.                                             |
| `busy`            | Trabajando.                                                               |
| `error`           | Parada por una alarma, esperando al operario.                             |
| `online`          | Encendido. Lo dan los equipos que no distinguen entre libre y trabajando. |

Qué estados comunes puede dar cada tipo de máquina

| Máquina                                                     | Estados que da          | Cuándo                                                                                      |
|-------------------------------------------------------------|-------------------------|---------------------------------------------------------------------------------------------|
| Impresoras                                                  | `idle`, `busy`, `error` | `error` en pausa por una alarma o con la impresión estropeada.                              |
| Brazos                                                      | `idle`, `busy`, `error` | `busy` mientras ejecuta un programa; `error` parado por una alarma.                         |
| Cinta                                                       | `idle`, `busy`, `error` | `busy` con alguna pieza encima; `error` atascada.                                           |
| Almacén                                                     | `idle`, `busy`, `error` | `busy` con movimientos en cola; `error` con cualquier alarma.                               |
| Cubas                                                       | `online`                | Siempre. Una cuba con alarma no cambia de estado: la alarma se ve solo en su dato `alarms`. |
| Climatización (`hvac-01`)                                   | `idle`, `busy`          | `busy` cuando calienta o enfría; `idle` con solo ventilación.                               |
| Fotovoltaica (`pv-01`)                                      | `idle`, `busy`          | `busy` cuando genera.                                                                       |
| Cargadores                                                  | `idle`, `busy`          | `busy` con un robot cargando.                                                               |
| Analizadores, contador, iluminación, ambiente y cambiadores | `online`                | Siempre.                                                                                    |

Ejemplo real de un mensaje del tema `factory/bambu-06/status`:

```json
{
  "id": "18857bfa-8e9a-4d19-b4bd-ec397f52e6dc",
  "type": "status",
  "deviceId": "bambu-06",
  "deviceType": "bambu",
  "timestamp": "2026-11-16T12:18:08.580+00:00",
  "payload": {
    "status": "busy"
  }
}
```

## Impresoras: bambu-01 a bambu-06

Imprimen una pieza cada vez. Cada impresora tiene:

- Un **cargador de bobinas (AMS)** con cuatro huecos: cuatro colores del mismo material. Alimenta la **boquilla 1**, la de la pieza.
- Una **bobina de fuera**, de PVA, para los soportes solubles. Alimenta la **boquilla 2**, que solo calienta si la pieza lleva soportes.
- Una **cama** que baja capa a capa mientras la pieza crece, y una **puerta** que abren y cierran los robots móviles.

Bobinas de cada impresora al arrancar la planta

| Impresora   | Punto del plano   | Material al arrancar   | Colores en el AMS (huecos 1 a 4)   |   Gramos por bobina | Bobina de fuera (soportes)   |
|-------------|-------------------|------------------------|------------------------------------|---------------------|------------------------------|
| `bambu-01`  | H2D1-VL           | PLA                    | gris, naranja, azul, grafito       |                1000 | PVA natural, 500 g           |
| `bambu-02`  | H2D2-VL           | PLA                    | gris, naranja, azul, grafito       |                1000 | PVA natural, 500 g           |
| `bambu-03`  | H2D3-VL           | PLA                    | gris, naranja, azul, grafito       |                1000 | PVA natural, 500 g           |
| `bambu-04`  | H2D4-VL           | PLA                    | gris, naranja, azul, grafito       |                1000 | PVA natural, 500 g           |
| `bambu-05`  | H2D5-VL           | PETG                   | gris, naranja, azul, grafito       |                1000 | PVA natural, 500 g           |
| `bambu-06`  | H2D6-VL           | PETG                   | gris, naranja, azul, grafito       |                1000 | PVA natural, 500 g           |

El material de una impresora puede cambiar en marcha (ver «Cambio de material», en el capítulo «El proceso»).

Temperaturas de trabajo: PLA, boquilla a 220 °C y cama a 55 °C; PETG, boquilla a 250 °C y cama a 75 °C; PVA (boquilla 2), 215 °C.

### Estados de impresión (print\_status)

Estados de impresión de una impresora (dato print\_status) y su estado común

| print_status   | Qué significa                                                                                  | Estado común   |
|----------------|------------------------------------------------------------------------------------------------|----------------|
| `IDLE`         | Libre y vacía.                                                                                 | `idle`         |
| `PREPARE`      | Calentando, nivelando y purgando antes de la primera capa.                                     | `busy`         |
| `RUNNING`      | Imprimiendo.                                                                                   | `busy`         |
| `PAUSE`        | En pausa por una alarma. Se queda caliente, en su capa, y sigue cuando el operario lo arregla. | `error`        |
| `FINISH`       | Impresión terminada. La pieza sigue dentro hasta que un robot la recoge.                       | `busy`         |
| `FAILED`       | La impresión se ha estropeado. El operario retira la pieza.                                    | `error`        |

### Datos de la telemetría de una impresora

Telemetría de las impresoras bambu-01 a bambu-06, tema factory/bambu-0X/telemetry

| Dato                               | Unidad   | Qué es                                                                                                                                                                                                                  |
|------------------------------------|----------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `print_status`                     | -        | Estado de impresión (tabla anterior).                                                                                                                                                                                   |
| `progress`                         | %        | Avance de la impresión, de 0 a 100.                                                                                                                                                                                     |
| `layer_num`, `total_layers`        | capas    | Capa por la que va y capas de la pieza.                                                                                                                                                                                 |
| `remaining_time`                   | s        | Tiempo que falta para terminar.                                                                                                                                                                                         |
| `gcode_file`                       | -        | Fichero de la pieza que imprime.                                                                                                                                                                                        |
| `nozzle_temp`, `nozzle_target`     | °C       | Temperatura de la boquilla 1 y su consigna.                                                                                                                                                                             |
| `nozzle_2_temp`, `nozzle_2_target` | °C       | Temperatura de la boquilla 2 (soportes) y su consigna.                                                                                                                                                                  |
| `active_nozzle`                    | -        | Boquilla que extruye ahora: 1, 2 o 0 (ninguna).                                                                                                                                                                         |
| `bed_temp`, `bed_target`           | °C       | Temperatura de la cama y su consigna.                                                                                                                                                                                   |
| `chamber_temp`                     | °C       | Temperatura dentro de la impresora.                                                                                                                                                                                     |
| `door_open`                        | sí o no  | La puerta está abierta.                                                                                                                                                                                                 |
| `bed_z`                            | mm       | Cuánto ha bajado la cama. Con la cama abajo del todo, 300 mm.                                                                                                                                                           |
| `part_pushed`                      | sí o no  | La pieza ya está empujada al borde de la cama.                                                                                                                                                                          |
| `maintenance`                      | sí o no  | El operario la tiene en mantenimiento: no admite trabajos.                                                                                                                                                              |
| `changing_to`                      | -        | El material que le están poniendo, si le están cambiando el material.                                                                                                                                                   |
| `power_w`                          | W        | Potencia eléctrica que consume ahora.                                                                                                                                                                                   |
| `filaments`                        | lista    | Las cinco bobinas. De cada una: `material`, `color`, `grams` (gramos que le quedan), `lot` (lote), `source` (`ams` o `external`), `slot` (hueco del AMS), `nozzle` (boquilla que alimenta) e `in_use` (se está usando). |
| `hms`                              | lista    | Alarmas activas, con su código.                                                                                                                                                                                         |
| `print_error`                      | -        | Código del error que ha estropeado la impresión, si lo hay.                                                                                                                                                             |
| `processId`                        | -        | Identificador de la pieza que tiene dentro.                                                                                                                                                                             |

Ejemplo real de un mensaje del tema `factory/bambu-06/telemetry`:

```json
{
  "id": "d91945f2-5b44-46c0-9ffc-1e81bc33ac21",
  "type": "telemetry",
  "deviceId": "bambu-06",
  "deviceType": "bambu",
  "timestamp": "2026-11-16T12:18:08.372+00:00",
  "payload": {
    "print_status": "RUNNING",
    "progress": 57,
    "layer_num": 28,
    "total_layers": 50,
    "remaining_time": 168,
    "gcode_file": "rejilla-ventilacion.gcode.3mf",
    "nozzle_temp": 249.8,
    "nozzle_target": 250.0,
    "nozzle_2_temp": 215.0,
    "nozzle_2_target": 215.0,
    "active_nozzle": 1,
    "bed_temp": 74.9,
    "bed_target": 75.0,
    "chamber_temp": 38.0,
    "door_open": false,
    "maintenance": false,
    "changing_to": null,
    "bed_z": 5.6,
    "part_pushed": false,
    "power_w": 287.5,
    "filaments": [
      {
        "material": "PETG",
        "color": "gris",
        "grams": 1000.0,
        "lot": "PETG-GRI-0001",
        "source": "ams",
        "slot": 1,
        "nozzle": 1,
        "in_use": false
      },
      {
        "material": "PETG",
        "color": "naranja",
        "grams": 1000.0,
        "lot": "PETG-NAR-0001",
        "source": "ams",
        "slot": 2,
        "nozzle": 1,
        "in_use": false
      },
      {
        "material": "PETG",
        "color": "azul",
        "grams": 940.5,
        "lot": "PETG-AZU-0001",
        "source": "ams",
        "slot": 3,
        "nozzle": 1,
        "in_use": true
      },
      "... (2 más)"
    ],
    "hms": [],
    "print_error": "",
    "processId": "bambu-06-1794831212321"
  }
}
```

Las listas largas del ejemplo están recortadas: el texto «... (N más)» no sale en el mensaje real.

## Brazos: dobot-01, dobot-02 y dobot-03

Son tres brazos Dobot CR5A, de seis articulaciones. Trabajan ejecutando **programas**:

Programas de los brazos dobot-01, dobot-02 y dobot-03

| Brazo                  | Programa (script)   | Qué hace                                                         | Duración                          |
|------------------------|---------------------|------------------------------------------------------------------|-----------------------------------|
| `dobot-01`, `dobot-02` | `sumergir`          | Pasa la pieza de su mesa a un hueco de la cuba.                  | 40 s                              |
| `dobot-01`, `dobot-02` | `sacar`             | Saca la pieza de la cuba, la escurre y la deja en su mesa.       | 50 s                              |
| `dobot-03`             | `surtir`            | Pasa a su mesa las piezas de un conjunto que le trae el almacén. | 20 s por pieza                    |
| `dobot-03`             | `montar`            | Monta un conjunto con las piezas de su mesa.                     | El tiempo de montaje del conjunto |
| `dobot-03`             | `devolver`          | Deja en la cinta el conjunto terminado.                          | 20 s                              |

### Datos de la telemetría de un brazo

Telemetría de los brazos dobot-01 a dobot-03, tema factory/dobot-0X/telemetry

| Dato             | Unidad      | Qué es                                                                              |
|------------------|-------------|-------------------------------------------------------------------------------------|
| `robot_mode`     | -           | Modo del brazo: `5` preparado, `7` ejecutando un programa, `9` parado por un error. |
| `script`         | -           | Programa que ejecuta.                                                               |
| `progress`       | %           | Avance del programa.                                                                |
| `remaining_time` | s           | Tiempo que le falta al programa.                                                    |
| `joints`         | grados      | Ángulo de cada una de las seis articulaciones.                                      |
| `pose`           | mm y grados | Posición del extremo del brazo: x, y, z y tres giros.                               |
| `alarms`         | lista       | Alarmas activas.                                                                    |
| `power_w`        | W           | Potencia eléctrica.                                                                 |
| `processId`      | -           | Pieza que lleva en la garra.                                                        |

Ejemplo real de un mensaje del tema `factory/dobot-03/telemetry`:

```json
{
  "id": "38713c56-263a-4728-86cd-258ecce28313",
  "type": "telemetry",
  "deviceId": "dobot-03",
  "deviceType": "dobot",
  "timestamp": "2026-11-16T12:18:08.373+00:00",
  "payload": {
    "robot_mode": 7,
    "alarms": [],
    "script": "surtir",
    "progress": 68,
    "remaining_time": 7,
    "joints": [
      15.98,
      12.76,
      -93.32,
      -9.21,
      89.89,
      16.22
    ],
    "pose": [
      150.5,
      43.3,
      951.5,
      180.0,
      0.0,
      16.22
    ],
    "power_w": 181.7,
    "processId": "bambu-03-1794829579396"
  }
}
```

## Cubas: tank-01 y tank-02

Cada cuba tiene un líquido caliente que disuelve los soportes de PVA. Caben 3 piezas a la vez. Un termostato mantiene el líquido a 40 °C: la resistencia se enciende y se apaga sola. El líquido se va ensuciando con cada pieza. El nivel sube mientras hay piezas dentro (1,5 % por pieza) y, cada vez que sale una, se pierde un poco de líquido (0,25 %), así que con el uso el nivel va bajando.

La cuba no avisa de que una pieza ya está limpia: quien dirige el proceso cuenta el tiempo de la receta.

### Datos de la telemetría de una cuba

Telemetría de las cubas tank-01 y tank-02, tema factory/tank-0X/telemetry

| Dato            | Unidad   | Qué es                                                         |
|-----------------|----------|----------------------------------------------------------------|
| `temperature`   | °C       | Temperatura del líquido.                                       |
| `turbidity_ntu` | NTU      | Turbidez: cuánto de sucio está el líquido. Limpio, unas 5 NTU. |
| `level`         | %        | Nivel del líquido, contando las piezas que hay dentro.         |
| `heating`       | sí o no  | La resistencia está encendida.                                 |
| `parts`         | piezas   | Piezas sumergidas ahora.                                       |
| `alarms`        | lista    | Alarmas activas.                                               |
| `power_w`       | W        | Potencia eléctrica.                                            |

Ejemplo real de un mensaje del tema `factory/tank-02/telemetry`:

```json
{
  "id": "12530fad-22fa-4c62-91f0-f03c09704305",
  "type": "telemetry",
  "deviceId": "tank-02",
  "deviceType": "tank",
  "timestamp": "2026-11-16T12:00:21.367+00:00",
  "payload": {
    "temperature": 38.9,
    "turbidity_ntu": 107.4,
    "level": 81.7,
    "heating": false,
    "parts": 1,
    "alarms": [
      {
        "alarm": "cuba_saturada",
        "effect": "aviso",
        "code": "CUBA-W01",
        "severity": "common",
        "message": "",
        "message_es": "Líquido de la cuba saturado (turbidez alta): disuelve peor"
      }
    ],
    "power_w": 15.0
  }
}
```

## Cinta y cámara: cinta-01 y vision-01

La cinta mide 3 m y avanza a 0,1 m/s. Las piezas guardan 0,4 m entre ellas. A lo largo de la cinta, medido desde la entrada:

Puntos de la cinta cinta-01, por distancia desde la entrada

| Punto     | Distancia (m)   | Qué pasa ahí                                                |
|-----------|-----------------|-------------------------------------------------------------|
| Entrada   | 0               | El robot móvil deja la pieza.                               |
| Cámara    | 1               | La cámara mide la pieza y decide OK o KO.                   |
| Desviador | 1,5             | Las piezas KO salen al contenedor de desecho.               |
| Montaje   | 2               | El brazo de montaje devuelve aquí los conjuntos terminados. |
| Final     | 3               | La boca del almacén.                                        |

La cinta tiene tres fotocélulas, que avisan del paso de cada pieza (aviso `photocell`, dato `sensor`): `entrada`, `montaje` y `salida`.

### Datos de la telemetría de la cinta

Telemetría de la cinta cinta-01, tema factory/cinta-01/telemetry

| Dato            | Unidad   | Qué es                                                                             |
|-----------------|----------|------------------------------------------------------------------------------------|
| `speed`         | m/s      | Velocidad de la cinta. Parada, 0.                                                  |
| `stopped`       | sí o no  | Está parada por un atasco.                                                         |
| `motor_current` | A        | Corriente del motor. Sube con las piezas que lleva encima.                         |
| `parts`         | piezas   | Piezas sobre la cinta.                                                             |
| `positions`     | lista    | Cada pieza con su `processId` y su `pos`, la distancia en metros desde la entrada. |
| `alarms`        | lista    | Alarmas activas.                                                                   |
| `power_w`       | W        | Potencia eléctrica del motor y de la cámara.                                       |

Ejemplo real de un mensaje del tema `factory/cinta-01/telemetry`:

```json
{
  "id": "d3aa326a-fbeb-4801-be06-d6df724fde45",
  "type": "telemetry",
  "deviceId": "cinta-01",
  "deviceType": "conveyor",
  "timestamp": "2026-11-16T12:17:12.157+00:00",
  "payload": {
    "speed": 0.1,
    "stopped": false,
    "alarms": [],
    "motor_current": 0.993,
    "power_w": 207.7,
    "parts": 1,
    "positions": [
      {
        "processId": "bambu-02-1794830264115",
        "pos": 3.0
      }
    ]
  }
}
```

### Qué mide la cámara

La cámara no tiene telemetría: publica un aviso `quality-checked` por cada pieza, con sus medidas.

Medidas de la cámara vision-01 en el aviso quality-checked (dentro de measurements)

| Medida                | Unidad   | Qué es                                            | La pieza es KO cuando                |
|-----------------------|----------|---------------------------------------------------|--------------------------------------|
| `height_mm`           | mm       | Alto de la pieza.                                 | Se aparta del nominal más de 0,3 mm. |
| `width_mm`            | mm       | Ancho de la pieza.                                | Se aparta del nominal más de 0,3 mm. |
| `surface_score`       | de 0 a 1 | Estado de la superficie: 0 es lisa y 1, muy mala. | Pasa de 0,6.                         |
| `support_residue_pct` | %        | Restos de soporte sin disolver.                   | Pasa del 2 %.                        |

El aviso lleva también: `nominal` (el alto y el ancho que debería tener, en mm), `tolerance_mm` (lo que pueden apartarse, en mm), `limits` (el máximo de `surface_score` y de `support_residue_pct`), `pieceId` (el tipo de pieza que reconoce la cámara), `confidence` (la seguridad con que lo reconoce, de 0 a 1) y `result` (`OK` o `KO`). No dice por qué una pieza ha salido mal.

Ejemplo real de un mensaje del tema `factory/events/quality-checked`:

```json
{
  "id": "bbe5cdfa-2419-43ea-b8fe-05f3f92d538d",
  "type": "event",
  "deviceId": "vision-01",
  "deviceType": "vision",
  "timestamp": "2026-11-16T12:16:44.638+00:00",
  "payload": {
    "processId": "bambu-02-1794830264115",
    "measurements": {
      "height_mm": 12.01,
      "width_mm": 36.68,
      "surface_score": 0.102,
      "support_residue_pct": 0.0
    },
    "nominal": {
      "height_mm": 12.0,
      "width_mm": 36.7
    },
    "tolerance_mm": 0.3,
    "limits": {
      "surface_score": 0.6,
      "support_residue_pct": 2.0
    },
    "result": "OK",
    "pieceId": 17,
    "confidence": 0.934
  }
}
```

## Cambiadores de herramientas: changer-01 y changer-02

Son los soportes donde los robots móviles cambian de herramienta. Cada uno publica las herramientas que tiene libres.

Telemetría de los cambiadores changer-01 y changer-02, tema factory/changer-0X/telemetry

| Dato          | Unidad       | Qué es                                                                                                                        |
|---------------|--------------|-------------------------------------------------------------------------------------------------------------------------------|
| `position`    | -            | Punto del plano donde está.                                                                                                   |
| `tools`       | herramientas | Cuántas herramientas de cada tipo hay en el soporte.                                                                          |
| `tools_total` | herramientas | Total de herramientas en el soporte.                                                                                          |
| `reserved`    | -            | Herramientas apartadas para un robot que viene a por ellas: un objeto con el robot y la herramienta. Vacío si no hay ninguna. |
| `unlimited`   | sí o no      | Las herramientas no están contadas. En esta planta, siempre no.                                                               |

Ejemplo real de un mensaje del tema `factory/changer-02/telemetry`:

```json
{
  "id": "a7579128-80c6-4f8f-9ef3-d3c9fd498024",
  "type": "telemetry",
  "deviceId": "changer-02",
  "deviceType": "tool_changer",
  "timestamp": "2026-11-16T12:18:08.374+00:00",
  "payload": {
    "position": "CAMBIADOR2",
    "tools": {
      "cgi_100_170": 1,
      "dh_pgi_140": 0,
      "vgc10": 0
    },
    "tools_total": 1,
    "reserved": {
      "mir-3": "vgc10"
    },
    "unlimited": false
  }
}
```

## Robots móviles, almacén y parte eléctrica

Tienen su capítulo: [Robots móviles y gestor de flota](/manual/robots), [Almacén automático](/manual/almacen) y [Energía](/manual/energia).

[← La planta](/manual/planta)[El proceso →](/manual/proceso)
