---
url: "http://192.168.136.214:18080/manual/datos"
titulo: "Acceso a los datos · Manual de la planta"
revision: "20dc8a5ca5"
fuente: "manual"
fecha_scrapeo: "2026-12-02T19:15:18.414843+00:00"
hash_contenido: "61c58f4391402fe345cae6c19f0e1b2e0678f2efe362c5443403e53c0e1bf732"
---

# Acceso a los datos

Cómo conectarse, todos los temas MQTT y un ejemplo real de cada mensaje

## Cómo conectarse

| Qué                             | Dónde                                                              | Para qué                                                                                                           |
|---------------------------------|--------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------|
| Broker MQTT, entrada de lectura | Puerto `11898` del servidor de la planta, con usuario y contraseña | Leer todos los datos de la planta en vivo. **Solo lectura:** lo que se publique por esta entrada no llega a nadie. |
| Web de la planta                | Puerto `18080`                                                     | Ver la planta, mandar pedidos y provocar incidencias.                                                              |
| Este manual                     | `/manual`, en la web de la planta                                  | Saber qué significa cada cosa.                                                                                     |
| Partes diarios                  | `/partes`, en la web de la planta                                  | Lo que ha pasado cada día, en una página por día (`/partes/AAAA-MM-DD`). La de hoy cambia durante el día.          |

- La dirección del servidor, el usuario y la contraseña los da el profesor.
- Protocolo MQTT 3.1.1 o 5, sin cifrar. Los mensajes son JSON en UTF-8.
- Si se pide al manual una página que no existe, contesta con el código 404 y la lista de capítulos.
- Para leerlo todo, suscribirse a `#`. Solo las máquinas: `factory/#`. Solo los robots: `vda5050/#`.
- Los puertos pueden cambiar según cómo se despliegue la planta.

```bash
mosquitto_sub -h SERVIDOR -p 11898 -u USUARIO -P CONTRASEÑA -t 'factory/events/#' -v
```

## Cuántos datos son

- Unas 30 máquinas y equipos publican su telemetría **una vez por segundo**: más de dos millones de mensajes al día.
- Los avisos llegan cuando pasa algo: unos pocos por minuto.
- Los mensajes **retenidos** se reciben nada más suscribirse, aunque se publicaran antes: son la última foto de ese tema.
- La planta no guarda histórico: lo que no se escucha, se pierde. Guardarlo es trabajo de quien usa los datos.

## El sobre común

La telemetría, el estado, los avisos, las respuestas de las máquinas y las detecciones de la cámara van dentro del mismo sobre. Los demás mensajes no lo llevan: el seguimiento de piezas, la cola del operario, el contenido del almacén, los pedidos, el generador de pedidos, el modo de incidencias, las órdenes a las máquinas y todo lo de los robots (`vda5050/...`) son JSON con sus propios campos.

El sobre común de los mensajes de las máquinas

| Campo        | Qué es                                                                                                                                                      |
|--------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `id`         | Identificador único del mensaje (UUID).                                                                                                                     |
| `type`       | Clase de mensaje: `telemetry`, `status`, `event`, `response` o `detection`.                                                                                 |
| `deviceId`   | Máquina que lo origina, como `bambu-01`. En los avisos es la máquina o el lugar donde ocurre: puede ser un punto del plano (`DOBOT1`) o un robot (`mir-2`). |
| `deviceType` | Tipo de máquina (tabla siguiente).                                                                                                                          |
| `timestamp`  | Fecha y hora, en formato ISO 8601 con su zona horaria. En el sobre común va en hora UTC (`+00:00`).                                                         |
| `payload`    | El contenido, que depende del tipo de máquina y de mensaje.                                                                                                 |

Formato de la fecha y la hora en cada clase de mensaje

| Mensajes                                                                                            | Hora                    | Ejemplo                         |
|-----------------------------------------------------------------------------------------------------|-------------------------|---------------------------------|
| Telemetría, estado, avisos, respuestas, seguimiento de piezas                                       | UTC, con `+00:00`       | `2026-11-16T10:34:57.183+00:00` |
| Órdenes a las máquinas, `factory/orders/status`, `factory/orders/open` y los robots (`vda5050/...`) | UTC, con `Z`            | `2026-11-16T10:34:43.396Z`      |
| `factory/orders/new` y las fechas de las tareas del operario (`created`, `started`)                 | Hora local de la planta | `2026-11-16T11:34:43.390+01:00` |
| El texto de un parte de mantenimiento                                                               | Hora local, escrita     | «a las 11:35»                   |

Tipos de máquina (deviceType) y sus máquinas

| deviceType                                     | Máquinas                                                                                                                                                       | Capítulo                                 |
|------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------|------------------------------------------|
| `bambu`                                        | `bambu-01` a `bambu-06`                                                                                                                                        | [Máquinas](/manual/maquinas#impresoras)  |
| `dobot`                                        | `dobot-01`, `dobot-02`, `dobot-03`                                                                                                                             | [Máquinas](/manual/maquinas#brazos)      |
| `tank`                                         | `tank-01`, `tank-02`                                                                                                                                           | [Máquinas](/manual/maquinas#cubas)       |
| `conveyor`                                     | `cinta-01`                                                                                                                                                     | [Máquinas](/manual/maquinas#cinta)       |
| `vision`                                       | `vision-01`                                                                                                                                                    | [Máquinas](/manual/maquinas#camara)      |
| `tool_changer`                                 | `changer-01`, `changer-02`                                                                                                                                     | [Máquinas](/manual/maquinas#cambiadores) |
| `warehouse`                                    | `almacen-01`                                                                                                                                                   | [Almacén](/manual/almacen)               |
| `main_meter`                                   | `meter-main`                                                                                                                                                   | [Energía](/manual/energia#contador)      |
| `power_meter`                                  | `meter-printers`, `meter-line`, `meter-charging`, `meter-services`                                                                                             | [Energía](/manual/energia#analizadores)  |
| `pv`, `hvac`, `lighting`, `ambient`, `charger` | `pv-01`, `hvac-01`, `lighting-01`, `ambient-01`, `charger-01`, `charger-02`                                                                                    | [Energía](/manual/energia#servicios)     |
| `plant`                                        | Avisos que no son de una de las máquinas de arriba: los de un punto del plano (`DOBOT1`, `DESECHO`), los de un robot móvil (`mir-2`) y los de la planta entera | -                                        |

## Todos los temas

Todos los temas MQTT de la planta

| Tema                                           | Cada cuánto            | Retenido   | Qué lleva                                                                                                |
|------------------------------------------------|------------------------|------------|----------------------------------------------------------------------------------------------------------|
| `factory/{máquina}/telemetry`                  | 1 s                    | No         | Los datos de la máquina, en el sobre común.                                                              |
| `factory/{máquina}/status`                     | Al cambiar y cada 10 s | Sí         | El estado común: `idle`, `busy`, `error` u `online`.                                                     |
| `factory/events/{aviso}`                       | Cuando pasa            | No         | Un aviso, en el sobre común. Lista completa, más abajo.                                                  |
| `factory/vision/detections`                    | Por cada pieza         | No         | Lo que ve la cámara: tipo de pieza, confianza y resultado.                                               |
| `factory/tracking/pieces`                      | 1 s                    | Sí         | Dónde está cada pieza en curso.                                                                          |
| `factory/operator/tasks`                       | 1 s                    | Sí         | La cola del operario.                                                                                    |
| `factory/warehouse/stock`                      | 1 s                    | Sí         | Qué hay en cada celda del almacén.                                                                       |
| `factory/incidents/status`                     | 1 s                    | Sí         | Las incidencias: `enabled` (la planta tiene incidencias) y `spontaneous` (además fallan solas, al azar). |
| `factory/orders/new`                           | Por cada pedido        | No         | Un pedido nuevo.                                                                                         |
| `factory/orders/status`                        | Al avanzar un pedido   | No         | Cómo va un pedido.                                                                                       |
| `factory/orders/open`                          | Al cambiar             | Sí         | La lista de pedidos sin terminar.                                                                        |
| `factory/demand/mode`, `factory/demand/status` | Al cambiar             | Sí         | El modo del generador de pedidos (`auto` o `manual`) y cuántos pedidos tiene abiertos.                   |
| `factory/commands/{máquina}`                   | Por cada orden         | No         | Una orden a una máquina: `id`, `command` y `params`.                                                     |
| `factory/commands/{máquina}/response`          | Por cada orden         | No         | Si la máquina la acepta (`ok`) y, si no, por qué (`error`).                                              |
| `vda5050/v3/...`                               | -                      | -          | Los robots móviles y el gestor de flota. Ver [Robots móviles](/manual/robots#temas).                     |

## Órdenes a las máquinas

Se pueden leer, no mandar. Sirven para ver qué decide el orquestador. Cada orden lleva `id`, `command` y `params`.

Órdenes a las máquinas (tema factory/commands/{máquina})

| Máquina     | Orden (command)   | Parámetros                                                                                                                      | Qué hace                                                                                                                            |
|-------------|-------------------|---------------------------------------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------|
| Impresora   | `print`           | `pieceId`, `material`, `color`, `pedido` (pedido y unidad)                                                                      | Imprime una pieza.                                                                                                                  |
| Impresora   | `lower-bed`       | -                                                                                                                               | Baja la cama.                                                                                                                       |
| Impresora   | `push`            | -                                                                                                                               | Empuja la pieza al borde.                                                                                                           |
| Impresora   | `stop`            | -                                                                                                                               | Para la impresión.                                                                                                                  |
| Impresora   | `change-material` | `material`                                                                                                                      | Pide al operario el cambio de material.                                                                                             |
| Brazo       | `runScript`       | `script`. Con `sumergir` y `sacar`: `processId` (la pieza). Con `montar`: `conjunto` (su código) y `piezas` (las que lo forman) | Ejecuta un programa.                                                                                                                |
| Almacén     | `ship`            | `order`                                                                                                                         | Expide un pedido por el muelle.                                                                                                     |
| Almacén     | `supply`          | `pieces`                                                                                                                        | Lleva a la boca las piezas de un conjunto.                                                                                          |
| Cualquiera  | `provoke`         | `alarm` (la clave de la alarma; ver [Incidencias](/manual/incidencias)). A un robot móvil: `sin_conexion`, con `seconds`        | Provoca una incidencia.                                                                                                             |
| Robot móvil | `clear-gripper`   | -                                                                                                                               | Lo que haría un operario: quitarle de la garra una pieza con la que se ha quedado tras una misión abortada. La pieza va al desecho. |
| `plant`     | `incidents`       | `spontaneous`                                                                                                                   | Enciende o apaga las incidencias espontáneas.                                                                                       |

Ejemplo real de un mensaje del tema `factory/commands/bambu-02`:

```json
{
  "id": "orq-91",
  "command": "print",
  "params": {
    "pieceId": 11,
    "material": "PLA",
    "color": "azul",
    "pedido": "P-261116-125454/1"
  },
  "timestamp": "2026-11-16T12:15:57.644Z"
}
```

Ejemplo real de un mensaje del tema `factory/commands/bambu-02/response`:

```json
{
  "id": "98bb52da-9026-4db5-802a-9a32123712a1",
  "type": "response",
  "deviceId": "bambu-02",
  "deviceType": "bambu",
  "timestamp": "2026-11-16T12:15:57.744+00:00",
  "payload": {
    "ok": true,
    "error": null,
    "result": "bambu-02-1794831357744",
    "command": "print",
    "commandId": "orq-91"
  }
}
```

La respuesta lleva `ok` (aceptada o no), `error` (por qué no, en texto), `command` y `commandId` (el `id` de la orden que contesta).

## Todos los avisos

Cada aviso sale en `factory/events/{aviso}`, en el sobre común. Casi todos llevan el `processId` de la pieza.

Todos los avisos de la planta (tema factory/events/{aviso})

| Aviso                             | Quién            | Qué ha pasado                                                           |
|-----------------------------------|------------------|-------------------------------------------------------------------------|
| `start-printing`                  | Impresora        | Empieza una impresión. Lleva los lotes de las bobinas (`lots`).         |
| `finish-printing`                 | Impresora        | Termina una impresión.                                                  |
| `print-failed`                    | Impresora        | La impresión se ha estropeado. Lleva el código.                         |
| `print-paused`, `print-resumed`   | Impresora        | La impresión se para por una alarma y sigue después.                    |
| `bed-lowered`                     | Impresora        | La cama está abajo.                                                     |
| `bed-cooled`                      | Impresora        | La cama ha bajado de 30 °C: ya se puede coger la pieza.                 |
| `piece-pushed`                    | Impresora        | La pieza está empujada al borde.                                        |
| `material-changed`                | Impresora        | El operario ha acabado el cambio de material. Lleva las bobinas nuevas. |
| `door-opened`, `door-closed`      | Impresora        | Un robot ha abierto o cerrado su puerta.                                |
| `object-picked`                   | Planta           | Un robot ha cogido una pieza.                                           |
| `object-delivered`                | Planta           | Un robot ha dejado una pieza en su destino.                             |
| `object-removed`                  | Planta           | El operario ha retirado una pieza.                                      |
| `start-mission`, `finish-mission` | Brazo            | Empieza y termina un programa. Lleva `script`.                          |
| `photocell`                       | Cinta            | Una pieza pasa por una fotocélula de la cinta. Lleva `sensor`.          |
| `quality-checked`                 | Cámara           | La cámara ha medido una pieza. Lleva las medidas y el resultado.        |
| `object-rejected`                 | Cinta            | Una pieza KO ha salido por el desviador.                                |
| `scrap-emptied`                   | Planta           | Se ha vaciado el contenedor de desecho (a las 20 piezas).               |
| `assembly-finished`               | Brazo de montaje | Un conjunto está montado. Lleva las piezas que lo forman.               |
| `object-stored`                   | Almacén          | Una unidad terminada está guardada en la cubeta de su pedido.           |
| `component-stored`                | Almacén          | Una pieza de conjunto está guardada, esperando a las demás.             |
| `kit-supplied`                    | Almacén          | Las piezas de un conjunto están en la boca, para montaje.               |
| `order-shipped`                   | Almacén          | Un pedido ha salido por el muelle.                                      |
| `stock-picked`                    | Almacén          | El operario ha cogido una bobina.                                       |
| `stock-returned`                  | Almacén          | Una bobina empezada ha vuelto al almacén.                               |
| `purchase-order`                  | Almacén          | Se han pedido bobinas al proveedor.                                     |
| `goods-received`                  | Almacén          | Ha llegado una compra de bobinas.                                       |
| `printer-alarm`                   | Impresora        | Salta una alarma de impresora.                                          |
| `device-alarm`                    | Otras máquinas   | Salta una alarma de un brazo, la cinta, una cuba o el almacén.          |
| `alarm-cleared`                   | Cualquiera       | Una alarma se apaga.                                                    |
| `maintenance-order`               | Planta           | Se crea una orden de mantenimiento.                                     |
| `maintenance-started`             | Planta           | El operario empieza una tarea.                                          |
| `maintenance-report`              | Planta           | El operario acaba una tarea y escribe su parte.                         |
| `robot-offline`, `robot-online`   | Robot móvil      | Un robot pierde la conexión y la recupera.                              |
| `incidents-mode`                  | Planta           | Se encienden o apagan las incidencias espontáneas.                      |
| `load-curve`                      | Contador         | Cierra un cuarto de hora: su curva de carga.                            |
| `power-exceeded`                  | Contador         | La media de un cuarto de hora supera la potencia contratada.            |

## Campos de los avisos

Lo que lleva el `payload` de los avisos, además del `processId`:

Campos del payload de los avisos

| Campo                                                                                                                                                                     | Unidad           | Qué es                                                                                                            | En qué avisos                                                        |
|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------|------------------|-------------------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------|
| `processId`                                                                                                                                                               | -                | La pieza.                                                                                                         | Casi todos                                                           |
| `robot`                                                                                                                                                                   | -                | El robot móvil que lo ha hecho.                                                                                   | `door-opened`, `door-closed`, `object-picked`, `object-delivered`    |
| `receta`                                                                                                                                                                  | -                | La receta de la pieza (ver [Catálogo](/manual/catalogo#receta)).                                                  | `start-printing`                                                     |
| `lots`                                                                                                                                                                    | -                | Lotes de las bobinas.                                                                                             | `start-printing`, `material-changed`, `goods-received`               |
| `progress`, `layer_num`                                                                                                                                                   | % y capa         | Por dónde iba la impresión.                                                                                       | `print-paused`, `print-resumed`                                      |
| `bed_temp`                                                                                                                                                                | °C               | Temperatura de la cama.                                                                                           | `bed-cooled`                                                         |
| `script`                                                                                                                                                                  | -                | Programa del brazo.                                                                                               | `start-mission`, `finish-mission`                                    |
| `sensor`                                                                                                                                                                  | -                | Fotocélula de la cinta: `entrada`, `montaje` o `salida`.                                                          | `photocell`                                                          |
| `measurements`, `nominal`, `tolerance_mm`, `limits`, `result`, `pieceId`, `confidence`                                                                                    | mm, % y de 0 a 1 | Medidas de la cámara (ver [Máquinas](/manual/maquinas#camara)).                                                   | `quality-checked`                                                    |
| `conjunto`, `componentes`                                                                                                                                                 | -                | Código del conjunto y lista de las piezas (`processId`) que lo forman.                                            | `assembly-finished`                                                  |
| `pedido`                                                                                                                                                                  | -                | Pedido y número de unidad, como `M-261116-113443-361/1`.                                                          | `object-stored`, `component-stored`, `assembly-finished`             |
| `order`                                                                                                                                                                   | -                | Pedido.                                                                                                           | `order-shipped`, `kit-supplied`                                      |
| `bin`, `cell`                                                                                                                                                             | -                | Cubeta y celda del almacén. En `object-rejected` y `scrap-emptied`, `bin` es el número del contenedor de desecho. | Los del almacén                                                      |
| `units`                                                                                                                                                                   | unidades         | Cuántas cosas hay en la cubeta, o cuántas se mueven.                                                              | Los del almacén                                                      |
| `contents`, `pieces`                                                                                                                                                      | -                | Lista de las piezas (`processId`) que salen o que se llevan a montaje.                                            | `order-shipped`, `kit-supplied`                                      |
| `dock`                                                                                                                                                                    | -                | Muelle por el que sale el pedido.                                                                                 | `order-shipped`                                                      |
| `reference`                                                                                                                                                               | -                | Referencia de bobina: material y color, como `PLA grafito`.                                                       | `stock-picked`, `stock-returned`, `purchase-order`, `goods-received` |
| `lot`                                                                                                                                                                     | -                | Lote de la bobina.                                                                                                | `stock-picked`, `stock-returned`                                     |
| `left`                                                                                                                                                                    | bobinas          | Bobinas de esa referencia que quedan en el almacén.                                                               | `stock-picked`, `stock-returned`, `purchase-order`                   |
| `grams`                                                                                                                                                                   | g                | Gramos que le quedan a la bobina que vuelve.                                                                      | `stock-returned`                                                     |
| `material`, `filaments`                                                                                                                                                   | -                | Material nuevo y bobinas que tiene ahora la impresora (material y color).                                         | `material-changed`                                                   |
| `alarm`, `code`, `severity`, `module`, `message`, `message_es`, `task`, `effect`                                                                                          | -                | La alarma (ver [Incidencias](/manual/incidencias#ciclo)). `effect`, solo en `device-alarm`.                       | `printer-alarm`, `device-alarm`, `alarm-cleared`                     |
| `orderId`, `task`, `kind`, `code`, `reason`, `created`, `state`, `attempt`, `operator`, `minutes`, `text`                                                                 | -                | La orden de mantenimiento (ver [Incidencias](/manual/incidencias#tareas-datos)).                                  | `maintenance-order`, `maintenance-started`, `maintenance-report`     |
| `seconds`                                                                                                                                                                 | s                | Cuánto va a durar la pérdida de conexión.                                                                         | `robot-offline`                                                      |
| `start`, `end`, `period`, `imported_energy_kwh`, `exported_energy_kwh`, `avg_power_kw`, `cost_eur`; en `power-exceeded`, `avg_power_kw`, `contracted_power_kw` y `period` | kWh, kW y €      | El cuarto de hora (ver [Energía](/manual/energia#tarifa)).                                                        | `load-curve`, `power-exceeded`                                       |

## Ejemplos de avisos

Mensajes reales, capturados de la planta en marcha.

#### Ejemplo del aviso alarm-cleared, tema factory/events/alarm-cleared

```json
{
  "id": "7daf9da7-ed3e-4b24-b790-2e69085c72bb",
  "type": "event",
  "deviceId": "tank-02",
  "deviceType": "tank",
  "timestamp": "2026-11-16T12:13:32.012+00:00",
  "payload": {
    "alarm": "cuba_saturada",
    "code": "CUBA-W01"
  }
}
```

#### Ejemplo del aviso assembly-finished, tema factory/events/assembly-finished

```json
{
  "id": "e12096d2-4179-47e5-8bcd-2374e349e165",
  "type": "event",
  "deviceId": "dobot-03",
  "deviceType": "dobot",
  "timestamp": "2026-11-16T12:02:59.985+00:00",
  "payload": {
    "processId": "S1-1794830551555",
    "conjunto": "S1",
    "componentes": [
      "bambu-02-1794827392190",
      "bambu-03-1794828443786",
      "bambu-02-1794828445217"
    ],
    "pedido": "M-261116-115216-097/1"
  }
}
```

#### Ejemplo del aviso bed-cooled, tema factory/events/bed-cooled

```json
{
  "id": "a2f9875a-fe32-4a65-a681-33b4fdd7e4ad",
  "type": "event",
  "deviceId": "bambu-03",
  "deviceType": "bambu",
  "timestamp": "2026-11-16T12:05:21.012+00:00",
  "payload": {
    "processId": "bambu-03-1794829579396",
    "bed_temp": 30.0
  }
}
```

#### Ejemplo del aviso bed-lowered, tema factory/events/bed-lowered

```json
{
  "id": "22e07b74-b84f-427d-955e-6c6aa6b83bc4",
  "type": "event",
  "deviceId": "bambu-03",
  "deviceType": "bambu",
  "timestamp": "2026-11-16T12:04:13.045+00:00",
  "payload": {
    "processId": "bambu-03-1794829579396"
  }
}
```

#### Ejemplo del aviso component-stored, tema factory/events/component-stored

```json
{
  "id": "97fe1abd-0842-4636-a8a9-3a557a23faa0",
  "type": "event",
  "deviceId": "almacen-01",
  "deviceType": "warehouse",
  "timestamp": "2026-11-16T12:17:27.745+00:00",
  "payload": {
    "processId": "bambu-02-1794830264115",
    "pedido": "M-261116-122149-738/1",
    "bin": "C-10",
    "cell": "V4-N2",
    "units": 4
  }
}
```

#### Ejemplo del aviso device-alarm, tema factory/events/device-alarm

```json
{
  "id": "c123fa90-be8f-4348-8d25-5cc0ee488be7",
  "type": "event",
  "deviceId": "tank-02",
  "deviceType": "tank",
  "timestamp": "2026-11-16T11:32:36.420+00:00",
  "payload": {
    "task": "cambiar_liquido",
    "alarm": "cuba_saturada",
    "effect": "aviso",
    "code": "CUBA-W01",
    "severity": "common",
    "message": "",
    "message_es": "Líquido de la cuba saturado (turbidez alta): disuelve peor"
  }
}
```

#### Ejemplo del aviso door-closed, tema factory/events/door-closed

```json
{
  "id": "433d357a-d8c0-401c-b594-731941030bc8",
  "type": "event",
  "deviceId": "bambu-02",
  "deviceType": "bambu",
  "timestamp": "2026-11-16T12:15:57.641+00:00",
  "payload": {
    "processId": null,
    "robot": "mir-1"
  }
}
```

#### Ejemplo del aviso door-opened, tema factory/events/door-opened

```json
{
  "id": "c10bc26a-a892-49c6-909b-0ccdb205d046",
  "type": "event",
  "deviceId": "bambu-02",
  "deviceType": "bambu",
  "timestamp": "2026-11-16T12:05:25.836+00:00",
  "payload": {
    "processId": "bambu-02-1794830264115",
    "robot": "mir-4"
  }
}
```

#### Ejemplo del aviso finish-mission, tema factory/events/finish-mission

```json
{
  "id": "c2bce72e-2a28-4546-8eb8-3e10c5d0602a",
  "type": "event",
  "deviceId": "dobot-03",
  "deviceType": "dobot",
  "timestamp": "2026-11-16T12:03:23.283+00:00",
  "payload": {
    "processId": "S1-1794830551555",
    "script": "devolver"
  }
}
```

#### Ejemplo del aviso finish-printing, tema factory/events/finish-printing

```json
{
  "id": "0698dc6b-a021-4ca1-854e-32f9b39ce51f",
  "type": "event",
  "deviceId": "bambu-03",
  "deviceType": "bambu",
  "timestamp": "2026-11-16T12:17:01.779+00:00",
  "payload": {
    "processId": "bambu-03-1794831127810"
  }
}
```

#### Ejemplo del aviso incidents-mode, tema factory/events/incidents-mode

```json
{
  "id": "4030fb4a-fa34-4884-a06d-3a38316267f3",
  "type": "event",
  "deviceId": "plant",
  "deviceType": "plant",
  "timestamp": "2026-11-16T11:12:12.186+00:00",
  "payload": {
    "spontaneous": true
  }
}
```

#### Ejemplo del aviso kit-supplied, tema factory/events/kit-supplied

```json
{
  "id": "93f939e5-8afd-4ca6-8580-0b93cdf44108",
  "type": "event",
  "deviceId": "almacen-01",
  "deviceType": "warehouse",
  "timestamp": "2026-11-16T12:17:51.157+00:00",
  "payload": {
    "order": "M-261116-122149-738",
    "pieces": [
      "bambu-03-1794829579396",
      "bambu-04-1794830145418",
      "bambu-01-1794829947266",
      "bambu-02-1794830264115"
    ],
    "units": 4,
    "bin": "C-10",
    "cell": "V4-N2"
  }
}
```

#### Ejemplo del aviso load-curve, tema factory/events/load-curve

```json
{
  "id": "6f60742a-7c7a-4e82-a38a-57872f45889b",
  "type": "event",
  "deviceId": "meter-main",
  "deviceType": "main_meter",
  "timestamp": "2026-11-16T12:15:00.046+00:00",
  "payload": {
    "start": "2026-11-16T13:00:00+01:00",
    "end": "2026-11-16T13:15:00+01:00",
    "period": "P2",
    "imported_energy_kwh": 2.2213,
    "exported_energy_kwh": 0.0,
    "avg_power_kw": 9.68,
    "cost_eur": 0.3998
  }
}
```

#### Ejemplo del aviso maintenance-order, tema factory/events/maintenance-order

```json
{
  "id": "5e1e9bbd-51f2-45f8-ae9b-be81c844019f",
  "type": "event",
  "deviceId": "bambu-05",
  "deviceType": "bambu",
  "timestamp": "2026-11-16T12:04:31.310+00:00",
  "payload": {
    "orderId": "OM-00011",
    "task": "desatascar",
    "kind": "correctivo",
    "code": "0300-0900-0002-0002",
    "reason": "Resistencia anormal al extruir: extrusor obstruido o filamento atascado en el cabezal",
    "created": "2026-11-16T13:04:31+01:00",
    "state": "pending"
  }
}
```

#### Ejemplo del aviso maintenance-report, tema factory/events/maintenance-report

```json
{
  "id": "9a93aace-4e5c-45c1-a2f1-30b751b129ce",
  "type": "event",
  "deviceId": "bambu-01",
  "deviceType": "printer",
  "timestamp": "2026-11-16T12:13:32.013+00:00",
  "payload": {
    "orderId": "OM-00008",
    "task": "retirar_pieza",
    "kind": "correctivo",
    "code": "0300-2500-0001-0005",
    "operator": "operario-01",
    "minutes": 3,
    "text": "Parte OM-00008 · bambu-01 · Retirada de pieza estropeada (código 0300-2500-0001-0005) · Ane Etxeberria, turno de día.\nAviso a las 16:46: El motor del eje Z no gira bien: husillo o guía bloqueados.\nAl llegar (16:48): La pantalla marca la capa 270 de 450 (60 % hecho). Bobina en uso: PLA gris, lote PLA-GRI-0001, con 670 g según el AMS. Pieza en la cama: Carcasa de reductora.\nDiagnóstico: Había un resto de soporte caído junto a la guía del eje Z que frenaba la cama.\nQué hago:\n1. Abro la puerta y espero a que la cama baje de temperatura lo suficiente para despegar la pieza.\n2. Retiro la pieza estropeada y los hilos sueltos, y la tiro al contenedor de desecho.\n3. Limpio la cama con alcohol isopropílico para quitar grasa y restos.\n4. Reviso que no haya restos dentro de la cámara ni en la polea del eje Z.\n5. Cierro la puerta y dejo la impresora libre para el siguiente trabajo.\nResultado: retirada de la pieza fallida (Carcasa de reductora) y limpieza de la cama.\nSeguridad: Con la boquilla caliente uso los guantes y las pinzas largas; nada de manos cerca del cabezal en movimiento.\nProcedimiento seguido: PM-IMP-05 (Retirada de pieza fallida y limpieza de la cama).\nComprobación: Hago subir y bajar la cama: se mueve bien.\nAntecedentes en bambu-01 (últimos 7 días): OM-00007 el 20/11 a las 16:48 (lubricación de husillos, Ane Etxeberria); OM-00001 el 20/11 a las 12:18 (atasco del extrusor, Ane Etxeberria).\nObservaciones: Nada que añadir.\nFin de la intervención a las 16:51 (3 min). Queda la máquina en servicio. - Ane E."
  }
}
```

#### Ejemplo del aviso maintenance-started, tema factory/events/maintenance-started

```json
{
  "id": "ec0a085b-3627-42cf-a965-b00335bf05a2",
  "type": "event",
  "deviceId": "bambu-05",
  "deviceType": "bambu",
  "timestamp": "2026-11-16T12:13:32.115+00:00",
  "payload": {
    "orderId": "OM-00011",
    "task": "desatascar",
    "kind": "correctivo",
    "attempt": 1,
    "operator": "operario-01"
  }
}
```

#### Ejemplo del aviso material-changed, tema factory/events/material-changed

```json
{
  "id": "05cc703c-9339-481d-bd7c-a208bf139dae",
  "type": "event",
  "deviceId": "bambu-05",
  "deviceType": "bambu",
  "timestamp": "2026-11-16T10:44:10.294+00:00",
  "payload": {
    "processId": null,
    "material": "PLA",
    "filaments": [
      [
        "PLA",
        "gris"
      ],
      [
        "PLA",
        "naranja"
      ],
      [
        "PLA",
        "azul"
      ],
      "... (2 más)"
    ],
    "lots": [
      "PLA-GRI-001-01",
      "PLA-NAR-001-01",
      "PLA-AZU-001-01",
      "PLA-GRA-001-01"
    ]
  }
}
```

Las listas largas del ejemplo están recortadas: el texto «... (N más)» no sale en el mensaje real.

#### Ejemplo del aviso object-delivered, tema factory/events/object-delivered

```json
{
  "id": "ad2c40b4-d6e9-4126-92cd-8df356f8cc56",
  "type": "event",
  "deviceId": "cinta-01",
  "deviceType": "conveyor",
  "timestamp": "2026-11-16T12:16:34.567+00:00",
  "payload": {
    "processId": "bambu-02-1794830264115",
    "robot": "mir-2"
  }
}
```

#### Ejemplo del aviso object-picked, tema factory/events/object-picked

```json
{
  "id": "59266e2e-43ce-4231-9ffd-cca41e4fa3b6",
  "type": "event",
  "deviceId": "bambu-02",
  "deviceType": "bambu",
  "timestamp": "2026-11-16T12:13:48.970+00:00",
  "payload": {
    "processId": "bambu-02-1794830264115",
    "robot": "mir-2"
  }
}
```

#### Ejemplo del aviso object-rejected, tema factory/events/object-rejected

```json
{
  "id": "8f1aeee4-36df-49f5-b6d6-ef843fdb51a7",
  "type": "event",
  "deviceId": "cinta-01",
  "deviceType": "conveyor",
  "timestamp": "2026-11-16T12:07:20.139+00:00",
  "payload": {
    "processId": "bambu-06-1794829049298",
    "bin": 1
  }
}
```

#### Ejemplo del aviso object-removed, tema factory/events/object-removed

```json
{
  "id": "433826eb-251b-4418-8782-4f56d8742b61",
  "type": "event",
  "deviceId": "bambu-06",
  "deviceType": "bambu",
  "timestamp": "2026-11-16T11:37:29.194+00:00",
  "payload": {
    "processId": "bambu-06-1794826336228",
    "bin": 1
  }
}
```

#### Ejemplo del aviso object-stored, tema factory/events/object-stored

```json
{
  "id": "4bac4cbc-50cc-482a-8e3e-3030e0cda741",
  "type": "event",
  "deviceId": "almacen-01",
  "deviceType": "warehouse",
  "timestamp": "2026-11-16T12:03:56.116+00:00",
  "payload": {
    "processId": "S1-1794830551555",
    "pedido": "M-261116-115216-097/1",
    "bin": "C-10",
    "cell": "V4-N2",
    "units": 1
  }
}
```

#### Ejemplo del aviso order-shipped, tema factory/events/order-shipped

```json
{
  "id": "ddde0106-1891-4240-974e-be7fbd49d485",
  "type": "event",
  "deviceId": "almacen-01",
  "deviceType": "warehouse",
  "timestamp": "2026-11-16T12:04:20.222+00:00",
  "payload": {
    "order": "M-261116-115216-097",
    "units": 1,
    "contents": [
      "S1-1794830551555"
    ],
    "bin": "C-10",
    "dock": "muelle-01"
  }
}
```

#### Ejemplo del aviso photocell, tema factory/events/photocell

```json
{
  "id": "585353cb-60e5-4911-a1ac-f80a2b33bd13",
  "type": "event",
  "deviceId": "cinta-01",
  "deviceType": "conveyor",
  "timestamp": "2026-11-16T12:17:07.635+00:00",
  "payload": {
    "sensor": "salida",
    "processId": "bambu-02-1794830264115"
  }
}
```

#### Ejemplo del aviso piece-pushed, tema factory/events/piece-pushed

```json
{
  "id": "c7bce6d6-b3e1-4d3c-9718-516d36c09651",
  "type": "event",
  "deviceId": "bambu-02",
  "deviceType": "bambu",
  "timestamp": "2026-11-16T12:09:03.395+00:00",
  "payload": {
    "processId": "bambu-02-1794830264115"
  }
}
```

#### Ejemplo del aviso print-failed, tema factory/events/print-failed

```json
{
  "id": "1cede27e-4dca-4604-9a89-651bcbdfe6f0",
  "type": "event",
  "deviceId": "bambu-06",
  "deviceType": "bambu",
  "timestamp": "2026-11-16T11:05:52.038+00:00",
  "payload": {
    "processId": "bambu-06-1794826336228",
    "code": "0C00-0300-0003-0008",
    "message": "A possible spaghetti failure has been detected. Please check the print quality and decide whether to stop the job.",
    "message_es": "Posible fallo de espagueti: la pieza se ha despegado o se ha deformado",
    "progress": 81,
    "layer_num": 244
  }
}
```

#### Ejemplo del aviso print-paused, tema factory/events/print-paused

```json
{
  "id": "bb57c45e-e73d-4d8c-8797-a59afa603a1a",
  "type": "event",
  "deviceId": "bambu-05",
  "deviceType": "bambu",
  "timestamp": "2026-11-16T12:04:31.311+00:00",
  "payload": {
    "processId": "bambu-05-1794830225468",
    "code": "0300-0900-0002-0002",
    "progress": 61,
    "layer_num": 138
  }
}
```

#### Ejemplo del aviso print-resumed, tema factory/events/print-resumed

```json
{
  "id": "1bad434d-3ba8-49c8-b562-d0a6525182a1",
  "type": "event",
  "deviceId": "bambu-01",
  "deviceType": "bambu",
  "timestamp": "2026-11-16T11:09:44.601+00:00",
  "payload": {
    "processId": "bambu-01-1794826336126",
    "progress": 49,
    "layer_num": 43
  }
}
```

#### Ejemplo del aviso printer-alarm, tema factory/events/printer-alarm

```json
{
  "id": "e49dac5b-0f94-44c3-862d-1316d5364387",
  "type": "event",
  "deviceId": "bambu-05",
  "deviceType": "bambu",
  "timestamp": "2026-11-16T12:04:31.310+00:00",
  "payload": {
    "processId": "bambu-05-1794830225468",
    "alarm": "atasco",
    "task": "desatascar",
    "code": "0300-0900-0002-0002",
    "module": "Extrusor",
    "severity": "serious",
    "message": "The extrusion resistance is abnormal. The extruder may be clogged or there may be filament stuck in the toolhead.",
    "message_es": "Resistencia anormal al extruir: extrusor obstruido o filamento atascado en el cabezal"
  }
}
```

#### Ejemplo del aviso purchase-order, tema factory/events/purchase-order

```json
{
  "id": "0a65c3ca-089f-4711-b178-4cfedc255712",
  "type": "event",
  "deviceId": "almacen-01",
  "deviceType": "warehouse",
  "timestamp": "2026-11-16T10:43:09.450+00:00",
  "payload": {
    "reference": "PLA grafito",
    "units": 3,
    "left": 1
  }
}
```

#### Ejemplo del aviso quality-checked, tema factory/events/quality-checked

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

#### Ejemplo del aviso robot-offline, tema factory/events/robot-offline

```json
{
  "id": "f54f2cab-403c-4e0e-8a75-0a354523d564",
  "type": "event",
  "deviceId": "mir-2",
  "deviceType": "plant",
  "timestamp": "2026-11-16T11:07:54.587+00:00",
  "payload": {
    "seconds": 60
  }
}
```

#### Ejemplo del aviso robot-online, tema factory/events/robot-online

```json
{
  "id": "5bb24ab4-df58-45ce-8f4d-f0714e169343",
  "type": "event",
  "deviceId": "mir-2",
  "deviceType": "plant",
  "timestamp": "2026-11-16T11:08:58.669+00:00",
  "payload": {}
}
```

#### Ejemplo del aviso start-mission, tema factory/events/start-mission

```json
{
  "id": "f0a258de-5e83-4f66-87f3-bb08e4d0f280",
  "type": "event",
  "deviceId": "dobot-03",
  "deviceType": "dobot",
  "timestamp": "2026-11-16T12:17:51.158+00:00",
  "payload": {
    "processId": "bambu-03-1794829579396",
    "script": "surtir"
  }
}
```

#### Ejemplo del aviso start-printing, tema factory/events/start-printing

```json
{
  "id": "34bf504f-f7d6-4381-90bf-4187fb4336e0",
  "type": "event",
  "deviceId": "bambu-02",
  "deviceType": "bambu",
  "timestamp": "2026-11-16T12:15:57.744+00:00",
  "payload": {
    "processId": "bambu-02-1794831357744",
    "receta": {
      "pieceId": 11,
      "nombre": "Soporte de móvil",
      "archivo": "soporte-movil.gcode.3mf",
      "printMinutes": 150,
      "requiresBedLowering": true,
      "requiresPushing": false,
      "requiresSubmersion": true,
      "submersionMinutes": 60,
      "requiresAssembly": false,
      "requiredTool": "cgi_100_170",
      "filamentos": [
        {
          "tipo": "PLA",
          "gramos": 68
        },
        {
          "tipo": "PVA",
          "gramos": 15
        }
      ],
      "capas": 400,
      "altura_mm": 80
    },
    "pedido": "P-261116-125454/1",
    "material": "PLA",
    "color": "azul",
    "lots": [
      "PLA-AZU-0001",
      "PVA-NAT-0001"
    ]
  }
}
```

#### Ejemplo del aviso stock-picked, tema factory/events/stock-picked

```json
{
  "id": "027a8525-9db6-4a16-872a-0794150cb51d",
  "type": "event",
  "deviceId": "almacen-01",
  "deviceType": "warehouse",
  "timestamp": "2026-11-16T10:43:09.343+00:00",
  "payload": {
    "reference": "PLA grafito",
    "lot": "PLA-GRA-001-01",
    "bin": "C-04",
    "cell": "V4-N1",
    "left": 1
  }
}
```

Avisos de los que todavía no hay ejemplo capturado: `scrap-emptied`, `stock-returned`, `goods-received`, `power-exceeded`.

## Otros ejemplos

Los campos de un pedido están en [El proceso](/manual/proceso#pedido).

Ejemplo real de un mensaje del tema `factory/orders/open`:

```json
{
  "timestamp": "2026-11-16T12:11:09.555Z",
  "orders": [
    {
      "orderId": "M-261116-115216-119",
      "customer": "Aula",
      "product": 12,
      "priority": "normal",
      "dueDate": null,
      "source": "manual",
      "quantity": 1,
      "material": "PETG",
      "color": "azul",
      "done": 0
    },
    {
      "orderId": "M-261116-122149-738",
      "customer": "Aula",
      "product": "C1",
      "priority": "normal",
      "dueDate": null,
      "source": "manual",
      "quantity": 1,
      "material": "PLA",
      "color": "azul",
      "done": 0
    },
    {
      "orderId": "P-261116-122726",
      "customer": "Mecanizados Galdames",
      "product": 1,
      "priority": "normal",
      "dueDate": "2026-11-16T21:36:04+01:00",
      "source": "auto",
      "quantity": 3,
      "material": "PLA",
      "color": "grafito",
      "done": 0
    },
    "... (3 más)"
  ]
}
```

Las listas largas del ejemplo están recortadas: el texto «... (N más)» no sale en el mensaje real.

Ejemplo real de un mensaje del tema `factory/vision/detections`:

```json
{
  "id": "789d3350-25d3-4fa7-b147-09e1d99f755e",
  "type": "detection",
  "deviceId": "vision-01",
  "deviceType": "vision",
  "timestamp": "2026-11-16T12:16:44.638+00:00",
  "payload": {
    "object": 17,
    "confidence": 0.934,
    "zone": "cinta",
    "result": "OK",
    "processId": "bambu-02-1794830264115"
  }
}
```

La detección de la cámara lleva `object` (el tipo de pieza que reconoce, su `pieceId`), `confidence` (de 0 a 1), `zone` (dónde mira), `result` (`OK` o `KO`) y `processId`.

Ejemplo real de un mensaje del tema `factory/demand/status`:

```json
{
  "mode": "auto",
  "open": 6,
  "created": 4,
  "max_open": 10
}
```

Ejemplo real de un mensaje del tema `factory/incidents/status`:

```json
{
  "spontaneous": true,
  "enabled": true
}
```

## Cómo se relacionan los datos

Identificadores que relacionan unos mensajes con otros

| Identificador                                              | Ejemplo                           | Une                                                                                                                                                                                                                                                                                                                                                      |
|------------------------------------------------------------|-----------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `processId`                                                | `bambu-01-1794825283432`          | Todo lo que le pasa a una pieza: su impresión, sus transportes, su medida de calidad y dónde se guarda.                                                                                                                                                                                                                                                  |
| El pedido, con tres nombres: `orderId`, `order` y `pedido` | `M-261116-113443-332`             | El pedido con sus piezas. Se llama `orderId` en `factory/orders/...`; `order` en el seguimiento de piezas (con el número de unidad detrás de una barra, `...-332/1`) y en los avisos `order-shipped` y `kit-supplied`; y `pedido` (también con la unidad) en la orden `print` y en los avisos `object-stored`, `component-stored` y `assembly-finished`. |
| `deviceId`                                                 | `bambu-01`                        | Una máquina con su telemetría, su estado, sus avisos y sus alarmas.                                                                                                                                                                                                                                                                                      |
| `lot`                                                      | `PLA-AZU-0001` o `PLA-AZU-001-01` | Una bobina con las piezas que se imprimieron con ella. Hay dos formatos: ver [Almacén](/manual/almacen#lotes).                                                                                                                                                                                                                                           |
| `orderId` de mantenimiento (no es un pedido)               | `OM-00001`                        | Una orden de mantenimiento con su inicio y su parte.                                                                                                                                                                                                                                                                                                     |
| `orderId` de la flota (no es un pedido)                    | `orq-6`                           | Una orden a la flota con el robot que la hace y su resultado.                                                                                                                                                                                                                                                                                            |
| `commandId`                                                | `web-1794825315302092270`         | Una orden a una máquina con su respuesta.                                                                                                                                                                                                                                                                                                                |

[← Energía](/manual/energia)
