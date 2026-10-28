"""The Examiner — Código. Guardián de la revisión.

Ficha: esqueleto cibernético con engranajes, cables y garras. Símbolo: una
calavera atravesada por circuitos. Paleta: negro, gris oscuro, plata y hueso.

Planteamiento a 54 columnas:

1. **La calavera es el símbolo y el personaje.** Un cráneo grande de frente, y
   nada más: es la forma más reconocible que existe en pocos píxeles.
2. **Mitad hueso, mitad máquina.** El lado izquierdo es hueso con grietas; el
   derecho, placas metálicas con remaches. La soldadura entre ambas es la línea
   de lectura del personaje.
3. **Circuitos ortogonales.** Trazas con ángulos rectos y pads cuadrados salen
   de la sien: eso dice «código» mejor que cualquier texto.
4. **Un pulso recorre la traza** cada ciclo, la pupila parpadea y sale vapor por
   la mandíbula: está pasando pruebas, no posando.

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

GRAY_D = (44, 45, 50)
GRAY = (92, 94, 100)
GRAY_L = (138, 141, 148)
GRAY_HI = (182, 186, 192)

BONE_D = (96, 94, 84)
BONE = (160, 157, 146)
BONE_L = (208, 205, 192)
BONE_HI = (242, 240, 228)

PLATA_D = (78, 82, 90)
PLATA = (134, 140, 150)
PLATA_L = (186, 192, 202)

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


# ── el cráneo ──────────────────────────────────────────────────
SKULL = (0.0, -0.30)
SKULL_RX, SKULL_RY = 0.370, 0.375
TEETH_Y = 0.11
JAW_TOP = 0.20


def skull(x, y, t):
    """Bóveda, pómulos y maxilar. La mandíbula va aparte, con bisagra."""
    dx = x - SKULL[0]
    dy = y - SKULL[1]

    # dientes del maxilar: van primero, si no el pómulo los tapa
    if TEETH_Y < y < JAW_TOP:
        if abs(dx) < 0.25:
            if abs((dx * 13.0) % 1.0 - 0.5) > 0.34:
                return (0.94 if dx < 0 else 0.86, BONE_RAMP if dx < 0 else PLATA_RAMP)
            return (0.04, INK_RAMP)
        return None

    inside = ell(x, y, SKULL[0], SKULL[1], SKULL_RX, SKULL_RY) < 1.0
    if 0.0 < y < 0.10 and abs(dx) < 0.30 - (y - 0.0) * 0.6:
        inside = True
    if inside:
        if dx > 0.03:                              # mitad máquina
            plate = math.sin((y + 1.0) * 24.0)
            if plate > 0.78:
                return (0.94, PLATA_RAMP)          # junta de placa
            for rx_, ry_ in ((0.20, -0.40), (0.25, -0.22), (0.18, -0.04)):
                if (x - rx_) ** 2 + (y - ry_) ** 2 < 0.0009:
                    return (1.0, BONE_RAMP)        # remache
            return (0.54 + 0.10 * math.sin(y * 8), PLATA_RAMP)
        crack = math.sin(dx * 21.0 + dy * 13.0)
        if crack > 0.88:
            return (0.30, BONE_RAMP)
        return (0.80 + 0.06 * math.sin(y * 7), BONE_RAMP)

    return None


def jaw(x, y, t):
    """Mandíbula inferior: se abre y cierra muy poco, como si masticara."""
    open_ = 0.030 * math.sin(t * 2.2)
    y0 = JAW_TOP + 0.02 + open_
    if not (y0 < y < y0 + 0.24):
        return None
    prog = (y - y0) / 0.24
    half = 0.25 - prog * 0.05
    if abs(x) > half:
        # bisagras en los extremos
        for sgn in (-1, 1):
            if (x - sgn * 0.255) ** 2 + (y - JAW_TOP) ** 2 < 0.0011:
                return (1.0, PLATA_RAMP)
        return None
    # dientes inferiores
    if prog < 0.35:
        if abs((x * 13.0) % 1.0 - 0.5) > 0.34:
            return (0.90 if x < 0 else 0.82, BONE_RAMP if x < 0 else PLATA_RAMP)
        return (0.04, INK_RAMP)
    if x > 0.03:
        return (0.50, PLATA_RAMP)
    return (0.72, BONE_RAMP)


def sockets(x, y, t):
    """Cuencas: dos huecos negros con un punto de luz que escanea."""
    for ex, sgn in ((-0.185, -1), (0.185, 1)):
        cx, cy = SKULL[0] + ex, SKULL[1] - 0.03
        if ell(x, y, cx, cy, 0.125, 0.110) < 1.0:
            # punto de luz desplazándose dentro de la cuenca
            px = cx + sgn * 0.035 * math.sin(t * 0.9 + sgn)
            if (x - px) ** 2 + (y - cy) ** 2 < 0.0012:
                return (1.0, PLATA_RAMP)
            if ell(x, y, cx, cy, 0.125, 0.110) > 0.80:
                return (0.30, GRAY_RAMP)           # borde de la cuenca
            return (0.0, INK_RAMP)
    # fosa nasal
    if abs(x - SKULL[0]) < 0.045 * (1.0 - (y - (SKULL[1] + 0.14)) / 0.16) and SKULL[1] + 0.10 < y < SKULL[1] + 0.26:
        return (0.0, INK_RAMP)
    return None


# ── circuitos ──────────────────────────────────────────────────
def ports(x, y):
    for px_, py_ in ((0.335, -0.44), (0.375, -0.22), (0.30, -0.62)):
        for sx in (-1, 1):
            if abs(x - sx * px_) < 0.040 and abs(y - py_) < 0.040:
                return (1.0, BONE_RAMP)
    return None


def circuit(x, y, t):
    """Trazas ortogonales y simétricas, en las dos sienes."""
    r = _traces(x, y, t)
    if r:
        return r
    return _traces(-x, y, t)


def _traces(x, y, t):
    paths = (
        ((0.30, -0.44), (0.58, -0.44), (0.58, -0.66), (0.90, -0.66)),
        ((0.34, -0.20), (0.62, -0.20), (0.62, 0.06), (0.94, 0.06)),
        ((0.28, -0.62), (0.44, -0.62), (0.44, -0.84), (0.66, -0.84)),
    )
    for i, pts in enumerate(paths):
        for j in range(len(pts) - 1):
            if seg2(x, y, *pts[j], *pts[j + 1]) < 0.00030:
                # pulso que recorre la traza
                p = ((t * 0.8 + i * 0.33) % 1.0)
                ax, ay = pts[j]
                bx, by = pts[j + 1]
                lx = ax + (bx - ax) * p
                ly = ay + (by - ay) * p
                if (x - lx) ** 2 + (y - ly) ** 2 < 0.0016:
                    return (1.0, BONE_RAMP)
                return (0.62, PLATA_RAMP)
        # pad cuadrado al final
        ex, ey = pts[-1]
        if abs(x - ex) < 0.035 and abs(y - ey) < 0.035:
            return (0.88, BONE_RAMP)
    return None


# ── cables colgando ────────────────────────────────────────────
def cables(x, y, t):
    """Dos cables continuos, espejados exactos, que caen de la mandíbula."""
    for sgn in (-1, 1):
        for k in range(60):
            u = k / 59.0
            px = sgn * (0.245 + 0.085 * u + 0.010 * math.sin(t * 1.4 + u * 3.0))
            py = 0.30 + u * 0.60
            if (x - px) ** 2 + (y - py) ** 2 < 0.00055:
                bright = 0.52 + 0.12 * math.sin(t * 2.0 + k * 0.3)
                return (bright, GRAY_RAMP)
    return None


# ── vapor ──────────────────────────────────────────────────────
_RNG = random.Random(64)
_PUFFS = [(_RNG.uniform(-0.42, 0.42), _RNG.uniform(0, 6.283),
           _RNG.uniform(0.22, 0.50)) for _ in range(8)]


def steam(x, y, t):
    for ex, ph, speed in _PUFFS:
        prog = ((t * speed * 0.30 + ph) % 6.283) / 6.283
        ey = 0.45 - prog * 1.2
        exx = ex + 0.08 * math.sin(t * 0.7 + ph)
        if ey < 0.18:                      # sólo junto a la mandíbula
            continue
        d2 = (x - exx) ** 2 + (y - ey) ** 2
        if d2 < 0.0011:
            fade = (1.0 - prog) * (1.0 - d2 / 0.0011)
            if fade > 0.06:
                return fade * 0.34
    return None


def sample(x, y, t):
    s = sockets(x, y, t)
    if s:
        return s

    pt = ports(x, y)
    if pt:
        return pt

    sk = skull(x, y, t)
    if sk:
        return sk

    jw = jaw(x, y, t)
    if jw:
        return jw

    c = circuit(x, y, t)
    if c:
        return c

    cb = cables(x, y, t)
    if cb:
        return cb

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
