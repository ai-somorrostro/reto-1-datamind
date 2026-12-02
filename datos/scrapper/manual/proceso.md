---
url: "http://192.168.136.214:18080/manual/proceso"
titulo: "El proceso · Manual de la planta"
revision: "20dc8a5ca5"
fuente: "manual"
fecha_scrapeo: "2026-12-02T19:15:12.672380+00:00"
hash_contenido: "853bc41361194f316bc608789862148b2d0d71535928485a6290a7a92564e74c"
---

# El proceso

El recorrido de una pieza y de un conjunto, del pedido al muelle

Quien dirige el proceso es el **orquestador**: un programa que recibe los pedidos, manda las órdenes a las máquinas y pide los transportes al gestor de flota. Solo habla por MQTT, así que todo lo que hace se puede ver en los mensajes.

## 1. Entra un pedido

- Un pedido pide **un producto** (una pieza suelta o un conjunto), una **cantidad**, un **material** (PLA o PETG) y un **color**.
- Llega por el tema `factory/orders/new`, lo mande el generador automático o una persona desde la web.
- El orquestador lo descompone en piezas: una fabricación por cada pieza. Un conjunto se descompone en todos sus componentes.
- El avance de cada pedido sale en `factory/orders/status`: `in_progress`, `done` o `rejected`, con las unidades hechas.

Campos de un pedido (temas factory/orders/new, factory/orders/open y factory/orders/status)

| Campo               | Qué es                                                                                                                                                                                                                   |
|---------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `orderId`           | Identificador del pedido. Los que manda una persona empiezan por `M-` y los del generador automático por `P-`; después van la fecha y la hora en que se creó (`M-261116-113443-390`: 16 de noviembre de 2026, 11:34:43). |
| `customer`          | Cliente.                                                                                                                                                                                                                 |
| `product`           | Lo que se pide: un número si es una pieza suelta (su `pieceId`, por ejemplo `10`) o un texto si es un conjunto (su código, por ejemplo `"R1"`).                                                                          |
| `quantity`          | Unidades pedidas, de 1 a 20.                                                                                                                                                                                             |
| `material`, `color` | Material (`PLA` o `PETG`) y color (`gris`, `naranja`, `azul` o `grafito`).                                                                                                                                               |
| `priority`          | Prioridad: `normal` o `urgent`.                                                                                                                                                                                          |
| `dueDate`           | Fecha de entrega pedida. Los pedidos manuales no la llevan (`null`).                                                                                                                                                     |
| `source`            | Quién lo ha creado: `auto` (el generador) o `manual` (una persona, desde la web).                                                                                                                                        |
| `status`            | Solo en `factory/orders/status`: `in_progress` (en curso), `done` (terminado) o `rejected` (rechazado).                                                                                                                  |
| `done`              | Unidades ya terminadas.                                                                                                                                                                                                  |

Ejemplo real de un mensaje del tema `factory/orders/new`:

```json
{
  "orderId": "P-261116-131109",
  "customer": "Suministros Zierbena",
  "product": "R1",
  "quantity": 1,
  "material": "PLA",
  "color": "azul",
  "priority": "normal",
  "dueDate": "2026-11-17T00:20:03+01:00",
  "source": "auto",
  "timestamp": "2026-11-16T13:11:09.552+01:00"
}
```

Ejemplo real de un mensaje del tema `factory/orders/status`:

```json
{
  "orderId": "P-261116-131109",
  "status": "in_progress",
  "product": "R1",
  "quantity": 1,
  "done": 0,
  "timestamp": "2026-11-16T12:11:09.554Z"
}
```

El generador automático publica cómo va en `factory/demand/status`: `mode` (`auto` o `manual`), `open` (pedidos sin terminar), `created` (pedidos que ha creado desde que arrancó) y `max_open` (con cuántos abiertos deja de crear).

## 2. El recorrido de una pieza

Recorrido de una pieza, paso a paso, con la orden o el aviso MQTT de cada paso

| Paso   | Qué pasa                                                                                                                                                                        | Quién lo hace             | Orden o aviso que se ve                                                                                           |
|--------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|---------------------------|-------------------------------------------------------------------------------------------------------------------|
| 1      | Se elige una impresora libre que tenga la bobina del material y el color pedidos.                                                                                               | Orquestador               | Orden `print` a la impresora                                                                                      |
| 2      | La impresora se prepara e imprime.                                                                                                                                              | Impresora                 | Avisos `start-printing` y `finish-printing`                                                                       |
| 3      | Si la pieza se recoge de la cama, la cama baja para que quepa la pinza.                                                                                                         | Impresora                 | Orden `lower-bed`, aviso `bed-lowered`                                                                            |
| 4      | Un robot con ventosa abre la puerta. Mientras, la cama se enfría.                                                                                                               | Robot móvil               | Avisos `door-opened` y `bed-cooled`                                                                               |
| 5      | Si la pieza se empuja, la impresora la empuja al borde de la cama.                                                                                                              | Impresora                 | Orden `push`, aviso `piece-pushed`                                                                                |
| 6      | Un robot con la pinza de la pieza la coge.                                                                                                                                      | Robot móvil               | Aviso `object-picked`                                                                                             |
| 7      | Un robot con ventosa cierra la puerta. La impresora queda libre.                                                                                                                | Robot móvil               | Aviso `door-closed`                                                                                               |
| 8      | Solo si la pieza lleva soportes: el robot la deja en la mesa de un brazo de cuba; el brazo la sumerge, se espera el tiempo de la receta, el brazo la saca y un robot la recoge. | Robot móvil, brazo y cuba | Aviso `object-delivered`; órdenes `runScript` con `sumergir` y `sacar`; avisos `start-mission` y `finish-mission` |
| 9      | El robot deja la pieza en la entrada de la cinta.                                                                                                                               | Robot móvil               | Aviso `object-delivered`                                                                                          |
| 10     | La cámara mide la pieza.                                                                                                                                                        | Cámara                    | Aviso `quality-checked`; mensaje en `factory/vision/detections`                                                   |
| 11a    | Si es KO, el desviador la manda al desecho y se vuelve a fabricar.                                                                                                              | Cinta                     | Aviso `object-rejected`                                                                                           |
| 11b    | Si es OK, sigue hasta el almacén.                                                                                                                                               | Cinta                     | Aviso `photocell` en cada punto                                                                                   |
| 12     | Pieza suelta: se guarda en la cubeta de su pedido. Pieza de conjunto: se guarda en otra cubeta hasta que estén todas las del conjunto.                                          | Almacén                   | Aviso `object-stored` o `component-stored`                                                                        |
| 13     | Con el pedido completo, la cubeta sale por el muelle.                                                                                                                           | Almacén                   | Orden `ship`, aviso `order-shipped`                                                                               |

Las piezas son de cuatro clases, según la receta: se recogen de la cama o las empuja la impresora, y se sumergen o no. Ver [Catálogo de productos](/manual/catalogo).

## 3. El recorrido de un conjunto

1. Cada componente se fabrica por separado, como cualquier pieza, en la impresora que toque.
2. Los componentes que pasan la cámara esperan en el almacén, en una cubeta de su pedido (`component-stored`).
3. Cuando están todos los de un conjunto, el orquestador manda `supply` al almacén: la cubeta va a la boca (`kit-supplied`).
4. El brazo de montaje pasa las piezas a su mesa (programa `surtir`) y monta el conjunto (programa `montar`).
5. Al terminar (`assembly-finished`) el aviso dice qué piezas concretas lleva el conjunto: es su genealogía.
6. El conjunto vuelve a la cinta y se guarda en el almacén como una unidad terminada (`object-stored`).

- Si un componente sale KO, se vuelve a fabricar solo ese componente y el conjunto espera.
- Un conjunto de nivel 2 lleva dentro otro conjunto: primero se monta el de dentro, que se queda en la mesa, y después el de fuera.

## 4. Dónde está cada pieza

El tema `factory/tracking/pieces` dice, cada segundo, dónde está cada pieza en curso. Lleva una lista, `pieces`, con estos datos de cada una:

Datos de cada pieza en el seguimiento (tema factory/tracking/pieces)

| Dato                | Qué es                                                                                                                                                                                                                                                                                 |
|---------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `processId`         | Identificador de la pieza: la impresora que la hizo y el momento en que empezó.                                                                                                                                                                                                        |
| `pieceId`           | Tipo de pieza del catálogo.                                                                                                                                                                                                                                                            |
| `assembly`          | Si es un conjunto montado, su código (por ejemplo `R1`); si es una pieza, `null`.                                                                                                                                                                                                      |
| `name`, `file`      | Nombre de la pieza y fichero de impresión.                                                                                                                                                                                                                                             |
| `parts`             | En un conjunto montado, cuántas piezas lleva dentro.                                                                                                                                                                                                                                   |
| `order`             | Pedido y número de unidad dentro del pedido, como `M-261116-113443-332/1`.                                                                                                                                                                                                             |
| `material`, `color` | Material y color.                                                                                                                                                                                                                                                                      |
| `place`             | Dónde está: el identificador de la máquina o del punto del plano. Por ejemplo, una impresora (`bambu-01`), un robot (`mir-1`), la mesa de un brazo de cuba (`DOBOT1`), la cinta (`cinta-01`), la mesa de montaje (`mesa-montaje`), el almacén (`almacen-01`) o el desecho (`DESECHO`). |
| `pos`               | Si está sobre la cinta, la distancia desde la entrada, en metros.                                                                                                                                                                                                                      |
| `bin`               | La cubeta del almacén donde está guardada.                                                                                                                                                                                                                                             |
| `state`             | Situación: `en curso`, `fallida` (impresión estropeada), `desechada` (en el desecho), `montando` (la están montando en un conjunto) o `terminada` (guardada en el almacén). Una pieza ya montada deja de salir: va dentro de su conjunto.                                              |
| `quality`           | Resultado de la cámara (`OK` o `KO`), cuando ya ha pasado por ella.                                                                                                                                                                                                                    |

El mensaje lleva además `scrap`, el contenedor de desecho: cuántas piezas tiene (`units`), cuántas caben (`capacity`) y el número del contenedor (`number`), que sube cada vez que se vacía. Y `pallet`, el palé que había al final de la línea antes de existir el almacén: con el almacén encendido está siempre vacío.

Ejemplo real de un mensaje del tema `factory/tracking/pieces`:

```json
{
  "timestamp": "2026-11-16T12:18:08.375+00:00",
  "pieces": [
    {
      "processId": "bambu-03-1794826336227",
      "pieceId": 7,
      "assembly": null,
      "name": "Brazo de soporte",
      "file": "brazo-soporte.gcode.3mf",
      "order": "M-261116-115216-097/1",
      "material": "PLA",
      "color": "naranja",
      "place": "DESECHO",
      "state": "desechada",
      "quality": null
    },
    {
      "processId": "bambu-04-1794826336228",
      "pieceId": 7,
      "assembly": null,
      "name": "Brazo de soporte",
      "file": "brazo-soporte.gcode.3mf",
      "order": "M-261116-115216-097/1",
      "material": "PLA",
      "color": "naranja",
      "place": "DESECHO",
      "state": "desechada",
      "quality": null
    },
    {
      "processId": "bambu-05-1794826336228",
      "pieceId": 12,
      "assembly": null,
      "name": "Rejilla de ventilación",
      "file": "rejilla-ventilacion.gcode.3mf",
      "order": "M-261116-115216-119/1",
      "material": "PETG",
      "color": "azul",
      "place": "DESECHO",
      "state": "desechada",
      "quality": null
    },
    "... (13 más)"
  ],
  "pallet": {
    "place": "pale-01",
    "number": 1,
    "units": 0,
    "capacity": 12
  },
  "scrap": {
    "place": "DESECHO",
    "number": 1,
    "units": 5,
    "capacity": 20
  }
}
```

Las listas largas del ejemplo están recortadas: el texto «... (N más)» no sale en el mensaje real.

## 5. Cambio de material de una impresora

- Un pedido solo lo puede imprimir una impresora que tenga cargado su material y su color.
- Cuando de un material esperan 4 piezas o más y hay una impresora libre del otro material sin trabajo, el orquestador pide cambiarla (orden `change-material`).
- El operario le cambia las cuatro bobinas del cargador por las del otro material, con los mismos colores. Tarda unos 10 minutos. La bobina de soportes no se toca.
- Las bobinas nuevas las pide al almacén y las que quita vuelven a él, con los gramos que les quedan.
- Siempre queda al menos una impresora con cada material, y una impresora recién cambiada no se vuelve a cambiar en 45 minutos.
- Al acabar, aviso `material-changed` con las bobinas que tiene ahora.

## 6. Dónde se pierde el tiempo

- Casi todos los movimientos de piezas dependen de los cuatro robots móviles. Una impresora puede tener la pieza terminada y estar esperando a que un robot venga a abrirle la puerta.
- Abrir o cerrar una puerta necesita la ventosa; coger una pieza, una pinza. Si el robot no lleva la herramienta, antes pasa por un cambiador.
- Si las cubas están llenas, la pieza espera en la impresora.
- Si la cinta o el brazo de montaje están en avería, las piezas esperan donde están y no se mandan a la cinta.

[← Máquinas y sus datos](/manual/maquinas)[Catálogo de productos →](/manual/catalogo)
