---
url: "http://192.168.136.214:18080/manual"
titulo: "Manual de la planta · Manual de la planta"
revision: "20dc8a5ca5"
fuente: "manual"
fecha_scrapeo: "2026-12-02T19:15:10.518185+00:00"
hash_contenido: "c6a16c1cdc09ef55a89156a8835df7991b9abfcf9a5fd86f3b3521e35fb11edf"
---

# Manual de la planta

Cómo funciona la planta y qué datos da

Este manual explica cómo funciona la planta y qué datos da. Está escrito para quien va a trabajar con sus datos: qué es cada máquina, qué recorrido hace una pieza, qué significa cada código de alarma y qué lleva cada mensaje.

La planta es una **fábrica simulada de piezas impresas en 3D** que produce sin parar, las 24 horas. Lo que se simula son las máquinas; los datos salen por MQTT como saldrían de una planta de verdad. Todos los datos son sintéticos.

1. [La planta](/manual/planta): Qué fabrica, qué máquinas tiene y cómo es su plano.
2. [Máquinas y sus datos](/manual/maquinas): Qué hace cada máquina, sus estados y cada dato que publica, con su unidad.
3. [El proceso](/manual/proceso): El recorrido de una pieza y de un conjunto, del pedido al muelle.
4. [Catálogo de productos](/manual/catalogo): Las piezas y los conjuntos que se pueden pedir, con su receta.
5. [Incidencias y mantenimiento](/manual/incidencias): Códigos de alarma, qué le pasa a la máquina y qué hace el operario.
6. [Robots móviles y gestor de flota](/manual/robots): Los cuatro robots, sus herramientas, sus misiones y sus mensajes.
7. [Almacén automático](/manual/almacen): La estantería, el transelevador, los pedidos guardados y las bobinas.
8. [Energía](/manual/energia): Consumo de cada máquina, cuadros eléctricos, fotovoltaica, contador y tarifa.
9. [Acceso a los datos](/manual/datos): Cómo conectarse, todos los temas MQTT y un ejemplo real de cada mensaje.

## Partes diarios

Además del manual, la planta publica un [parte de cada día](/partes): los pedidos, la producción, las piezas KO, las alarmas, los partes de mantenimiento, las bobinas y la energía de ese día. El del día en curso se va completando solo. Son también páginas sin JavaScript.

## Documentos de la planta

La documentación de mantenimiento y seguridad está aparte, en los [documentos de la planta](/documentos): procedimientos de cada tarea del operario (PM), guías de averías por código de alarma (GA), fichas de los equipos y de los materiales (FT y FM), normas de seguridad (NS) y la organización de los turnos y del mantenimiento preventivo (OR). Los partes de mantenimiento citan el procedimiento que se ha seguido por su código.

## Cómo está hecho este manual

- Son páginas de HTML sencillo, sin JavaScript: una página por capítulo, con sus tablas. Los capítulos son los enlaces de la lista de arriba (`ol.indice`); cada página enlaza además a la anterior y a la siguiente (`rel="prev"` y `rel="next"`).
- Cada apartado tiene un identificador (`id`) para enlazarlo. Algunos identificadores se repiten de un capítulo a otro: lo que distingue un apartado es la página más el identificador.
- Los ejemplos de mensajes son reales, capturados de la planta en marcha.
- Las tablas de catálogo, códigos de alarma, tiempos y tarifa salen de la configuración de la planta: si la planta cambia, el manual cambia con ella.
- Cada página lleva al pie una **revisión** (también en la etiqueta `<meta name="revision">`). Cambia cuando cambia cualquier página.
- Los identificadores de máquinas, datos y mensajes están en inglés, tal como salen por MQTT. Las explicaciones, en español.

## Vocabulario

Vocabulario de la planta

| Palabra       | Qué es                                                                                                                                    |
|---------------|-------------------------------------------------------------------------------------------------------------------------------------------|
| Pieza         | Lo que sale de una impresora. Cada pieza fabricada tiene un identificador de proceso (`processId`), por ejemplo `bambu-01-1794825283432`. |
| Tipo de pieza | El modelo del catálogo (`pieceId`, un número del 1 al 20).                                                                                |
| Conjunto      | Varias piezas montadas. Tiene un código de letras y número, como `R1`.                                                                    |
| Unidad        | Lo que se entrega al cliente: una pieza suelta o un conjunto montado.                                                                     |
| Pedido        | Una petición de un cliente: un producto, una cantidad, un material y un color (`orderId`).                                                |
| Aviso         | Un mensaje que cuenta que ha pasado algo (ha terminado una impresión, ha saltado una alarma).                                             |
| Telemetría    | Los datos que cada máquina publica una vez por segundo.                                                                                   |
| Operario      | La persona (simulada) que atiende las averías y el mantenimiento. Hay uno solo.                                                           |

[La planta →](/manual/planta)
