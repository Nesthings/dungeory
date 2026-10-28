"""Spec Writer — The Scribe. Personaje animado para TUI.

Entidad encapuchada inclinada sobre un libro que no termina: manto índigo,
manos de hueso, página encendida y una vela que no se apaga. Escribe sin parar.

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

CLOAK_D = (8, 7, 14)
CLOAK = (22, 20, 38)
CLOAK_L = (40, 36, 66)
CLOAK_HI = (104, 92, 154)

BONE_D = (46, 42, 34)
BONE = (110, 102, 84)
BONE_L = (170, 160, 134)
BONE_HI = (220, 212, 188)

PARCH_D = (92, 66, 34)
PARCH = (176, 138, 82)
PARCH_L = (226, 196, 138)
PARCH_HI = (248, 232, 186)

FLAME_D = (86, 30, 6)
FLAME = (206, 96, 18)
FLAME_L = (250, 172, 60)
FLAME_HI = (255, 236, 180)

RUNE_D = (40, 24, 70)
RUNE = (110, 78, 190)
RUNE_L = (176, 148, 240)

INK_D = (4, 4, 8)
INK = (14, 14, 22)

CLOAK_RAMP = (CLOAK_D, CLOAK, CLOAK_L, CLOAK_HI)
BONE_RAMP = (BONE_D, BONE, BONE_L, BONE_HI)
PARCH_RAMP = (PARCH_D, PARCH, PARCH_L, PARCH_HI)
FLAME_RAMP = (FLAME_D, FLAME, FLAME_L, FLAME_HI)
RUNE_RAMP = (RUNE_D, RUNE, RUNE_L)
INK_RAMP = (INK_D, INK)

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


# ── fondo: cortinajes y runas flotantes ──────────────────────────
RUNE_SEEDS = [(0.30, 0.9, 0.62), (0.72, 1.7, 0.55), (1.10, 2.4, 0.48),
              (1.62, 3.1, 0.66), (2.05, 3.8, 0.52)]


def drape(x, y, t):
    """Cortinas verticales muy oscuras: dan profundidad sin ruido."""
    if abs(x) < 0.0:
        return None
    band = math.sin(x * 7.0 + 1.2)
    if band < -0.55:
        return (0.05 + 0.03 * math.sin(t * 0.7 + x * 3), INK_RAMP)
    return None


def scraps(x, y, t):
    """Recortes de pergamino que suben: la escritura no se detiene."""
    for k, (px, speed, size) in enumerate(RUNE_SEEDS):
        ph = k * 1.7
        yy = 0.95 - ((t * speed * 0.06 + ph * 0.13) % 1.0) * 1.9
        xx = px + 0.03 * math.sin(t * 0.9 + ph)
        if xx < 0.16:                          # nunca sobre la cabeza
            continue
        if abs(x - xx) < size * 0.045 and abs(y - yy) < size * 0.030:
            fade = 1.0 - abs(yy) * 0.45
            return (0.55 * max(0.2, fade), PARCH_RAMP)
    return None


# ── el escriba ───────────────────────────────────────────────────
HOOD = (-0.02, -0.56)
HOOD_RX, HOOD_RY = 0.30, 0.31


def robe(x, y, t):
    sway = 0.012 * math.sin(t * 0.8)
    if not (-0.10 < y < 1.05):
        return None
    prog = (y + 0.10) / 1.15
    half = 0.34 + 0.42 * prog
    if abs(x - sway * prog) < half:
        # pliegues: bandas verticales
        fold = math.sin((x - sway * prog) * 26.0 + prog * 3.0)
        if y > 0.20 and fold > 0.45:
            return (0.86, CLOAK_RAMP)          # pliegue iluminado
        if y > 0.20 and fold < -0.55:
            return (0.30, CLOAK_RAMP)          # pliegue en sombra
        return (0.58 - 0.12 * prog, CLOAK_RAMP)
    return None


def mantle(x, y):
    """Manto sobre los hombros: da la masa ancha."""
    if -0.28 < y < 0.10:
        w = 0.58 - abs(y - (-0.09)) * 0.55
        if abs(x + 0.01) < w:
            return (0.50, CLOAK_RAMP)
    return None


HEAD_C = (HOOD[0], HOOD[1])
HEAD_R = 0.250


def head(x, y):
    """Círculo con volumen: filo morado, luz de vela por la derecha."""
    dx = (x - HEAD_C[0]) / HEAD_R
    dy = (y - HEAD_C[1]) / HEAD_R
    d = math.hypot(dx, dy)
    if d >= 1.0:
        # cuello: la cabeza no flota sobre el manto
        if -0.345 < y < -0.235 and abs(x - HEAD_C[0]) < 0.105:
            return (0.46, CLOAK_RAMP)
        return None
    if d > 0.86:
        return (0.97, CLOAK_RAMP)              # contorno morado
    # luz: entra por la derecha y cae hacia la izquierda
    lit = 0.52 + 0.34 * dx - 0.10 * (dy * dy)
    return (max(0.10, min(0.92, lit)), CLOAK_RAMP)


def eyes(x, y, t):
    """Dos ascuas: núcleo encendido y halo, con parpadeo lento."""
    flick = 0.78 + 0.22 * math.sin(t * 2.7) + 0.06 * math.sin(t * 9.1)
    for ex in (-0.082, 0.078):
        exx = HEAD_C[0] + ex
        eyy = HEAD_C[1] + 0.030
        d2 = ((x - exx) / 0.030) ** 2 + ((y - eyy) / 0.026) ** 2
        if d2 < 0.55:
            return (1.0, RUNE_RAMP)            # núcleo
        if d2 < 1.0:
            return (flick, RUNE_RAMP)          # iris
        if d2 < 2.6:
            return (0.42 * flick, RUNE_RAMP)   # halo
    return None


# ── atril, libro y página encendida ──────────────────────────────
BOOK = [(0.10, 0.30), (0.96, 0.18), (0.99, 0.52), (0.13, 0.62)]


def lectern(x, y):
    if 0.62 < y < 0.72 and 0.10 < x < 0.92:
        return (0.34, CLOAK_RAMP)              # tablero
    if 0.72 < y < 0.98 and 0.28 < x < 0.36:
        return (0.26, CLOAK_RAMP)              # pata
    if 0.72 < y < 0.98 and 0.66 < x < 0.74:
        return (0.26, CLOAK_RAMP)
    return None


def book(x, y, t, written):
    if not poly(x, y, BOOK):
        return None
    # canto del libro
    if x < 0.17 or x > 0.93 or y < 0.24 or y > 0.56:
        return (0.30, BONE_RAMP)
    # página: luz cálida que respira
    glow = 0.62 + 0.14 * math.sin(t * 1.9)
    u = (x - 0.14) / 0.78
    v = (y - 0.28) / 0.28
    # lomo del libro abierto
    if abs(x - 0.545) < 0.022:
        return (0.16, INK_RAMP)
    # renglones: guiones cortos, no barras (si no, parece un piano)
    if 0.06 < v < 0.94:
        line = (v - 0.06) / 0.88
        if abs(line * 7.0 - round(line * 7.0)) < 0.075 and u < written:
            if math.sin(u * 46.0 + line * 5.0) > -0.25:
                return (0.26, INK_RAMP)
    return (glow * (0.85 + 0.15 * math.sin(v * 9)), PARCH_RAMP)


# ── mano y pluma ─────────────────────────────────────────────────
def hand_pos(p):
    return (0.46 + 0.10 * math.sin(p * 12.0), 0.24 + 0.010 * math.sin(p * 24.0))


def arm(x, y, p):
    hx, hy = hand_pos(p)
    if seg2(x, y, -0.10, 0.06, hx - 0.04, hy - 0.02) < 0.0026:
        return (0.62, BONE_RAMP)               # manga de hueso
    if ell(x, y, hx, hy, 0.055, 0.045) < 1.0:
        return (0.95, BONE_RAMP)               # mano
    return None


def quill(x, y, p):
    hx, hy = hand_pos(p)
    tip = (hx, hy + 0.04)
    tail = (hx + 0.30, hy - 0.46)
    if seg2(x, y, hx, hy, tip[0], tip[1]) < 0.00035:
        return (0.98, BONE_RAMP)               # cañón
    vx, vy = tail[0] - hx, tail[1] - hy
    l2 = vx * vx + vy * vy
    u = ((x - hx) * vx + (y - hy) * vy) / l2
    if 0.0 <= u <= 1.0:
        dx = x - (hx + vx * u)
        dy = y - (hy + vy * u)
        w = 0.075 * math.sin(math.pi * u) ** 0.55
        if dx * dx + dy * dy < w * w:
            return (0.85 if (dx * dx + dy * dy) < (w * 0.6) ** 2 else 1.0, BONE_RAMP)
    return None


# ── vela ─────────────────────────────────────────────────────────
def candle(x, y, t):
    if abs(x - 0.99) < 0.035 and 0.02 < y < 0.30:
        return (0.80, PARCH_RAMP)
    fy = -0.06 + 0.012 * math.sin(t * 6.9)
    flick = 0.85 + 0.15 * math.sin(t * 12.0) + 0.07 * math.sin(t * 27.0)
    if ell(x, y, 0.99, fy, 0.032, 0.085) < flick:
        return (1.0, FLAME_RAMP)
    d = math.hypot(x - 0.99, y - fy)
    if d < 0.30:
        return ((1.0 - d / 0.30) ** 2 * 0.45 * flick, FLAME_RAMP)
    return None


def sample(x, y, t, p, written):
    h = head(x, y)
    if h:
        e = eyes(x, y, t)
        return e if e else h

    q = quill(x, y, p)
    if q:
        return q
    a = arm(x, y, p)
    if a:
        return a

    # ascuas dentro de la capucha
    e = eyes(x, y, t)
    if e:
        return e

    b = book(x, y, t, written)
    if b:
        return b

    l = lectern(x, y)
    if l:
        return l

    m = mantle(x, y)
    if m:
        if x > -0.12 and mantle(x + 0.05, y) is None:
            return (0.95, CLOAK_RAMP)
        return m

    r = robe(x, y, t)
    if r:
        if x > -0.12 and robe(x + 0.055, y, t) is None:
            return (0.95, CLOAK_RAMP)          # filo iluminado
        return r

    c = candle(x, y, t)
    if c:
        return c

    s = scraps(x, y, t)
    if s:
        return s

    return None


def _frame(t, cols, rows):
    p = (t / PERIOD) % 1.0
    written = min(1.0, max(0.0, (p - 0.05) / 0.80))
    h2 = rows * 2
    lines = []
    for cy in range(rows):
        row = []
        vtop = (cy * 2 + 0.5) / h2 * 2.0 - 1.0
        vbot = (cy * 2 + 1.5) / h2 * 2.0 - 1.0
        for cx in range(cols):
            x = (cx + 0.5) / cols * 2.0 - 1.0
            st = sample(x, vtop, t, p, written)
            sb = sample(x, vbot, t, p, written)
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
