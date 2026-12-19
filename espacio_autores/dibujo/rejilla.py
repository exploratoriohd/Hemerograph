# -*- coding: utf-8 -*-
"""
Rejillas de paneles con medidas exactas en milímetros al tamaño final.

Todos los paneles de una figura tienen el mismo tamaño y los mismos límites
de datos (los del mapa completo), así que un autor ocupa el mismo lugar en
cada panel.
"""
import math

import matplotlib.pyplot as plt

from espacio_autores.dibujo.estilo import mm_a_pulgadas


def figura_paneles(n_paneles, columnas, ancho_mm, aspecto, alto_titulo_panel_mm=4.0, alto_leyenda_mm=0.0,
                   alto_titulo_mm=0.0, separacion_mm=2.0):
    """
    Returns:
        tuple: (figura, lista de ejes de panel, eje de leyenda o None)
    """
    columnas = max(1, min(columnas, n_paneles))
    filas = math.ceil(n_paneles / columnas)
    ancho_panel = (ancho_mm - separacion_mm * (columnas - 1)) / columnas
    alto_panel = ancho_panel * aspecto
    alto_fila = alto_titulo_panel_mm + alto_panel
    alto_total = alto_titulo_mm + filas * alto_fila + (filas - 1) * separacion_mm + alto_leyenda_mm
    figura = plt.figure(figsize=(mm_a_pulgadas(ancho_mm), mm_a_pulgadas(alto_total)))

    ejes = []
    for k in range(n_paneles):
        fila, columna = divmod(k, columnas)
        izquierda = columna * (ancho_panel + separacion_mm)
        arriba = alto_titulo_mm + fila * (alto_fila + separacion_mm) + alto_titulo_panel_mm
        abajo = alto_total - arriba - alto_panel
        ejes.append(figura.add_axes([izquierda / ancho_mm, abajo / alto_total, ancho_panel / ancho_mm, alto_panel / alto_total]))

    eje_leyenda = None
    if alto_leyenda_mm > 0:
        eje_leyenda = figura.add_axes([0, 0, 1, alto_leyenda_mm / alto_total])
        eje_leyenda.set_axis_off()
    return figura, ejes, eje_leyenda
