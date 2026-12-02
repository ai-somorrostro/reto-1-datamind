---
url: "http://192.168.136.214:18080/manual/almacen"
titulo: "Almacén automático · Manual de la planta"
revision: "20dc8a5ca5"
fuente: "manual"
fecha_scrapeo: "2026-12-02T19:15:20.547138+00:00"
hash_contenido: "1ba0c2c04e169234ba7fc337a00fa7185803689e16c0df219a4c4d9d68845077"
---

# Almacén automático

La estantería, el transelevador, los pedidos guardados y las bobinas

## Qué es

Una estantería de 6 vanos por 5 niveles: 30 celdas, cada una con su **cubeta**. Un **transelevador** (un carro sobre un carril, con un mástil y una horquilla) lleva las cubetas de su celda a uno de estos tres sitios y las devuelve:

Los tres sitios donde el transelevador del almacén deja y recoge cubetas

| Sitio (target_place)   | Dónde está           | Para qué                                                                              |
|------------------------|----------------------|---------------------------------------------------------------------------------------|
| `boca`                 | Al final de la cinta | Recibe las unidades que llegan por la cinta y entrega las piezas al brazo de montaje. |
| `muelle`               | En el otro extremo   | Por aquí sale cada pedido completo.                                                   |
| `picking`              | Más allá del muelle  | Mesa donde el operario coge y deja bobinas. Un láser en el techo le marca la celda.   |

- Las celdas se nombran por vano y nivel: `V1-N1` es el vano 1, nivel 1. Las cubetas, `C-01` a `C-30`.
- El carro va a 1 m/s por el carril y la horquilla sube a 0,4 m/s. Coger o dejar una cubeta lleva 5 s. Un movimiento completo, de 15 a 30 s.
- Cuando no tiene nada que hacer, el transelevador vuelve a su reposo, junto a la boca.

## Qué guarda

Usos de una cubeta del almacén (dato use)

| Uso de la cubeta (use)   | Qué lleva                                                                               |
|--------------------------|-----------------------------------------------------------------------------------------|
| `order`                  | Unidades terminadas de un pedido, hasta 12 por cubeta. Un pedido mayor usa otra cubeta. |
| `components`             | Piezas de un conjunto que esperan a que estén todas para montarlo.                      |
| `filament`               | Bobinas de filamento de una referencia (material y color), hasta 4 por cubeta.          |
| `empty`                  | Cubeta vacía.                                                                           |

## Qué movimientos hace

Movimientos del transelevador del almacén (dato task) y el aviso de cada uno

| Tarea (task)   | Sitio   | Qué hace                                                                               | Aviso                                |
|----------------|---------|----------------------------------------------------------------------------------------|--------------------------------------|
| `guardar`      | boca    | Lleva la cubeta a la boca para meter la unidad que ha llegado por la cinta.            | `object-stored` o `component-stored` |
| `surtir`       | boca    | Lleva a la boca las piezas de un conjunto y espera a que el brazo de montaje las coja. | `kit-supplied`                       |
| `expedir`      | muelle  | Saca por el muelle la cubeta de un pedido completo.                                    | `order-shipped`                      |
| `servir`       | picking | Lleva al operario la cubeta de la bobina que ha pedido.                                | `stock-picked`                       |
| `devolver`     | picking | Recoge una bobina empezada que el operario ha quitado de una impresora.                | `stock-returned`                     |

Pasos de cada movimiento (`step`): `to_cell` (va a la celda), `picking_bin` (coge la cubeta), `to_place` (la lleva), `at_place` (está en el sitio), `waiting_robot` (espera al brazo de montaje), `returning` (vuelve a la celda) y `placing_bin` (deja la cubeta).

## Bobinas y compras

Bobinas de filamento en el almacén al arrancar la planta

| Referencia   |   Bobinas al arrancar |
|--------------|-----------------------|
| PLA gris     |                     2 |
| PLA naranja  |                     2 |
| PLA azul     |                     2 |
| PLA grafito  |                     2 |
| PETG gris    |                     2 |
| PETG naranja |                     2 |
| PETG azul    |                     2 |
| PETG grafito |                     2 |
| PVA natural  |                     3 |

- Cada bobina tiene un lote (`lot`), con dos formatos. Las bobinas que salen del almacén: `PLA-AZU-001-01`, que es material, color, número de entrega y número de bobina. Las bobinas con las que arrancan puestas las impresoras: `PLA-AZU-0001`, que es material, color y un número.
- Cuando el operario repone una bobina, la pide al almacén. Si no hay, la tarea espera.
- Cuando de una referencia queda 1 bobina o ninguna, se compran 3 al proveedor (aviso `purchase-order`). Llegan a los 120 minutos (aviso `goods-received`).
- Las bobinas empezadas que vuelven de una impresora guardan los gramos que les quedan y son las primeras en salir.

## Datos de la telemetría de almacen-01

Telemetría del almacén almacen-01, tema factory/almacen-01/telemetry

| Dato                          | Unidad      | Qué es                                                                                                                                                                                                                                 |
|-------------------------------|-------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `x_m`                         | m           | Posición del carro a lo largo del carril. El 0 está al principio de la estantería; el muelle y la mesa de picking quedan antes, con valores negativos (el muelle, en −0,4; la mesa de picking, en −1,1), y la boca, al final (en 4,6). |
| `z_m`                         | m           | Altura de la horquilla sobre el suelo.                                                                                                                                                                                                 |
| `task`                        | -           | Tarea que hace ahora.                                                                                                                                                                                                                  |
| `target_cell`, `target_place` | -           | Celda de la cubeta y sitio al que la lleva.                                                                                                                                                                                            |
| `step`                        | -           | Paso del movimiento.                                                                                                                                                                                                                   |
| `carrying`                    | -           | Cubeta que lleva en la horquilla.                                                                                                                                                                                                      |
| `laser_cell`                  | -           | Celda que marca el láser.                                                                                                                                                                                                              |
| `queue`                       | movimientos | Movimientos que esperan.                                                                                                                                                                                                               |
| `waiting_at_infeed`           | unidades    | Unidades que esperan en la boca, al final de la cinta.                                                                                                                                                                                 |
| `offered_at_infeed`           | piezas      | Piezas que el brazo de montaje todavía tiene que coger de la cubeta.                                                                                                                                                                   |
| `safety_scanner`              | -           | Escáner de seguridad: `clear` (zona libre) o `intrusion` (hay alguien).                                                                                                                                                                |
| `misplaced_bin`               | -           | Cubeta mal colocada, si la hay.                                                                                                                                                                                                        |
| `bins_in_use`, `bins_total`   | cubetas     | Cubetas ocupadas y cubetas que hay.                                                                                                                                                                                                    |
| `cycles`                      | movimientos | Movimientos hechos desde que arrancó.                                                                                                                                                                                                  |
| `alarms`                      | lista       | Alarmas activas.                                                                                                                                                                                                                       |
| `power_w`                     | W           | Potencia eléctrica.                                                                                                                                                                                                                    |

Ejemplo real de un mensaje del tema `factory/almacen-01/telemetry`:

```json
{
  "id": "ed68fc68-58e1-4a56-9d1c-a0c35908247c",
  "type": "telemetry",
  "deviceId": "almacen-01",
  "deviceType": "warehouse",
  "timestamp": "2026-11-16T12:18:08.373+00:00",
  "payload": {
    "x_m": 4.604,
    "z_m": 0.349,
    "task": "surtir",
    "target_cell": "V4-N2",
    "target_place": "boca",
    "step": "waiting_robot",
    "carrying": "C-10",
    "laser_cell": "V4-N2",
    "queue": 1,
    "waiting_at_infeed": 0,
    "offered_at_infeed": 3,
    "safety_scanner": "clear",
    "misplaced_bin": null,
    "bins_in_use": 11,
    "bins_total": 30,
    "cycles": 19,
    "alarms": [],
    "power_w": 529.0
  }
}
```

## Qué hay en cada celda

El tema `factory/warehouse/stock` da, cada segundo, el contenido de las 30 celdas, como lo daría un programa de gestión de almacén. Lleva una lista, `cells`, con estos datos de cada celda:

Datos de cada celda del almacén (tema factory/warehouse/stock)

| Dato                   | Qué es                                                                    |
|------------------------|---------------------------------------------------------------------------|
| `cell`, `bay`, `level` | Celda, vano y nivel.                                                      |
| `bin`                  | Cubeta.                                                                   |
| `use`                  | Para qué se usa la cubeta.                                                |
| `reference`            | El pedido o la referencia de bobina.                                      |
| `units`, `contents`    | Cuántas cosas tiene y cuáles: identificadores de pieza o lotes de bobina. |
| `out`                  | La cubeta está fuera de su celda, en la horquilla.                        |
| `grams`                | En las cubetas de bobinas, los gramos de las empezadas.                   |
| `filament`             | Resumen de bobinas por referencia.                                        |

Ejemplo real de un mensaje del tema `factory/warehouse/stock`:

```json
{
  "warehouse": "almacen-01",
  "bays": 6,
  "levels": 5,
  "cells": [
    {
      "cell": "V1-N1",
      "bay": 1,
      "level": 1,
      "bin": "C-01",
      "use": "filament",
      "reference": "PLA gris",
      "units": 2,
      "contents": [
        "PLA-GRI-001-01",
        "PLA-GRI-001-02"
      ],
      "out": false
    },
    {
      "cell": "V2-N1",
      "bay": 2,
      "level": 1,
      "bin": "C-02",
      "use": "filament",
      "reference": "PLA naranja",
      "units": 2,
      "contents": [
        "PLA-NAR-001-01",
        "PLA-NAR-001-02"
      ],
      "out": false
    },
    {
      "cell": "V3-N1",
      "bay": 3,
      "level": 1,
      "bin": "C-03",
      "use": "filament",
      "reference": "PLA azul",
      "units": 2,
      "contents": [
        "PLA-AZU-001-01",
        "PLA-AZU-001-02"
      ],
      "out": false
    },
    "... (27 más)"
  ],
  "filament": {
    "PETG azul": 2,
    "PETG grafito": 2,
    "PETG gris": 2,
    "PETG naranja": 2,
    "PLA azul": 2,
    "PLA grafito": 2,
    "PLA gris": 2,
    "PLA naranja": 2,
    "PVA natural": 3
  }
}
```

Las listas largas del ejemplo están recortadas: el texto «... (N más)» no sale en el mensaje real.

[← Robots móviles y gestor de flota](/manual/robots)[Energía →](/manual/energia)
