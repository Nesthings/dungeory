# characters/ — arte original con el contrato de la TUI

Los nueve personajes, con el dibujo aprobado, expuestos como `sample(x, y, t)`.

## Estructura

```
characters/
├── _base.py            # el del programa, sin tocar
├── architect.py        # envoltorio  ->  _art/brain.py
├── gatekeeper.py       # envoltorio  ->  _art/gatekeeper.py
├── scribe.py           # envoltorio  ->  _art/scribe.py
├── forgekeeper.py      # envoltorio  ->  _art/forgekeeper.py
├── inquisitor.py       # envoltorio  ->  _art/inquisitor.py
├── oracle.py           # envoltorio  ->  _art/oracle.py
├── artificer.py        # envoltorio  ->  _art/artificer.py
├── examiner.py         # envoltorio  ->  _art/examiner.py
├── arbiter.py          # envoltorio  ->  _art/arbiter.py
└── _art/               # el arte, tal cual se aprobó. NO EDITAR AQUÍ.
```

El arte vive **sólo** en `_art/`. Los módulos de la raíz no dibujan: calculan los
parámetros del cuadro (fase, apertura del ojo, avance de la escritura, ángulo del
martillo, motas) y convierten `(valor, rampa)` a `RGB`. Si hay que cambiar un
personaje, se cambia en `_art/` y el envoltorio lo hereda.

## Contrato

```python
from characters import gatekeeper

gatekeeper.NAME      # "THE GATEKEEPER"
gatekeeper.PAPEL     # "UMBRAL"
gatekeeper.COLS      # 54   ancho natural en celdas
gatekeeper.ROWS      # 26   alto natural en celdas
gatekeeper.FPS       # 12
gatekeeper.PERIOD    # 2π
gatekeeper.sample(x, y, t)          # -> (r, g, b) o None
gatekeeper.frame(t, cols, rows)     # -> list[str] ya con ANSI, atajo opcional
```

`x` e `y` van en `[-1, 1]`; `t` en segundos. Sin estado: el mismo `t` da el mismo
cuadro.

## Colocación en el panel (lo que falla ahora)

El personaje se está dibujando a un tamaño fijo pequeño y pegándose en la esquina
superior izquierda del área. Hay que ajustarlo al hueco y centrarlo. `panel.py`
hace las dos cosas:

```python
from characters import panel, gatekeeper

# área del personaje = panel menos marco y menos las líneas de texto
x, y, w, h = panel.area_texto(panel_w, panel_h, lineas_texto=3, marco=2)

# y al pintar:
for dy, dx, linea in panel.colocar(gatekeeper, t, w, h):
    escribir(y + dy, x + dx, linea)
```

`colocar()` devuelve `[(dy, dx, linea), ...]` con el tamaño ya ajustado a la
proporción y el bloque centrado en el hueco. Nunca estira y nunca deja el
personaje pegado a una esquina.

Con los paneles de la captura —unos 28 × 22 celdas de área— el gatekeeper pasa
de 20 × 10 a **26 × 13**, que es el máximo que cabe sin deformarlo.

## Los cuatro paneles que salen vacíos

Inquisitor, Oracle, Artificer y Examiner aparecen sin dibujo mientras los otros
sí lo tienen. No es el arte: es la condición del panel. Esos cuatro están
marcados `PENDIENTE` y el renderizador **no dibuja el personaje cuando el módulo
no está conectado**; pinta el texto de estado y deja el área vacía.

El personaje no depende del estado. Hay que dibujarlo siempre, y que el estado
cambie sólo el color del texto:

```python
# bien: el personaje se dibuja con cualquier estado
for dy, dx, linea in panel.colocar(mod, t, w, h):
    escribir(y + dy, x + dx, linea)

# el estado es texto, no un interruptor del dibujo
color = VERDE if estado == "OK" else AMBAR if estado == "PENDIENTE" else GRIS
escribir(y_titulo + 1, x, f"{estado} · {mod.PAPEL}", color)
```

Si de verdad se quiere un panel sin personaje, que sea una decisión de diseño
explícita y no el efecto secundario de un estado.

Y si el área útil baja de **9 filas**, `colocar()` no devuelve líneas: es el
único caso en que un panel debe quedarse sin dibujo.

## Dos formas de usarlo

**A. Con el `_base` actual** (no hay que cambiar nada más):

```python
from characters import _base, gatekeeper
lineas = _base.frame(gatekeeper.sample, t, cols, rows)
```

**B. Pegando el cuadro ya renderizado** (recomendado si el panel tiene título y
texto encima, porque permite limpiar el área y centrar):

```python
cols, rows = caja_ajustada(area_w, area_h, gatekeeper.COLS, gatekeeper.ROWS)
for i, linea in enumerate(gatekeeper.frame(t, cols, rows)):
    mover_cursor(y_area + (area_h - rows) // 2 + i,
                 x_area + (area_w - cols) // 2)
    escribir(linea)
```

## Reglas

1. **No editar `_art/`.** Es el dibujo aprobado; cualquier cambio ahí rompe la
   fidelidad con el documento.
2. **No reescalar la salida ANSI.** El tamaño se pide con `frame(t, cols, rows)`.
   Recortar o recomponer secuencias rompe colores y medio bloque.
3. **Centrar con la proporción del personaje**, nunca rellenando los dos ejes.
   La proporción se compara en celdas: `COLS / ROWS`.

## Tamaños naturales

| módulo | celdas | mínimo legible |
|---|---|---|
| architect (brain) | 52 × 24 | 34 × 16 |
| gatekeeper | 54 × 26 | 34 × 16 |
| scribe | 54 × 26 | 40 × 20 |
| forgekeeper | 54 × 26 | 34 × 16 |
| inquisitor | 54 × 26 | 34 × 16 |
| oracle | 54 × 26 | 34 × 16 |
| artificer | 54 × 26 | 34 × 16 |
| examiner | 54 × 26 | 34 × 16 |
| arbiter | 54 × 26 | 34 × 16 |
