"""The Oracle — UX. Guardián de la revisión.

Ficha: figura encapuchada ante un arco circular blanco, con balanzas. Símbolo:
un ojo dentro de un laberinto. Paleta: negro, gris, hueso, plata.

Decisiones de composición (a 54 columnas todo depende de esto):

1. **Un solo ojo en la cara.** El símbolo no se repite en el pecho: la cara ES
   el ojo dentro del laberinto, y el anillo roto que lo rodea es el laberinto.
   Así no hay dos emblemas compitiendo en el mismo tercio.
2. **Aro alrededor de la cabeza**, no de todo el cuerpo: deja el pecho libre.
3. **Balanza en las manos, abierta.** Las manos de hueso van a los extremos del
   travesaño, por fuera del manto, así que los platos caen contra el negro y se
   leen por contraste.
4. **Cuerpo estrecho**: menos masa, más aire alrededor de los objetos.

Movimiento: las balanzas alternan el fiel, el ojo parpadea, el aro respira y
suben motas de polvo.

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

INK_D = (6, 6, 8)
INK = (15, 15, 18)
INK_L = (30, 30, 35)

GRAY_D = (40, 41, 46)
GRAY = (88, 90, 96)
GRAY_L = (134, 137, 144)
GRAY_HI = (178, 182, 188)

BONE_D = (94, 92, 82)
BONE = (158, 155, 144)
BONE_L = (206, 203, 190)
BONE_HI = (240, 238, 226)

PLATA_D = (76, 80, 88)
PLATA = (130, 136, 146)
PLATA_L = (182, 188, 198)

INK_RAMP = (INK_D, INK, INK_L)
GRAY_RAMP = (GRAY_D, GRAY, GRAY_L, GRAY_HI)
BONE_RAMP = (BONE_D, BONE, BONE_L, BONE_HI)
PLATA_RAMP = (PLATA_D, PLATA, PLATA_L, BONE_HI)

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


def ell(x, y, cx, cy, rx, ry):
    return ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2


HOOD = (0.0, -0.56)
HALO_R = 0.345
BEAM_Y = 0.08


def tilt(t):
    return 0.15 * math.sin(t * 0.85)


# ── aro alrededor de la cabeza ────────────────────────────────
def halo(x, y, t):
    d = math.hypot(x - HOOD[0], y - HOOD[1])
    if abs(d - HALO_R) > 0.042:
        return None
    ang = math.atan2(y - HOOD[1], x - HOOD[0])
    # roto en dos: el laberinto tiene entradas
    for g in (1.05, 3.95):
        if abs(((ang - g + math.pi) % 6.283185) - math.pi) < 0.20:
            return None
    glow = 0.78 + 0.10 * math.sin(t * 1.3)
    return (glow + (0.16 if d > HALO_R else 0.0), BONE_RAMP)


# ── la figura ─────────────────────────────────────────────────
def robe(x, y, t):
    sw = 0.010 * math.sin(t * 0.7)
    if not (-0.30 < y < 1.02):
        return None
    prog = (y + 0.30) / 1.32
    half = 0.24 + 0.20 * prog
    u = x - sw * prog
    if abs(u) > half:
        return None
    for fx in (-0.12, 0.04, 0.17):
        if abs(u - fx * (0.55 + prog * 0.7)) < 0.014:
            return (0.16, INK_RAMP)
    if abs(u) > half - 0.026:
        return (0.60, GRAY_RAMP)
    return (0.30, GRAY_RAMP)


def mantle(x, y, t):
    if -0.36 < y < -0.04:
        w = 0.34 - abs(y + 0.20) * 0.42
        if abs(x) < w:
            if abs(x) > w - 0.040:
                return (0.66, GRAY_RAMP)
            return (0.36, GRAY_RAMP)
    return None


def hood(x, y, t):
    cx, cy = HOOD
    if ell(x, y, cx, cy, 0.205, 0.245) < 1.0:
        inner = ell(x, y, cx, cy + 0.030, 0.136, 0.160)
        if inner < 1.0:
            return (0.0, INK_RAMP)
        if inner < 1.40:
            return (0.22, GRAY_RAMP)
        return (0.62 if x > 0.03 else 0.32, GRAY_RAMP)
    return None


def eye(x, y, t):
    """El ojo dentro del laberinto: almendra con pupila y parpadeo."""
    p = (t * 0.5) % 6.283185
    opening = 1.0 if p < 4.6 else max(0.08, 1.0 - (p - 4.6) / 1.7)
    cx, cy = HOOD[0], HOOD[1] + 0.01
    ex = (x - cx) / 0.110
    ey = (y - cy) / (0.078 * opening)
    if ex * ex + ey * ey < 1.0:
        flick = 0.86 + 0.14 * math.sin(t * 2.1)
        if ell(x, y, cx, cy, 0.034, 0.038) < 1.0:
            return (0.08, INK_RAMP)            # pupila
        return (flick, BONE_RAMP)              # esclerótica
    return None


# ── balanza ───────────────────────────────────────────────────
def scales(x, y, t):
    th = tilt(t)
    cx, cy = 0.0, BEAM_Y
    dx, dy = math.cos(th), math.sin(th)

    # manos de hueso en los extremos
    for sgn in (-1, 1):
        if ell(x, y, cx + sgn * 0.52, cy + 0.01, 0.064, 0.052) < 1.0:
            return (0.94, BONE_RAMP)

    # travesaño
    px, py = x - cx, y - cy
    u = px * dx + py * dy
    v = -px * dy + py * dx
    if abs(u) < 0.53 and abs(v) < 0.026:
        return (0.90, BONE_RAMP)

    # cuerdas y platos, colgando rectos de cada extremo
    for sgn in (-1, 1):
        ax = cx + sgn * 0.52
        ay = cy + sgn * 0.52 * dy
        if seg2(x, y, ax, ay + 0.04, ax, ay + 0.17) < 0.00038:
            return (0.58, PLATA_RAMP)
        pl = ell(x, y, ax, ay + 0.225, 0.100, 0.072)
        if pl < 1.0:
            if pl > 0.58:
                return (0.98, PLATA_RAMP)      # borde del plato
            if y < ay + 0.210:
                return (0.20, INK_RAMP)        # hueco
            return (0.76, PLATA_RAMP)
    return None


_RNG = random.Random(91)
_MOTES = [(_RNG.uniform(-0.9, 0.9), _RNG.uniform(0, 6.283),
           _RNG.uniform(0.16, 0.36)) for _ in range(16)]


def motes(x, y, t):
    for ex, ph, speed in _MOTES:
        prog = ((t * speed * 0.28 + ph) % 6.283) / 6.283
        ey = 0.95 - prog * 2.0
        exx = ex + 0.035 * math.sin(t * 0.8 + ph)
        if (x - exx) ** 2 + (y - ey) ** 2 < 0.00016:
            if 1.0 - prog > 0.20:
                return 0.40 * (1.0 - prog)
    return None


def sample(x, y, t):
    e = eye(x, y, t)
    if e:
        return e

    sc = scales(x, y, t)
    if sc:
        return sc

    h = hood(x, y, t)
    if h:
        return h

    m = mantle(x, y, t)
    if m:
        return m

    r = robe(x, y, t)
    if r:
        return r

    a = halo(x, y, t)
    if a:
        return a

    mo = motes(x, y, t)
    if mo:
        return (mo, BONE_RAMP)
    return None


def _frame(t, cols, rows):
    h2 = rows * 2
    lines = []
    for cy in range(rows):
        row = []
        vtop = (cy * 2 + 0.5) / h2 * 2.0 - 1.0
        vbot = (cy * 2 + 1.5) / h2 * 2.0 - 1.0
        for cx in range(cols):
            x = (cx + 0.5) / cols * 2.0 - 1.0
            st = sample(x, vtop, t)
            sb = sample(x, vbot, t)
            if st is None and sb is None:
                row.append("\x1b[0m ")
                continue
            vt, rt = st if st else (0.0, INK_RAMP)
            vb, rb = sb if sb else (0.0, INK_RAMP)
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
