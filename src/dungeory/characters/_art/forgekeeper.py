"""Builder — The Forgekeeper. Primer plano a contraluz.

La cámara está detrás y cerca: del herrero sólo se ve del torso para arriba.
Delante de él, en el mismo plano, el yunque recortado con su cuerno y la pieza
incandescente encima.

    fondo      resplandor limpio de la forja (sin ruido)
    figura     cabeza, cuello, hombros brazos y martillo, en negro
    delante    yunque en negro con la pieza encendida sobre la cara

Todo lo oscuro es una sola máscara; el filo cálido sale de buscar su borde, así
que la silueta se lee igual en el herrero que en el yunque.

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
IMPACT = 0.66

VOID = (7, 7, 9)
IRON_D = (14, 13, 16)
IRON = (26, 24, 27)

EMBER_D = (52, 14, 3)
EMBER = (132, 42, 6)
EMBER_M = (208, 86, 12)
EMBER_L = (248, 154, 42)
EMBER_HI = (255, 234, 176)

BG_RAMP = (VOID, EMBER_D, EMBER, EMBER_M, EMBER_L, EMBER_HI)
FIG_RAMP = (VOID, IRON_D, IRON)
RIM_RAMP = (EMBER_M, EMBER_L, EMBER_HI)
FLASH_RAMP = (EMBER_M, EMBER_L, EMBER_HI, (255, 250, 226))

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


def in_rect_rot(x, y, cx, cy, ux, uy, half_u, half_v):
    px, py = x - cx, y - cy
    du = px * ux + py * uy
    dv = -px * uy + py * ux
    return abs(du) < half_u and abs(dv) < half_v


# ── ciclo ──────────────────────────────────────────────────────
def swing(p):
    """Ciclo continuo, sin rebote: reposo -> alzado -> golpe -> reposo."""
    if p < 0.12:                               # reposo sobre la cara
        return 1.0
    if p < 0.55:                               # alzado suave
        w = (p - 0.12) / 0.43
        return 1.0 - (w * w * (3 - 2 * w))
    if p < IMPACT:                             # caída acelerando
        w = (p - 0.55) / (IMPACT - 0.55)
        return w ** 0.6
    if p < 0.80:                               # asentamiento mínimo
        w = (p - IMPACT) / (0.80 - IMPACT)
        return 1.0 - 0.015 * math.sin(w * math.pi)
    return 1.0


def flash_at(p):
    return max(0.0, 1.0 - abs(p - IMPACT) / 0.075)


# ── montaje: brazo y martillo ──────────────────────────────────
HEAD = (0.0, -0.56)
SHOULDER_R = (0.56, -0.34)


def rig(k):
    """k=0 alzado, k=1 golpeando."""
    elbow = (0.74 - 0.10 * k, -0.06 + 0.16 * k)
    fist = (0.58 - 0.16 * k, -0.48 + 0.64 * k)
    ang = -1.52 + 2.86 * k
    head = (fist[0] + 0.34 * math.cos(ang), fist[1] + 0.34 * math.sin(ang))
    return elbow, fist, head


# ── una sola máscara: herrero + yunque ─────────────────────────
def sil_smith(x, y, k):
    elbow, fist, head = rig(k)
    lift = (1.0 - k) * 0.05
    hy = HEAD[1] - lift

    # testuz de minotauro: cráneo ancho, mandíbula, orejas y cuernos
    if ell(x, y, HEAD[0], hy, 0.250, 0.225) < 1.0:
        return True
    if ell(x, y, HEAD[0], hy + 0.12, 0.205, 0.145) < 1.0:
        return True
    for sx in (-1, 1):
        if ell(x, y, sx * 0.270, hy + 0.03, 0.085, 0.052) < 1.0:
            return True
        for (ax, ay, bx, by, rr) in (
            (sx * 0.16, hy - 0.05, sx * 0.34, hy - 0.12, 0.0062),
            (sx * 0.34, hy - 0.12, sx * 0.47, hy - 0.24, 0.0042),
            (sx * 0.47, hy - 0.24, sx * 0.50, hy - 0.40, 0.0022),
        ):
            if seg2(x, y, ax, ay, bx, by) < rr:
                return True
    # cuello con melena
    if abs(x) < 0.145 and hy < y < -0.22 - lift:
        return True
    if abs(x) < 0.190 + 0.018 * math.sin(y * 40) and -0.34 - lift < y < -0.20 - lift:
        return True
    # torso de verdad: baja hasta el borde, el yunque lo tapa por delante
    if poly(x, y, [(-0.60, -0.32 - lift), (0.60, -0.32 - lift),
                   (0.33, 0.98), (-0.33, 0.98)]):
        return True
    # brazo izquierdo, colgando
    if seg2(x, y, -0.58, -0.26, -0.60, 0.52) < 0.0105:
        return True
    # brazo derecho
    if seg2(x, y, SHOULDER_R[0], SHOULDER_R[1] - lift, elbow[0], elbow[1]) < 0.0090:
        return True
    if seg2(x, y, elbow[0], elbow[1], fist[0], fist[1]) < 0.0070:
        return True
    if ell(x, y, fist[0], fist[1], 0.090, 0.082) < 1.0:
        return True
    return False


def sil_hammer(x, y, k):
    elbow, fist, head = rig(k)
    if seg2(x, y, fist[0], fist[1], head[0], head[1]) < 0.0013:
        return True
    dx, dy = head[0] - fist[0], head[1] - fist[1]
    n = math.hypot(dx, dy) or 1.0
    return in_rect_rot(x, y, head[0], head[1], dx / n, dy / n, 0.070, 0.215)


def sil_anvil(x, y):
    """Abajo a la derecha, en la zona libre: el cuerno apunta al herrero."""
    # cara
    if 0.54 < y < 0.66 and 0.26 < x < 0.98:
        return True
    # cuerno, afilado hacia el cuerpo
    if 0.00 < x <= 0.26:
        t = (0.26 - x) / 0.26
        h = 0.058 * (1.0 - t)
        if 0.60 - h < y < 0.60 + h:
            return True
    # cuerpo, se estrecha
    if 0.66 < y < 0.79:
        half = 0.32 - (y - 0.66) * 1.6
        if 0.62 - half < x < 0.62 + half:
            return True
    # cuello
    if 0.79 < y < 0.87 and 0.44 < x < 0.80:
        return True
    # columna, cortada por el borde
    if 0.87 < y < 1.05 and 0.44 + (y - 0.87) * 0.15 < x < 0.80 - (y - 0.87) * 0.15:
        return True
    return False


def edge_of(fn, x, y, *args):
    """True si la celda está en el borde de esa máscara."""
    for ox, oy in ((-0.042, 0.0), (0.042, 0.0), (0.0, -0.042), (0.0, 0.042)):
        if not fn(x + ox, y + oy, *args):
            return True
    return False


# ── resplandor limpio ──────────────────────────────────────────
def glow(x, y, t):
    """Resplandor contenido: fuera del óvalo el fondo queda negro."""
    d = math.hypot((x + 0.02) / 0.74, (y + 0.10) / 0.70)
    if d >= 1.0:
        return None
    breath = 0.92 + 0.08 * math.sin(t * 0.9)
    return (1.0 - d) ** 1.4 * 0.95 * breath


_RNG = random.Random(41)
_EMBERS = [(_RNG.uniform(-0.9, 0.9), _RNG.uniform(0, 6.283),
            _RNG.uniform(0.22, 0.42)) for _ in range(10)]


def embers(x, y, t):
    for ex, ph, speed in _EMBERS:
        prog = ((t * speed * 0.34 + ph) % 6.283) / 6.283
        ey = -0.20 - prog * 0.90
        exx = ex + 0.07 * math.sin(t * 1.2 + ph)
        if (x - exx) ** 2 + (y - ey) ** 2 < 0.00022:
            if 1.0 - prog > 0.15:
                return min(1.0, 0.45 + 0.55 * (1.0 - prog))
    return None


def sample(x, y, t, p, k):
    fl = flash_at(p)

    # bloom del golpe
    if fl > 0.02:
        d = math.hypot((x - 0.40) / 0.46, (y - 0.53) / 0.22)
        if d < 1.0:
            v = (1.0 - d) ** 3.4 * fl * 0.95
            if v > 0.03:
                return (min(1.0, v), FLASH_RAMP)

    if sil_smith(x, y, k):
        return (0.58, RIM_RAMP) if edge_of(sil_smith, x, y, k) else (0.07, FIG_RAMP)
    if sil_anvil(x, y):
        # negro como el cuerpo, pero con el contorno encendido: así se lee
        # delante sin necesidad de otro tono
        if edge_of(sil_anvil, x, y):
            return (0.86, RIM_RAMP)
        if 0.58 < y < 0.67:                    # la cara refleja algo de luz
            return (0.22, RIM_RAMP)
        return (0.06, FIG_RAMP)
    if sil_hammer(x, y, k):
        return (0.90, RIM_RAMP) if edge_of(sil_hammer, x, y, k) else (0.06, FIG_RAMP)

    # la pieza incandescente sobre la cara del yunque
    d = math.hypot((x - 0.33) / 0.28, (y - 0.505) / 0.055)
    if d < 1.0:
        return (min(1.0, (1.0 - d) ** 0.7 * (0.26 + 1.10 * fl)), FLASH_RAMP)

    e = embers(x, y, t)
    if e:
        return (e, FLASH_RAMP)

    g = glow(x, y, t)
    if g is None:
        return None
    return (g, BG_RAMP)


def _frame(t, cols, rows):
    p = (t / PERIOD) % 1.0
    k = swing(p)
    jolt = 0.014 if abs(p - IMPACT) < 0.030 else 0.0
    h2 = rows * 2
    lines = []
    for cy in range(rows):
        row = []
        vtop = (cy * 2 + 0.5) / h2 * 2.0 - 1.0
        vbot = (cy * 2 + 1.5) / h2 * 2.0 - 1.0
        for cx in range(cols):
            x = (cx + 0.5) / cols * 2.0 - 1.0
            st = sample(x, vtop - jolt, t, p, k)
            sb = sample(x, vbot - jolt, t, p, k)
            if st is None and sb is None:
                row.append("\x1b[0m ")
                continue
            vt, rt = st if st else (0.0, BG_RAMP)
            vb, rb = sb if sb else (0.0, BG_RAMP)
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
