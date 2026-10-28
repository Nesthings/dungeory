"""The Inquisitor — Seguridad. Guardián de la revisión.

Ficha del documento: figura encapuchada y esquelética, con linterna, bastón con
emblema circular y una llave colgada al cuello. Símbolo: una llave atravesada
por una daga. Paleta monocroma: negro, gris, hueso. Personalidad: severo,
desconfiado, meticuloso, implacable.

Cómo se resolvió a 54 columnas:

1. **Silueta grande y frontal.** Capucha picuda, manto ancho, ropa hasta el
   suelo. Se reconoce por el contorno, no por el detalle.
2. **Una sola luz: la linterna.** Fría, hueso-azulada, colgando del bastón.
   Todo lo demás es negro con filo de gris.
3. **El emblema manda.** El anillo del bastón y la llave del pecho repiten el
   símbolo del documento; la daga aparece atravesando la llave.
4. **Movimiento mínimo y severo:** la linterna se mece, el manto respira, los
   dos puntos de la capucha parpadean y cada ciclo sale un pulso de barrido —
   está inspeccionando.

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

INK_D = (5, 5, 7)
INK = (13, 13, 16)
INK_L = (26, 26, 31)
INK_HI = (44, 44, 51)

GRAY_D = (34, 35, 39)
GRAY = (78, 80, 86)
GRAY_L = (124, 127, 134)
GRAY_HI = (168, 172, 180)

BONE_D = (86, 84, 76)
BONE = (146, 144, 134)
BONE_L = (196, 194, 182)
BONE_HI = (230, 228, 216)

COLD_D = (54, 64, 74)
COLD = (128, 152, 170)
COLD_L = (186, 208, 222)
COLD_HI = (238, 248, 255)

INK_RAMP = (INK_D, INK, INK_L, INK_HI)
GRAY_RAMP = (GRAY_D, GRAY, GRAY_L, GRAY_HI)
BONE_RAMP = (BONE_D, BONE, BONE_L, BONE_HI)
COLD_RAMP = (COLD_D, COLD, COLD_L, COLD_HI)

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


# ── la figura ───────────────────────────────────────────────────
HOOD = (-0.06, -0.60)
LANTERN = (0.46, 0.18)
STAFF_X = -0.60
RING = (-0.60, -0.80)


def sway(t):
    return 0.014 * math.sin(t * 0.9)


def robe(x, y, t):
    """Masa única con tres pliegues, no un código de barras."""
    sw = sway(t)
    if not (-0.24 < y < 1.02):
        return None
    prog = (y + 0.24) / 1.26
    half = 0.31 + 0.40 * prog
    u = x - sw * prog
    if abs(u) > half:
        return None
    # hemisferio: tres pliegues verticales muy separados
    for fx in (-0.16, 0.06, 0.26):
        if abs(u - fx * (0.6 + prog * 0.7)) < 0.016:
            return (0.18, GRAY_RAMP)
    if abs(u) > half - 0.030:
        return (0.74, GRAY_RAMP)               # filo del borde
    return (0.34, GRAY_RAMP)


def mantle(x, y, t):
    sw = sway(t)
    if -0.32 < y < -0.02:
        w = 0.48 - abs(y + 0.17) * 0.50
        if abs(x - sw * 0.3) < w:
            if abs(x - sw * 0.3) > w - 0.045:
                return (0.58, GRAY_RAMP)
            return (0.40, GRAY_RAMP)
    return None


def hood(x, y, t):
    """Capucha: óvalo con el vacío dentro y la punta caída a la derecha."""
    cx, cy = HOOD
    dx, dy = x - cx, y - cy
    if ell(x, y, cx, cy, 0.215, 0.255) < 1.0:
        inner = ell(x, y, cx + 0.005, cy + 0.030, 0.140, 0.165)
        if inner < 1.0:
            return (0.0, INK_RAMP)             # el vacío
        if inner < 1.45:
            return (0.22, GRAY_RAMP)
        if dx > 0.06:
            return (0.78, GRAY_RAMP)           # filo de luz
        return (0.30, GRAY_RAMP)
    # punta de la cogulla, doblada
    if seg2(x, y, cx + 0.10, cy - 0.18, cx + 0.24, cy - 0.38) < 0.0030:
        return (0.44, GRAY_RAMP)
    return None


def eyes(x, y, t):
    flick = 0.72 + 0.28 * math.sin(t * 2.3) ** 2
    for ex in (-0.075, 0.055):
        if ell(x, y, HOOD[0] + ex, HOOD[1] - 0.01, 0.022, 0.017) < 1.0:
            return (flick, COLD_RAMP)
    return None


def staff(x, y, t):
    if abs(x - STAFF_X) < 0.022 and -0.72 < y < 1.02:
        return (0.42, BONE_RAMP)
    # anillo del emblema
    d = math.hypot(x - RING[0], y - RING[1])
    if 0.088 < d < 0.115:
        pulse = 0.60 + 0.40 * math.sin(t * 1.5)
        return (0.55 + 0.35 * pulse, BONE_RAMP)
    return None


def hand(x, y, t):
    lx = LANTERN[0] + 0.020 * math.sin(t * 1.15)
    if ell(x, y, 0.40, -0.03, 0.055, 0.042) < 1.0:
        return (0.86, BONE_RAMP)
    if seg2(x, y, 0.30, 0.02, 0.40, -0.03) < 0.0020:
        return (0.52, BONE_RAMP)               # muñeca
    return None


def lantern(x, y, t):
    lx = LANTERN[0] + 0.020 * math.sin(t * 1.15)
    ly = LANTERN[1]
    # cadena desde el anillo
    # la cadena cuelga de la mano, no cruza el cuerpo
    ax, ay = 0.40, -0.02
    for k in (0.35, 0.70):
        px = ax + (lx - ax) * k
        py = ay + (ly - 0.09 - ay) * k
        if (x - px) ** 2 + (y - py) ** 2 < 0.00040:
            return (1.0, BONE_RAMP)
    if seg2(x, y, ax, ay, lx, ly - 0.090) < 0.00080:
        return (0.78, BONE_RAMP)
    # caja
    if abs(x - lx) < 0.080 and abs(y - ly) < 0.090:
        if abs(x - lx) > 0.060 or abs(y - ly) > 0.072:
            return (0.88, BONE_RAMP)           # armazón de hueso
        flick = 0.86 + 0.14 * math.sin(t * 9.0) + 0.06 * math.sin(t * 23.0)
        return (flick, COLD_RAMP)              # la llama fría
    # halo
    d = math.hypot(x - lx, y - ly)
    if d < 0.24:
        return ((1.0 - d / 0.24) ** 2.6 * 0.34, COLD_RAMP)
    return None


def key(x, y):
    """La llave del cuello, atravesada por la daga."""
    kx, ky = 0.00, 0.17
    # cadena
    if seg2(x, y, HOOD[0], HOOD[1] + 0.18, kx, ky - 0.13) < 0.00030:
        return (0.40, GRAY_RAMP)
    # anilla
    d = math.hypot(x - kx, y - (ky - 0.095))
    if 0.042 < d < 0.060:
        return (0.75, BONE_RAMP)
    # caña
    if abs(x - kx) < 0.018 and ky - 0.055 < y < ky + 0.090:
        return (0.70, BONE_RAMP)
    # dientes
    for dy in (0.055, 0.082):
        if abs(y - (ky + dy)) < 0.012 and kx < x < kx + 0.070:
            return (0.70, BONE_RAMP)
    # daga atravesada
    if seg2(x, y, kx - 0.100, ky + 0.105, kx + 0.090, ky - 0.095) < 0.00080:
        return (0.92, BONE_RAMP)
    return None


def scan(x, y, t):
    """Pulso de barrido: cada ciclo sale un anillo del bastón."""
    p = (t / PERIOD) % 1.0
    if p > 0.55:
        return None
    r = 0.06 + p * 1.5
    d = math.hypot(x - RING[0], y - RING[1])
    if abs(d - r) < 0.028:
        return max(0.0, 0.55 * (1.0 - p / 0.55))
    return None


_RNG = random.Random(77)
_DUST = [(_RNG.uniform(-0.95, 0.95), _RNG.uniform(0, 6.283),
          _RNG.uniform(0.18, 0.40)) for _ in range(14)]


def dust(x, y, t):
    for ex, ph, speed in _DUST:
        prog = ((t * speed * 0.30 + ph) % 6.283) / 6.283
        ey = 0.90 - prog * 1.9
        exx = ex + 0.03 * math.sin(t * 0.9 + ph)
        if (x - exx) ** 2 + (y - ey) ** 2 < 0.00018:
            if 1.0 - prog > 0.18:
                return 0.34 * (1.0 - prog)
    return None


def sample(x, y, t):
    e = eyes(x, y, t)
    if e:
        return e

    k = key(x, y)
    if k:
        return k

    hd = hand(x, y, t)
    if hd:
        return hd

    l = lantern(x, y, t)
    if l:
        return l

    s = staff(x, y, t)
    if s:
        return s

    h = hood(x, y, t)
    if h:
        return h

    m = mantle(x, y, t)
    if m:
        return m

    r = robe(x, y, t)
    if r:
        return r

    sc = scan(x, y, t)
    if sc:
        return (sc, COLD_RAMP)

    du = dust(x, y, t)
    if du:
        return (du, COLD_RAMP)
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
