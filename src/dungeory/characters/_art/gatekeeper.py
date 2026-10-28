"""Entrada — The Gatekeeper. Personaje animado para TUI.

Una puerta de piedra con un ojo cerrado. El centinela escucha lo que llega, lo
registra y lo introduce en el dungeon; no resuelve nada.

Lo que se ve: marco de piedra claro, hueco casi negro, el ojo ámbar, la luz fría
del umbral y las voces que entran desde fuera y estallan en su color.

Sólo biblioteca estándar. Interfaz pública: `frame(t, cols, rows)`.
"""
from __future__ import annotations

import argparse
import math
import pathlib
import random

COLS = 54
ROWS = 26
FPS = 12
PERIOD = 6.283185

STONE_D = (30, 34, 40)
STONE = (86, 94, 104)
STONE_L = (150, 160, 170)
STONE_HI = (196, 204, 210)

VOID = (6, 7, 9)
VOID_EDGE = (18, 20, 24)

COLD_D = (26, 44, 50)
COLD = (92, 140, 146)
COLD_L = (176, 222, 224)
COLD_HI = (236, 250, 248)

AMBER_D = (86, 44, 6)
AMBER = (184, 104, 20)
AMBER_L = (238, 162, 44)
AMBER_HI = (255, 222, 150)

STONE_RAMP = (STONE_D, STONE, STONE_L, STONE_HI)
DARK_RAMP = (VOID, VOID_EDGE, STONE_D)
COLD_RAMP = (COLD_D, COLD, COLD_L, COLD_HI)
AMBER_RAMP = (AMBER_D, AMBER, AMBER_L, AMBER_HI)

FLASH = (
    (70, 10, 8), (228, 62, 44), (255, 150, 120),      # rojo
    (70, 44, 6), (240, 186, 40), (255, 232, 150),     # amarillo
    (10, 56, 22), (72, 216, 110), (186, 255, 190),    # verde
    (8, 50, 62), (64, 208, 232), (196, 248, 255),     # cian
    (36, 12, 62), (168, 108, 244), (226, 200, 255),   # violeta
    (60, 56, 40), (232, 226, 196), (255, 255, 240),   # hueso
)
FLASH_RAMPS = tuple(FLASH[i:i + 3] for i in range(0, len(FLASH), 3))

_CACHE: dict = {}


def lerp(a, b, k):
    return tuple(int(p + (q - p) * k) for p, q in zip(a, b))


def ramp(colors, v):
    q = int(max(0.0, min(1.0, v)) * 63)
    key = (colors, q)
    hit = _CACHE.get(key)
    if hit is not None:
        return hit
    f = q / 63 * (len(colors) - 1)
    i = int(f)
    out = colors[-1] if i >= len(colors) - 1 else lerp(colors[i], colors[i + 1], f - i)
    _CACHE[key] = out
    return out


def seg2(px, py, ax, ay, bx, by):
    vx, vy = bx - ax, by - ay
    t = ((px - ax) * vx + (py - ay) * vy) / (vx * vx + vy * vy + 1e-9)
    t = 0.0 if t < 0 else (1.0 if t > 1 else t)
    dx = px - (ax + vx * t)
    dy = py - (ay + vy * t)
    return dx * dx + dy * dy


def poly(x, y, pts):
    inside = False
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        if (y1 > y) != (y2 > y):
            if x < (x2 - x1) * (y - y1) / (y2 - y1 + 1e-9) + x1:
                inside = not inside
    return inside


# ── puerta: hueco con arco y marco grueso ────────────────────────
SPRING_Y, BOT_Y = -0.50, 0.74
HALF_W, ARCH_RY = 0.33, 0.30


def opening(x, y, pad=0.0):
    if y > BOT_Y + pad:
        return False
    if abs(x) > HALF_W + pad:
        return False
    if y < SPRING_Y - pad:
        r = math.sqrt((x / (HALF_W + pad)) ** 2 +
                      ((y - SPRING_Y) / (ARCH_RY + pad)) ** 2)
        return r <= 1.0
    return True


def door(x, y, t):
    """Marco claro, hueco oscuro. El contraste es lo que lo hace legible."""
    if opening(x, y):
        # el ojo y el umbral se pintan antes; aquí sólo el fondo del hueco
        depth = (y - SPRING_Y) / (BOT_Y - SPRING_Y)
        return (0.04 + 0.10 * max(0.0, depth) + 0.03 * (0.5 + 0.5 * math.sin(t * 1.2)),
                DARK_RAMP)

    if opening(x, y, 0.115):
        # marco: dovelas con junta, y el canto interior en sombra
        if opening(x, y, 0.085):
            return (0.10, DARK_RAMP)
        ang = math.atan2(y - SPRING_Y, x)
        seg = (ang + math.pi) / (2 * math.pi) * 16.0
        v = 0.76 + 0.14 * math.cos(ang * 3.0)
        if abs(seg - round(seg)) < 0.11:
            v = 0.34
        if y > SPRING_Y:                        # jambas: vetas horizontales
            if abs((y * 9.0) % 1.0) < 0.18:
                v -= 0.14
        return (max(0.0, min(1.0, v)), STONE_RAMP)

    # clave del arco
    if -1.00 < y < -0.84 and abs(x) < 0.075:
        return (0.92, STONE_RAMP)

    # escalón
    if BOT_Y < y < BOT_Y + 0.14 and abs(x) < 0.50:
        return (0.62 - 0.30 * (y - BOT_Y) / 0.14, STONE_RAMP)
    return None


def threshold(x, y, t):
    """Luz fría que se cuela por debajo de la puerta."""
    if not opening(x, y):
        return None
    d = (y - (BOT_Y - 0.16)) / 0.16
    if d < 0:
        return None
    pulse = 0.55 + 0.25 * math.sin(t * 1.6 - 0.8)
    v = (1.0 - d) * (1.0 - (abs(x) / HALF_W) ** 2) * pulse * 2.2
    return max(0.0, min(1.0, v))


# ── el ojo ───────────────────────────────────────────────────────
EYE = (0.0, -0.20)
EYE_W, EYE_H = 0.240, 0.150


def openness(p):
    if 0.26 < p < 0.33:
        return (p - 0.26) / 0.07
    if 0.33 <= p < 0.62:
        return 1.0
    if 0.62 <= p < 0.70:
        return 1.0 - (p - 0.62) / 0.08
    if 0.84 < p < 0.872:
        return (p - 0.84) / 0.032 * 0.8
    if 0.872 <= p < 0.905:
        return 0.8 * (1.0 - (p - 0.872) / 0.033)
    return 0.0


def eye(x, y, op, t):
    dx = (x - EYE[0]) / EYE_W
    if abs(dx) > 1.0:
        return None
    dy = (y - EYE[1]) / EYE_H
    lid = (1.0 - dx * dx) ** 0.6
    inner = lid * (0.10 + 0.90 * op)      # apertura real del ojo
    a = abs(dy)

    # línea del párpado: el borde mismo de la abertura, fino
    if inner - 0.035 < a < inner + 0.045:
        return (0.74 * (1.0 - abs(dx) * 0.5), STONE_RAMP)

    # pliegue por encima: da cuenca, evita que el ojo flote
    if lid + 0.10 < a < lid + 0.26 and abs(dx) < 0.90:
        return (0.34, STONE_RAMP)

    if a < inner:
        if op < 0.15:
            return (0.02, DARK_RAMP)      # cerrado: rendija negra
        scan = 0.06 * math.sin(t * 2.2)
        d2 = ((x - EYE[0] - scan) / 0.060) ** 2 + ((y - EYE[1]) / 0.060) ** 2
        if d2 < 1.0:
            return (1.0 - 0.35 * d2, AMBER_RAMP)
        return (0.26 * (1.0 - abs(dx)), DARK_RAMP)
    return None


# ── el centinela, pegado a la jamba izquierda ───────────────────
HOOD = (-0.80, -0.30)
CLOAK = [(-0.93, -0.08), (-0.68, -0.10), (-0.64, 0.74), (-0.97, 0.74)]


def _sentinel_mask(x, y):
    if ((x - HOOD[0]) / 0.115) ** 2 + ((y - HOOD[1]) / 0.135) ** 2 < 1.0:
        return "hood"
    if poly(x, y, CLOAK):
        return "cloak"
    return None


def sentinel(x, y):
    """Centinela pegado a la jamba: masa oscura con filo, como los demás."""
    if seg2(x, y, -0.985, 0.72, -0.960, -0.24) < 0.0006:
        return (0.52, STONE_RAMP)              # bastón
    kind = _sentinel_mask(x, y)
    if kind is None:
        return None
    # filo iluminado del lado que mira a la puerta
    for ox, oy in ((0.035, 0.0), (0.0, -0.035), (0.0, 0.035)):
        if _sentinel_mask(x + ox, y + oy) is None:
            return (0.70, STONE_RAMP)
    if kind == "hood":
        if ((x - HOOD[0]) / 0.070) ** 2 + ((y - HOOD[1] + 0.02) / 0.085) ** 2 < 1.0:
            return (0.0, DARK_RAMP)            # hueco
        return (0.22, STONE_RAMP)
    return (0.12, STONE_RAMP)


# ── voces ────────────────────────────────────────────────────────
_RNG = random.Random(17)
_VOICES = [(_RNG.uniform(0, 1), _RNG.choice((-1, 1)), _RNG.uniform(-0.62, 0.52),
            _RNG.uniform(0.28, 0.46), _RNG.randrange(len(FLASH_RAMPS)))
           for _ in range(11)]
_ARRIVE = 0.58


def voices(x, y, t, p):
    for phase, side, vy, speed, ci in _VOICES:
        age = (p - phase) % 1.0
        if age > 0.80:
            continue
        travel = age / _ARRIVE if age < _ARRIVE else 1.0
        vx = side * (1.10 - 1.58 * travel) + 0.02 * math.sin(t * 3.0 + phase)
        yy = vy + 0.06 * math.sin(t * 1.7 + phase)

        if age <= _ARRIVE:
            continue        # sin motas viajando: ensuciaban el hueco

        burst = (age - _ARRIVE) / (0.80 - _ARRIVE)
        rad = 0.03 + 0.12 * burst
        d = math.sqrt((x - side * 0.42) ** 2 + (y - yy) ** 2)
        if abs(d - rad) < 0.018 and burst < 0.80:
            return (max(0.0, 0.9 * (1.0 - burst) ** 1.5), FLASH_RAMPS[ci])
    return None


def tally(x, y, p):
    """Muescas en la jamba: una se enciende por cada voz registrada."""
    if not (0.545 < abs(x) < 0.60 and -0.60 < y < 0.70):
        return None
    for k in range(7):
        yy = -0.55 + k * 0.16
        if abs(y - yy) < 0.018:
            age = (p - (0.62 + 0.045 * k)) % 1.0
            if age < 0.26:
                return 0.40 + 0.60 * (1.0 - age / 0.26)
    return None


def sample(x, y, t, p):
    e = eye(x, y, openness(p), t)
    if e:
        return e

    v = voices(x, y, t, p)
    if v is not None:
        return v

    tl = tally(x, y, p)
    if tl is not None:
        return (tl, COLD_RAMP)

    d = door(x, y, t)
    if d:
        return d

    th = threshold(x, y, t)
    if th is not None:
        return (th, COLD_RAMP)

    return None


def _frame(t, cols, rows):
    p = (t / PERIOD) % 1.0
    flick = 0.97 + 0.03 * math.sin(t * 9.0)
    h2 = rows * 2
    lines = []
    for cy in range(rows):
        row = []
        vtop = (cy * 2 + 0.5) / h2 * 2.0 - 1.0
        vbot = (cy * 2 + 1.5) / h2 * 2.0 - 1.0
        for cx in range(cols):
            x = (cx + 0.5) / cols * 2.0 - 1.0
            st = sample(x, vtop, t, p)
            sb = sample(x, vbot, t, p)
            if st is None and sb is None:
                row.append("\x1b[0m ")
                continue
            vt, rt = st if st else (0.0, DARK_RAMP)
            vb, rb = sb if sb else (0.0, DARK_RAMP)
            vt = min(1.0, vt * flick) if vt > 0.01 else 0.0
            vb = min(1.0, vb * flick) if vb > 0.01 else 0.0
            if vt <= 0.01 and vb <= 0.01:
                row.append("\x1b[0m ")
                continue
            fg = ramp(rt, vt)
            bg = ramp(rb, vb)
            row.append(f"\x1b[38;2;{fg[0]};{fg[1]};{fg[2]}m"
                       f"\x1b[48;2;{bg[0]};{bg[1]};{bg[2]}m▀")
        lines.append("".join(row) + "\x1b[0m")
    return lines


def frame(t: float, cols: int = COLS, rows: int = ROWS) -> list[str]:
    return _frame(t, cols, rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cols", type=int, default=COLS)
    ap.add_argument("--rows", type=int, default=ROWS)
    ap.add_argument("--still", type=float, default=None)
    ap.add_argument("--frames", type=int, default=0)
    ap.add_argument("--out", default="frames")
    a = ap.parse_args()
    if a.frames:
        pathlib.Path(a.out).mkdir(exist_ok=True)
        for i in range(a.frames):
            t = i / a.frames * PERIOD
            (pathlib.Path(a.out) / f"f{i:03d}.txt").write_text(
                "\n".join(_frame(t, a.cols, a.rows)) + "\n")
        print(f"  {a.frames} cuadros -> {a.out}/")
    else:
        print("\n".join(_frame(a.still or 0.0, a.cols, a.rows)))


if __name__ == "__main__":
    main()
