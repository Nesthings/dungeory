"""Brain — The Architect. Cerebro verde en corona de piedra con runa naranja.

Módulo de personaje según el contrato del programa: expone `sample()` y `frame()`
y no guarda estado — el mismo `t` produce el mismo cuadro.

    from .brain import frame, COLS, ROWS, FPS
    for linea in frame(t):
        salida.write(linea + "\n")

Rejilla nativa 52 x 24 celdas; con medio bloque son 52 x 48 píxeles.

Claves del dibujo, en orden de capas:

1. **Corona de piedra** con 7 puntas, 18 dovelas con junta y abertura inferior:
   es el marco y la masa oscura.
2. **Cerebro** de dos hemisferios con cisura, surcos oscuros sobre masa clara:
   a esta resolución la circunvolución sólo se lee si el surco es negro.
3. **Tronco encefálico** bajo la cisura.
4. **Seis hilos** que unen cerebro y corona, con parpadeo.
5. **Runa naranja** que recorre las dovelas, y 34 motas que flotan.
6. **Lámpara** con parpadeo de dos frecuencias y un apagón breve cada ciclo.
"""
from __future__ import annotations

import math
import random

from ._base import COLS, FPS, GREEN, ORANGE, PERIOD, RGB, ROWS, STONE, ramp
from ._base import frame as _render_frame

NAME = "THE ARCHITECT"

__all__ = ["COLS", "FPS", "PERIOD", "ROWS", "frame"]

# ── cerebro ──────────────────────────────────────────────────────
BRAIN_R = 0.615
CENTERS = (-0.285, 0.285)

# ── corona de piedra ─────────────────────────────────────────────
SEGMENTS = 18
SPARK_FREQ = 1.5
SPARK_WIDTH = 0.85
SPIKES = 7
SPIKE_START = -2.75
SPIKE_STEP = 0.86
JOINT_WIDTH = 0.085

# ── hilos ────────────────────────────────────────────────────────
FILAMENTS = 6
FIL_START = -2.6
FIL_STEP = 1.05
FIL_WIDTH = 0.045

# ── motas ────────────────────────────────────────────────────────
_RNG = random.Random(11)
_MOTES_BASE = [(_RNG.uniform(-0.95, 0.95), _RNG.uniform(-0.95, 0.95),
                _RNG.uniform(0.0, 6.28)) for _ in range(34)]
_MOTE_R2 = 0.011 * 0.011

# caché por cuadro: las motas y la chispa se calculan una vez por `t`
_cache_t = None
_cache_motes: list[tuple[float, float, float]] = []
_cache_spark = 0.0


def _frame_params(t: float) -> tuple[list[tuple[float, float, float]], float]:
    global _cache_t, _cache_motes, _cache_spark
    if _cache_t != t:
        _cache_motes = [
            (mx + 0.03 * math.sin(t + ph),
             my - 0.04 * math.cos(t * 0.8 + ph),
             0.30 + 0.35 * max(0.0, math.sin(t * 2.5 + ph)))
            for mx, my, ph in _MOTES_BASE
        ]
        _cache_spark = (math.sin(t * SPARK_FREQ) * 0.5 + 0.5) * SEGMENTS
        _cache_t = t
    return _cache_motes, _cache_spark


_cache_lamp_t = None
_cache_lamp = 1.0


def _lamp(t: float) -> float:
    """Parpadeo de lámpara: dos frecuencias y un apagón breve cada ciclo."""
    global _cache_lamp_t, _cache_lamp
    if _cache_lamp_t != t:
        flick = 0.93 + 0.07 * math.sin(t * 16.7) + 0.03 * math.sin(t * 41.0)
        if 5.55 < (t % 6.283) < 5.95:
            flick *= 0.55
        _cache_lamp, _cache_lamp_t = flick, t
    return _cache_lamp


def _crown(x: float, y: float, spark: float) -> tuple[str, float, float] | None:
    """None | ('void', 0, 0) | ('stone', valor, runa)."""
    yy = y / 0.97
    r2 = x * x + yy * yy
    if r2 > 1.14 * 1.14 or r2 < 0.80 * 0.80:
        return None
    r = math.sqrt(r2)
    ang = math.atan2(y, x)

    # puntas: la corona no es un aro liso
    if r > 0.99:
        for k in range(SPIKES):
            if abs(ang - (SPIKE_START + k * SPIKE_STEP)) < 0.055:
                return ("stone", 0.55 + 0.20 * math.cos(ang * 3.0), 0.0)
        return None

    if 0.62 < ang < 2.52:                     # abertura inferior
        return None

    seg = (ang + math.pi) / (2.0 * math.pi) * SEGMENTS
    if abs(seg - round(seg)) < JOINT_WIDTH:   # junta entre dovelas
        return ("void", 0.0, 0.0)

    base = 0.52 + 0.12 * math.cos(ang * 2.0)
    if r > 0.955:
        base += 0.22                          # canto exterior iluminado
    if r < 0.845:
        base -= 0.14                          # sombra interior
    lit = 1.0 - abs(seg - spark) / SPARK_WIDTH
    return ("stone", max(0.0, min(1.0, base)), max(0.0, lit))


def _brain(x: float, y: float, t: float) -> float | None:
    """Dos hemisferios: devuelve el valor del verde más claro, o None."""
    if abs(x) < 0.026 and y > -0.55:          # cisura interhemisférica
        return None
    best = None
    for cx in CENTERS:
        dx = (x - cx) / BRAIN_R
        dy = y / BRAIN_R
        r2 = dx * dx + dy * dy
        if r2 >= 1.0:
            continue
        r = math.sqrt(r2)
        theta = math.atan2(dy, dx)
        # surcos: anillos deformados, oscuros sobre masa clara
        groove = math.sin(r * 17.0 + 1.6 * math.sin(3.0 * theta + 0.6)) * \
            math.sin(r * 5.5 + 2.2 * theta)
        pulse = 0.5 + 0.5 * math.sin(t * 1.7 - 2.4 * x)
        edge = 1.0 - r
        base = 0.46 + 0.40 * edge + 0.10 * math.sin(theta * 2.0)
        v = base * (0.88 + 0.16 * pulse)
        if groove < -0.30:                    # surco
            v *= 0.34
        elif groove > 0.55:                   # cresta iluminada
            v = min(1.0, v * 1.25)
        if r > 0.93:
            v *= 0.35                         # borde: da volumen
        if best is None or v > best:
            best = v
    return best


def _stem(x: float, y: float) -> bool:
    """Tronco encefálico bajo la cisura."""
    if not (-0.92 < y < -0.60):
        return False
    prog = (-0.60 - y) / 0.32
    return abs(x) < 0.085 - 0.030 * prog


def _filament(x: float, y: float, t: float) -> float:
    """Hilos entre cerebro y corona; devuelve 0 si no toca."""
    r2 = x * x + y * y
    if not (0.567 ** 2 < r2 < 0.86 ** 2):
        return 0.0
    ang = math.atan2(y, x)
    for k in range(FILAMENTS):
        if abs(ang - (FIL_START + k * FIL_STEP)) < FIL_WIDTH:
            blink = math.sin(t * 5.0 + k * 1.7)
            if blink > -0.2:
                return 0.35 + 0.45 * (blink * 0.5 + 0.5)
    return 0.0


def sample(x: float, y: float, t: float) -> RGB | None:
    """Color de una muestra, o None si no hay nada (la celda queda vacía)."""
    motes, spark = _frame_params(t)

    c = _crown(x, y, spark)
    if c:
        kind, stone_v, lit = c
        if kind == "void":
            return None          # junta: celda vacía, como en el original
        if lit > 0.35:
            return ramp(ORANGE, (0.55 + 0.45 * lit) * _lamp(t))
        return ramp(STONE, 0.34 + 0.52 * stone_v)

    b = _brain(x, y, t)
    if b is not None:
        return ramp(GREEN, min(1.0, b * _lamp(t)))

    if _stem(x, y):
        return ramp(GREEN, 0.30 * _lamp(t))

    f = _filament(x, y, t)
    if f > 0.0:
        return ramp(ORANGE, f * _lamp(t))

    for px, py, bri in motes:
        dx = x - px
        if dx > 0.011 or dx < -0.011:
            continue
        dy = y - py
        if dx * dx + dy * dy < _MOTE_R2:
            return ramp(ORANGE, bri * _lamp(t))

    return None


def frame(t: float, cols: int = COLS, rows: int = ROWS) -> list[str]:
    """Cuadro en el instante `t` (radianes). Sin estado: mismo t, mismo cuadro."""
    return _render_frame(sample, t, cols, rows)
