"""Approver — The Arbiter. La última autoridad visible.

Ficha: juez antiguo, inmóvil, en un trono de piedra; recibe los veredictos de los
cuatro guardianes y decide si el artefacto sale del dungeon. Personalidad
imparcial y severa. Símbolo: una balanza con una espada vertical.

Planteamiento a 54 columnas:

1. **Trono detrás, figura delante.** El respaldo de piedra da la masa y el
   encuadre; sin él la figura flotaría como las demás.
2. **Cara de calavera bajo la capucha**, con las cuencas vacías: es lo que lo
   separa del Oráculo y del Inquisidor.
3. **La espada manda.** Vertical, hoja abajo, en el lado izquierdo: es el único
   elemento claro y recto del cuadro, y ancla toda la composición.
4. **La balanza, pequeña y a la derecha**, cuelga de la mano. Aquí no es el
   símbolo principal —lo es la espada— y por eso no compite.
5. **Quietud de tribunal:** la hoja destella al recorrerla un brillo, la balanza
   se inclina despacio y las cuencas laten. Nada más se mueve.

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

GRAY_D = (42, 43, 48)
GRAY = (90, 92, 98)
GRAY_L = (136, 139, 146)
GRAY_HI = (180, 184, 190)

BONE_D = (96, 94, 84)
BONE = (160, 157, 146)
BONE_L = (208, 205, 192)
BONE_HI = (242, 240, 228)

PLATA_D = (80, 84, 92)
PLATA = (136, 142, 152)
PLATA_L = (188, 194, 204)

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


# ── trono ──────────────────────────────────────────────────────
def throne(x, y):
    # respaldo con arco ojival
    if -0.66 < y < 0.94:
        half = 0.70
        if y < -0.30:
            half = 0.70 * math.sqrt(max(0.0, 1.0 - ((y + 0.30) / 0.36) ** 2))
        if abs(x) < half:
            if abs(x) > half - 0.030:
                return (0.52, GRAY_RAMP)       # filo del respaldo
            if abs(abs(x) - 0.46) < 0.040:
                return (0.34, GRAY_RAMP)       # poste lateral
            if abs(y - (-0.10)) < 0.014 or abs(y - 0.28) < 0.014:
                return (0.22, GRAY_RAMP)       # junta de sillares
            return (0.14, GRAY_RAMP)
    return None


# ── la figura ──────────────────────────────────────────────────
HOOD = (0.0, -0.42)


def robe(x, y, t):
    sw = 0.008 * math.sin(t * 0.6)
    if not (-0.20 < y < 0.98):
        return None
    prog = (y + 0.20) / 1.18
    half = 0.26 + 0.16 * prog
    u = x - sw * prog
    if abs(u) > half:
        return None
    for fx in (-0.13, 0.05):
        if abs(u - fx * (0.6 + prog * 0.6)) < 0.014:
            return (0.16, INK_RAMP)
    if abs(u) > half - 0.026:
        return (0.58, GRAY_RAMP)
    return (0.28, GRAY_RAMP)


def hood(x, y, t):
    cx, cy = HOOD
    if ell(x, y, cx, cy, 0.210, 0.250) < 1.0:
        inner = ell(x, y, cx, cy + 0.040, 0.140, 0.165)
        if inner < 1.0:
            return (0.0, INK_RAMP)
        if inner < 1.40:
            return (0.20, GRAY_RAMP)
        return (0.60 if x > 0.02 else 0.30, GRAY_RAMP)
    return None


def skull_face(x, y, t):
    """Cuencas vacías y dientes: calavera, no fantasma."""
    cx, cy = HOOD[0], HOOD[1] + 0.055
    for ex in (-0.070, 0.070):
        if ell(x, y, cx + ex, cy - 0.020, 0.048, 0.042) < 1.0:
            pulse = 0.45 + 0.45 * math.sin(t * 1.4)
            if ell(x, y, cx + ex, cy - 0.020, 0.020, 0.018) < 1.0:
                return (pulse, BONE_RAMP)
            return (0.0, INK_RAMP)
    # maxilar y dientes
    if cy + 0.075 < y < cy + 0.150 and abs(x - cx) < 0.075:
        if abs(((x - cx) * 22.0) % 1.0 - 0.5) > 0.32:
            return (0.82, BONE_RAMP)
        return (0.04, INK_RAMP)
    if cy + 0.030 < y < cy + 0.075 and abs(x - cx) < 0.040:
        return (0.0, INK_RAMP)                 # fosa nasal
    if ell(x, y, cx, cy + 0.02, 0.115, 0.115) < 1.0:
        return (0.62, BONE_RAMP)               # calavera
    return None


# ── espada ─────────────────────────────────────────────────────
SWORD_X = -0.40


def sword(x, y, t):
    # hoja: de la cruz hacia abajo, con punta
    if -0.14 < y < 0.70:
        # hoja: ancha arriba, punta triangular abajo
        if y < 0.55:
            w = 0.036
        else:
            w = 0.036 * max(0.0, 1.0 - (y - 0.55) / 0.15)
        if abs(x - SWORD_X) < max(0.004, w):
            g = 0.62 + 0.38 * math.sin(y * 8.0 - t * 2.2)
            if abs(x - SWORD_X) < 0.010:
                return (min(1.0, g + 0.16), BONE_RAMP)     # filo
            return (g * 0.86, PLATA_RAMP)
    # guarda
    if abs(y + 0.165) < 0.026 and abs(x - SWORD_X) < 0.175:
        return (0.86, PLATA_RAMP)
    # empuñadura y pomo
    if abs(x - SWORD_X) < 0.028 and -0.42 < y < -0.18:
        return (0.52, INK_L and GRAY_RAMP)
    if ell(x, y, SWORD_X, -0.44, 0.050, 0.042) < 1.0:
        return (0.90, PLATA_RAMP)
    return None


# ── balanza pequeña ────────────────────────────────────────────
def scales(x, y, t):
    cx, cy = 0.44, 0.02
    th = 0.07 * math.sin(t * 0.75)
    dx, dy = math.cos(th), math.sin(th)
    # mano
    if ell(x, y, cx, cy - 0.16, 0.052, 0.044) < 1.0:
        return (0.90, BONE_RAMP)
    # barra
    px, py = x - cx, y - cy
    u = px * dx + py * dy
    v = -px * dy + py * dx
    if abs(u) < 0.24 and abs(v) < 0.024:
        return (0.86, PLATA_RAMP)
    for sgn in (-1, 1):
        ax = cx + sgn * 0.23 * dx
        ay = cy + sgn * 0.23 * dy
        if seg2(x, y, ax, ay, ax, ay + 0.10) < 0.00040:
            return (0.56, PLATA_RAMP)
        pl = ell(x, y, ax, ay + 0.140, 0.070, 0.048)
        if pl < 1.0:
            if pl > 0.55:
                return (0.96, PLATA_RAMP)
            if y < ay + 0.130:
                return (0.14, INK_RAMP)
            return (0.70, PLATA_RAMP)
    return None


_RNG = random.Random(108)
_DUST = [(_RNG.uniform(-0.95, 0.95), _RNG.uniform(0, 6.283),
          _RNG.uniform(0.14, 0.30)) for _ in range(10)]


def dust(x, y, t):
    for ex, ph, speed in _DUST:
        prog = ((t * speed * 0.26 + ph) % 6.283) / 6.283
        ey = 0.98 - prog * 2.0
        exx = ex + 0.02 * math.sin(t * 0.7 + ph)
        if (x - exx) ** 2 + (y - ey) ** 2 < 0.00012:
            if 1.0 - prog > 0.25:
                return 0.30 * (1.0 - prog)
    return None


def sample(x, y, t):
    sk = skull_face(x, y, t)
    if sk:
        return sk

    sw = sword(x, y, t)
    if sw:
        return sw

    sc = scales(x, y, t)
    if sc:
        return sc

    h = hood(x, y, t)
    if h:
        return h

    r = robe(x, y, t)
    if r:
        return r

    th = throne(x, y)
    if th:
        return th

    du = dust(x, y, t)
    if du:
        return (du, GRAY_RAMP)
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
