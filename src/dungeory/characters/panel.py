"""Colocación de un personaje dentro de un panel.

Dos funciones y nada más. El panel no debe saber nada del personaje salvo su
tamaño natural (`mod.COLS`, `mod.ROWS`).

    from characters import panel, gatekeeper
    for dy, dx, linea in panel.colocar(gatekeeper, t, area_w, area_h):
        escribir(y_area + dy, x_area + dx, linea)
"""
from __future__ import annotations

from ._base import ROWS, COLS


def caja_ajustada(w: int, h: int, nat_cols: int, nat_rows: int) -> tuple[int, int]:
    """Mayor caja de w × h que conserva la proporción del personaje.

    La proporción se compara en CELDAS, no en píxeles: la celda mide el doble de
    alto que de ancho y los personajes se dibujaron así.
    """
    if w <= 0 or h <= 0:
        return 0, 0
    if w / h > nat_cols / nat_rows:          # el hueco es más ancho
        rows = h
        cols = max(1, round(h * nat_cols / nat_rows))
    else:                                     # el hueco es más alto
        cols = w
        rows = max(1, round(w * nat_rows / nat_cols))
    return min(cols, w), min(rows, h)


def colocar(mod, t: float, w: int, h: int, margen: int = 0,
            cols: int | None = None, rows: int | None = None
            ) -> list[tuple[int, int, str]]:
    """Coloca el personaje centrado en un hueco de w × h celdas.

    Devuelve `[(dy, dx, linea), ...]`, relativo a la esquina del hueco. `linea`
    ya trae sus secuencias ANSI: se escribe tal cual, sin recortar ni reescalar.

    Si se pasan `cols`/`rows` se respetan (útil para forzar un tamaño mínimo),
    pero nunca se estira: si no caben, se reduce manteniendo la proporción.
    """
    aw, ah = w - 2 * margen, h - 2 * margen
    if aw <= 0 or ah <= 0:
        return []

    if cols is not None and rows is not None:
        # respeta el tamaño pedido, pero sin salirse ni deformar
        factor = min(aw / cols, ah / rows)
        cols = max(1, min(aw, round(cols * min(1.0, factor))))
        rows = max(1, min(ah, round(rows * min(1.0, factor))))
        # vuelve a la proporción natural por si el redondeo la rompió
        cols, rows = caja_ajustada(cols, rows, mod.COLS, mod.ROWS)
    else:
        cols, rows = caja_ajustada(aw, ah, mod.COLS, mod.ROWS)

    lineas = mod.frame(t, cols, rows)
    dy = margen + (ah - rows) // 2
    dx = margen + (aw - cols) // 2
    return [(dy + i, dx, linea) for i, linea in enumerate(lineas)]


def area_texto(panel_w: int, panel_h: int, lineas_texto: int,
               marco: int = 2, margen: int = 1) -> tuple[int, int, int, int]:
    """Hueco útil de un panel: (x, y, w, h) del área del personaje.

    `lineas_texto` es todo lo que va arriba: título, estado, commit, versión...
    El área del personaje empieza debajo de eso.
    """
    x = marco + margen
    y = marco + lineas_texto + margen
    w = max(0, panel_w - 2 * (marco + margen))
    h = max(0, panel_h - y - (marco + margen))
    return x, y, w, h
