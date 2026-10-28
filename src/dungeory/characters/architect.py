"""THE ARCHITECT — ARQUITECTURA.

Envoltorio del arte original: `sample(x, y, t)` devuelve el color de una muestra
o `None` si la celda queda vacía, que es el contrato de `_base`.

El dibujo **no** se reimplementa aquí: vive en `._art.brain` y se usa tal cual.
Si hay que cambiar el personaje, se cambia allí, no en este archivo.
"""
from __future__ import annotations

import math

from ._base import RGB
from ._art import brain as _src

NAME = "THE ARCHITECT"
PAPEL = "ARQUITECTURA"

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


_params_t = None
_params_motas: list[tuple[float, float, float]] = []
_params_chispa = 0.0


def _params(t: float):
    """Motas y chispa de la runa: se calculan una vez por cuadro, no por muestra."""
    global _params_t, _params_motas, _params_chispa
    if _params_t != t:
        _params_motas = [
            (mx + 0.03 * math.sin(t + ph),
             my - 0.04 * math.cos(t * 0.8 + ph),
             0.30 + 0.35 * max(0.0, math.sin(t * 2.5 + ph)))
            for mx, my, ph in _src._MOTES_BASE
        ]
        _params_chispa = (math.sin(t * _src.SPARK_FREQ) * 0.5 + 0.5) * _src.SEGMENTS
        _params_t = t
    return _params_motas, _params_chispa


def sample(x: float, y: float, t: float) -> RGB | None:
    motas, chispa = _params(t)
    return _caja(_src.sample(x, y, t, motas, chispa), None)


def frame(t: float, cols: int = COLS, rows: int = ROWS) -> list[str]:
    """Atajo: el cuadro completo, ya con color, por si se quiere pegar directo."""
    return _src.frame(t, cols, rows)
