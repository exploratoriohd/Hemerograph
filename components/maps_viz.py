import pandas as pd
import plotly.express as px
import numpy as np

from components.visualization import aplicar_estilo_legible, construir_titulo_figura


def crear_mapa_coropletico(df_mapa, col_geocodigo, col_color, col_pais_hover, titulo, locationmode='ISO-3', usar_escala_log=False, hover_data_config=None, labels=None, subtitulo=None):
    """
    Crea un mapa coroplético interactivo, robusto y completo, con soporte para labels personalizados.

    Args:
        titulo (str): Título del mapa, o "" para no mostrar ninguno.
        subtitulo (str): Línea secundaria opcional, bajo el título.
    """
    if df_mapa.empty or col_geocodigo not in df_mapa.columns:
        return None
    
    df_para_graficar = df_mapa.copy()
    col_a_usar_para_color = col_color
    barra_color_titulo = "Valor"

    if usar_escala_log:
        col_a_usar_para_color = f"{col_color}_log"
        df_para_graficar[col_a_usar_para_color] = np.log1p(df_para_graficar[col_color])
        barra_color_titulo = "Valor (Escala Log)"
        if hover_data_config is None: hover_data_config = {}
        hover_data_config[col_a_usar_para_color] = False

    fig = px.choropleth(
        df_para_graficar,
        locations=col_geocodigo,
        locationmode=locationmode,
        color=col_a_usar_para_color,
        hover_name=col_pais_hover,
        hover_data=hover_data_config,
        color_continuous_scale=px.colors.sequential.YlGnBu,
        labels=labels if labels else {} # <-- Aplicamos los labels personalizados aquí
    )

    fig.update_geos(
        visible=False, resolution=50,
        showcountries=True, countrycolor="DimGray",
        showland=True, landcolor="lightgray",
        showocean=True, oceancolor="azure"
    )

    fig.update_layout(
        title=construir_titulo_figura(titulo, subtitulo),
        margin={"r":0,"t":40,"l":0,"b":0},
        coloraxis_colorbar=dict(title=barra_color_titulo)
    )
    return aplicar_estilo_legible(fig, margen_superior=40)
