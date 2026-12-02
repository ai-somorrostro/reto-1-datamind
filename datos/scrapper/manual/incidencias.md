---
url: "http://192.168.136.214:18080/manual/incidencias"
titulo: "Incidencias y mantenimiento · Manual de la planta"
revision: "20dc8a5ca5"
fuente: "manual"
fecha_scrapeo: "2026-12-02T19:15:16.104006+00:00"
hash_contenido: "86061f6b003114c21aa448185c1ef92c4fa5434b7cdf5adb8622d291f639cbee"
---

# Incidencias y mantenimiento

Códigos de alarma, qué le pasa a la máquina y qué hace el operario

Las máquinas fallan, se gastan y piden mantenimiento. Cada incidencia tiene un **código**, una **severidad** y una tarea para el **operario**. La planta dice qué alarma ha saltado; **no dice la causa de fondo** (por qué se atascó esa boquilla, por qué esa pieza salió mal). Eso hay que buscarlo en los datos.

## Qué pasa cuando salta una alarma

1. La máquina publica un aviso: `printer-alarm` si es una impresora, `device-alarm` si es otra máquina. Lleva la clave (`alarm`), el código (`code`), la severidad (`severity`), el texto del fabricante (`message`), el texto en español (`message_es`) y la tarea que crea para el operario (`task`). En las impresoras lleva también el módulo de la máquina (`module`).
2. La alarma aparece en la telemetría de la máquina (`hms` en las impresoras, `alarms` en las demás) y, si la para, su estado común pasa a `error`.
3. Se crea una **orden de mantenimiento** para el operario (aviso `maintenance-order`), que entra en su cola.
4. Cuando le toca, el operario empieza (`maintenance-started`) y, al acabar, escribe su **parte** (`maintenance-report`).
5. La alarma se apaga (`alarm-cleared`) y la máquina sigue. Una impresora en pausa sigue por la capa donde estaba (`print-resumed`).

## Los tres efectos

El aviso `device-alarm` lleva el efecto en su dato `effect`. El aviso `printer-alarm` no lo lleva: en una impresora el efecto se sabe por la tabla de códigos de abajo, o porque después llega `print-paused` (pausa) o `print-failed` (falla).

Los tres efectos de una alarma sobre la máquina y sobre la pieza

| Efecto (effect)   | Qué le pasa a la máquina                   | Qué le pasa a la pieza                                   |
|-------------------|--------------------------------------------|----------------------------------------------------------|
| `pausa`           | Se para y espera al operario.              | No se pierde: sigue cuando se arregla.                   |
| `aviso`           | Sigue trabajando, con la alarma encendida. | Nada.                                                    |
| `falla`           | La impresión se estropea (`print-failed`). | El operario la retira al desecho y se vuelve a fabricar. |

## Alarmas de las impresoras

Son los códigos HMS reales de la Bambu Lab H2D. El tercer grupo del código indica la severidad: `0001` es fatal, `0002` es grave y `0003` es normal.

Alarmas de las impresoras bambu-01 a bambu-06 (códigos HMS de la Bambu Lab H2D)

| Código (code)         | Clave (alarm)          | Severidad (severity)   | Qué significa                                                                         | Qué le pasa a la máquina                        | Qué hace el operario (task)                              | Texto original del fabricante (message)                                                                            |
|-----------------------|------------------------|------------------------|---------------------------------------------------------------------------------------|-------------------------------------------------|----------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------|
| `0700-2000-0002-0001` | `bobina_agotada`       | Grave (serious)        | Filamento agotado en el hueco 1 del AMS                                               | La máquina se para y espera al operario (pausa) | Reponer una bobina (reponer_bobina), unos 4 min          | AMS A Slot 1 filament has run out. Please insert a new filament.                                                   |
| `07FE-2000-0002-0001` | `bobina_fuera_agotada` | Grave (serious)        | Filamento agotado en la bobina de fuera (extrusor izquierdo)                          | La máquina se para y espera al operario (pausa) | Reponer una bobina (reponer_bobina), unos 4 min          | External filament of left extruder has run out; please load a new filament.                                        |
| `0300-0900-0002-0002` | `atasco`               | Grave (serious)        | Resistencia anormal al extruir: extrusor obstruido o filamento atascado en el cabezal | La máquina se para y espera al operario (pausa) | Desatascar el extrusor (desatascar), unos 8 min          | The extrusion resistance is abnormal. The extruder may be clogged or there may be filament stuck in the toolhead.  |
| `0501-0400-0003-0002` | `lubricacion`          | Normal (common)        | Los husillos necesitan lubricación                                                    | Aviso: la máquina sigue trabajando (aviso)      | Lubricar los husillos (lubricar), unos 12 min            | Threaded rods need lubrication now.                                                                                |
| `0C00-0300-0003-0008` | `espagueti`            | Normal (common)        | Posible fallo de espagueti: la pieza se ha despegado o se ha deformado                | La pieza se estropea y se retira (falla)        | Retirar una pieza estropeada (retirar_pieza), unos 3 min | A possible spaghetti failure has been detected. Please check the print quality and decide whether to stop the job. |
| `0300-2500-0001-0005` | `husillo_bloqueado`    | Fatal (fatal)          | El motor del eje Z no gira bien: husillo o guía bloqueados                            | La pieza se estropea y se retira (falla)        | Retirar una pieza estropeada (retirar_pieza), unos 3 min | Z-axis motor rotation is obstructed; please check if foreign objects are stuck in the Z slider or Z timing pulley. |

El código del hueco del AMS cambia con el hueco: 0700-2000 es el hueco 1; 0700-2100, el 2; 0700-2200, el 3; 0700-2300, el 4.

- **Bobina agotada:** la impresora se para cuando a la bobina que usa le quedan 0 gramos. El operario pone una nueva, de otro lote.
- **Lubricación:** es un aviso y la impresora sigue imprimiendo. Como en la máquina real, el aviso se puede confirmar sin lubricar; entonces vuelve a saltar a las 20 horas de impresión.
- **Mantenimiento preventivo:** la boquilla se cambia a las 200 horas de extrusión, con la impresora libre y vacía. Mientras, no acepta trabajos.
- Esas horas son horas de impresión de las recetas, sin acortar: una pieza de 2 horas cuenta 2 horas aunque en la planta se imprima en 8 minutos.

## Alarmas de las demás máquinas

Los códigos del brazo son los reales del Dobot CR5A. Los de la cinta, las cubas y el almacén son propios de esta planta: máquina, una `E` si la para o una `W` si solo avisa, y un número.

Alarmas de los brazos, la cinta, las cubas y el almacén

| Código (code)   | Clave (alarm)      | Máquina                              | Severidad (severity)   | Qué significa                                                                    | Qué le pasa a la máquina                        | Qué hace el operario (task)                                   | Texto original del fabricante (message)   |
|-----------------|--------------------|--------------------------------------|------------------------|----------------------------------------------------------------------------------|-------------------------------------------------|---------------------------------------------------------------|-------------------------------------------|
| `2063`          | `dobot_par`        | Brazo (dobot-01, dobot-02, dobot-03) | Grave (serious)        | El par de la articulación 1 supera el límite: el brazo se ha parado              | La máquina se para y espera al operario (pausa) | Rearmar un brazo (rearmar_robot), unos 5 min                  | Joint 1 torque exceeds the limit          |
| `29056`         | `dobot_sobrecarga` | Brazo (dobot-01, dobot-02, dobot-03) | Grave (serious)        | Motor en sobrecarga: el brazo se ha parado                                       | La máquina se para y espera al operario (pausa) | Rearmar un brazo (rearmar_robot), unos 5 min                  | Motor is in overload status               |
| `CINTA-E01`     | `cinta_atasco`     | Cinta (cinta-01)                     | Grave (serious)        | Cinta atascada: el motor se ha parado                                            | La máquina se para y espera al operario (pausa) | Desatascar la cinta (desatascar_cinta), unos 4 min            | -                                         |
| `CUBA-W01`      | `cuba_saturada`    | Cuba (tank-01, tank-02)              | Normal (common)        | Líquido de la cuba saturado (turbidez alta): disuelve peor                       | Aviso: la máquina sigue trabajando (aviso)      | Cambiar el líquido de una cuba (cambiar_liquido), unos 20 min | -                                         |
| `CUBA-W02`      | `cuba_nivel`       | Cuba (tank-01, tank-02)              | Normal (common)        | Nivel de la cuba bajo                                                            | Aviso: la máquina sigue trabajando (aviso)      | Rellenar una cuba (rellenar_cuba), unos 5 min                 | -                                         |
| `ALM-E01`       | `almacen_escaner`  | Almacén (almacen-01)                 | Grave (serious)        | Escáner de seguridad: alguien en la zona del transelevador; parada de protección | La máquina se para y espera al operario (pausa) | Rearmar el almacén (rearmar_almacen), unos 2 min              | -                                         |
| `ALM-E02`       | `almacen_cubeta`   | Almacén (almacen-01)                 | Grave (serious)        | Cubeta mal colocada en su celda: el transelevador se ha parado                   | La máquina se para y espera al operario (pausa) | Recolocar una cubeta (recolocar_cubeta), unos 6 min           | -                                         |

El código 2063 es el de la articulación 1 del brazo; las demás van seguidas: 2064 la 2, hasta 2068 la 6.

- **Brazo parado:** se queda a medio programa, con la pieza en la garra (`robot_mode` 9). El operario lo rearma y sigue por donde iba.
- **Cinta atascada:** no se mueve (`stopped`). Las piezas esperan donde están y los robots no traen más.
- **Cuba con el líquido saturado:** sigue trabajando, pero disuelve peor. La cuba avisa de nivel bajo por debajo del 70 %. Una cuba con alarma no cambia de estado común: se ve en su dato `alarms`.
- **Almacén:** las dos alarmas paran el transelevador. Lo que llega por la cinta espera en la boca.

## Incidencias de los robots móviles

Incidencias de los robots móviles mir-1 a mir-4

| Incidencia            | Qué pasa                                                                                                                                                           | Cómo se resuelve                                                          |
|-----------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------|
| Batería baja          | Por debajo del 20 % el gestor de flota manda al robot a cargar.                                                                                                    | Sola.                                                                     |
| Camino bloqueado      | El robot lleva 180 segundos parado ante otro. La misión se aborta.                                                                                                 | La orden se repite.                                                       |
| Fallo de acople       | El robot no encuentra el marcador de la estación. La misión se aborta con el texto «Docking failed... marker not found».                                           | La orden se repite.                                                       |
| Sin herramienta libre | Las tres herramientas del tipo que hace falta están en uso.                                                                                                        | La orden espera en la cola del gestor de flota hasta que quede una libre. |
| Sin conexión          | El robot sigue con su misión, pero no informa ni se le puede mandar nada. El gestor publica el error `ROBOT_UNREACHABLE`. Avisos `robot-offline` y `robot-online`. | Vuelve sola. Solo ocurre si se provoca.                                   |

## El operario

- Hay **un operario cada vez**, y según el turno es una persona distinta: `operario-01` de día, `operario-02` de noche y `operario-03` el fin de semana (horarios en el documento [OR-01](/documentos/or-01)). Atiende las tareas por orden de llegada; cada tarea la termina quien la empieza, aunque cambie el turno.
- Cada tarea es una orden de mantenimiento con su número (`OM-00001`, `OM-00002`...).
- Su cola sale, cada segundo, en el tema `factory/operator/tasks`.

Tareas del operario y lo que tarda en cada una

| Tarea (task)       | Qué hace                             |   Minutos de reloj | Procedimiento (en los documentos)   |
|--------------------|--------------------------------------|--------------------|-------------------------------------|
| `reponer_bobina`   | Reponer una bobina                   |                  4 | [PM-IMP-04](/documentos/pm-imp-04)  |
| `desatascar`       | Desatascar el extrusor               |                  8 | [PM-IMP-01](/documentos/pm-imp-01)  |
| `lubricar`         | Lubricar los husillos                |                 12 | [PM-IMP-03](/documentos/pm-imp-03)  |
| `cambiar_boquilla` | Cambiar la boquilla                  |                 15 | [PM-IMP-02](/documentos/pm-imp-02)  |
| `retirar_pieza`    | Retirar una pieza estropeada         |                  3 | [PM-IMP-05](/documentos/pm-imp-05)  |
| `rearmar_robot`    | Rearmar un brazo                     |                  5 | [PM-DOB-01](/documentos/pm-dob-01)  |
| `desatascar_cinta` | Desatascar la cinta                  |                  4 | [PM-CIN-01](/documentos/pm-cin-01)  |
| `cambiar_liquido`  | Cambiar el líquido de una cuba       |                 20 | [PM-CUB-01](/documentos/pm-cub-01)  |
| `rellenar_cuba`    | Rellenar una cuba                    |                  5 | [PM-CUB-02](/documentos/pm-cub-02)  |
| `cambiar_material` | Cambiar el material de una impresora |                 10 | [PM-IMP-06](/documentos/pm-imp-06)  |
| `rearmar_almacen`  | Rearmar el almacén                   |                  2 | [PM-ALM-01](/documentos/pm-alm-01)  |
| `recolocar_cubeta` | Recolocar una cubeta                 |                  6 | [PM-ALM-02](/documentos/pm-alm-02)  |

Minutos de reloj, con una variación del 20 %. De 22:00 a 6:00 tarda 2 veces más.

### Datos de la cola del operario

El mensaje de `factory/operator/tasks` lleva `operator` (el operario de turno), `busy` (está con una tarea), `done` (tareas acabadas desde que arrancó la planta) y `tasks`, la lista de tareas en curso o en cola, con estos datos de cada una:

Datos de una tarea del operario (tema factory/operator/tasks y avisos maintenance-order, maintenance-started y maintenance-report)

| Dato                 | Qué es                                                                                                                     |
|----------------------|----------------------------------------------------------------------------------------------------------------------------|
| `orderId`            | Número de la orden de mantenimiento.                                                                                       |
| `task`               | Tarea (tabla anterior).                                                                                                    |
| `deviceId`           | Máquina.                                                                                                                   |
| `kind`               | Clase de trabajo: `correctivo` (por una alarma), `preventivo` o `cambio` (cambio de material).                             |
| `code`               | Código de la alarma que la ha creado, si la hay.                                                                           |
| `reason`             | Motivo, en texto.                                                                                                          |
| `created`, `started` | Cuándo se creó y cuándo se empezó.                                                                                         |
| `state`              | `pending` (en cola) o `in_progress` (el operario está con ella).                                                           |
| `attempt`            | Número de intento. Sube si la tarea tuvo que esperar a algo (por ejemplo, a que el almacén tuviera la bobina) y se retoma. |

Ejemplo real de un mensaje del tema `factory/operator/tasks`:

```json
{
  "operator": "operario-01",
  "busy": true,
  "done": 7,
  "tasks": [
    {
      "orderId": "OM-00008",
      "task": "desatascar_cinta",
      "deviceId": "cinta-01",
      "kind": "correctivo",
      "code": "CINTA-E01",
      "reason": "Cinta atascada: el motor se ha parado",
      "created": "2026-11-16T12:11:07+01:00",
      "state": "in_progress",
      "started": "2026-11-16T12:43:16+01:00",
      "attempt": 1
    },
    {
      "orderId": "OM-00009",
      "task": "recolocar_cubeta",
      "deviceId": "almacen-01",
      "kind": "correctivo",
      "code": "ALM-E02",
      "reason": "Cubeta mal colocada en su celda: el transelevador se ha parado",
      "created": "2026-11-16T12:16:28+01:00",
      "state": "pending"
    },
    {
      "orderId": "OM-00010",
      "task": "cambiar_liquido",
      "deviceId": "tank-02",
      "kind": "correctivo",
      "code": "CUBA-W01",
      "reason": "Líquido de la cuba saturado (turbidez alta): disuelve peor",
      "created": "2026-11-16T12:32:36+01:00",
      "state": "pending"
    }
  ]
}
```

### El parte de mantenimiento

Al acabar cada tarea, el operario escribe un parte en texto libre, en varias líneas: lo que marcaba la máquina al llegar, lo que ha encontrado, qué ha hecho, el procedimiento seguido, las intervenciones anteriores en esa máquina y sus observaciones. Cada persona escribe a su manera: unos partes son largos y detallados, otros breves. Cómo es un parte completo: documento [OR-01](/documentos/or-01). Va en el aviso `maintenance-report`, que lleva los datos de la tarea y además `operator` (quién lo ha hecho), `minutes` (minutos de reloj que ha durado) y `text` (el parte; las líneas van separadas por `\n`). La primera línea del texto resume la orden. Las horas que cita el texto son hora local.

Ejemplo real de un mensaje del tema `factory/events/maintenance-report`:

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

## Provocar una incidencia

- Desde la web, tarjeta «Provocar una incidencia»: se elige la máquina y lo que le pasa.
- La máquina contesta si la acepta. Las que pausan o estropean una impresión solo valen con la impresora imprimiendo; la del brazo, solo mientras ejecuta un programa.
- Por dentro, la web manda a la máquina la orden `provoke` con la clave de la alarma en `alarm` (la columna «Clave» de las tablas de arriba; para la parada de un brazo, `dobot_error`).
- A un robot móvil se le puede provocar una pérdida de conexión: clave `sin_conexion`, con `seconds` (cuántos segundos dura; por defecto, 60).
- La web tiene también un interruptor de **incidencias espontáneas**. Apagado, las máquinas dejan de fallar al azar; sigue pasando lo que es consecuencia del uso (una bobina que se acaba, el aviso de lubricación, una cuba saturada). El estado sale en `factory/incidents/status`.

## Datos de contexto de la planta

Además de las alarmas, la planta publica todo el tiempo estos datos:

- El lote de cada bobina (`lot` en `filaments`) y los lotes con los que se imprime cada pieza (`lots` en el aviso `start-printing`).
- El ambiente de la nave (`ambient-01`).
- Las medidas de la cámara de cada pieza (aviso `quality-checked`).
- La telemetría de cada máquina, cada segundo.

[← Catálogo de productos](/manual/catalogo)[Robots móviles y gestor de flota →](/manual/robots)
