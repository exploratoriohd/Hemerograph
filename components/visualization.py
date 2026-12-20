import math
import os
import shutil
import tempfile
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st


# Fuente por defecto de la interfaz de Streamlit (tema claro estándar). Se fija
# explícitamente aquí, en vez de heredarla del navegador, para que la versión
# interactiva y la exportada usen exactamente la misma familia tipográfica.
FUENTE_STREAMLIT = '"Source Sans Pro", sans-serif'

# Paleta categórica real que el frontend de Streamlit usa para pintar series
# discretas en gráficos Plotly con tema claro (extraída de su tema de diseño:
# blue80, blue40, red80, red40, blueGreen80, green40, orange80, orange50,
# purple80, gray40). Streamlit solo aplica esta sustitución dentro de su propio
# navegador; para que la imagen exportada se vea igual hay que aplicarla también
# antes de exportar (ver `corregir_colores_placeholder_streamlit`).
PALETA_CATEGORICA_STREAMLIT = [
    "#0068c9", "#83c9ff", "#ff2b2b", "#ffabab", "#29b09d",
    "#7defa1", "#ff8700", "#ffd16a", "#6d3fc0", "#d5dae5",
]


# Opacidad de las barras NO resaltadas cuando hay un elemento resaltado. Se
# resalta atenuando el resto en vez de cambiar el color del elegido: así el
# color conserva su significado (p. ej. la tipología en barras apiladas) y el
# resaltado funciona igual en gráficos de un solo color y de varios.
OPACIDAD_NO_RESALTADO = 0.25

# Color de sombreado para los huecos del corpus (periodos sin ninguna revista
# activa), compartido entre la cronología de revistas y cualquier otro
# gráfico temporal que quiera señalar los mismos huecos (p. ej. evolución de
# tipologías por año).
COLOR_HUECO_CORPUS = '#f3efe6'


def construir_titulo_figura(titulo, subtitulo=None, fuente_texto=None, color_subtitulo='#666', **extra_font):
    """
    Combina título y subtítulo (y una fuente/crédito opcional) en el dict
    que espera `fig.update_layout(title=...)`, con el subtítulo como segunda
    línea más pequeña y gris -- el mismo patrón visual que ya usaban la
    cronología de revistas y el diagrama aluvial de traducciones, ahora
    centralizado para que cualquier gráfico lo use. Si no hay nada que
    mostrar (el usuario quitó título y subtítulo), el texto queda vacío y
    Plotly no reserva espacio para un título.

    Args:
        titulo (str): Título principal, o "" para no mostrar ninguno.
        subtitulo (str): Línea secundaria opcional.
        fuente_texto (str): Crédito/fuente opcional, se agrega al final del subtítulo.
        color_subtitulo (str): Color del subtítulo/fuente.
        **extra_font: Otros atributos de `layout.title` (p. ej. `x`, `xanchor`, `font`).

    Returns:
        dict: Listo para pasar directamente a `fig.update_layout(title=...)`.
    """
    texto_fuente = f" · {fuente_texto}" if fuente_texto else ""
    texto_secundario = f"{subtitulo or ''}{texto_fuente}"
    texto = titulo or ""
    if texto_secundario:
        etiqueta_secundaria = f"<sup style='color:{color_subtitulo}'>{texto_secundario}</sup>"
        texto = f"{texto}<br>{etiqueta_secundaria}" if texto else etiqueta_secundaria
    return dict(text=texto, **extra_font)


def widget_editor_titulo(clave, titulo_auto, subtitulo_auto=""):
    """
    Control opcional, replegado en un expander, para personalizar (o quitar)
    el título y subtítulo de un gráfico sin perder el título automático que
    la vista ya calcula según los filtros/selecciones activas: por defecto
    (casilla sin marcar) se sigue usando ese título automático exactamente
    como hasta ahora. Solo si el usuario marca la casilla puede escribir su
    propio texto -- y, si lo deja vacío, el título o subtítulo correspondiente
    se oculta por completo.

    Nota: al marcar la casilla, el texto se "congela" en lo que el título
    automático decía en ese momento; si luego cambian los filtros, el título
    personalizado ya no se actualiza solo (es la contrapartida esperada de
    tomar control manual del texto). Desmarcar la casilla vuelve a seguir el
    título automático en vivo.

    Args:
        clave (str): Identificador único del gráfico (reutilizar el mismo
                      `clave` que ya se usa para las descargas de ese gráfico).
        titulo_auto (str): Título que se usaría si no se personaliza nada.
        subtitulo_auto (str): Subtítulo automático, o "" si el gráfico no tiene.

    Returns:
        tuple[str, str]: (titulo, subtitulo) a pasar a la función de gráfico.
    """
    with st.expander("✏️ Personalizar título"):
        personalizar = st.checkbox(
            "Personalizar título y subtítulo de este gráfico",
            value=False, key=f"chk_personalizar_titulo_{clave}",
        )
        if not personalizar:
            resumen = f"Automático: _{titulo_auto}_"
            if subtitulo_auto:
                resumen += f" — _{subtitulo_auto}_"
            st.caption(resumen)
            return titulo_auto, subtitulo_auto

        titulo = st.text_input(
            "Título (déjalo vacío para quitarlo)",
            value=titulo_auto, key=f"input_titulo_{clave}",
        )
        subtitulo = st.text_input(
            "Subtítulo (déjalo vacío para quitarlo)",
            value=subtitulo_auto, key=f"input_subtitulo_{clave}",
        )
        return titulo, subtitulo


def _anio_decimal(valor):
    """
    Convierte una fecha (pd.Timestamp) a su equivalente en año decimal, para
    poder dibujar sobre un eje de año entero (como el de los gráficos de
    evolución). Si ya es un número (año), se devuelve sin cambios.
    """
    if isinstance(valor, (int, float)):
        return valor
    dias_anio = 366 if valor.is_leap_year else 365
    return valor.year + (valor.dayofyear - 1) / dias_anio


def resaltar_etiqueta_eje(fig, orden_categorias, categoria_resaltada, eje='y'):
    """
    Pone en negrita, en el eje indicado, la etiqueta de la categoría resaltada
    (p. ej. un colaborador seleccionado), sin tocar ningún color. Sirve como
    refuerzo de `atenuar_barras_no_resaltadas`: funciona igual sin importar el
    color del elemento resaltado, porque no depende de él en absoluto.

    Args:
        fig (go.Figure): Figura a modificar (en el lugar).
        orden_categorias (list): Categorías del eje en el orden en que deben
                                  mostrarse (de abajo hacia arriba, si `eje='y'`
                                  y el gráfico es de barras horizontales).
        categoria_resaltada: Valor de la categoría a poner en negrita. Si es
                              None o no está en `orden_categorias`, no hace nada.
        eje (str): 'y' o 'x', según en qué eje estén las categorías.

    Returns:
        go.Figure: La misma figura recibida, para poder encadenar llamadas.
    """
    if categoria_resaltada is None or categoria_resaltada not in orden_categorias:
        return fig

    texto_etiquetas = [
        f"<b>{categoria}</b>" if categoria == categoria_resaltada else str(categoria)
        for categoria in orden_categorias
    ]

    actualizar_eje = fig.update_yaxes if eje == 'y' else fig.update_xaxes
    actualizar_eje(
        categoryorder='array',
        categoryarray=orden_categorias,
        tickmode='array',
        tickvals=orden_categorias,
        ticktext=texto_etiquetas,
    )
    return fig


def atenuar_barras_no_resaltadas(fig, categoria_resaltada, eje='y', opacidad=OPACIDAD_NO_RESALTADO):
    """
    Vuelve semitransparentes todas las barras cuya categoría (en el eje `eje`)
    no sea `categoria_resaltada`, dejando la resaltada con opacidad completa.
    Funciona también con barras apiladas: se aplica a cada traza, segmento por
    segmento, así que el color de cada segmento conserva su significado.

    Args:
        fig (go.Figure): Figura de barras a modificar (en el lugar).
        categoria_resaltada: Categoría a mantener opaca. Si es None, no hace nada.
        eje (str): 'y' (barras horizontales) o 'x' (barras verticales).
        opacidad (float): Opacidad de las barras no resaltadas (0-1).

    Returns:
        go.Figure: La misma figura recibida, para poder encadenar llamadas.
    """
    if categoria_resaltada is None:
        return fig

    for trace in fig.data:
        categorias = trace.y if eje == 'y' else trace.x
        if categorias is None:
            continue
        trace.marker.opacity = [1.0 if c == categoria_resaltada else opacidad for c in categorias]
    return fig


def aplicar_estilo_legible(fig, tamano_titulo=18, tamano_ejes=14, tamano_leyenda=13, margen_superior=60, fuente=FUENTE_STREAMLIT):
    """
    Ajusta tamaños de fuente y márgenes de una figura Plotly para mejorar su
    legibilidad tanto en pantalla como en descargas rápidas, sobrescribiendo los
    valores por defecto de Plotly (calibrados para dashboards a pantalla completa,
    no para verse en una columna de página impresa o un PNG reducido). Fija
    también la familia tipográfica explícitamente, para que coincida con la
    que se usa al exportar la figura para publicación.
    """
    fig.update_layout(
        title_font_size=tamano_titulo,
        font=dict(size=tamano_ejes, family=fuente),
        legend=dict(font=dict(size=tamano_leyenda)),
        margin=dict(t=margen_superior),
    )
    fig.update_xaxes(tickfont=dict(size=tamano_ejes), title_font=dict(size=tamano_ejes))
    fig.update_yaxes(tickfont=dict(size=tamano_ejes), title_font=dict(size=tamano_ejes))
    return fig


_kaleido_parcheado = False


def asegurar_kaleido_compatible():
    """
    Corrige un problema conocido de Kaleido 0.2.x en Windows: si la ruta de
    instalación del proyecto contiene caracteres no ASCII (tildes, eñes), el
    subproceso de Kaleido falla al recibir la ruta de 'plotly.min.js' y la
    exportación a PNG/estático nunca funciona. Copiamos ese archivo a una ruta
    temporal segura (ASCII) y apuntamos Kaleido allí. Se ejecuta una sola vez
    por proceso; llamadas posteriores no hacen nada.
    """
    global _kaleido_parcheado
    if _kaleido_parcheado:
        return

    ruta_original = pio.kaleido.scope.plotlyjs
    try:
        ruta_original.encode('ascii')
        _kaleido_parcheado = True
        return  # La ruta ya es compatible, no hace falta nada más.
    except UnicodeEncodeError:
        pass

    destino_dir = os.path.join(tempfile.gettempdir(), 'hemerograph_kaleido')
    destino = os.path.join(destino_dir, 'plotly.min.js')
    os.makedirs(destino_dir, exist_ok=True)
    if not os.path.exists(destino):
        shutil.copy(ruta_original, destino)
    pio.kaleido.scope.plotlyjs = destino
    _kaleido_parcheado = True


def corregir_colores_placeholder_streamlit(fig, paleta_real=None):
    """
    Streamlit, al importarse, hace que Plotly Express asigne a las series
    discretas sin color explícito (p. ej. `px.bar(..., color=categoria)` sin
    `color_discrete_map`) una paleta de marcadores internos (`#000001`,
    `#000002`, ...) que solo el frontend de Streamlit sabe traducir a colores
    reales al mostrar el gráfico en el navegador. Al exportar la figura fuera
    de ese contexto (vía Kaleido), esos marcadores se renderizan literalmente
    como negro casi puro. Aquí los sustituimos por una paleta cualitativa real
    antes de exportar, usando la posición de cada color dentro del colorway
    ya asignado a la figura (así no se altera nada si los colores ya eran reales).
    """
    if paleta_real is None:
        paleta_real = PALETA_CATEGORICA_STREAMLIT

    colorway_original = None
    if fig.layout.template is not None and fig.layout.template.layout.colorway:
        colorway_original = list(fig.layout.template.layout.colorway)

    if not colorway_original:
        return fig

    mapa_reemplazo = {
        color_original: paleta_real[i % len(paleta_real)]
        for i, color_original in enumerate(colorway_original)
    }

    for trace in fig.data:
        # getattr(..., 'color', None) dos veces: algunos tipos de traza (p. ej.
        # choropleth, usado en los mapas) no tienen 'marker.color'/'line.color'
        # en absoluto -- acceder directo lanzaría AttributeError. Y el valor,
        # cuando existe, puede ser una lista/array (escala de color continua
        # por punto) en vez de un string: isinstance(..., str) evita que
        # `in mapa_reemplazo` explote con un TypeError (unhashable type) en
        # ese caso, que de todas formas nunca es el placeholder que buscamos.
        marker = getattr(trace, 'marker', None)
        color_marker = getattr(marker, 'color', None)
        if isinstance(color_marker, str) and color_marker in mapa_reemplazo:
            trace.marker.color = mapa_reemplazo[color_marker]

        line = getattr(trace, 'line', None)
        color_linea = getattr(line, 'color', None)
        if isinstance(color_linea, str) and color_linea in mapa_reemplazo:
            trace.line.color = mapa_reemplazo[color_linea]

    return fig


def preparar_figura_para_publicacion(fig, ancho_cm=16.0, alto_cm=10.0, dpi=300, tamano_titulo_pt=14, tamano_ejes_pt=10, tamano_leyenda_pt=10, fuente=FUENTE_STREAMLIT):
    """
    Devuelve una copia de `fig` ajustada para exportarse como imagen de alta
    resolución destinada a una publicación impresa/estática: dimensiones en
    píxeles calculadas a partir del tamaño físico y el dpi deseados, y
    tipografía en tamaños de punto tipográfico (no en píxeles de pantalla),
    de forma que el texto se vea con un tamaño legible al imprimirse al
    tamaño físico indicado. Usa la misma familia tipográfica y la misma
    paleta de colores que la versión interactiva del dashboard, para que
    el resultado se vea consistente con lo que el usuario ya vio en pantalla.

    Args:
        fig (go.Figure): Figura ya construida (no se modifica, se devuelve una copia).
        ancho_cm (float): Ancho físico deseado de la imagen impresa.
        alto_cm (float): Alto físico deseado de la imagen impresa.
        dpi (int): Resolución deseada (300 es el estándar habitual de imprenta).
        tamano_titulo_pt (float): Tamaño del título en puntos tipográficos.
        tamano_ejes_pt (float): Tamaño de ejes/ticks en puntos tipográficos.
        tamano_leyenda_pt (float): Tamaño de la leyenda en puntos tipográficos.
        fuente (str): Familia tipográfica CSS a usar.

    Returns:
        go.Figure: Copia de la figura lista para `to_image()`/`write_image()`
                   o para previsualizar con `st.plotly_chart()`.
    """
    fig_pub = go.Figure(fig)
    corregir_colores_placeholder_streamlit(fig_pub)

    ancho_px = round(ancho_cm / 2.54 * dpi)
    alto_px = round(alto_cm / 2.54 * dpi)

    def pt_a_px(tamano_pt):
        return round(tamano_pt / 72 * dpi)

    fig_pub.update_layout(
        width=ancho_px,
        height=alto_px,
        title_font_size=pt_a_px(tamano_titulo_pt),
        font=dict(size=pt_a_px(tamano_ejes_pt), family=fuente),
        legend=dict(font=dict(size=pt_a_px(tamano_leyenda_pt))),
        margin=dict(t=pt_a_px(tamano_titulo_pt) * 3),
    )
    # automargin=True le pide a Plotly que calcule el margen necesario para que
    # las etiquetas de los ejes quepan por completo, en vez de usar un margen
    # fijo que no escala con el tamaño de fuente ya ampliado para impresión.
    fig_pub.update_xaxes(tickfont=dict(size=pt_a_px(tamano_ejes_pt)), title_font=dict(size=pt_a_px(tamano_ejes_pt)), automargin=True)
    fig_pub.update_yaxes(tickfont=dict(size=pt_a_px(tamano_ejes_pt)), title_font=dict(size=pt_a_px(tamano_ejes_pt)), automargin=True)

    return fig_pub


def mostrar_descarga_publicacion(fig, clave, ancho_cm_defecto=16.0, alto_cm_defecto=10.0):
    """
    Muestra un expander con controles de tamaño, resolución y tipografía, una
    vista previa en vivo, y un botón para generar y descargar una versión de
    `fig` en alta resolución lista para usarse en una publicación impresa o
    estática. La vista previa y el archivo final comparten exactamente la
    misma figura preparada, así que lo que se ve en la vista previa es lo que
    se descarga. Requiere Kaleido instalado (solo para el PNG final; la vista
    previa se renderiza igual que cualquier gráfico interactivo del dashboard).

    Args:
        fig (go.Figure): Figura a ofrecer para descarga. Si es None, no muestra nada.
        clave (str): Identificador único para las claves de los widgets de Streamlit
                     y el nombre del archivo descargado (debe ser distinto por gráfico).
    """
    if fig is None:
        return

    with st.expander("📥 Descargar versión para publicación (PNG en alta resolución)"):
        col_ancho, col_alto, col_dpi = st.columns(3)
        ancho_cm = col_ancho.number_input("Ancho (cm)", min_value=5.0, max_value=40.0, value=ancho_cm_defecto, step=0.5, key=f"ancho_cm_{clave}")
        alto_cm = col_alto.number_input("Alto (cm)", min_value=5.0, max_value=40.0, value=alto_cm_defecto, step=0.5, key=f"alto_cm_{clave}")
        dpi = col_dpi.selectbox("Resolución (dpi)", [150, 300, 600], index=1, key=f"dpi_{clave}")

        col_tit, col_ejes, col_leyenda = st.columns(3)
        tamano_titulo_pt = col_tit.number_input("Título (pt)", min_value=6.0, max_value=36.0, value=14.0, step=1.0, key=f"pt_titulo_{clave}")
        tamano_ejes_pt = col_ejes.number_input("Ejes (pt)", min_value=6.0, max_value=24.0, value=10.0, step=1.0, key=f"pt_ejes_{clave}")
        tamano_leyenda_pt = col_leyenda.number_input("Leyenda (pt)", min_value=6.0, max_value=24.0, value=10.0, step=1.0, key=f"pt_leyenda_{clave}")

        fig_pub = preparar_figura_para_publicacion(
            fig,
            ancho_cm=ancho_cm, alto_cm=alto_cm, dpi=dpi,
            tamano_titulo_pt=tamano_titulo_pt, tamano_ejes_pt=tamano_ejes_pt, tamano_leyenda_pt=tamano_leyenda_pt
        )

        st.caption("Vista previa (misma tipografía y colores que se usarán en el PNG final; en pantalla se ve reducida, pero las proporciones son las que tendrá la imagen impresa).")
        st.plotly_chart(fig_pub, use_container_width=True, key=f"preview_pub_{clave}")

        # La configuración actual identifica el PNG generado, para no ofrecer
        # una descarga desactualizada si el usuario cambia los controles
        # después de generar una imagen.
        config_actual = (ancho_cm, alto_cm, dpi, tamano_titulo_pt, tamano_ejes_pt, tamano_leyenda_pt)
        estado_key = f"png_pub_{clave}"

        if st.button("Generar imagen en alta resolución", key=f"btn_generar_pub_{clave}"):
            try:
                asegurar_kaleido_compatible()
                st.session_state[estado_key] = (config_actual, fig_pub.to_image(format='png'))
            except Exception as e:
                st.error(f"No se pudo generar la imagen en alta resolución: {e}")

        estado_guardado = st.session_state.get(estado_key)
        if estado_guardado and estado_guardado[0] == config_actual:
            st.download_button(
                "Descargar PNG",
                data=estado_guardado[1],
                file_name=f"{clave}.png",
                mime="image/png",
                key=f"dl_pub_{clave}"
            )
        elif estado_guardado:
            st.info("Cambiaste la configuración: genera la imagen de nuevo para descargar la versión actualizada.")


def colaboradores_genero_total(dataset):
    """
    Crea la tabla de colaboradores por género y calcula la frecuencia de colaboraciones por autor.

    Args:
        combined_dataset (pd.DataFrame): Datos de revistas combinados con información biográfica.

    Returns:
        pd.DataFrame: DataFrame con información de género y colaboración de los autores.
    """
    # Filtramos las columnas relevantes
    colaboradores_genero = dataset[['Colaborador', 'Tipo']]
    colaboradores_genero = colaboradores_genero.groupby(['Colaborador', 'Tipo']).size().reset_index(name='n')

    # Filtrar colaboradores no anónimos

    colaboradores_genero = colaboradores_genero[colaboradores_genero['Colaborador'] != "Anónimo"]
    
    # Total de colaboraciones por autor
    total_colaboraciones_genero = colaboradores_genero.groupby(['Colaborador', 'Tipo']).agg({'n': 'sum'}).reset_index()

    top_25_autores = total_colaboraciones_genero.nlargest(25, 'n')['Colaborador']

    # Filtrar los datos para obtener los top 25 autores
    top_colaboradores_revistas = colaboradores_genero[colaboradores_genero['Colaborador'].isin(top_25_autores)]
    top_colaboradores_revistas = top_colaboradores_revistas.groupby(['Colaborador', 'Tipo']).agg({'n': 'sum'}).reset_index()
    
    return top_colaboradores_revistas


def crear_grafico_barras_apiladas(top_colaboradores_revistas):
    """
    Crea un gráfico de barras apiladas mostrando el número de textos por autor y tipología textual.

    Args:
        top_colaboradores_revistas (pd.DataFrame): Datos de los autores más prolíficos.

    Returns:
        plotly.graph_objs._figure.Figure: Gráfico de barras apiladas de colaboraciones por autor y género.
    """
    # Crear gráfico de barras apiladas
    figura = px.bar(
        top_colaboradores_revistas,
        x="n",
        y="Colaborador",
        orientation="h",
        color="Tipo",
        text="n",
        labels={'n': 'Número de textos', 'Colaborador': 'Autor'},
        title="Número de textos por colaborador y tipología textual",
        template="plotly_white",
    )
    figura.update_layout(
        barmode='stack',
        yaxis={'categoryorder':'total ascending'},
        xaxis_title='Número de textos',
        yaxis_title='Colaborador',
        legend_title=dict(text='Tipología')
    )

    return aplicar_estilo_legible(figura)


def visualizar_mejores_conectados(colaboradores_mejor_conectados):
    """
    Genera un gráfico de barras horizontales de los colaboradores mejor conectados.
    """
    # Ordenamos los colaboradores por número de conexiones en orden descendente
    colaboradores_mejor_conectados = colaboradores_mejor_conectados.sort_values(
        by="Nro_conexiones", ascending=True
    )

    # Creamos la figura con Plotly Express
    figura = px.bar(
        colaboradores_mejor_conectados,
        x="Nro_conexiones",
        y="Colaborador",
        orientation="h",
        text="Nro_conexiones",
        labels={"Nro_conexiones": "Número de revistas en las que aparece", "Colaborador": "Autor"},
        title="Colaborador mejor conectado",
        template="plotly_white"
    )

    # Ajustes adicionales
    figura.update_layout(
        xaxis_title="Número de revistas en las que aparece",
        yaxis_title="Colaborador",
    )

    return aplicar_estilo_legible(figura)

def crear_grafico_conexiones(df_conexiones, rango_inicio=1, rango_fin=15, col_entidad='Colaborador', col_conexiones='Nro_Conexiones', highlight_item=None, titulo=None, subtitulo=None):
    """
    Crea un gráfico de barras horizontales para mostrar entidades mejor conectadas
    dentro de un rango de posiciones del ranking (1-indexado), con la opción de
    resaltar una entidad específica.

    Args:
        titulo (str): Título a usar. Si es None, se calcula uno automático
                       ("Top N ..." o el rango exacto); pasar "" para no
                       mostrar ningún título.
        subtitulo (str): Línea secundaria opcional, bajo el título.
    """
    if df_conexiones.empty or rango_fin < rango_inicio:
        return None

    # Seleccionar el rango de posiciones solicitado y copiar para evitar advertencias de Pandas
    df_top = df_conexiones.iloc[rango_inicio - 1:rango_fin].copy()

    if df_top.empty:
        return None

    # Título automático: "Top N" si el rango empieza en el puesto 1, o el rango exacto en otro caso.
    # Se usa solo si no se pasó un `titulo` explícito (None).
    if rango_inicio == 1:
        titulo_automatico = f"Top {len(df_top)} {col_entidad}es por número de revistas distintas"
    else:
        titulo_automatico = f"{col_entidad}es del puesto {rango_inicio} al {rango_fin} por número de revistas distintas"
    titulo = titulo_automatico if titulo is None else titulo
    label_eje_x = "Número de revistas distintas"
    label_eje_y = col_entidad

    fig = px.bar(
        df_top,
        x=col_conexiones,
        y=col_entidad,
        orientation='h',
        labels={col_conexiones: label_eje_x, col_entidad: label_eje_y},
        text=col_conexiones,
    )
    # Número al lado de la barra, no dentro; cliponaxis=False evita que se
    # recorte la etiqueta de la barra más larga en el borde del área de trazado.
    fig.update_traces(textposition='outside', cliponaxis=False)

    # Resaltado: se atenúan las demás barras en vez de cambiar el color de la elegida.
    if highlight_item and highlight_item in df_top[col_entidad].values:
        atenuar_barras_no_resaltadas(fig, highlight_item, eje='y')

    fig.update_layout(
        title=construir_titulo_figura(titulo, subtitulo),
        yaxis={'categoryorder':'total ascending'},
        xaxis_title=label_eje_x,
        yaxis_title=label_eje_y,
        showlegend=False # Ocultamos la leyenda para que sea más limpio
    )

    # Refuerzo del resaltado: la etiqueta de la entidad resaltada también se
    # pone en negrita en el eje, independientemente de su color.
    orden_ascendente = list(reversed(df_top[col_entidad].tolist()))
    resaltar_etiqueta_eje(fig, orden_ascendente, highlight_item, eje='y')

    return aplicar_estilo_legible(fig)

def crear_grafico_frecuencia(df_frecuencia, top_n=10, col_categoria='Categoría', col_valor='Frecuencia', titulo="Gráfico de Frecuencia", subtitulo=None):
    """
    Crea un gráfico de barras verticales para mostrar la frecuencia de categorías.

    Args:
        df_frecuencia (pd.DataFrame): DataFrame con la categoría y su frecuencia.
        top_n (int): El número de las N categorías principales a mostrar.
        col_categoria (str): Nombre de la columna de la categoría.
        col_valor (str): Nombre de la columna del conteo/frecuencia.
        titulo (str): Título del gráfico, o "" para no mostrar ninguno.
        subtitulo (str): Línea secundaria opcional, bajo el título.

    Returns:
        plotly.graph_objs._figure.Figure: La figura de Plotly para mostrar.
    """
    if df_frecuencia.empty or top_n == 0:
        return None

    df_top = df_frecuencia.head(top_n)

    fig = px.bar(
        df_top,
        x=col_categoria,
        y=col_valor,
        labels={col_categoria: col_categoria, col_valor: "Número de publicaciones"},
        text_auto=True # Muestra el valor directamente sobre las barras
    )

    fig.update_layout(
        title=construir_titulo_figura(titulo, subtitulo),
        xaxis_title=col_categoria,
        yaxis_title="Número de publicaciones",
        xaxis={'categoryorder':'total descending'} # Ordenar por frecuencia
    )

    return aplicar_estilo_legible(fig)

def crear_grafico_evolucion(df_evolucion, col_ano='Año publicación', col_valor='Frecuencia', col_categoria='Tipología', titulo="Evolución de tipologías por año", subtitulo=None, huecos=None):
    """
    Crea un gráfico de líneas para mostrar la evolución de categorías a lo largo del tiempo.
    Sombrea además, si se indican, los huecos del corpus (periodos sin ninguna
    revista activa) para no sugerir que la ausencia de puntos en esos años es
    una caída a cero en vez de una ausencia de datos.

    Args:
        df_evolucion (pd.DataFrame): DataFrame con año, categoría y valor.
        col_ano (str): Nombre de la columna del año.
        col_valor (str): Nombre de la columna del valor/frecuencia.
        col_categoria (str): Nombre de la columna de la categoría (para colorear las líneas).
        titulo (str): Título del gráfico, o "" para no mostrar ninguno.
        subtitulo (str): Línea secundaria opcional, bajo el título.
        huecos (list[tuple]): Salida de `calcular_huecos_corpus`, o None.

    Returns:
        plotly.graph_objs._figure.Figure: La figura de Plotly para mostrar.
    """
    if df_evolucion.empty:
        return None

    if huecos is None:
        huecos = []

    fig = px.line(
        df_evolucion,
        x=col_ano,
        y=col_valor,
        color=col_categoria,
        labels={
            col_ano: "Año de publicación",
            col_valor: "Número de publicaciones",
            col_categoria: "Tipología textual"
        },
        markers=True # Añadir marcadores a los puntos de datos para mayor claridad
    )

    fig.update_layout(
        title=construir_titulo_figura(titulo, subtitulo),
        xaxis_title="Año",
        yaxis_title="Número de publicaciones",
        legend_title_text='Tipología'
    )

    for inicio_hueco, fin_hueco in huecos:
        # Este eje agrupa por año completo (p. ej. el punto de 1910 resume todo
        # 1910), mientras que el hueco viene de fechas exactas: si se sombreara
        # directamente el rango decimal, el borde del hueco podía caer encima
        # de un punto real (un año límite con datos parciales, como enero-marzo
        # de 1910 antes de que la última revista activa cerrara). Por eso se
        # sombrean solo los años que caen ENTEROS dentro del hueco, con medio
        # año de margen hacia cada punto real vecino para que el sombreado
        # tampoco toque la línea que lo conecta con ese punto.
        primer_anio_vacio = math.ceil(_anio_decimal(inicio_hueco))
        ultimo_anio_vacio = math.floor(_anio_decimal(fin_hueco))
        if ultimo_anio_vacio < primer_anio_vacio:
            continue  # el hueco no cubre ningún año completo en este eje de años enteros
        x0, x1 = primer_anio_vacio - 0.5, ultimo_anio_vacio + 0.5
        fig.add_vrect(x0=x0, x1=x1, fillcolor=COLOR_HUECO_CORPUS, line_width=0, layer='below')
        fig.add_annotation(
            x=(x0 + x1) / 2, y=1.0, yref='paper', yanchor='bottom',
            text="sin revistas<br>en el corpus", showarrow=False, font=dict(size=10.5, color='#8a7a5a'),
        )

    return aplicar_estilo_legible(fig)


def crear_grafico_barras_apiladas_h(df_datos, col_x, col_y, col_color, titulo, label_x, label_y, subtitulo=None):
    """
    Crea un gráfico de barras horizontales apiladas genérico.
    (h es de horizontal)

    Args:
        titulo (str): Título del gráfico, o "" para no mostrar ninguno.
        subtitulo (str): Línea secundaria opcional, bajo el título.
    """
    if df_datos.empty:
        return None

    fig = px.bar(
        df_datos,
        x=col_x,
        y=col_y,
        color=col_color,
        orientation='h',
        labels={col_x: label_x, col_y: label_y},
        text_auto=True
    )

    fig.update_layout(
        title=construir_titulo_figura(titulo, subtitulo),
        barmode='stack',
        yaxis={'categoryorder':'total ascending'}
    )

    return aplicar_estilo_legible(fig)


def crear_grafico_pictograma(datos, escala=100, columnas_grid=6, color_relleno='#1f77b4', color_vacio='rgba(128,128,128,0.3)', titulo=None, subtitulo=None):
    """
    Crea un gráfico de pictogramas (waffle chart) para comparar magnitudes absolutas
    entre categorías: cada punto representa `escala` unidades, y todas las categorías
    comparten la misma cuadrícula (dimensionada según el valor máximo).

    Args:
        datos (dict): Mapeo {categoría: valor}, en el orden en que deben mostrarse.
        escala (int): Número de unidades que representa cada punto.
        columnas_grid (int): Número de columnas de la cuadrícula de puntos por categoría.
        color_relleno (str): Color de los puntos "llenos".
        color_vacio (str): Color de los puntos "vacíos". Por defecto, gris semitransparente: sobre fondo
                           claro equivale a #d9d9d9 y también se ve sobre el fondo del modo oscuro.
        titulo (str): Título a usar. Si es None, se calcula uno automático
                       ("Resumen general del corpus (...)"); pasar "" para no
                       mostrar ningún título.
        subtitulo (str): Línea secundaria opcional, bajo el título.

    Returns:
        plotly.graph_objs._figure.Figure: La figura de Plotly para mostrar.
    """
    if not datos:
        return None

    categorias = list(datos.keys())
    valores = list(datos.values())

    max_valor = max(valores) if valores else 0
    if max_valor <= 0:
        return None

    total_puntos = math.ceil(max_valor / escala)
    filas_grid = math.ceil(total_puntos / columnas_grid)
    espacio_categoria = columnas_grid + 2  # separación horizontal entre bloques

    fig = go.Figure()

    for i, (categoria, valor) in enumerate(zip(categorias, valores)):
        puntos_llenos = min(round(valor / escala), total_puntos)

        xs, ys, colores = [], [], []
        for punto in range(total_puntos):
            fila, col = divmod(punto, columnas_grid)
            xs.append(i * espacio_categoria + col)
            ys.append(filas_grid - fila)  # de arriba hacia abajo
            colores.append(color_relleno if punto < puntos_llenos else color_vacio)

        fig.add_trace(go.Scatter(
            x=xs,
            y=ys,
            mode='markers',
            marker=dict(symbol='square', size=13, color=colores, line=dict(width=0)),
            text=[f"{categoria}: {valor:,}".replace(',', '.')] * total_puntos,
            hoverinfo='text',
            showlegend=False,
        ))

        centro_x = i * espacio_categoria + (columnas_grid - 1) / 2
        fig.add_annotation(x=centro_x, y=filas_grid + 1.5, text=f"<b>{valor:,}</b>".replace(',', '.'), showarrow=False, font=dict(size=14))
        fig.add_annotation(x=centro_x, y=-1.5, text=categoria, showarrow=False, font=dict(size=11))

    titulo_automatico = f"Resumen general del corpus (■ = {escala} unidades)"
    titulo = titulo_automatico if titulo is None else titulo

    fig.update_xaxes(visible=False, range=[-1.5, len(categorias) * espacio_categoria])
    fig.update_yaxes(visible=False, scaleanchor='x', scaleratio=1, range=[-3, filas_grid + 3])
    fig.update_layout(
        title=construir_titulo_figura(titulo, subtitulo),
        height=450,
        margin=dict(t=80, b=40),
        # Sin color de fondo propio: así sigue al tema de Streamlit (claro u oscuro), como los demás gráficos.
    )

    return fig


def crear_grafico_cronologia_revistas(
    df_vigencia,
    df_numeros,
    huecos=None,
    contexto=None,
    col_revista='Revista',
    col_fecha='Fecha Publicación',
    col_inicio='Fecha Inicio',
    col_fin='Fecha Fin',
    col_inicio_visual='Fecha Inicio Visual',
    col_fin_visual='Fecha Fin Visual',
    mostrar_marcas_numeros=True,
    titulo="Vigencia de las revistas en el corpus",
    subtitulo="Barra: del primer al último número registrado · Marcas: números presentes en el corpus",
    fuente_texto=None,
):
    """
    Crea un diagrama de barras temporal (cronología) para las revistas del
    corpus: una fila por revista, ordenada cronológicamente por fecha de
    inicio (la más antigua arriba), con una barra desde su primer hasta su
    último número (con ancho visual mínimo para que las revistas efímeras no
    desaparezcan) y una marca vertical por cada fecha/número distinto
    registrado, para revelar interrupciones e irregularidad de periodicidad.
    Sombrea además los huecos del corpus (periodos sin ninguna revista
    activa) y, opcionalmente, bandas de contexto histórico.

    No usa barras con `base`/`x_start` de fecha (p. ej. `px.bar` o
    `px.timeline`): Plotly no las combina bien con un eje de tipo fecha. Los
    segmentos de vigencia y las marcas de número se dibujan en su lugar como
    líneas gruesas (`go.Scatter` con `mode='lines'`/`'markers'`).

    Args:
        df_vigencia (pd.DataFrame): Salida de `calcular_vigencia_revistas`.
        df_numeros (pd.DataFrame): Salida de `calcular_numeros_por_revista`.
        huecos (list[tuple]): Salida de `calcular_huecos_corpus`, o None.
        contexto (list[tuple]): Bandas de contexto histórico opcionales,
                                 como (año_inicio, año_fin, etiqueta).
        col_revista, col_fecha, col_inicio, col_fin, col_inicio_visual, col_fin_visual (str):
            Nombres de columna relevantes en `df_vigencia`/`df_numeros`.
        mostrar_marcas_numeros (bool): Si se dibujan las marcas por número.
        titulo (str): Título principal de la figura.
        subtitulo (str): Leyenda de lectura, mostrada como subtítulo.
        fuente_texto (str): Texto de fuente/crédito opcional, al final del subtítulo.

    Returns:
        plotly.graph_objs._figure.Figure: La figura de Plotly, o None si no hay datos.
    """
    if df_vigencia.empty:
        return None

    if huecos is None:
        huecos = []
    if contexto is None:
        contexto = []

    df_vigencia = df_vigencia.sort_values(col_inicio).reset_index(drop=True)
    orden = df_vigencia[col_revista].tolist()

    fig = go.Figure()

    # --- Bandas de contexto histórico (opcionales) ---
    for anio_inicio, anio_fin, etiqueta in contexto:
        fig.add_vrect(
            x0=f"{anio_inicio}-01-01", x1=f"{anio_fin}-12-31",
            fillcolor='#e8e8e8', opacity=0.5, line_width=0, layer='below',
            annotation_text=etiqueta, annotation_position='top left',
            annotation_font=dict(size=11, color='#666'),
        )

    # --- Huecos del corpus: periodos sin ninguna revista activa ---
    for inicio_hueco, fin_hueco in huecos:
        fig.add_vrect(x0=inicio_hueco, x1=fin_hueco, fillcolor=COLOR_HUECO_CORPUS, line_width=0, layer='below')
        fig.add_annotation(
            x=inicio_hueco + (fin_hueco - inicio_hueco) / 2, y=1.0, yref='paper', yanchor='bottom',
            text="sin revistas<br>en el corpus", showarrow=False, font=dict(size=10.5, color='#8a7a5a'),
        )

    # --- Barra de vigencia (gris-azulado), con el ancho mínimo ya aplicado en los datos ---
    xs, ys = [], []
    for inicio_v, fin_v, revista in zip(df_vigencia[col_inicio_visual], df_vigencia[col_fin_visual], df_vigencia[col_revista]):
        xs += [inicio_v, fin_v, None]
        ys += [revista, revista, None]
    fig.add_trace(go.Scatter(
        x=xs, y=ys, mode='lines', line=dict(color='#c9d6e8', width=13),
        showlegend=False, hoverinfo='skip',
    ))

    # --- Punto invisible en el centro real de cada barra, para el tooltip ---
    centro = df_vigencia[col_inicio] + (df_vigencia[col_fin] - df_vigencia[col_inicio]) / 2
    titulo_hover = df_vigencia['Revista (completo)'] if 'Revista (completo)' in df_vigencia.columns else df_vigencia[col_revista]
    customdata = pd.DataFrame({
        'inicio': df_vigencia[col_inicio],
        'fin': df_vigencia[col_fin],
        'registros': df_vigencia['Registros'],
        'numeros': df_vigencia['Números'],
        'titulo_completo': titulo_hover,
    })
    fig.add_trace(go.Scatter(
        x=centro, y=df_vigencia[col_revista], mode='markers',
        marker=dict(size=14, opacity=0), showlegend=False,
        customdata=customdata,
        hovertemplate=(
            "<b>%{customdata[4]}</b><br>"
            "%{customdata[0]|%Y-%m}–%{customdata[1]|%Y-%m}<br>"
            "%{customdata[3]} números · %{customdata[2]} registros"
            "<extra></extra>"
        ),
    ))

    # --- Marcas verticales: un número/fecha distinta registrada (revela interrupciones) ---
    if mostrar_marcas_numeros and not df_numeros.empty:
        fig.add_trace(go.Scatter(
            y=df_numeros[col_revista], x=df_numeros[col_fecha], mode='markers',
            marker=dict(symbol='line-ns', size=11, line=dict(width=1.4, color='#0068c9')),
            showlegend=False, hoverinfo='skip',
        ))

    # --- Etiqueta a la derecha de cada barra: "AAAA–AAAA · N núm." ---
    # Se ancla al final de la barra VISUAL (no la fecha real), para no quedar
    # encimada con el ensanchado aplicado a las revistas efímeras.
    etiquetas = []
    for inicio, fin, numeros in zip(df_vigencia[col_inicio], df_vigencia[col_fin], df_vigencia['Números']):
        rango_anios = f"{inicio.year}" if inicio.year == fin.year else f"{inicio.year}–{fin.year}"
        etiquetas.append(f"{rango_anios} · {numeros} núm.")

    fig.add_trace(go.Scatter(
        y=df_vigencia[col_revista], x=df_vigencia[col_fin_visual] + pd.Timedelta(days=40), mode='text',
        text=etiquetas, textposition='middle right',
        textfont=dict(size=10.5, color='#555'), showlegend=False, hoverinfo='skip',
    ))

    # --- Rango del eje X: por décadas, con margen a la derecha para las etiquetas ---
    anio_min = df_vigencia[col_inicio].min().year
    anio_max = df_vigencia[col_fin].max().year
    decada_inicio = (anio_min // 10) * 10
    decada_fin = ((anio_max // 10) + 1) * 10
    margen_derecha_anios = max(10, round((decada_fin - decada_inicio) * 0.12))

    fig.update_layout(
        title=construir_titulo_figura(titulo, subtitulo, fuente_texto, x=0, xanchor='left', font=dict(size=17)),
        template='simple_white',
        height=max(320, 28 * len(orden) + 170),
        margin=dict(l=10, r=140, t=120, b=50),
        font=dict(family=FUENTE_STREAMLIT, size=12.5, color='#222'),
    )
    fig.update_yaxes(
        categoryorder='array', categoryarray=orden, autorange='reversed',
        title=None, ticks='', showline=False,
    )
    fig.update_xaxes(
        type='date', dtick='M120', tickformat='%Y',
        range=[f"{decada_inicio}-01-01", f"{decada_fin + margen_derecha_anios}-01-01"],
        showgrid=True, gridcolor='#eeeeee',
        minor=dict(dtick='M60', showgrid=True, gridcolor='#f7f7f7'),
        title=None,
    )

    return fig


def mostrar_descargas_estaticas(fig, clave, scale=3):
    """
    Muestra botones de descarga para una versión estática de `fig` en SVG
    (vectorial) y PNG de alta resolución (factor de escala `scale`),
    pensados para usarse directamente como figura de una publicación (sin
    los controles de tamaño físico/tipografía de `mostrar_descarga_publicacion`).
    Si Kaleido no está instalado o falla al exportar, se muestra un aviso
    claro en el botón correspondiente, sin interrumpir el resto de la página.

    Args:
        fig (go.Figure): Figura a exportar. Si es None, no muestra nada.
        clave (str): Identificador único para las claves de los widgets y el
                     nombre de archivo (debe ser distinto por gráfico).
        scale (float): Factor de escala para el PNG (aumenta la resolución
                        manteniendo las proporciones de la figura).
    """
    if fig is None:
        return

    fig_exportable = go.Figure(fig)
    corregir_colores_placeholder_streamlit(fig_exportable)

    col_svg, col_png = st.columns(2)

    try:
        asegurar_kaleido_compatible()
        svg_bytes = fig_exportable.to_image(format='svg')
        col_svg.download_button(
            "Descargar SVG (vectorial)", data=svg_bytes,
            file_name=f"{clave}.svg", mime="image/svg+xml", key=f"dl_svg_{clave}",
        )
    except Exception as e:
        col_svg.warning(f"SVG no disponible (¿está instalado Kaleido?): {e}")

    try:
        asegurar_kaleido_compatible()
        png_bytes = fig_exportable.to_image(format='png', scale=scale)
        col_png.download_button(
            f"Descargar PNG (escala x{scale})", data=png_bytes,
            file_name=f"{clave}.png", mime="image/png", key=f"dl_png_{clave}",
        )
    except Exception as e:
        col_png.warning(f"PNG no disponible (¿está instalado Kaleido?): {e}")
