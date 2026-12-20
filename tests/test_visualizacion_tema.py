# -*- coding: utf-8 -*-
"""Los gráficos de Plotly no fijan un fondo propio: siguen al tema (claro u oscuro) de Streamlit."""
from components.visualization import crear_grafico_pictograma


def test_pictograma_sin_fondo_propio():
    figura = crear_grafico_pictograma({"Textos": 950, "Autores": 420, "Revistas": 70}, escala=100)
    assert figura.layout.plot_bgcolor is None and figura.layout.paper_bgcolor is None
    # Puntos vacíos en gris semitransparente (visible sobre fondo claro y oscuro), sin borde blanco.
    colores = set(figura.data[-1].marker.color)   # la categoría menor tiene puntos vacíos
    assert "rgba(128,128,128,0.3)" in colores
    assert figura.data[0].marker.line.width == 0
