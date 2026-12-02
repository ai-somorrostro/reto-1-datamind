---
url: "http://192.168.136.214:18080/manual/planta"
titulo: "La planta · Manual de la planta"
revision: "20dc8a5ca5"
fuente: "manual"
fecha_scrapeo: "2026-12-02T19:15:13.725875+00:00"
hash_contenido: "7b8fbb0db915e74a79bb0e48586bcf6ea6dc720e97b24adf906050ccb7ecdb33"
---

# La planta

Qué fabrica, qué máquinas tiene y cómo es su plano

## Qué es

Una nave de 26 × 12 metros que fabrica piezas de plástico por impresión 3D, las acaba, las revisa, las monta si hace falta y las guarda hasta que el pedido está completo. Trabaja sola, las 24 horas de todos los días. Nadie toca las piezas: las mueven robots móviles, brazos, una cinta y un almacén automático. Solo hay una persona, el operario, que atiende las averías y el mantenimiento.

Fabrica **20 tipos de pieza** y **6 conjuntos**, en dos materiales (PLA y PETG) y cuatro colores (gris, naranja, azul y grafito). Ver [Catálogo de productos](/manual/catalogo).

## Qué máquinas tiene

Máquinas de la planta y sus identificadores

| Máquina                        | Cuántas               | Identificadores                                                           | Qué hace                                                                                      |
|--------------------------------|-----------------------|---------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------|
| Impresora 3D (Bambu Lab H2D)   | 6                     | `bambu-01` a `bambu-06`                                                   | Imprime las piezas. Tiene dos boquillas: una para la pieza y otra para los soportes solubles. |
| Robot móvil con brazo (MiR250) | 4                     | `mir-1` a `mir-4`                                                         | Abre y cierra las puertas de las impresoras y lleva las piezas de un sitio a otro.            |
| Cambiador de herramientas      | 2                     | `changer-01`, `changer-02`                                                | Soporte donde los robots móviles dejan una herramienta y cogen otra.                          |
| Brazo de cuba (Dobot CR5A)     | 2                     | `dobot-01`, `dobot-02`                                                    | Mete las piezas en la cuba y las saca.                                                        |
| Cuba de disolución             | 2                     | `tank-01`, `tank-02`                                                      | Disuelve los soportes de las piezas que los llevan. Tres huecos cada una.                     |
| Cinta transportadora           | 1                     | `cinta-01`                                                                | Línea final, de 3 m: lleva cada pieza bajo la cámara y hasta el almacén.                      |
| Cámara de calidad              | 1                     | `vision-01`                                                               | Mide cada pieza sobre la cinta y decide si es buena (OK) o mala (KO).                         |
| Brazo de montaje (Dobot CR5A)  | 1                     | `dobot-03`                                                                | Monta los conjuntos en su mesa, junto a la cinta.                                             |
| Almacén automático             | 1                     | `almacen-01`                                                              | Guarda las unidades terminadas, las piezas que esperan montaje y las bobinas de filamento.    |
| Cargador de robots             | 2                     | `charger-01`, `charger-02`                                                | Carga la batería de los robots móviles.                                                       |
| Operario de mantenimiento      | 1 cada vez (3 turnos) | `operario-01` (día), `operario-02` (noche), `operario-03` (fin de semana) | Repone bobinas, desatasca, lubrica, rearma y cambia el material de las impresoras.            |

La parte eléctrica (analizadores, contador, fotovoltaica, climatización e iluminación) está en [Energía](/manual/energia).

## El plano

Las coordenadas están en metros: `x` de 0 a 26 (de oeste a este) e `y` de 0 a 12 (de sur a norte). Son las mismas que publican los robots móviles en su posición.

```
  y
 12      H2D1  H2D2  H2D3  H2D4  H2D5  H2D6   ESPERA4
          │     │     │     │     │     │      │
 10  E1 ─┬──▶──┴──▶──┼──▶──┴──▶──┼──▶──┴──▶───┬─ CARGA1
         │    DOBOT1  ║  DOBOT2   ║  CAMBIADOR2 │
7,5  E2 ─▲    + cuba  ║  + cuba   ║            ▼
         │ CAMBIADOR1 ║           ║            │
  5  E3 ─┴──◀──┬──◀──┼──◀────────┼──◀──┬──◀───┴─ CARGA2
               │      │           │      │
  3          CINTA ─▶ cámara ─▶ montaje ─▶ ALMACÉN ─▶ muelle     DESECHO
     x:  1   3   5    8    11    14    17    20    23   25
         ──▶ anillo de sentido único      ║ atajo de doble sentido
```

- **Norte:** las seis impresoras, en fila. Cada una tiene delante un punto donde se coloca el robot (`H2D1-VL` a `H2D6-VL`).
- **Centro:** una isla con los dos brazos de cuba y sus cubas (`DOBOT1`, `DOBOT2`) y los dos cambiadores de herramientas (`CAMBIADOR1`, `CAMBIADOR2`).
- **Sur:** la línea final. De oeste a este: la entrada de la cinta (`CINTA`), la cámara, el desviador al contenedor de desecho (`DESECHO`), el brazo de montaje y el almacén, que acaba en el muelle de expedición.
- **Paredes este y oeste:** los sitios de espera de los robots (`ESPERA1` a `ESPERA4`) y los dos cargadores (`CARGA1`, `CARGA2`).

Puntos del plano y sus coordenadas

| Punto del plano   | Qué es                      |   x (m) | y (m)   |
|-------------------|-----------------------------|---------|---------|
| `H2D1-VL`         | Punto de una impresora      |       5 | 12      |
| `H2D2-VL`         | Punto de una impresora      |       8 | 12      |
| `H2D3-VL`         | Punto de una impresora      |      11 | 12      |
| `H2D4-VL`         | Punto de una impresora      |      14 | 12      |
| `H2D5-VL`         | Punto de una impresora      |      17 | 12      |
| `H2D6-VL`         | Punto de una impresora      |      20 | 12      |
| `DOBOT1`          | Mesa de un brazo de cuba    |       8 | 8       |
| `DOBOT2`          | Mesa de un brazo de cuba    |      14 | 8       |
| `CAMBIADOR1`      | Cambiador de herramientas   |       5 | 7       |
| `CAMBIADOR2`      | Cambiador de herramientas   |      20 | 8       |
| `CINTA`           | Entrada de la cinta         |       5 | 3       |
| `DESECHO`         | Contenedor de desecho       |       7 | 3       |
| `PALETIZADO`      | Acceso al final de la línea |       9 | 3,8     |
| `MONTAJE`         | Acceso al brazo de montaje  |      11 | 3,8     |
| `CARGA1`          | Cargador                    |      25 | 10      |
| `CARGA2`          | Cargador                    |      25 | 5       |
| `ESPERA1`         | Sitio de espera de un robot |       1 | 10      |
| `ESPERA2`         | Sitio de espera de un robot |       1 | 7,5     |
| `ESPERA3`         | Sitio de espera de un robot |       1 | 5       |
| `ESPERA4`         | Sitio de espera de un robot |      23 | 12      |

## Los pasillos

- Son de un solo carril: dos robots no caben uno al lado del otro.
- Hay un **anillo de sentido único**, en el sentido de las agujas del reloj, alrededor de la isla central. Por el anillo los robots se siguen, nunca vienen de frente.
- Hay **dos atajos de doble sentido** que cruzan la isla (en x = 11 y x = 17). Ahí sí pueden encontrarse dos robots de frente.
- Nadie coordina el tráfico. Un robot que encuentra a otro en su camino se para; a los 6 segundos busca otro camino. Si lleva 180 segundos sin poder avanzar, su misión se aborta por camino bloqueado.

## El tiempo en la planta

- Las marcas de tiempo de todos los mensajes son la hora real del reloj.
- Los **tiempos de proceso están acortados 15 veces**: preparar, imprimir, calentar, enfriar, disolver y montar. Una impresión que en la realidad dura 2 horas, aquí dura 8 minutos. Así la planta da muchos datos.
- Los **movimientos no se acortan**: los robots móviles, los brazos, la cinta, el almacén y el operario tardan lo que tardarían de verdad.
- La planta puede arrancarse en un **modo rápido de pruebas**, en el que todo va varias veces más deprisa. La web lo avisa en la cabecera. Los datos de ese modo no valen para análisis.

## Pedidos: modo automático y manual

- **Automático:** un generador crea pedidos solo, más de día que de noche. No crea más cuando hay 10 pedidos sin terminar.
- **Manual:** solo entran los pedidos que alguien manda desde la web.
- En los dos modos se pueden mandar pedidos a mano y provocar incidencias desde la web.

[Máquinas y sus datos →](/manual/maquinas)
