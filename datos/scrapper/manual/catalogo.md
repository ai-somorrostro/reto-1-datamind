---
url: "http://192.168.136.214:18080/manual/catalogo"
titulo: "Catálogo de productos · Manual de la planta"
revision: "20dc8a5ca5"
fuente: "manual"
fecha_scrapeo: "2026-12-02T19:15:19.488283+00:00"
hash_contenido: "af16d035b722a7b9e2f81f3e376200d2db2c933112ac1592800a185e13b5e7bd"
---

# Catálogo de productos

Las piezas y los conjuntos que se pueden pedir, con su receta

## Qué se puede pedir

- Una **pieza suelta**, por su `pieceId`, o un **conjunto**, por su código.
- Las piezas marcadas «Solo en conjunto» no se pueden pedir solas: se fabrican cuando se pide su conjunto.
- Cada pedido elige **material** (PLA o PETG) y **color** (gris, naranja, azul o grafito). La receta es la misma.
- La cantidad va de 1 a 20 unidades por pedido.

## Piezas

Piezas del catálogo: cómo se fabrica cada una

| pieceId   | Pieza                  | Se pide          | Cómo sale de la impresora   | Se sumerge en la cuba   | Herramienta del robot móvil     |
|-----------|------------------------|------------------|-----------------------------|-------------------------|---------------------------------|
| `1`       | Clip de cable          | Suelta           | Empujada por la impresora   | No                      | Pinza paralela (dh_pgi_140)     |
| `2`       | Escuadra               | Suelta           | Recogida de la cama         | No                      | Pinza concéntrica (cgi_100_170) |
| `3`       | Carcasa de reductora   | Solo en conjunto | Recogida de la cama         | Sí, 120 min reales      | Pinza concéntrica (cgi_100_170) |
| `4`       | Tapa de reductora      | Solo en conjunto | Empujada por la impresora   | No                      | Pinza paralela (dh_pgi_140)     |
| `5`       | Engranaje              | Solo en conjunto | Recogida de la cama         | Sí, 60 min reales       | Pinza paralela (dh_pgi_140)     |
| `6`       | Eje                    | Solo en conjunto | Empujada por la impresora   | No                      | Pinza paralela (dh_pgi_140)     |
| `7`       | Brazo de soporte       | Solo en conjunto | Recogida de la cama         | Sí, 90 min reales       | Pinza concéntrica (cgi_100_170) |
| `8`       | Rótula                 | Solo en conjunto | Recogida de la cama         | No                      | Pinza concéntrica (cgi_100_170) |
| `9`       | Gancho de pared        | Suelta           | Empujada por la impresora   | No                      | Pinza paralela (dh_pgi_140)     |
| `10`      | Pomo                   | Suelta           | Recogida de la cama         | No                      | Pinza concéntrica (cgi_100_170) |
| `11`      | Soporte de móvil       | Suelta           | Recogida de la cama         | Sí, 60 min reales       | Pinza concéntrica (cgi_100_170) |
| `12`      | Rejilla de ventilación | Suelta           | Empujada por la impresora   | Sí, 45 min reales       | Pinza paralela (dh_pgi_140)     |
| `13`      | Cuerpo de pinza        | Solo en conjunto | Recogida de la cama         | Sí, 60 min reales       | Pinza concéntrica (cgi_100_170) |
| `14`      | Dedo de pinza          | Solo en conjunto | Empujada por la impresora   | No                      | Pinza paralela (dh_pgi_140)     |
| `15`      | Caja                   | Solo en conjunto | Recogida de la cama         | No                      | Pinza concéntrica (cgi_100_170) |
| `16`      | Tapa de caja           | Solo en conjunto | Empujada por la impresora   | No                      | Pinza paralela (dh_pgi_140)     |
| `17`      | Bisagra                | Solo en conjunto | Empujada por la impresora   | No                      | Pinza paralela (dh_pgi_140)     |
| `18`      | Soporte de motor       | Solo en conjunto | Recogida de la cama         | Sí, 60 min reales       | Pinza concéntrica (cgi_100_170) |
| `19`      | Acoplamiento           | Solo en conjunto | Recogida de la cama         | No                      | Pinza paralela (dh_pgi_140)     |
| `20`      | Base giratoria         | Solo en conjunto | Recogida de la cama         | Sí, 90 min reales       | Pinza concéntrica (cgi_100_170) |

Piezas del catálogo: tiempo de impresión, material y tamaño

| pieceId   | Pieza                  |   Impresión real (min) | Impresión en la planta (min)   |   Material (g) | Soportes de PVA (g)   |   Capas |   Altura (mm) |
|-----------|------------------------|------------------------|--------------------------------|----------------|-----------------------|---------|---------------|
| `1`       | Clip de cable          |                     60 | 4                              |             14 | -                     |      90 |            18 |
| `2`       | Escuadra               |                    120 | 8                              |             46 | -                     |     300 |            60 |
| `3`       | Carcasa de reductora   |                    300 | 20                             |            180 | 35                    |     450 |            90 |
| `4`       | Tapa de reductora      |                    120 | 8                              |             52 | -                     |      60 |            12 |
| `5`       | Engranaje              |                     90 | 6                              |             28 | 9                     |     100 |            20 |
| `6`       | Eje                    |                     60 | 4                              |             16 | -                     |      80 |            16 |
| `7`       | Brazo de soporte       |                    180 | 12                             |             95 | 22                    |     200 |            40 |
| `8`       | Rótula                 |                     90 | 6                              |             33 | -                     |     175 |            35 |
| `9`       | Gancho de pared        |                     45 | 3                              |             11 | -                     |      75 |            15 |
| `10`      | Pomo                   |                     75 | 5                              |             24 | -                     |     150 |            30 |
| `11`      | Soporte de móvil       |                    150 | 10                             |             68 | 15                    |     400 |            80 |
| `12`      | Rejilla de ventilación |                    100 | 6,7                            |             38 | 10                    |      50 |            10 |
| `13`      | Cuerpo de pinza        |                    150 | 10                             |             74 | 16                    |     225 |            45 |
| `14`      | Dedo de pinza          |                     40 | 2,7                            |              9 | -                     |      70 |            14 |
| `15`      | Caja                   |                    240 | 16                             |            150 | -                     |     350 |            70 |
| `16`      | Tapa de caja           |                     90 | 6                              |             44 | -                     |      40 |             8 |
| `17`      | Bisagra                |                     30 | 2                              |              6 | -                     |      60 |            12 |
| `18`      | Soporte de motor       |                    120 | 8                              |             58 | 14                    |     275 |            55 |
| `19`      | Acoplamiento           |                     45 | 3                              |             13 | -                     |     125 |            25 |
| `20`      | Base giratoria         |                    200 | 13,3                           |            120 | 28                    |     150 |            30 |

Los tiempos de impresión y de disolución de la receta son los reales; la planta los acorta 15 veces.

- **Cómo sale de la impresora.** «Recogida de la cama»: la cama baja del todo y el robot coge la pieza con la pinza. «Empujada»: la impresora empuja la pieza al borde y el robot la coge de ahí.
- **Se sumerge.** Las piezas con soportes de PVA pasan por una cuba, que los disuelve.
- **Herramienta del robot.** La pinza que necesita el robot móvil para coger esa pieza.
- **Capas y tiempo son independientes:** una pieza puede tener muchas capas rápidas o pocas capas lentas.

## Conjuntos

Conjuntos del catálogo

| Código   | Conjunto              |   Nivel | Qué lleva                                                                                                               |   Montaje real (min) | Montaje en la planta (min)   |
|----------|-----------------------|---------|-------------------------------------------------------------------------------------------------------------------------|----------------------|------------------------------|
| `R1`     | Reductora R1          |       1 | 1 × Carcasa de reductora (pieceId 3); 1 × Tapa de reductora (pieceId 4); 2 × Engranaje (pieceId 5); 1 × Eje (pieceId 6) |                   10 | 0,7                          |
| `S1`     | Soporte articulado S1 |       1 | 2 × Brazo de soporte (pieceId 7); 1 × Rótula (pieceId 8)                                                                |                    6 | 0,4                          |
| `G1`     | Pinza de agarre G1    |       1 | 1 × Cuerpo de pinza (pieceId 13); 2 × Dedo de pinza (pieceId 14); 1 × Engranaje (pieceId 5)                             |                    8 | 0,5                          |
| `C1`     | Caja con tapa C1      |       1 | 1 × Caja (pieceId 15); 1 × Tapa de caja (pieceId 16); 2 × Bisagra (pieceId 17)                                          |                    6 | 0,4                          |
| `M1`     | Motorreductor M1      |       2 | 1 × Soporte de motor (pieceId 18); 1 × Acoplamiento (pieceId 19); 1 × Reductora R1 (conjunto R1)                        |                    8 | 0,5                          |
| `B1`     | Brazo manipulador B1  |       2 | 1 × Base giratoria (pieceId 20); 1 × Soporte articulado S1 (conjunto S1); 1 × Pinza de agarre G1 (conjunto G1)          |                   12 | 0,8                          |

Un conjunto de nivel 2 lleva dentro otro conjunto ya montado.

Una misma pieza puede servir a varios conjuntos: el engranaje (pieceId 5) va en la Reductora R1 y en la Pinza de agarre G1.

## Los campos de una receta

La receta completa de la pieza va en el aviso `start-printing`, dentro de `receta`. Unos campos van en inglés y otros en español:

Campos de la receta de una pieza (dato receta del aviso start-printing)

| Campo                                     | Qué es                                                                                                                                                  |
|-------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------|
| `pieceId`                                 | Número del tipo de pieza.                                                                                                                               |
| `printMinutes`                            | Minutos reales de impresión.                                                                                                                            |
| `requiresBedLowering`                     | La cama tiene que bajar antes de recoger la pieza.                                                                                                      |
| `requiresPushing`                         | La impresora empuja la pieza al borde.                                                                                                                  |
| `requiresSubmersion`, `submersionMinutes` | La pieza se sumerge, y cuántos minutos reales.                                                                                                          |
| `requiresAssembly`                        | La pieza va a un conjunto.                                                                                                                              |
| `requiredTool`                            | Herramienta del robot móvil para cogerla.                                                                                                               |
| `nombre`, `archivo`                       | Nombre de la pieza y fichero de impresión.                                                                                                              |
| `filamentos`                              | Lista de filamentos que gasta: de cada uno, `tipo` (material) y `gramos` (g). El primero es el de la pieza; el segundo, si lo hay, los soportes de PVA. |
| `capas`                                   | Número de capas.                                                                                                                                        |
| `altura_mm`                               | Altura de la pieza, en mm.                                                                                                                              |

[← El proceso](/manual/proceso)[Incidencias y mantenimiento →](/manual/incidencias)
