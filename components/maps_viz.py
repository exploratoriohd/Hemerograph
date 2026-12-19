# -*- coding: utf-8 -*-
"""
Construcción de figuras geográficas (mapas coropléticos y de burbujas) a
partir de DataFrames ya procesados por `components/maps.py`. Sin lógica de
negocio: solo dibuja.
"""
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from components.visualization import aplicar_estilo_legible, construir_titulo_figura

PALETA_SECUENCIAL = px.colors.sequential.YlGnBu
COLOR_DESTACADO_CLARO = '#8a8a8a'
COLOR_DESTACADO_OSCURO = '#aaaaaa'


def _resolver_tema(tema=None):
    """Tema activo ('light'/'dark'): el parámetro explícito gana; si no se da, se lee de la config de Streamlit."""
    if tema in ('light', 'dark'):
        return tema
    try:
        return st.get_option('theme.base') or 'light'
    except Exception:
        return 'light'


def _configurar_geos(fig, proyeccion='natural earth', encuadre='mundo', ubicaciones=None, tema=None):
    """Aplica una configuración geográfica consistente (proyección, encuadre, colores legibles en claro/oscuro)."""
    if _resolver_tema(tema) == 'dark':
        color_tierra, color_frontera = '#3f3f3f', '#8a8a8a'
    else:
        color_tierra, color_frontera = '#d9d9d9', '#999999'

    fig.update_geos(
        projection_type=proyeccion,
        showcountries=True, countrycolor=color_frontera,
        showland=True, landcolor=color_tierra,
        showocean=False,
        bgcolor='rgba(0,0,0,0)',
        lataxis_range=[-58, 78],
        visible=False, resolution=50,
    )
    if encuadre == 'americas_europa':
        fig.update_geos(lonaxis_range=[-130, 60])
    elif encuadre == 'auto' and ubicaciones:
        fig.update_geos(fitbounds='locations')

    fig.update_layout(paper_bgcolor='rgba(0,0,0,0)', plot_bgcolor='rgba(0,0,0,0)', separators=',.')
    return fig


def _etiquetas_bins(bins):
    """
    Etiquetas legibles para `bins` (lista de arranques de categoría): el
    último valor queda abierto. P. ej. [1, 2, 6, 21, 101] ->
    ['1', '2–5', '6–20', '21–100', '>100'].
    """
    etiquetas = []
    for i, inicio in enumerate(bins):
        if i < len(bins) - 1:
            fin = bins[i + 1] - 1
            etiquetas.append(str(inicio) if fin == inicio else f"{inicio}–{fin}")
        else:
            etiquetas.append(f">{inicio - 1}")
    return etiquetas


def _ticks_escala_log(serie_valores):
    """tickvals/ticktext para una escala log10, con el valor real (separador de miles con punto) en cada marca."""
    maximo = serie_valores.max() if len(serie_valores) else 1
    exponente_max = max(1, int(np.ceil(np.log10(max(maximo, 1)))))
    tickvals = list(range(0, exponente_max + 1))
    ticktext = [f"{10 ** v:,.0f}".replace(',', '.') for v in tickvals]
    return tickvals, ticktext


def _construir_hovertemplate(col_pais_hover, col_valor, nombre_metrica, columnas_hover_extra, col_porcentaje):
    """Hovertemplate con el país en negrita, el valor con separador de miles y, si se pasa, el porcentaje del total."""
    hovertemplate = '<b>%{customdata[0]}</b><br>' + f"{nombre_metrica}: " + '%{customdata[1]:,.0f}'
    indice = 2
    for etiqueta, _ in columnas_hover_extra:
        hovertemplate += f"<br>{etiqueta}: " + f"%{{customdata[{indice}]}}"
        indice += 1
    if col_porcentaje:
        hovertemplate += '<br>%{customdata[' + str(indice) + ']:.1f}% del total'
    hovertemplate += '<extra></extra>'
    return hovertemplate


def _columnas_custom_data(col_pais_hover, col_color, columnas_hover_extra, col_porcentaje):
    columnas = [col_pais_hover, col_color] + [col for _, col in columnas_hover_extra]
    if col_porcentaje:
        columnas = columnas + [col_porcentaje]
    return columnas


def crear_mapa_coropletico(df_mapa, col_geocodigo, col_color, col_pais_hover, titulo, locationmode='ISO-3',
                            usar_escala_log=False, labels=None, subtitulo=None,
                            proyeccion='natural earth', encuadre='mundo', tema=None, bins=None,
                            pais_destacado=None, col_porcentaje=None, columnas_hover_extra=None,
                            mapa_color_categorico=None, col_valor_hover=None):
    """
    Mapa coroplético interactivo.

    Args:
        titulo, subtitulo (str): título y línea secundaria, o "" para omitir.
        usar_escala_log (bool): colorea con log10(valor) pero muestra en la
            barra de color los valores reales (1, 10, 100, 1.000...).
        bins (list[int]): si se da, el color pasa a categórico ordenado por
            intervalos (ver `_etiquetas_bins`); tiene prioridad sobre
            `usar_escala_log`.
        proyeccion (str): `projection_type` de Plotly (p. ej. "natural earth").
        encuadre (str): "mundo" (recorta la Antártida), "americas_europa"
            (recorta longitudes) o "auto" (ajusta a los países con datos).
        tema (str): "light"/"dark"; por defecto se lee de Streamlit.
        pais_destacado (str): código ISO3 a pintar en gris y excluir de la
            escala de color, con su valor en una anotación aparte.
        col_porcentaje (str): columna opcional con el % del total, para el hover.
        columnas_hover_extra (list[tuple[str, str]]): pares (etiqueta, columna)
            adicionales a mostrar en el hover, en orden.
        mapa_color_categorico (dict): si se da, `col_color` se trata como
            categórico (p. ej. una región) y se colorea con estos colores
            fijos {categoría: color}, en vez de con una escala continua. La
            intensidad del color ya no representa ningún total agregado.
        col_valor_hover (str): columna numérica a mostrar en el hover como
            "valor" (por defecto, `col_color`). Útil junto con
            `mapa_color_categorico`, donde `col_color` ya no es numérica.

    Returns:
        plotly.graph_objs._figure.Figure, o None si no hay datos.
    """
    if df_mapa.empty or col_geocodigo not in df_mapa.columns:
        return None

    labels = labels or {}
    columnas_hover_extra = columnas_hover_extra or []
    col_valor_hover = col_valor_hover or col_color
    nombre_metrica = labels.get(col_valor_hover, col_valor_hover)

    df_para_graficar = df_mapa.copy()
    df_destacado = pd.DataFrame()
    if pais_destacado:
        es_destacado = df_para_graficar[col_geocodigo] == pais_destacado
        df_destacado = df_para_graficar[es_destacado].copy()
        df_para_graficar = df_para_graficar[~es_destacado].copy()

    columnas_custom_data = _columnas_custom_data(col_pais_hover, col_valor_hover, columnas_hover_extra, col_porcentaje)
    col_a_usar_para_color = col_color
    barra_color_titulo = nombre_metrica
    tickvals = ticktext = None

    if mapa_color_categorico:
        categorias = list(mapa_color_categorico.keys())
        fig = px.choropleth(
            df_para_graficar, locations=col_geocodigo, locationmode=locationmode,
            color=col_color, category_orders={col_color: categorias},
            color_discrete_map=mapa_color_categorico, custom_data=columnas_custom_data,
        )
    elif bins:
        col_a_usar_para_color = f'{col_color}_bin'
        etiquetas = _etiquetas_bins(bins)
        df_para_graficar[col_a_usar_para_color] = pd.cut(
            df_para_graficar[col_color], bins=list(bins) + [np.inf], right=False, labels=etiquetas, ordered=True,
        )
        paleta = px.colors.sample_colorscale('YlGnBu', [i / max(len(etiquetas) - 1, 1) for i in range(len(etiquetas))])
        fig = px.choropleth(
            df_para_graficar, locations=col_geocodigo, locationmode=locationmode,
            color=col_a_usar_para_color, category_orders={col_a_usar_para_color: etiquetas},
            color_discrete_sequence=paleta, custom_data=columnas_custom_data,
        )
    else:
        if usar_escala_log:
            col_a_usar_para_color = f'{col_color}_log'
            df_para_graficar[col_a_usar_para_color] = np.log10(df_para_graficar[col_color].clip(lower=1))
            tickvals, ticktext = _ticks_escala_log(df_para_graficar[col_color])
            barra_color_titulo = f"{nombre_metrica} (escala log.)"

        fig = px.choropleth(
            df_para_graficar, locations=col_geocodigo, locationmode=locationmode,
            color=col_a_usar_para_color, color_continuous_scale=PALETA_SECUENCIAL,
            custom_data=columnas_custom_data,
        )

    fig.update_traces(
        selector=dict(type='choropleth'),
        hovertemplate=_construir_hovertemplate(col_pais_hover, col_valor_hover, nombre_metrica, columnas_hover_extra, col_porcentaje),
    )

    _configurar_geos(fig, proyeccion=proyeccion, encuadre=encuadre, ubicaciones=df_para_graficar[col_geocodigo].tolist(), tema=tema)

    if not df_destacado.empty:
        color_destacado = COLOR_DESTACADO_OSCURO if _resolver_tema(tema) == 'dark' else COLOR_DESTACADO_CLARO
        fig.add_trace(go.Choropleth(
            locations=df_destacado[col_geocodigo], locationmode=locationmode,
            z=[1] * len(df_destacado), showscale=False,
            colorscale=[[0, color_destacado], [1, color_destacado]],
            marker_line_color='#333333', marker_line_width=1.5,
            customdata=df_destacado[[col_pais_hover, col_valor_hover]].to_numpy(),
            hovertemplate='<b>%{customdata[0]}</b> (país destacado)<br>' + f"{nombre_metrica}: " + '%{customdata[1]:,.0f}<extra></extra>',
        ))
        fila_destacada = df_destacado.iloc[0]
        valor_formateado = f"{fila_destacada[col_valor_hover]:,.0f}".replace(',', '.')
        fig.add_annotation(
            text=f"<b>{fila_destacada[col_pais_hover]}</b> (destacado): {valor_formateado}",
            x=0.02, y=0.02, xref='paper', yref='paper', xanchor='left', yanchor='bottom',
            showarrow=False, font=dict(size=11, color='#555'), bgcolor='rgba(255,255,255,0.7)',
        )

    if mapa_color_categorico or bins:
        fig.update_layout(legend_title=labels.get(col_color, col_color) if mapa_color_categorico else barra_color_titulo)
    elif usar_escala_log:
        fig.update_layout(coloraxis_colorbar=dict(title=barra_color_titulo, tickvals=tickvals, ticktext=ticktext))
    else:
        fig.update_layout(coloraxis_colorbar=dict(title=barra_color_titulo))

    fig.update_layout(title=construir_titulo_figura(titulo, subtitulo), margin={'r': 0, 't': 40, 'l': 0, 'b': 0})
    return aplicar_estilo_legible(fig, margen_superior=40)


def crear_mapa_burbujas(df_mapa, col_geocodigo, col_color, col_pais_hover, titulo, locationmode='ISO-3',
                         labels=None, subtitulo=None, size_max=40, proyeccion='natural earth', encuadre='mundo',
                         tema=None, col_porcentaje=None, columnas_hover_extra=None):
    """
    Mapa de burbujas: mismo encuadre/estilo geográfico que `crear_mapa_coropletico`,
    pero el valor se representa con el tamaño (área) de cada burbuja en vez de
    con el color de relleno del país.
    """
    if df_mapa.empty or col_geocodigo not in df_mapa.columns:
        return None

    labels = labels or {}
    columnas_hover_extra = columnas_hover_extra or []
    nombre_metrica = labels.get(col_color, col_color)
    columnas_custom_data = _columnas_custom_data(col_pais_hover, col_color, columnas_hover_extra, col_porcentaje)

    fig = px.scatter_geo(
        df_mapa, locations=col_geocodigo, locationmode=locationmode,
        size=col_color, color=col_color, size_max=size_max,
        color_continuous_scale=PALETA_SECUENCIAL, custom_data=columnas_custom_data,
    )
    fig.update_traces(
        selector=dict(type='scattergeo'),
        marker=dict(line=dict(width=0.5, color='#555555')),
        hovertemplate=_construir_hovertemplate(col_pais_hover, col_color, nombre_metrica, columnas_hover_extra, col_porcentaje),
    )
    _configurar_geos(fig, proyeccion=proyeccion, encuadre=encuadre, ubicaciones=df_mapa[col_geocodigo].tolist(), tema=tema)
    fig.update_layout(
        title=construir_titulo_figura(titulo, subtitulo),
        margin={'r': 0, 't': 40, 'l': 0, 'b': 0},
        coloraxis_colorbar=dict(title=nombre_metrica),
    )
    return aplicar_estilo_legible(fig, margen_superior=40)
