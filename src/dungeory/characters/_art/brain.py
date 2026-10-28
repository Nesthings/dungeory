"""Brain — The Architect. Personaje animado para TUI.

Módulo autónomo: sólo biblioteca estándar. La interfaz pública es `frame()`.

    from characters.brain import frame, COLS, ROWS, FPS
    for linea in frame(t):          # t en radianes, bucle de 2π
        salida.write(linea + "\\n")

Cada celda lleva dos muestras verticales con medio bloque, así que la rejilla
de 52x24 celdas equivale a 52x48 píxeles.

    python3 brain.py --still 1.5708
    python3 brain.py --frames 24 --out frames
    python3 brain.py --play
"""
from __future__ import annotations

import argparse
import math
import pathlib
import random

# ── contrato del personaje ──────────────────────────────────────
COLS = 52          # ancho natural en celdas
ROWS = 24          # alto natural en celdas
FPS = 12           # cuadros por segundo sugeridos
PERIOD = 6.283185  # segundos de un ciclo completo del bucle

GREEN_D = (8, 26, 18)
GREEN = (26, 70, 48)
GREEN_M = (54, 120, 80)
GREEN_L = (112, 178, 120)
GREEN_HI = (180, 226, 170)

OR_D = (72, 28, 8)
OR = (158, 70, 18)
OR_M = (216, 118, 32)
OR_L = (244, 160, 60)
OR_HI = (255, 212, 138)

STONE_D = (46, 50, 44)
STONE = (98, 104, 90)
STONE_L = (148, 154, 132)

GREEN_RAMP = (GREEN_D, GREEN, GREEN_M, GREEN_L, GREEN_HI)
ORANGE_RAMP = (OR_D, OR, OR_M, OR_L, OR_HI)
STONE_RAMP = (STONE_D, STONE, STONE_L)

_RAMP_CACHE: dict = {}


def lerp(a, b, k):
    return tuple(int(p + (q - p) * k) for p, q in zip(a, b))


def ramp(colors, v):
    """Interpola en la rampa. Memoriza por tramo: son ~2 500 llamadas/cuadro."""
    q = int(max(0.0, min(1.0, v)) * 63)
    key = (colors, q)
    hit = _RAMP_CACHE.get(key)
    if hit is not None:
        return hit
    f = q / 63 * (len(colors) - 1)
    i = int(f)
    out = colors[-1] if i >= len(colors) - 1 else lerp(colors[i], colors[i + 1], f - i)
    _RAMP_CACHE[key] = out
    return out


# ── cerebro ──────────────────────────────────────────────────────
BRAIN_R = 0.615
CENTERS = (-0.285, 0.285)


def brain_px(x, y, t):
    """(valor, naranja=0) o None. Dos hemisferios con surcos oscuros."""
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
        # surcos: anillos deformados. Se pintan OSCUROS sobre masa clara, que es
        # lo único que se lee como circunvolución a esta resolución.
        g = math.sin(r * 17.0 + 1.6 * math.sin(3.0 * theta + 0.6)) * \
            math.sin(r * 5.5 + 2.2 * theta)
        pulse = 0.5 + 0.5 * math.sin(t * 1.7 - 2.4 * x)
        edge = 1.0 - r
        base = 0.46 + 0.40 * edge + 0.10 * math.sin(theta * 2.0)
        v = base * (0.88 + 0.16 * pulse)
        if g < -0.30:                          # surco
            v *= 0.34
        elif g > 0.55:                         # cresta iluminada
            v = min(1.0, v * 1.25)
        if r > 0.93:
            v *= 0.35                          # borde: da volumen
        if best is None or v > best[0]:
            best = (min(1.0, v), 0.0)
    return best


def stem_px(x, y):
    """Tronco encefálico, bajo la cisura."""
    if not (-0.60 > y > -0.92):
        return False
    prog = (-0.60 - y) / 0.32
    return abs(x) < 0.085 - 0.030 * prog


# ── corona de piedra ─────────────────────────────────────────────
CROWN_R = 0.925
SEGMENTS = 18
SPARK_FREQ = 1.5
SPARK_WIDTH = 0.85


def crown_px(x, y, t, spark):
    """None | ('void',0,0) junta | ('stone', valor, runa) corona de piedra."""
    yy = y / 0.97
    r2 = x * x + yy * yy
    if r2 > 1.14 * 1.14 or r2 < 0.80 * 0.80:
        return None
    r = math.sqrt(r2)
    ang = math.atan2(y, x)

    # puntas: la corona no es un aro liso, tiene dientes hacia fuera
    if r > 0.99:
        for k in range(7):
            a0 = -2.75 + k * 0.86
            if abs(ang - a0) < 0.055:
                return ("stone", 0.55 + 0.20 * math.cos(ang * 3), 0.0)
        return None

    if 0.62 < ang < 2.52:                      # abertura inferior
        return None

    seg = (ang + math.pi) / (2 * math.pi) * SEGMENTS
    if abs(seg - round(seg)) < 0.085:          # junta entre piedras
        return ("void", 0.0, 0.0)

    base = 0.52 + 0.12 * math.cos(ang * 2.0)
    if r > 0.955:                              # canto exterior iluminado
        base += 0.22
    if r < 0.845:                              # sombra interior
        base -= 0.14

    lit = 1.0 - abs(seg - spark) / SPARK_WIDTH
    return ("stone", max(0.0, min(1.0, base)), max(0.0, lit))


def filaments(x, y, t):
    """Hilos que unen cerebro y corona; parpadean."""
    r2 = x * x + y * y
    if not (0.567 * 0.567 < r2 < 0.86 * 0.86):
        return 0.0
    ang = math.atan2(y, x)
    for k in range(6):
        a0 = -2.6 + k * 1.05
        if abs(ang - a0) < 0.045:
            blink = math.sin(t * 5.0 + k * 1.7)
            if blink > -0.2:
                return 0.35 + 0.45 * (blink * 0.5 + 0.5)
    return 0.0


# las motas son siempre las mismas: sólo se mueven
_RNG = random.Random(11)
_MOTES_BASE = [(_RNG.uniform(-0.95, 0.95), _RNG.uniform(-0.95, 0.95),
                _RNG.uniform(0, 6.28)) for _ in range(34)]
_MOTE_R2 = 0.011 * 0.011


def sample(x, y, t, motes, spark):
    c = crown_px(x, y, t, spark)
    if c:
        kind, stone_v, lit = c
        if kind == "void":
            return (0.0, False, GREEN_RAMP)
        if lit > 0.35:
            return (0.55 + 0.45 * lit, True, ORANGE_RAMP)
        return (0.34 + 0.52 * stone_v, False, STONE_RAMP)

    b = brain_px(x, y, t)
    if b:
        v, orange = b
        return (v, orange > 0.16, ORANGE_RAMP if orange > 0.16 else GREEN_RAMP)

    if stem_px(x, y):
        return (0.30, False, GREEN_RAMP)

    f = filaments(x, y, t)
    if f > 0:
        return (f, True, ORANGE_RAMP)

    for px, py, bri in motes:
        dx = x - px
        if dx > 0.011 or dx < -0.011:
            continue
        dy = y - py
        if dx * dx + dy * dy < _MOTE_R2:
            return (bri, True, ORANGE_RAMP)
    return (0.0, False, GREEN_RAMP)


def _frame(t, cols, rows):
    # parpadeo de lámpara: nunca es constante, y cada ciclo hay un apagón breve
    flick = 0.93 + 0.07 * math.sin(t * 16.7) + 0.03 * math.sin(t * 41.0)
    if 5.55 < (t % 6.283) < 5.95:
        flick *= 0.55

    # motas ya colocadas en este instante: 3 trig por mota, no por muestra
    motes = [(mx + 0.03 * math.sin(t + ph),
              my - 0.04 * math.cos(t * 0.8 + ph),
              0.30 + 0.35 * max(0.0, math.sin(t * 2.5 + ph)))
             for mx, my, ph in _MOTES_BASE]

    spark = (math.sin(t * SPARK_FREQ) * 0.5 + 0.5) * SEGMENTS
    h2 = rows * 2
    lines = []
    for cy in range(rows):
        row = []
        vtop = (cy * 2 + 0.5) / h2 * 2.0 - 1.0
        vbot = (cy * 2 + 1.5) / h2 * 2.0 - 1.0
        for cx in range(cols):
            x = (cx + 0.5) / cols * 2.0 - 1.0
            vt, _, rt = sample(x, vtop, t, motes, spark)
            vb, _, rb = sample(x, vbot, t, motes, spark)
            if vt > 0.01:
                vt *= flick
            else:
                vt = 0.0
            if vb > 0.01:
                vb *= flick
            else:
                vb = 0.0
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
    """Cuadro en el instante `t` (radianes). Sin estado: mismo t, mismo cuadro."""
    return _frame(t, cols, rows)


def play(out, fps: int = FPS, cols: int = COLS, rows: int = ROWS,
         cycles: float = float("inf")):
    """Reproduce en un stream. Pensado para la pantalla alternativa de la TUI."""
    import time
    out.write("\x1b[?25l")          # oculta el cursor
    try:
        n = 0
        while n / fps < cycles * PERIOD:
            t = (n / fps) / PERIOD * PERIOD
            out.write("\x1b[H" + "\n".join(_frame(t, cols, rows)))
            out.flush()
            n += 1
            time.sleep(1.0 / fps)
    except KeyboardInterrupt:
        pass
    finally:
        out.write("\x1b[0m\x1b[?25h\n")   # restaura el cursor
        out.flush()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cols", type=int, default=COLS)
    ap.add_argument("--rows", type=int, default=ROWS)
    ap.add_argument("--still", type=float, default=None)
    ap.add_argument("--play", action="store_true")
    ap.add_argument("--frames", type=int, default=0)
    ap.add_argument("--out", default="frames")
    a = ap.parse_args()

    if a.play:
        import sys
        play(sys.stdout, cols=a.cols, rows=a.rows)
        return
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
