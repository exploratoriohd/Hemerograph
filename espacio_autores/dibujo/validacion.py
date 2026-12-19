# -*- coding: utf-8 -*-
"""
Figuras de validación del mapa de fondo: el mismo mapa coloreado por
comunidad, por país del autor y por década de primera publicación, y la
comparación entre dos versiones del mapa (p. ej. solo no-traducciones frente
a todos los textos).

Solo construyen figuras a partir de mapas ya calculados (sin lógica de negocio).
"""
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib import colormaps
from matplotlib.lines import Line2D

from espacio_autores.dibujo.estilo import (
    COLOR_TEXTO, GRIS_OTROS, GRIS_SIN_DATO, colores_por_grupo, mm_a_pulgadas, tamano_nodo,
)
from espacio_autores.dibujo.mapa_base import (
    dibujar_aristas, dibujar_nodos, preparar_eje, relacion_aspecto, rotular_grupos,
)
from espacio_autores.mapa.construir import POSICION_TRADUCCION

ALTO_LEYENDA_MM = 17
ALTO_TITULO_MM = 5
SEPARACION_MM = 3


def _rejilla(ancho_mm, n_paneles, aspecto, con_leyenda=True, titulo=False):
    """Figura con `n_paneles` ejes del mismo tamaño en una fila, posiciones en mm exactos."""
    ancho_panel = (ancho_mm - SEPARACION_MM * (n_paneles - 1)) / n_paneles
    alto_mapa = ancho_panel * aspecto
    alto_total = alto_mapa + (ALTO_LEYENDA_MM if con_leyenda else 0) + (ALTO_TITULO_MM if titulo else 0) + ALTO_TITULO_MM
    figura = plt.figure(figsize=(mm_a_pulgadas(ancho_mm), mm_a_pulgadas(alto_total)))
    ejes = []
    for k in range(n_paneles):
        izquierda = k * (ancho_panel + SEPARACION_MM)
        abajo = ALTO_LEYENDA_MM if con_leyenda else 0
        ejes.append(figura.add_axes([
            izquierda / ancho_mm, abajo / alto_total, ancho_panel / ancho_mm, alto_mapa / alto_total,
        ]))
    return figura, ejes, alto_total


def _dibujar_coloreado(eje, coordenadas, aristas, colores, titulo):
    preparar_eje(eje, coordenadas)
    dibujar_aristas(eje, coordenadas, aristas, alfa=0.10, grosor=0.2)
    orden = coordenadas.assign(_c=colores).sort_values("textos", ascending=False, kind="mergesort")
    tamanos = tamano_nodo(orden["textos"], maximo=coordenadas["textos"].max(), minimo_pt2=0.6, maximo_pt2=14)
    en_layout = (orden["posicion"] != POSICION_TRADUCCION).to_numpy()
    dibujar_nodos(eje, orden.loc[en_layout, "x"], orden.loc[en_layout, "y"], orden.loc[en_layout, "_c"].tolist(),
                  tamanos[en_layout], forma="relleno", gid="encendidos", grosor_borde=0.15)
    dibujar_nodos(eje, orden.loc[~en_layout, "x"], orden.loc[~en_layout, "y"], orden.loc[~en_layout, "_c"].tolist(),
                  tamanos[~en_layout], forma="anillo", gid="colocados-por-traduccion", zorder=4)
    eje.set_title(titulo, loc="left", pad=2, fontweight="bold")


def _leyenda(eje, entradas, columnas=3, anillo=False):
    manejadores = [Line2D([], [], marker="o", linestyle="", markersize=4, markerfacecolor=color,
                          markeredgecolor="white", markeredgewidth=0.3, label=texto) for texto, color in entradas]
    if anillo:
        manejadores.append(Line2D([], [], marker="o", linestyle="", markersize=4, markerfacecolor="none",
                                  markeredgecolor=GRIS_OTROS, markeredgewidth=0.6, label="Solo traducido (no influye en el layout)"))
    leyenda = eje.legend(handles=manejadores, loc="upper left", bbox_to_anchor=(0, -0.01), ncol=columnas,
                         frameon=False, handletextpad=0.2, columnspacing=0.8, borderaxespad=0, labelspacing=0.3)
    leyenda.set_gid("leyenda")
    return leyenda


def colores_comunidad(coordenadas):
    grupos = sorted(coordenadas["comunidad"].unique())
    mapa = colores_por_grupo(grupos)
    return coordenadas["comunidad"].map(mapa).tolist(), mapa


def colores_pais(coordenadas, max_paises=7, nombres=None):
    en_mapa = coordenadas[coordenadas["posicion"] != POSICION_TRADUCCION]
    conteo = en_mapa["pais_autor"].dropna().value_counts()
    conteo = conteo.sort_index().sort_values(ascending=False, kind="mergesort")
    principales = list(conteo.index[:max_paises])
    mapa = colores_por_grupo(principales)
    colores = [mapa.get(p, GRIS_SIN_DATO if pd.isna(p) else GRIS_OTROS) for p in coordenadas["pais_autor"]]
    nombre = (lambda iso: nombres.get(iso, iso)) if nombres else (lambda iso: iso)
    entradas = [(nombre(p), mapa[p]) for p in principales] + [("Otros países", GRIS_OTROS), ("Sin país", GRIS_SIN_DATO)]
    return colores, entradas


def colores_decada(coordenadas):
    decadas = sorted(int(d) for d in coordenadas["decada_primera"].dropna().unique())
    paleta = colormaps["viridis"]
    mapa = {d: paleta(k / max(len(decadas) - 1, 1)) for k, d in enumerate(decadas)}
    colores = [mapa.get(int(d), GRIS_SIN_DATO) if pd.notna(d) else GRIS_SIN_DATO for d in coordenadas["decada_primera"]]
    return colores, [(f"{d}s", mapa[d]) for d in decadas]


def figura_validacion(mapa, ancho_mm=180, titulo=None, max_paises=7, nombres_pais=None):
    """Tres paneles del mismo mapa: comunidad, país del autor, década de primera publicación."""
    coordenadas, aristas = mapa.coordenadas, mapa.aristas
    figura, ejes, _ = _rejilla(ancho_mm, 3, relacion_aspecto(coordenadas), titulo=bool(titulo))

    colores, mapa_colores = colores_comunidad(coordenadas)
    _dibujar_coloreado(ejes[0], coordenadas, aristas, colores, "a) Comunidad")
    etiquetas = {c: f"C{c + 1}" for c in mapa_colores}
    rotular_grupos(ejes[0], coordenadas[coordenadas["posicion"] != POSICION_TRADUCCION], "comunidad", etiquetas, minimo=10)
    n_com = len(mapa_colores)
    ejes[0].text(0, -0.03, f"{n_com} comunidades · Q = {mapa.informe.get('modularidad_Q', float('nan')):.3f}\n"
                 f"{mapa.informe.get('autores_layout', 0)} autores en el layout · {mapa.informe.get('aristas_esqueleto', 0)} aristas",
                 transform=ejes[0].transAxes, va="top", ha="left", color=COLOR_TEXTO)
    if (coordenadas["posicion"] == POSICION_TRADUCCION).any():
        _leyenda(ejes[0], [], columnas=1, anillo=True).set_bbox_to_anchor((0, -0.22), transform=ejes[0].transAxes)

    colores, entradas = colores_pais(coordenadas, max_paises, nombres_pais)
    _dibujar_coloreado(ejes[1], coordenadas, aristas, colores, "b) País del autor")
    _leyenda(ejes[1], entradas, columnas=3)

    colores, entradas = colores_decada(coordenadas)
    _dibujar_coloreado(ejes[2], coordenadas, aristas, colores, "c) Década de primera publicación")
    _leyenda(ejes[2], entradas, columnas=4)

    if titulo:
        figura.suptitle(titulo, x=0.0, ha="left", y=0.995, va="top", fontweight="bold")
    return figura


def figura_comparacion(mapa_a, mapa_b, etiqueta_a, etiqueta_b, ancho_mm=180):
    """
    a) mapa A con sus comunidades; b) mapa B con las comunidades de A (mismos
    colores; gris = autores que no están en A); c) mapa B con sus propias
    comunidades. Si las regiones se conservan, b) se ve como a) reordenado.
    """
    coords_a, coords_b = mapa_a.coordenadas, mapa_b.coordenadas
    aspecto = max(relacion_aspecto(coords_a), relacion_aspecto(coords_b))
    figura, ejes, _ = _rejilla(ancho_mm, 3, aspecto, con_leyenda=False)
    colores_a, mapa_colores = colores_comunidad(coords_a)
    _dibujar_coloreado(ejes[0], coords_a, mapa_a.aristas, colores_a, f"a) {etiqueta_a}")

    comunidad_a = coords_a.set_index("autor")["comunidad"]
    colores_b = [mapa_colores.get(comunidad_a.get(autor), GRIS_SIN_DATO) if autor in comunidad_a.index else GRIS_SIN_DATO
                 for autor in coords_b["autor"]]
    _dibujar_coloreado(ejes[1], coords_b, mapa_b.aristas, colores_b, f"b) {etiqueta_b} (com. de a)")
    colores_b_propios, _ = colores_comunidad(coords_b)
    _dibujar_coloreado(ejes[2], coords_b, mapa_b.aristas, colores_b_propios, f"c) {etiqueta_b} (com. propias)")
    return figura
