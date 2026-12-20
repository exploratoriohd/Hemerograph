# -*- coding: utf-8 -*-
"""
Primitivas de dibujo sobre el mapa de fondo, compartidas por todas las figuras.

Cada capa lleva un `gid` legible (fondo, aristas, encendidos, etiquetas,
leyenda), que matplotlib escribe como `<g id="...">` en el SVG para poder
retocar la figura por capas en Inkscape.
"""
import numpy as np
from matplotlib.collections import LineCollection

from espacio_autores.dibujo.estilo import COLOR_ARISTA, COLOR_TEXTO, GRIS_FONDO

MARGEN = 0.03


def preparar_eje(eje, coordenadas):
    """Aspecto 1:1, sin ejes, límites comunes a todas las vistas del mismo mapa."""
    x, y = coordenadas["x"].to_numpy(), coordenadas["y"].to_numpy()
    ancho, alto = x.max() - x.min(), y.max() - y.min()
    eje.set_xlim(x.min() - MARGEN * ancho, x.max() + MARGEN * ancho)
    eje.set_ylim(y.min() - MARGEN * alto, y.max() + MARGEN * alto)
    eje.set_aspect("equal")
    eje.set_axis_off()


def relacion_aspecto(coordenadas):
    """alto / ancho del mapa, para dimensionar paneles sin deformarlo."""
    x, y = coordenadas["x"], coordenadas["y"]
    return float((y.max() - y.min()) / max(x.max() - x.min(), 1e-9))


def dibujar_aristas(eje, coordenadas, aristas, alfa=0.12, grosor=0.25, gid="aristas", color=COLOR_ARISTA, zorder=1, solo_entre=None):
    """Aristas del esqueleto; con `solo_entre` (conjunto de autores), solo las que unen a dos de ellos."""
    posicion = coordenadas.set_index("autor")[["x", "y"]]
    validas = aristas["autor_i"].isin(posicion.index) & aristas["autor_j"].isin(posicion.index)
    if solo_entre is not None:
        validas &= aristas["autor_i"].isin(solo_entre) & aristas["autor_j"].isin(solo_entre)
    origen = posicion.loc[aristas.loc[validas, "autor_i"]].to_numpy()
    destino = posicion.loc[aristas.loc[validas, "autor_j"]].to_numpy()
    segmentos = np.stack([origen, destino], axis=1)
    coleccion = LineCollection(segmentos.reshape(-1, 2, 2), colors=color, linewidths=grosor, alpha=alfa, zorder=zorder)
    coleccion.set_gid(gid)
    eje.add_collection(coleccion)
    return coleccion


def dibujar_nodos(eje, x, y, colores, tamanos, forma="relleno", gid="encendidos", zorder=3, borde="white", grosor_borde=0.25):
    """
    forma: 'relleno' (círculo relleno, con borde blanco fino), 'anillo'
    (círculo hueco con borde del color del grupo), 'punto' (punto pequeño
    sin borde) o 'rombo' (reservado para reproducciones).
    """
    if len(x) == 0:
        return None
    if forma == "anillo":
        coleccion = eje.scatter(x, y, s=tamanos, facecolors="none", edgecolors=colores, linewidths=0.6, zorder=zorder)
    elif forma == "punto":
        coleccion = eje.scatter(x, y, s=tamanos, c=colores, linewidths=0, zorder=zorder)
    elif forma == "rombo":
        coleccion = eje.scatter(x, y, s=tamanos, c=colores, marker="D", edgecolors=borde, linewidths=grosor_borde, zorder=zorder)
    else:
        coleccion = eje.scatter(x, y, s=tamanos, c=colores, edgecolors=borde, linewidths=grosor_borde, zorder=zorder)
    coleccion.set_gid(gid)
    return coleccion


def dibujar_fondo(eje, coordenadas, tamano=0.8, color=GRIS_FONDO, gid="fondo"):
    """Todos los nodos del mapa como puntos gris claro pequeños."""
    return dibujar_nodos(eje, coordenadas["x"], coordenadas["y"], color, tamano, forma="punto", gid=gid, zorder=2)


def texto_con_halo(eje, x, y, texto, tamano=None, peso="normal", gid=None, **kwargs):
    """
    Rótulo legible sobre los nodos. El "halo" es un recuadro blanco
    semitransparente, no un path effect: con path effects matplotlib convierte
    el texto en trazados y deja de ser editable en el SVG y de llevar la fuente
    incrustada en el PDF.
    """
    artista = eje.text(
        x, y, texto, fontsize=tamano, fontweight=peso, color=COLOR_TEXTO, ha="center", va="center", zorder=6,
        bbox=dict(boxstyle="round,pad=0.1", facecolor="white", edgecolor="none", alpha=0.7), **kwargs,
    )
    if gid:
        artista.set_gid(gid)
    return artista


def rotular_grupos(eje, coordenadas, columna, etiquetas=None, tamano=None, minimo=1, gid="etiquetas"):
    """Rótulo directo de cada grupo en la mediana de las posiciones de sus nodos."""
    artistas = []
    for grupo, filas in coordenadas.groupby(columna, sort=True):
        if len(filas) < minimo:
            continue
        texto = etiquetas.get(grupo, str(grupo)) if etiquetas else str(grupo)
        artistas.append(texto_con_halo(eje, filas["x"].median(), filas["y"].median(), texto, tamano=tamano, peso="bold"))
    for k, artista in enumerate(artistas):
        artista.set_gid(f"{gid}-{k}")  # ids únicos en el SVG
    return artistas
