"""The Artificer — UI. Guardián de la revisión.

Ficha: el artífice que inspecciona presentación visual, consistencia de
componentes, jerarquía, espaciado y estados de la interfaz. Símbolo: una máscara
partida en cuatro. Paleta cálida: sepia, ámbar, oro, hueso.

Planteamiento a 54 columnas:

1. **La máscara es la cara y el símbolo a la vez:** cuatro cuadrantes con
   valores distintos, separados por una cruz. Se lee a cualquier tamaño porque
   son cuatro rectángulos, no un dibujo fino.
2. **Los paneles flotan alrededor.** Rectángulos con barra de título y
   renglones: es la forma más barata y más legible de decir «interfaz».
3. **Luz de taller desde abajo**, cálida y única, para que la máscara recorte.
4. **Un panel cambia de estado** cada ciclo —el borde se enciende y el título
   late—: está revisando, no posando.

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


# ── la máscara ─────────────────────────────────────────────────
MASK = (0.0, -0.46)
MASK_RX, MASK_RY = 0.235, 0.285


def mask(x, y, t):
    d = ell(x, y, MASK[0], MASK[1], MASK_RX, MASK_RY)
    if d >= 1.0:
        return None
    dx = x - MASK[0]
    dy = y - MASK[1]
    # la cruz que la parte en cuatro: dorado con sombra a los lados
    if abs(dx) < 0.020 or abs(dy) < 0.020:
        return (0.04, INK_RAMP)                # junta oscura
    if abs(dx) < 0.032 or abs(dy) < 0.032:
        return (0.55, GRAY_RAMP)               # bisel de la junta
    # cuadrantes con valores distintos: el contraste es el personaje
    quad = (0 if dx < 0 else 1) + (0 if dy < 0 else 2)
    tones = ((0.22, GRAY_RAMP), (1.00, BONE_RAMP),
             (0.50, GRAY_RAMP), (0.82, PLATA_RAMP))
    v, r = tones[quad]
    # luz desde abajo: el cuadrante inferior se enciende
    v += 0.10 * max(0.0, dy / MASK_RY) + 0.05 * math.sin(t * 0.9 + quad)
    if d > 0.76:
        return (0.96, BONE_RAMP)              # filo de la máscara
    return (max(0.0, min(1.0, v)), r)


def eyes(x, y, t):
    for ex in (-0.090, 0.090):
        cx, cy = MASK[0] + ex, MASK[1] - 0.085
        # aro de hueso y hueco oscuro: se lee igual sobre cuadrante claro u oscuro
        if ell(x, y, cx, cy, 0.086, 0.058) < 1.0:
            if ell(x, y, cx, cy, 0.058, 0.036) < 1.0:
                return (0.03, INK_RAMP)
            return (1.0, BONE_RAMP)
    return None


# ── cuerpo ─────────────────────────────────────────────────────
def body(x, y, t):
    # gola y hombros
    if -0.14 < y < 0.40:
        half = 0.30 + 0.16 * ((y + 0.14) / 0.54)
        if abs(x) < half:
            if abs(x) > half - 0.035:
                return (0.72, GRAY_RAMP)
            return (0.34, GRAY_RAMP)
    if 0.40 < y < 0.98:
        half = 0.40 + 0.12 * ((y - 0.40) / 0.58)
        if abs(x) < half:
            fold = math.sin(x * 20.0 + y * 3.0)
            if fold > 0.62:
                return (0.62, GRAY_RAMP)
            if abs(x) > half - 0.030:
                return (0.78, GRAY_RAMP)
            return (0.30, GRAY_RAMP)
    # engranaje en el hombro izquierdo
    gx, gy = -0.40, 0.02
    d = math.hypot(x - gx, y - gy)
    ang = math.atan2(y - gy, x - gx)
    if 0.075 < d < 0.105 and math.cos(ang * 8.0) > -0.2:
        return (0.80, BONE_RAMP)
    if d < 0.055:
        return (0.46, BONE_RAMP)

    # mano con punzón
    hx, hy = 0.44, -0.02
    if ell(x, y, hx, hy, 0.055, 0.045) < 1.0:
        return (0.90, BONE_RAMP)
    if seg2(x, y, 0.26, 0.06, hx, hy) < 0.0022:
        return (0.48, BONE_RAMP)
    if seg2(x, y, hx, hy, hx + 0.14, hy - 0.22) < 0.00040:
        return (0.96, BONE_RAMP)               # punzón
    return None


# ── paneles flotantes ──────────────────────────────────────────
PANELS = (
    (-0.86, -0.62, 0.40, 0.34, 0.0),
    (0.46, -0.58, 0.40, 0.30, 1.6),
    (-0.88, 0.22, 0.40, 0.32, 3.1),
    (0.48, 0.20, 0.40, 0.34, 4.5),
)


def panels(x, y, t):
    for i, (px, py, pw, ph, ph0) in enumerate(PANELS):
        drift = 0.018 * math.sin(t * 0.7 + ph0)
        yy = y - drift
        x0, x1 = px, px + pw
        y0, y1 = py, py + ph
        if not (x0 < x < x1 and y0 < yy < y1):
            continue
        # estado: un panel se enciende cada ciclo
        p = (t / PERIOD) % 1.0
        hot = 1.0 if (i == 1 and 0.42 < p < 0.72) else 0.0
        # borde
        if x < x0 + 0.022 or x > x1 - 0.022 or yy < y0 + 0.022 or yy > y1 - 0.022:
            return (0.72 + 0.28 * hot, BONE_RAMP if hot else GRAY_RAMP)
        # barra de título
        if yy < y0 + 0.085:
            return (0.60 + 0.40 * hot, BONE_RAMP if hot else GRAY_RAMP)
        # renglones: tres, gruesos, con longitud variable
        rel = (yy - y0 - 0.11) / (ph - 0.14)
        for k, ln in ((0, 0.86), (1, 0.68), (2, 0.44)):
            if abs(rel - (0.20 + k * 0.26)) < 0.055:
                if x < x0 + 0.05 + (x1 - x0 - 0.10) * ln:
                    return (0.62 + 0.10 * hot, BONE_RAMP if hot else BONE_RAMP)
        return (0.14, INK_RAMP)
    return None


# ── luz de taller desde abajo ─────────────────────────────────
_RNG = random.Random(55)
_SPARKS = [(_RNG.uniform(-0.95, 0.95), _RNG.uniform(0, 6.283),
            _RNG.uniform(0.20, 0.45)) for _ in range(14)]


def sparks(x, y, t):
    for ex, ph, speed in _SPARKS:
        prog = ((t * speed * 0.30 + ph) % 6.283) / 6.283
        ey = 0.98 - prog * 1.8
        exx = ex + 0.04 * math.sin(t * 1.1 + ph)
        if (x - exx) ** 2 + (y - ey) ** 2 < 0.00014:
            if 1.0 - prog > 0.22:
                return 0.9 * (1.0 - prog)
    return None


def sample(x, y, t):
    e = eyes(x, y, t)
    if e:
        return e

    mk = mask(x, y, t)
    if mk:
        return mk

    pn = panels(x, y, t)
    if pn:
        return pn

    bd = body(x, y, t)
    if bd:
        return bd

    sp = sparks(x, y, t)
    if sp:
        return (sp, BONE_RAMP)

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
