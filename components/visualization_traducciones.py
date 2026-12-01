# -*- coding: utf-8 -*-
"""
Construcción del diagrama aluvial (conjuntos paralelos, go.Parcats) de
traducciones: Lengua original -> [Autor] -> Mediación -> Revista.

Sin lógica de negocio: recibe la tabla ya agregada por
components/data_processing_traducciones.py y solo dibuja.
"""
import plotly.graph_objects as go

from components.visualization import FUENTE_STREAMLIT, PALETA_CATEGORICA_STREAMLIT, construir_titulo_figura

# Etiquetas que siempre van al final del orden de categorías dentro de su
# columna, sin importar su volumen (coinciden con las que usa
# components/data_processing_traducciones.py para agrupar/clasificar).
ETIQUETAS_AL_FINAL = [
    'Otros autores', 'Otros traductores', 'Otras revistas',
    'Anónimo', 'Anónimo o sin dato', 'No declarada',
]

COLOR_NO_DECLARADA = '#999999'
COLOR_ATENUADO = 'rgba(200, 200, 200, 0.35)'


def _orden_categorias(serie_valores, serie_peso):
    """
    Ordena las categorías únicas de una dimensión por volumen (peso total)
    descendente, salvo las que están en `ETIQUETAS_AL_FINAL`, que van al
    final en ese orden fijo (sin importar cuánto volumen tengan).
    """
    peso_por_categoria = serie_peso.groupby(serie_valores).sum().sort_values(ascending=False)
    categorias_normales = [c for c in peso_por_categoria.index if c not in ETIQUETAS_AL_FINAL]
    categorias_al_final = [c for c in ETIQUETAS_AL_FINAL if c in peso_por_categoria.index]
    return categorias_normales + categorias_al_final


def _construir_colorscale_discreto(categorias, paleta, color_no_declarada=COLOR_NO_DECLARADA):
    """
    Construye un colorscale "escalonado" de Plotly (cada entero mapea a un
    único color sólido) para colorear las bandas del aluvial por una
    dimensión categórica (Parcats no tiene un parámetro "color por
    categoría" nativo como px.*; esto es la técnica estándar para lograrlo
    con `line.color` numérico + `line.colorscale`).

    Args:
        categorias (list): Categorías en el orden en que reciben color.
        paleta (list[str]): Colores hex a asignar en orden (se recicla si
                             hay más categorías que colores).
        color_no_declarada (str): Color fijo para la categoría 'No declarada'.

    Returns:
        tuple: (mapa_codigo {categoria: int}, colorscale [[pos, color], ...])
    """
    n = len(categorias)
    mapa_codigo = {cat: i for i, cat in enumerate(categorias)}
    colorscale = []
    for i, cat in enumerate(categorias):
        color = color_no_declarada if cat == 'No declarada' else paleta[i % len(paleta)]
        colorscale.append([i / n, color])
        colorscale.append([(i + 1) / n, color])
    return mapa_codigo, colorscale


def crear_grafico_aluvial_traducciones(
    df_aluvial,
    columnas_dimension,
    col_peso='n',
    col_color_por='Lengua original',
    paleta=None,
    resaltar_valor=None,
    titulo="Circuitos de mediación de las traducciones",
    subtitulo="Barra: combinación real de valores (lengua, mediación y revista) · "
              "Color: lengua original · Fuente: elaboración con Hemerograph",
    nota_pie="El grosor indica el número de traducciones publicadas en el periodo y la selección filtrados.",
):
    """
    Crea el diagrama aluvial (conjuntos paralelos) de traducciones a partir
    de la tabla ya agregada por `preparar_datos_aluvial`.

    Args:
        df_aluvial (pd.DataFrame): Salida de `preparar_datos_aluvial`, con
                                    las columnas de `columnas_dimension`,
                                    `col_peso` y `col_color_por`.
        columnas_dimension (list[str]): Columnas a usar como ejes del
            diagrama, en orden (p. ej. ['Lengua original', 'Autor',
            'Mediación', 'Revista'], o sin 'Autor' para la vista "Circuito").
        col_peso (str): Columna con el peso de cada combinación (nº de
                         traducciones, entero o fraccional).
        col_color_por (str): Columna que determina el color de cada banda
                              (debe estar en `columnas_dimension`).
        paleta (list[str]): Colores hex para las categorías de `col_color_por`
                             (por defecto, la paleta categórica del proyecto).
        resaltar_valor: Si se da, las bandas de `col_color_por` distintas de
                        este valor se atenúan (gris semitransparente).
        titulo, subtitulo (str): Título principal y leyenda de lectura.
        nota_pie (str): Nota fija mostrada bajo la figura (como anotación).

    Returns:
        plotly.graph_objs._figure.Figure: La figura de Plotly, o None si no
                                           hay datos.
    """
    if df_aluvial.empty or col_color_por not in columnas_dimension:
        return None

    if paleta is None:
        paleta = PALETA_CATEGORICA_STREAMLIT

    peso = df_aluvial[col_peso]

    # --- Dimensiones (una por columna), categorías ordenadas por volumen ---
    dimensiones = []
    for col in columnas_dimension:
        orden = _orden_categorias(df_aluvial[col], peso)
        dimensiones.append(go.parcats.Dimension(
            values=df_aluvial[col], label=col, categoryarray=orden,
        ))

    # --- Color de las bandas por `col_color_por`, constante en todo el diagrama ---
    orden_color = _orden_categorias(df_aluvial[col_color_por], peso)
    mapa_codigo, colorscale = _construir_colorscale_discreto(orden_color, paleta)
    codigos_por_fila = df_aluvial[col_color_por].map(mapa_codigo)

    if resaltar_valor is not None and resaltar_valor in orden_color:
        # Reconstruir el colorscale dejando solo `resaltar_valor` con su
        # color real; el resto pasa a un gris semitransparente (atenuado).
        colorscale = []
        n_cat = len(orden_color)
        for i, cat in enumerate(orden_color):
            if cat == resaltar_valor:
                color = COLOR_NO_DECLARADA if cat == 'No declarada' else paleta[i % len(paleta)]
            else:
                color = COLOR_ATENUADO
            colorscale.append([i / n_cat, color])
            colorscale.append([(i + 1) / n_cat, color])

    fig = go.Figure(go.Parcats(
        dimensions=dimensiones,
        counts=peso,
        line=dict(
            color=codigos_por_fila,
            colorscale=colorscale,
            cmin=0, cmax=len(orden_color),
            shape='hspline',
        ),
        hoveron='color',
        hovertemplate=(
            "Traducciones: %{count:.0f}<br>"
            "Porcentaje del total filtrado: %{probability:.1%}"
            "<extra></extra>"
        ),
    ))

    altura = max(420, 32 * max(len(_orden_categorias(df_aluvial[c], peso)) for c in columnas_dimension) + 180)

    fig.update_layout(
        title=construir_titulo_figura(titulo, subtitulo, x=0, xanchor='left', font=dict(size=17)),
        height=altura,
        margin=dict(l=80, r=80, t=110, b=70),
        font=dict(family=FUENTE_STREAMLIT, size=12.5, color='#222'),
    )

    fig.add_annotation(
        text=nota_pie, x=0, y=-0.12, xref='paper', yref='paper',
        xanchor='left', yanchor='top', showarrow=False,
        font=dict(size=10.5, color='#666'),
    )

    return fig
