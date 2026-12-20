# -*- coding: utf-8 -*-
"""
Estilo común de todas las figuras del espacio de autores.

- Paleta categórica Okabe–Ito (segura para daltonismo), sin el negro, que se
  reserva para texto. Con más grupos que colores se repiten colores, y las
  figuras deben añadir rótulos directos (ver `colores_por_grupo`: del 8.º grupo en adelante, gris).
- Tamaños en milímetros al tamaño final: nunca se dibuja grande y se reduce.
- Texto editable en SVG (svg.fonttype='none') y TrueType incrustada en PDF
  (pdf.fonttype=42).
"""
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

OKABE_ITO = ["#E69F00", "#56B4E9", "#009E73", "#F0E442", "#0072B2", "#D55E00", "#CC79A7"]
GRIS_FONDO = "#d4d4d4"
GRIS_OTROS = "#8c8c8c"
GRIS_SIN_DATO = "#e6e6e6"
# Perfil de impresión (solo matplotlib; la web tiene el suyo en `dibujo/web.py`).
# Comprobado a tamaño final (85 y 180 mm) en PDF y PNG: las aristas se ven.
PERFIL_IMPRESION = {
    "arista_fondo": {"color": "#c9c9c9", "grosor": 0.35, "alfa": 0.6},
    "arista_encendida": {"color": "#666666", "grosor": 0.5, "alfa": 0.9},
}
GRIS_SIN_CLASIFICAR = "#8f8f8f"   # autores encendidos solo con textos sin clasificar (triángulo pequeño)
ESCALA_SIN_CLASIFICAR = 0.5       # área relativa del triángulo frente al círculo del mismo nº de textos
COLOR_ARISTA = "#9e9e9e"
COLOR_TEXTO = "#222222"

MM_POR_PULGADA = 25.4


def mm_a_pulgadas(mm):
    return mm / MM_POR_PULGADA


def configurar_matplotlib(fuente="DejaVu Sans", tamano_letra=7):
    """Ajustes globales de matplotlib para impresión. Llamar antes de crear figuras."""
    plt.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": [fuente, "DejaVu Sans"],
        "font.size": tamano_letra,
        "axes.titlesize": tamano_letra + 1,
        "legend.fontsize": tamano_letra - 0.5,
        "svg.fonttype": "none",
        "svg.hashsalt": "hemerograph",  # ids internos del SVG estables entre ejecuciones
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "savefig.facecolor": "white",
        "figure.facecolor": "white",
        "axes.edgecolor": COLOR_TEXTO,
        "text.color": COLOR_TEXTO,
    })


def colores_por_grupo(grupos):
    """
    Asigna un color Okabe–Ito a cada grupo, en el orden dado (los primeros
    deben ser los mayores). Con más de 7 grupos, los siguientes van en gris
    (`GRIS_OTROS`): repetir colores haría que dos comunidades distintas
    parecieran la misma.
    """
    return {grupo: OKABE_ITO[k] if k < len(OKABE_ITO) else GRIS_OTROS for k, grupo in enumerate(grupos)}


def tamano_nodo(valores, maximo=None, minimo_pt2=1.2, maximo_pt2=28.0):
    """Área del marcador (pt²) proporcional a la raíz del valor, en un rango legible a tamaño de impresión."""
    import numpy as np
    valores = np.asarray(valores, dtype=float)
    tope = maximo if maximo is not None else (valores.max() if len(valores) else 1.0)
    tope = tope if tope > 0 else 1.0
    return minimo_pt2 + (maximo_pt2 - minimo_pt2) * np.sqrt(np.clip(valores, 0, None) / tope)


# Jerarquía de las revistas sobre el mapa.
COLOR_REVISTA_SELECCIONADA = "#222222"
GRIS_REVISTA = "#efefef"          # cuadrado de las demás revistas
BORDE_REVISTA = "#c4c4c4"
GRIS_NOMBRE_REVISTA = "#6f6f6f"   # nombre de las revistas cercanas (o de todas, sin selección)
ALFA_REVISTA_INACTIVA = 0.15      # revistas sin textos en el rango de años


def aclarar(color, factor=0.55):
    """Mezcla `color` con blanco (factor = proporción de blanco): el color claro de los encendidos no característicos."""
    from matplotlib.colors import to_hex, to_rgb
    r, g, b = to_rgb(color)
    return to_hex((r + (1 - r) * factor, g + (1 - g) * factor, b + (1 - b) * factor))


def tamano_revista(exclusivos, maximo, minimo_pt=4.0, maximo_pt=11.0):
    """
    Lado del cuadrado de una revista (en puntos) según su nº de autores
    exclusivos: escala acotada (raíz, entre `minimo_pt` y `maximo_pt`), para
    que una revista con cientos de exclusivos no tape el mapa.
    """
    import numpy as np
    valores = np.asarray(exclusivos, dtype=float)
    tope = maximo if maximo and maximo > 0 else 1.0
    return minimo_pt + (maximo_pt - minimo_pt) * np.sqrt(np.clip(valores, 0, None) / tope)
