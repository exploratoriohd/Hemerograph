# -*- coding: utf-8 -*-
"""
Espacio de autores: un único mapa de fondo, al estilo del Product Space
(Hidalgo et al., Science 2007), sobre el que se dibujan todas las vistas.

Subpaquetes:
- `mapa/`: proximidad entre autores, esqueleto, layout y comunidades. Se
  calcula una vez y se guarda en `mapa_coordenadas.csv`.
- `seleccion/`: criterios que deciden qué nodos se encienden (pendiente).
- `dibujo/`: estilo común y figuras.
- `exportar/`: guardado determinista de figuras (SVG/PDF/PNG).

Las funciones de `datos.py`, `mapa/` y `seleccion/` son puras (sin `st.*`).
"""
