---
url: "http://192.168.136.214:18080/manual/robots"
titulo: "Robots móviles y gestor de flota · Manual de la planta"
revision: "20dc8a5ca5"
fuente: "manual"
fecha_scrapeo: "2026-12-02T19:15:11.587416+00:00"
hash_contenido: "59e7586efa957b4378c762e4ddc2c8abdcc4411561a272f60a7dcfec4f056f77"
---

# Robots móviles y gestor de flota

Los cuatro robots, sus herramientas, sus misiones y sus mensajes

## Los cuatro robots

Son robots móviles MiR250 con un brazo encima. Abren y cierran las puertas de las impresoras y llevan las piezas de un sitio a otro. Todos llevan cambiador de herramienta y pueden usar las tres herramientas.

Los cuatro robots móviles

| Robot   | Sitio de espera   | Cargador   | Herramienta al arrancar         |   Batería al arrancar (%) |
|---------|-------------------|------------|---------------------------------|---------------------------|
| `mir-1` | ESPERA1           | CARGA1     | Pinza paralela (dh_pgi_140)     |                        85 |
| `mir-2` | ESPERA2           | CARGA2     | Pinza concéntrica (cgi_100_170) |                        70 |
| `mir-3` | ESPERA3           | CARGA1     | Ventosa (vgc10)                 |                        95 |
| `mir-4` | ESPERA4           | CARGA2     | Ventosa (vgc10)                 |                        80 |

- Velocidad: 0,8 m/s.
- Acoplarse a una estación o a un cargador: unos 25 s.
- Una maniobra del brazo: abrir una puerta, 35 s; cerrarla, 30 s; coger una pieza, 45 s; dejarla, 35 s.
- Cambiar de herramienta: 75 s.
- Todas estas duraciones varían hasta un 15 % arriba o abajo.

## Herramientas

Herramientas de los robots móviles

| Herramienta   | Nombre            |   Número en el registro 5 del robot | Para qué                                   |
|---------------|-------------------|-------------------------------------|--------------------------------------------|
| `cgi_100_170` | Pinza concéntrica |                                   1 | Coger piezas que se recogen de la cama     |
| `dh_pgi_140`  | Pinza paralela    |                                   2 | Coger piezas pequeñas o empujadas al borde |
| `vgc10`       | Ventosa           |                                   3 | Abrir y cerrar la puerta de las impresoras |

- Las herramientas son **compartidas y están contadas: 3 de cada tipo** para los cuatro robots. Las que no lleva puestas un robot están en un cambiador.
- Hay dos cambiadores, `CAMBIADOR1` y `CAMBIADOR2`. El robot va al más cercano que tenga la herramienta y deja allí la que llevaba.
- Si las tres de un tipo están en uso, la orden que necesita otra espera en la cola del gestor de flota.

## El gestor de flota

Los robots no reciben órdenes del orquestador directamente. Entre los dos está el **gestor de flota**, que habla el estándar **VDA 5050** (versión 3.0.0) por MQTT. El orquestador pide un trabajo sin decir qué robot; el gestor elige el robot y sigue la misión.

Acciones que el orquestador pide a la flota de robots (actionType de una orden VDA 5050)

| Acción (actionType)   | Qué hace el robot                                                                           | Parámetros                                             |
|-----------------------|---------------------------------------------------------------------------------------------|--------------------------------------------------------|
| `abrir_puerta`        | Va a la impresora y le abre la puerta. Necesita la ventosa.                                 | `target_pos` (punto de la impresora), `garra`          |
| `cerrar_puerta`       | Va a la impresora y le cierra la puerta.                                                    | `target_pos`                                           |
| `transportar`         | Coge una pieza en un sitio y la deja en otro.                                               | `origen`, `destino`, `pieza` (su `processId`), `garra` |
| `ir_a_espera`         | Vuelve a su sitio de espera. La manda el propio gestor al robot que lleva 15 s sin trabajo. | `target_pos`                                           |

- El gestor manda a cargar al robot que baja del 20 % de batería, y no le da trabajos nuevos por debajo del 25 %.
- La cola del gestor admite 50 órdenes.
- El gestor tiene su propia web, enlazada desde la tarjeta «Robots móviles» de la web de la planta.

## Temas MQTT de la flota

Temas MQTT de los robots móviles y del gestor de flota (VDA 5050)

| Tema                                           | Quién publica   | Qué lleva                                                                                                                                                                                                                                                                                                                    |
|------------------------------------------------|-----------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `vda5050/v3/neurofactory/fleet/order`          | Orquestador     | Una orden de trabajo para la flota, sin decir qué robot.                                                                                                                                                                                                                                                                     |
| `vda5050/v3/neurofactory/fleet/order_response` | Gestor          | Qué ha pasado con la orden, en `status`: `ASSIGNED` (asignada, con el robot en `assignedSerial`), `QUEUED` o `WAITING` (espera robot o herramienta), `FINISHED` (terminada), `REJECTED` (rechazada), `FAILED` (ha fallado), `EXPIRED` (ha caducado en la cola) o `CANCELLED` (cancelada). `description` lo explica en texto. |
| `vda5050/v3/neurofactory/fleet/queue`          | Gestor          | Las órdenes que esperan robot.                                                                                                                                                                                                                                                                                               |
| `vda5050/v3/MiR/{robot}/state`                 | Gestor          | El estado del robot, cada pocos segundos.                                                                                                                                                                                                                                                                                    |
| `vda5050/v3/MiR/{robot}/connection`            | Gestor          | Si el robot está conectado: `ONLINE` u `OFFLINE`.                                                                                                                                                                                                                                                                            |
| `vda5050/v3/MiR/{robot}/factsheet`             | Gestor          | La ficha técnica del robot.                                                                                                                                                                                                                                                                                                  |

## El estado de un robot

Estado de un robot móvil (tema vda5050/v3/MiR/mir-X/state)

| Dato                        | Unidad       | Qué es                                                                                                                                                                                                                                                                                                                             |
|-----------------------------|--------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `serialNumber`              | -            | El robot: `mir-1` a `mir-4`.                                                                                                                                                                                                                                                                                                       |
| `mobileRobotPosition`       | m y radianes | Posición en el plano (`x`, `y`) y orientación (`theta`).                                                                                                                                                                                                                                                                           |
| `velocity`                  | m/s y rad/s  | Velocidad: `vx` y `vy` en m/s, y `omega` (giro) en rad/s.                                                                                                                                                                                                                                                                          |
| `driving`                   | sí o no      | Se está moviendo.                                                                                                                                                                                                                                                                                                                  |
| `paused`                    | sí o no      | Está en pausa.                                                                                                                                                                                                                                                                                                                     |
| `powerSupply.stateOfCharge` | %            | Batería.                                                                                                                                                                                                                                                                                                                           |
| `powerSupply.charging`      | sí o no      | Está cargando.                                                                                                                                                                                                                                                                                                                     |
| `orderId`                   | -            | La orden que está haciendo.                                                                                                                                                                                                                                                                                                        |
| `actionStates`              | lista        | Cómo va cada acción de la orden: `RUNNING`, `FINISHED` o `FAILED`.                                                                                                                                                                                                                                                                 |
| `errors`                    | lista        | Errores activos.                                                                                                                                                                                                                                                                                                                   |
| `information`               | lista        | Datos sueltos del robot, cada uno con su clase en `infoType` y su valor en `infoDescriptor`: `MISSION` (texto de la misión), `MIR_STATUS` (estado interno del robot), `ROBOT_NAME`, `ROBOT_MODEL`, `ROBOT_STATE`, `DISTANCE_TO_TARGET` (metros hasta el destino), `ODOMETER` (metros recorridos), `UPTIME` (segundos encendido)... |

Ejemplo real de un mensaje del tema `vda5050/v3/MiR/mir-3/state`:

```json
{
  "headerId": 4354,
  "timestamp": "2026-11-16T12:18:09.290Z",
  "version": "3.0.0",
  "manufacturer": "MiR",
  "serialNumber": "mir-3",
  "orderId": "orq-92",
  "orderUpdateId": 0,
  "lastNodeId": "",
  "lastNodeSequenceId": 0,
  "driving": true,
  "paused": false,
  "newBaseRequest": false,
  "operatingMode": "AUTOMATIC",
  "mobileRobotPosition": {
    "x": 20.0,
    "y": 8.0,
    "theta": -1.5707963267948968,
    "mapId": "c9933f51-747f-5bb2-9ac8-b13e8cc973a6",
    "localized": true
  },
  "velocity": {
    "vx": 0.0,
    "vy": 0.0,
    "omega": 0.0
  },
  "powerSupply": {
    "stateOfCharge": 84.13,
    "charging": false
  },
  "safetyState": {
    "activeEmergencyStop": "NONE",
    "fieldViolation": false
  },
  "nodeStates": [],
  "edgeStates": [],
  "actionStates": [
    {
      "actionId": "orq-92-a",
      "actionStatus": "RUNNING",
      "actionType": "abrir_puerta"
    }
  ],
  "instantActionStates": [],
  "zoneActionStates": [],
  "errors": [],
  "information": [
    {
      "infoType": "TOOL_REQUESTED",
      "infoLevel": "INFO",
      "infoDescriptor": "vgc10"
    },
    {
      "infoType": "MISSION",
      "infoLevel": "INFO",
      "infoDescriptor": "Changing tool"
    },
    {
      "infoType": "MIR_STATUS",
      "infoLevel": "DEBUG",
      "infoDescriptor": "state_id=5 key=auto mission_queue_id=33 (propia)"
    },
    "... (8 más)"
  ],
  "maps": [],
  "zoneSets": [],
  "zoneRequests": [],
  "edgeRequests": []
}
```

Las listas largas del ejemplo están recortadas: el texto «... (N más)» no sale en el mensaje real.

### Una orden y su respuesta

Ejemplo real de un mensaje del tema `vda5050/v3/neurofactory/fleet/order`:

```json
{
  "headerId": 1,
  "timestamp": "2026-11-16T12:17:01.782Z",
  "version": "3.0.0",
  "manufacturer": "neurofactory",
  "serialNumber": "fleet",
  "orderId": "orq-92",
  "orderUpdateId": 0,
  "edges": [],
  "nodes": [
    {
      "nodeId": "N0",
      "sequenceId": 0,
      "released": true,
      "actions": [
        {
          "actionType": "abrir_puerta",
          "actionId": "orq-92-a",
          "blockingType": "HARD",
          "actionParameters": [
            {
              "key": "target_pos",
              "value": "H2D3-VL"
            },
            {
              "key": "garra",
              "value": "vgc10"
            }
          ]
        }
      ]
    }
  ]
}
```

Ejemplo real de un mensaje del tema `vda5050/v3/neurofactory/fleet/order_response`:

```json
{
  "headerId": 179,
  "timestamp": "2026-11-16T12:18:08.238Z",
  "version": "3.0.0",
  "manufacturer": "neurofactory",
  "serialNumber": "fleet",
  "orderId": "orq-92",
  "orderUpdateId": 0,
  "status": "ASSIGNED",
  "assignedSerial": "mir-3",
  "description": "asignado a mir-3"
}
```

## Avisos de la planta sobre los robots

Además de lo que publica el gestor, la planta avisa cuando la misión de un robot hace su efecto: `door-opened`, `door-closed`, `object-picked` y `object-delivered`, con el robot (`robot`) y la pieza (`processId`). En estos avisos, `deviceId` es el sitio donde ocurre (la impresora, la mesa de un brazo, la cinta), no el robot.

## Batería y carga

- Hay dos cargadores, `charger-01` y `charger-02`, cada uno para dos robots.
- Cargar del 20 al 70 % lleva unos 20 minutos. Una carga da para unas 8 horas de trabajo.
- Cada cargador publica su telemetría: `charging` (está cargando), `robot` (qué robot tiene) y `power_w` (potencia, en W).

Ejemplo real de un mensaje del tema `factory/charger-02/telemetry`:

```json
{
  "id": "53831d13-8b2a-4152-8e3b-ce64dc3eabf2",
  "type": "telemetry",
  "deviceId": "charger-02",
  "deviceType": "charger",
  "timestamp": "2026-11-16T12:18:08.374+00:00",
  "payload": {
    "charging": false,
    "robot": null,
    "power_w": 10.0
  }
}
```

[← Incidencias y mantenimiento](/manual/incidencias)[Almacén automático →](/manual/almacen)
