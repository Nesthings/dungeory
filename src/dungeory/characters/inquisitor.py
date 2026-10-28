"""THE INQUISITOR — SEGURIDAD.

Envoltorio del arte original: `sample(x, y, t)` devuelve el color de una muestra
o `None` si la celda queda vacía, que es el contrato de `_base`.

El dibujo **no** se reimplementa aquí: vive en `._art.inquisitor` y se usa tal cual.
Si hay que cambiar el personaje, se cambia allí, no en este archivo.
"""
from __future__ import annotations

from ._base import PERIOD, RGB
from ._art import inquisitor as _src

NAME = "THE INQUISITOR"
PAPEL = "SEGURIDAD"

COLS = _src.COLS
ROWS = _src.ROWS
FPS = _src.FPS
PERIOD = _src.PERIOD

__all__ = ["COLS", "FPS", "PERIOD", "ROWS", "frame", "sample"]


def _caja(valor, rampa):
    """(valor, rampa) del arte -> RGB, o None si no hay nada que pintar."""
    if valor is None:
        return None
    if isinstance(valor, tuple):
        if len(valor) == 3:               # brain devuelve (v, naranja, rampa)
            valor, _, rampa = valor
        else:                             # el resto, (v, rampa)
            valor, rampa = valor
    if valor <= 0.01:
        return None
    return _src.ramp(rampa, valor)


def sample(x: float, y: float, t: float) -> RGB | None:
    return _caja(_src.sample(x, y, t), None)


def frame(t: float, cols: int = COLS, rows: int = ROWS) -> list[str]:
    """Atajo: el cuadro completo, ya con color, por si se quiere pegar directo."""
    return _src.frame(t, cols, rows)
