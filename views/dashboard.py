# pages/3_Dashboard_Integrado.py
import streamlit as st
import pandas as pd
import plotly.express as px
from components.data_processing import *
from components.data_processing_bio import calcular_resumen_pictograma
from components.data_processing_traducciones import preparar_datos_aluvial, cargar_mediacion_traductores
from components.visualization import (
    crear_grafico_conexiones,
    crear_grafico_frecuencia,
    crear_grafico_evolucion,
    crear_grafico_barras_apiladas_h,
    crear_grafico_pictograma,
    crear_grafico_cronologia_revistas,
    mostrar_descargas_estaticas,
    aplicar_estilo_legible,
    mostrar_descarga_publicacion,
    construir_titulo_figura,
    widget_editor_titulo,
    COLOR_BORDE_RESALTADO,
    resaltar_etiqueta_eje,
    corregir_colores_placeholder_streamlit
)
from components.visualization_traducciones import crear_grafico_aluvial_traducciones

# --- CONSTANTES ---
ETIQUETAS_ANONIMOS = ["Anónimo", "Anonymous", "n.I.", "Redacción"]

# Normalización opcional de títulos largos a nombres cortos, para el gráfico
# de cronología de revistas (eje "Revista"). Vacío por defecto: el título
# completo se usa tal cual. Ojo al rellenarlo: valores que parecen la misma
# revista pueden ser títulos distintos en los datos crudos (p. ej. "Revista
# Contemporánea" vs. "Revista Contemporánea. Publicación mensual") — decidir
# si son la misma revista antes de mapearlos al mismo nombre corto.
TITULOS_CORTOS_REVISTAS = {}

# Bandas de contexto histórico opcionales para el gráfico de cronología,
# como (año_inicio, año_fin, etiqueta). Vacía por defecto.
BANDAS_CONTEXTO_HISTORICO_REVISTAS = []

# Normalización opcional de valores libres de 'Idioma Original', para el
# diagrama aluvial de traducciones. Vacío por defecto: 'Idioma Original' no
# es un vocabulario controlado en los datasets de ejemplo (aparecen variantes
# como "Francés (posiblemente)" o "Postugués") y fusionarlas requiere
# decidir caso por caso -- no se hace automáticamente.
NORMALIZACION_IDIOMA_ORIGINAL_TRADUCCIONES = {}

st.set_page_config(page_title="Hemerograph - Dashboard de visualización", layout="wide")
st.title("📊 Dashboard integrado: visualización de datos de revistas culturales y literarias")

# --- Carga y Verificación de Datos ---
# Estos datos vienen del preprocesamiento en app.py
df_listo = st.session_state.get('df_listo_para_seleccion_cols')
selected_cols = st.session_state.get('selected_columns_for_analysis')
bio_data_disponible = st.session_state.get('bio_data_successfully_integrated', False)

if df_listo is None or not selected_cols:
    st.warning("Primero debes cargar, configurar y seleccionar columnas en la página de 'Inicio'.")
    st.info("Navega a la página principal para comenzar.")
    st.stop() # Detiene la ejecución de esta página si los datos base no están listos

# DataFrame base para este dashboard
df_dashboard_base = df_listo[selected_cols].copy()

st.sidebar.header("Filtros del dashboard")

# --- PREPARACIÓN DE LA COLUMNA DE FECHA ---
# Asumimos que la columna se llama "Fecha Publicación"
columna_fecha = "Fecha Publicación" 

if columna_fecha in df_dashboard_base.columns:
    # Convertir a datetime, los errores se vuelven NaT (Not a Time)
    df_dashboard_base[columna_fecha] = pd.to_datetime(df_dashboard_base[columna_fecha], errors='coerce')
    # Eliminar filas donde la fecha no pudo ser convertida (opcional, pero bueno para los filtros)
    df_dashboard_base.dropna(subset=[columna_fecha], inplace=True)
else:
    st.sidebar.warning(f"La columna '{columna_fecha}' no se encuentra en los datos seleccionados. No se podrá filtrar por fecha.")

# --- FILTROS ---
# Obtener listas únicas para los filtros (sin NaNs y ordenadas)
# Asegurarse de que las columnas de filtro existan en el df_dashboard_base

lista_revistas = []
if 'Revista' in df_dashboard_base.columns:
    lista_revistas = sorted(df_dashboard_base['Revista'].dropna().unique())

lista_colaboradores = []
if 'Colaborador' in df_dashboard_base.columns:
    lista_colaboradores = sorted(df_dashboard_base['Colaborador'].dropna().unique())


# --- Nuevo Filtro de Rango de Fechas ---
min_fecha_disponible = None
max_fecha_disponible = None
fecha_inicio_seleccionada = None
fecha_fin_seleccionada = None

if columna_fecha in df_dashboard_base.columns and not df_dashboard_base[columna_fecha].empty:
    min_fecha_disponible = df_dashboard_base[columna_fecha].min()
    max_fecha_disponible = df_dashboard_base[columna_fecha].max()

    # Asegurarse que min y max sean fechas válidas antes de pasarlas al widget
    if pd.notna(min_fecha_disponible) and pd.notna(max_fecha_disponible):
        st.sidebar.markdown("##### Filtrar por rango de fechas de publicación:")
        
        # Usamos dos st.date_input para un rango
        col1_fecha, col2_fecha = st.sidebar.columns(2)
        with col1_fecha:
            fecha_inicio_seleccionada = st.date_input(
                "Desde:",
                value=min_fecha_disponible,
                min_value=min_fecha_disponible,
                max_value=max_fecha_disponible,
                key='fecha_inicio_dashboard'
            )
        with col2_fecha:
            fecha_fin_seleccionada = st.date_input(
                "Hasta:",
                value=max_fecha_disponible,
                min_value=min_fecha_disponible, # min_value puede ser la fecha de inicio seleccionada para asegurar coherencia
                max_value=max_fecha_disponible,
                key='fecha_fin_dashboard'
            )
        
        # Validar que la fecha de inicio no sea posterior a la fecha de fin
        if fecha_inicio_seleccionada and fecha_fin_seleccionada and fecha_inicio_seleccionada > fecha_fin_seleccionada:
            st.sidebar.error("La fecha 'Desde' no puede ser posterior a la fecha 'Hasta'.")
            # Podrías resetear una de las fechas o impedir la aplicación del filtro
            # Por ahora, el filtro simplemente no se aplicará correctamente si esto ocurre.
            # O mejor, no permitir que se aplique si el rango no es válido.
            fecha_inicio_seleccionada = None # Invalida el filtro si el rango no es correcto
            fecha_fin_seleccionada = None

lista_sexo = []
if bio_data_disponible and 'Sexo' in df_dashboard_base.columns:
    lista_sexo = sorted(df_dashboard_base['Sexo'].dropna().unique())

# --- Widgets de Filtro en la Sidebar ---
selected_revistas = st.sidebar.multiselect(
    "Filtrar por revista(s):",
    options=lista_revistas,
    default=[], 
    key="filtro_revistas_dashboard"
)

selected_colaboradores = st.sidebar.multiselect(
    "Filtrar por colaborador(es):",
    options=lista_colaboradores,
    default=[],
    key="filtro_colaboradores_dashboard"
)

selected_sexo_list = [] # Renombrar para evitar conflicto con 'selected_sexo'
if bio_data_disponible and lista_sexo: # Mostrar solo si hay datos bio y la columna Sexo existe
    selected_sexo_list = st.sidebar.multiselect(
        "Filtrar por sexo:",
        options=lista_sexo,
        default=[],
        key="filtro_sexo_dashboard"
    )

# --- Aplicar Filtros al DataFrame ---
df_filtrado = df_dashboard_base.copy() # Empezar con una copia del df base

if selected_revistas and 'Revista' in df_filtrado.columns:
    df_filtrado = df_filtrado[df_filtrado['Revista'].isin(selected_revistas)]
if selected_colaboradores and 'Colaborador' in df_filtrado.columns:
    df_filtrado = df_filtrado[df_filtrado['Colaborador'].isin(selected_colaboradores)]
if selected_sexo_list and bio_data_disponible and 'Sexo' in df_filtrado.columns:
    df_filtrado = df_filtrado[df_filtrado['Sexo'].isin(selected_sexo_list)]


# Aplicar filtro de fecha si las fechas seleccionadas son válidas
if fecha_inicio_seleccionada and fecha_fin_seleccionada and (columna_fecha in df_filtrado.columns):
    # Asegurarse de que la columna de fecha en df_filtrado sea datetime para la comparación
    # (ya debería serlo por la conversión al principio de la página)
    if pd.api.types.is_datetime64_any_dtype(df_filtrado[columna_fecha]):
        df_filtrado = df_filtrado[
            (df_filtrado[columna_fecha] >= pd.to_datetime(fecha_inicio_seleccionada)) &
            (df_filtrado[columna_fecha] <= pd.to_datetime(fecha_fin_seleccionada))
        ]
    else:
        st.warning(f"La columna '{columna_fecha}' no es de tipo fecha. No se pudo aplicar el filtro de fecha.")

# --- Retroalimentación inmediata de los filtros, junto a los widgets ---
# df_filtrado ya incorpora revista(s) + colaborador(es) + sexo + rango de
# fechas en este punto, y es el DataFrame que usa cada sección de la página
# más abajo (ninguna sección recalcula desde df_dashboard_base). Se muestra
# aquí, en la barra lateral, para que el efecto de mover CUALQUIER filtro
# -- incluido el de fecha -- se note al instante, sin tener que bajar por
# toda la página a comprobarlo gráfico por gráfico.
st.sidebar.markdown("---")
st.sidebar.metric("Registros tras aplicar filtros", f"{len(df_filtrado):,}".replace(',', '.'))
if len(df_dashboard_base) > 0:
    st.sidebar.caption(f"De un total de {len(df_dashboard_base):,} registros disponibles.".replace(',', '.'))

st.markdown("---")
st.header("Visualizaciones")

if df_filtrado.empty:
    st.warning("⚠️ No hay datos disponibles con los filtros seleccionados. Por favor, ajuste los filtros en la barra lateral.")
else:
    st.info(f"Mostrando análisis para **{len(df_filtrado)}** registros después de aplicar filtros.")
    
    # --- AQUÍ COMENZAREMOS A AÑADIR LOS GRÁFICOS PASO A PASO ---
    st.markdown("### Área de visualizaciones")

    # --- PASO 0: RESUMEN GENERAL DEL CORPUS (PICTOGRAMA) ---
    st.markdown("---")
    st.subheader("0. Resumen general del corpus")

    if 'Colaborador' in df_filtrado.columns and bio_data_disponible and 'Sexo' in df_filtrado.columns:
        try:
            resumen_corpus = calcular_resumen_pictograma(
                df_filtrado,
                col_colaborador='Colaborador',
                col_sexo='Sexo',
                etiquetas_anonimos=ETIQUETAS_ANONIMOS
            )

            escala_pictograma = st.slider(
                "Unidades representadas por cada punto:",
                min_value=10,
                max_value=500,
                value=100,
                step=10,
                key="slider_escala_pictograma",
                help="Controla a cuántas entradas equivale cada punto del pictograma."
            )

            titulo_pictograma, subtitulo_pictograma = widget_editor_titulo(
                clave="resumen_corpus",
                titulo_auto=f"Resumen general del corpus (● = {escala_pictograma} unidades)",
            )
            fig_resumen_corpus = crear_grafico_pictograma(
                resumen_corpus, escala=escala_pictograma,
                titulo=titulo_pictograma, subtitulo=subtitulo_pictograma,
            )
            if fig_resumen_corpus:
                st.plotly_chart(fig_resumen_corpus, use_container_width=True)
                mostrar_descarga_publicacion(fig_resumen_corpus, clave="resumen_corpus")
            else:
                st.info("No hay datos suficientes para generar el resumen del corpus.")
        except Exception as e:
            st.error(f"Error al generar el resumen general del corpus: {e}")
            st.exception(e)
    else:
        st.info("Este resumen requiere datos biográficos integrados (columna 'Sexo'). Actívalo desde la página de 'Inicio' para verlo.")

    # --- CRONOLOGÍA: VIGENCIA DE LAS REVISTAS (acompaña el resumen general) ---
    st.markdown("#### Cronología: vigencia de las revistas")
    fig_cronologia_revistas = None  # Inicializada antes del try para evitar NameError si el bloque falla
    huecos_corpus_revistas = []  # Idem: la usa también el gráfico de evolución de tipologías (Paso 4)

    if 'Revista' in df_filtrado.columns and columna_fecha in df_filtrado.columns:
        try:
            n_fechas_invalidas_cronologia = contar_registros_fecha_invalida(df_filtrado, col_fecha=columna_fecha)
            if n_fechas_invalidas_cronologia:
                st.caption(f"⚠️ {n_fechas_invalidas_cronologia} registro(s) con fecha no interpretable, excluidos de este gráfico.")

            col_umbral_huecos, col_marcas_numeros, col_titulos_cortos = st.columns(3)
            umbral_huecos_anios = col_umbral_huecos.number_input(
                "Umbral de huecos (años):",
                min_value=1, max_value=20, value=3, step=1,
                key="umbral_huecos_cronologia",
                help="Periodos sin ninguna revista activa, de al menos esta duración, se resaltan en el gráfico."
            )
            mostrar_marcas_numeros_cronologia = col_marcas_numeros.checkbox(
                "Marcar números registrados", value=True, key="cb_marcas_numeros_cronologia"
            )
            usar_titulos_cortos_cronologia = col_titulos_cortos.checkbox(
                "Usar títulos cortos", value=bool(TITULOS_CORTOS_REVISTAS), key="cb_titulos_cortos_cronologia",
                help="Se definen en TITULOS_CORTOS_REVISTAS, al inicio de este archivo." if TITULOS_CORTOS_REVISTAS
                     else "Diccionario TITULOS_CORTOS_REVISTAS vacío: no hay títulos cortos definidos todavía.",
                disabled=not TITULOS_CORTOS_REVISTAS,
            )
            titulos_cortos_a_aplicar = TITULOS_CORTOS_REVISTAS if usar_titulos_cortos_cronologia else None

            vigencia_revistas = calcular_vigencia_revistas(
                df_filtrado,
                col_revista='Revista',
                col_fecha=columna_fecha,
                col_fasciculo='Fascículo',
                titulos_cortos=titulos_cortos_a_aplicar,
            )
            numeros_revistas = calcular_numeros_por_revista(
                df_filtrado,
                col_revista='Revista',
                col_fecha=columna_fecha,
                titulos_cortos=titulos_cortos_a_aplicar,
            )
            # Los huecos se calculan sobre el corpus COMPLETO (tras los filtros de
            # la barra lateral), no sobre el subconjunto que los filtros de abajo
            # terminen mostrando: "sin revistas en el corpus" debe seguir siendo
            # una afirmación sobre el corpus real, no un artefacto de qué revistas
            # se decidió mostrar en pantalla.
            huecos_corpus_revistas = calcular_huecos_corpus(vigencia_revistas, min_anios=umbral_huecos_anios)

            # --- Acotar revistas mostradas (útil con corpus grandes, 40+ revistas) ---
            vigencia_revistas_mostrar = vigencia_revistas
            if not vigencia_revistas.empty:
                with st.expander(f"🔍 Acotar revistas mostradas ({len(vigencia_revistas)} en total)", expanded=False):
                    col_rango_numeros, col_rango_decadas = st.columns(2)

                    max_numeros_disponible = int(vigencia_revistas['Números'].max())
                    if max_numeros_disponible > 1:
                        rango_numeros_sel = col_rango_numeros.slider(
                            "Número de fascículos registrados:",
                            min_value=1, max_value=max_numeros_disponible,
                            value=(1, max_numeros_disponible),
                            key="rango_numeros_cronologia",
                            help="P. ej. 1–12 para aislar revistas efímeras/pequeñas, o el extremo superior para las más prolíficas."
                        )
                    else:
                        rango_numeros_sel = (1, max_numeros_disponible)
                        col_rango_numeros.caption("Todas las revistas tienen 1 número registrado.")

                    decada_min_corpus = (vigencia_revistas['Fecha Inicio'].min().year // 10) * 10
                    decada_max_corpus = (vigencia_revistas['Fecha Fin'].max().year // 10) * 10
                    if decada_min_corpus < decada_max_corpus:
                        rango_decadas_sel = col_rango_decadas.slider(
                            "Rango de décadas:",
                            min_value=decada_min_corpus, max_value=decada_max_corpus,
                            value=(decada_min_corpus, decada_max_corpus), step=10,
                            key="rango_decadas_cronologia",
                            help="Muestra solo revistas cuya vigencia se solapa con estas décadas (no recorta su barra)."
                        )
                    else:
                        rango_decadas_sel = (decada_min_corpus, decada_max_corpus)
                        col_rango_decadas.caption("Todas las revistas caen en la misma década.")

                    fecha_decada_desde = pd.Timestamp(year=rango_decadas_sel[0], month=1, day=1)
                    fecha_decada_hasta = pd.Timestamp(year=rango_decadas_sel[1] + 10, month=1, day=1)

                    vigencia_revistas_mostrar = vigencia_revistas[
                        vigencia_revistas['Números'].between(rango_numeros_sel[0], rango_numeros_sel[1])
                        & (vigencia_revistas['Fecha Fin'] >= fecha_decada_desde)
                        & (vigencia_revistas['Fecha Inicio'] < fecha_decada_hasta)
                    ]

                    if len(vigencia_revistas_mostrar) < len(vigencia_revistas):
                        st.caption(
                            f"Mostrando {len(vigencia_revistas_mostrar)} de {len(vigencia_revistas)} revistas según los filtros de arriba. "
                            "Los huecos marcados reflejan el corpus completo, no esta selección."
                        )

            numeros_revistas_mostrar = (
                numeros_revistas[numeros_revistas['Revista'].isin(vigencia_revistas_mostrar['Revista'])]
                if not numeros_revistas.empty else numeros_revistas
            )

            titulo_cronologia, subtitulo_cronologia = widget_editor_titulo(
                clave="cronologia_revistas",
                titulo_auto="Vigencia de las revistas en el corpus",
                subtitulo_auto="Barra: del primer al último número registrado · Marcas: números presentes en el corpus",
            )
            fig_cronologia_revistas = crear_grafico_cronologia_revistas(
                vigencia_revistas_mostrar,
                numeros_revistas_mostrar,
                huecos=huecos_corpus_revistas,
                contexto=BANDAS_CONTEXTO_HISTORICO_REVISTAS,
                col_fecha=columna_fecha,
                mostrar_marcas_numeros=mostrar_marcas_numeros_cronologia,
                titulo=titulo_cronologia,
                subtitulo=subtitulo_cronologia,
            )

            if fig_cronologia_revistas:
                st.plotly_chart(fig_cronologia_revistas, use_container_width=True)

                st.caption("📥 Descargas para publicación")
                mostrar_descarga_publicacion(fig_cronologia_revistas, clave="cronologia_revistas")
                mostrar_descargas_estaticas(fig_cronologia_revistas, clave="cronologia_revistas", scale=3)

                csv_vigencia_revistas = preparar_csv_para_descarga(vigencia_revistas_mostrar)
                if csv_vigencia_revistas:
                    st.download_button(
                        "Descargar tabla de vigencia como CSV",
                        data=csv_vigencia_revistas,
                        file_name="vigencia_revistas.csv",
                        mime="text/csv",
                        key="dl_csv_vigencia_revistas"
                    )
            elif vigencia_revistas.empty:
                st.info("No hay suficientes fechas válidas para calcular la vigencia de las revistas.")
            else:
                st.info("Ninguna revista coincide con los filtros de 'Acotar revistas mostradas'. Ajusta los rangos de arriba.")
        except Exception as e:
            st.error(f"Error al generar la cronología de las revistas: {e}")
            st.exception(e)
    else:
        st.info(f"Esta visualización requiere las columnas 'Revista' y '{columna_fecha}'.")

    # --- FIN PASO 0 ---

# --- PASO 1: GRÁFICO DE FRECUENCIA DE COLABORADORES APILADO POR TIPOLOGÍA TEXTUAL ---
    st.markdown("---") # Separador visual
    st.subheader("1. Colaboradores más activos y sus tipologías textuales")

    col_colaborador = "Colaborador" 
    col_tipologia = "Tipología"    # O "Tipo Publicación", según tu CORE_COLUMNS

    if col_colaborador in df_filtrado.columns and col_tipologia in df_filtrado.columns:
        
        # --- Checkbox para descartar anónimos ANTES de este gráfico específico ---
        # Usar una clave única para el checkbox para evitar conflictos
        descartar_anonimos_tipologia = st.checkbox(
            "Descartar colaboraciones anónimas para este gráfico", 
            value=True,  # Por defecto, descartar anónimos
            key="cb_anonimos_tipologia"
        )

        df_para_grafico_tipologia = df_filtrado.copy() # Trabajar con una copia para no alterar df_filtrado globalmente
        num_anonimos_descartados_tipologia = 0

        if descartar_anonimos_tipologia:
            # Usar la lista de etiquetas para identificar anónimos
            es_anonimo = df_para_grafico_tipologia[col_colaborador].isin(ETIQUETAS_ANONIMOS)
            num_anonimos_descartados_tipologia = es_anonimo.sum()
            
            # Filtrar para quitar los anónimos
            df_para_grafico_tipologia = df_para_grafico_tipologia[~es_anonimo] # ~ invierte la condición booleana

            if num_anonimos_descartados_tipologia > 0:
                st.metric(label="Colaboraciones anónimas descartadas (para este gráfico)", value=num_anonimos_descartados_tipologia)
            else:
                st.info("No se encontraron colaboraciones anónimas para descartar con la etiqueta 'Anónimo' o 'Anonymous'.")
        
        # Ahora usar df_para_grafico_tipologia para el resto de la lógica del gráfico
        if not df_para_grafico_tipologia.empty:
            try:
                # Contar publicaciones por colaborador y tipología del df ya filtrado (o no) de anónimos
                colab_tipologia_counts = df_para_grafico_tipologia.groupby([col_colaborador, col_tipologia]).size().reset_index(name='Frecuencia')

                # Calcular el total de publicaciones por colaborador para identificar a los más activos
                total_pubs_por_colab = colab_tipologia_counts.groupby(col_colaborador)['Frecuencia'].sum().sort_values(ascending=False)
                
                if not total_pubs_por_colab.empty:
                    num_colaboradores_disponibles = len(total_pubs_por_colab)
                    rango_inicio_tipologia, rango_fin_tipologia = 0, 0 # Inicializar
                    df_grafico_colab_tipologia_final = pd.DataFrame() # Inicializar para evitar NameError si no hay top a mostrar
                    colaborador_a_resaltar_tipologia = None

                    if num_colaboradores_disponibles == 1:
                        # Si solo hay un colaborador, no necesitamos un slider para elegir el rango.
                        # Simplemente mostramos ese único colaborador.
                        st.info("Solo hay 1 colaborador disponible para mostrar con los filtros y opciones actuales.")
                        rango_inicio_tipologia, rango_fin_tipologia = 1, 1
                    elif num_colaboradores_disponibles > 1:
                        # Usamos columnas para poner los controles uno al lado del otro
                        col_rango_tipologia, col_resaltar_tipologia = st.columns([2, 1])

                        with col_rango_tipologia:
                            slider_max_val = min(50, num_colaboradores_disponibles)
                            rango_inicio_tipologia, rango_fin_tipologia = st.slider(
                                "Rango de colaboradores a mostrar (por número de publicaciones):",
                                min_value=1,
                                max_value=slider_max_val,
                                value=(1, min(15, slider_max_val)),
                                key="slider_rango_colabs_tipologia_v3",
                                help=f"Mueve ambos extremos para ver, por ejemplo, del puesto 5 al 15 o del 20 al 25 (máximo {slider_max_val})."
                            )

                        with col_resaltar_tipologia:
                            # Extraemos solo los colaboradores que se van a graficar para el selector
                            colaboradores_en_grafico_tipologia = total_pubs_por_colab.iloc[
                                rango_inicio_tipologia - 1:rango_fin_tipologia
                            ].index.tolist()

                            colaborador_a_resaltar_tipologia = st.selectbox(
                                "🔍 Resaltar un colaborador:",
                                options=["Ninguno"] + colaboradores_en_grafico_tipologia,
                                index=0,
                                key="resaltar_colaborador_tipologia"
                            )
                            # Si elige "Ninguno", pasamos None
                            if colaborador_a_resaltar_tipologia == "Ninguno":
                                colaborador_a_resaltar_tipologia = None
                    else: # num_colaboradores_disponibles es 0 (aunque if not total_pubs_por_colab.empty ya lo cubre)
                        st.info("No hay colaboradores para mostrar.")
                        # No se procede a graficar si rango_fin_tipologia sigue siendo 0

                    if rango_fin_tipologia > 0: # Solo proceder si hay algo que mostrar
                        top_colaboradores_nombres = total_pubs_por_colab.iloc[rango_inicio_tipologia - 1:rango_fin_tipologia].index
                        df_grafico_colab_tipologia_final = colab_tipologia_counts[colab_tipologia_counts[col_colaborador].isin(top_colaboradores_nombres)]

                    if not df_grafico_colab_tipologia_final.empty:
                        # Título dinámico: "top N" si el rango empieza en el puesto 1, o el rango exacto en otro caso
                        if rango_inicio_tipologia == 1:
                            titulo_tipologia = f"Distribución de tipologías textuales para el top {rango_fin_tipologia} colaboradores"
                        else:
                            titulo_tipologia = f"Distribución de tipologías textuales para colaboradores del puesto {rango_inicio_tipologia} al {rango_fin_tipologia}"

                        titulo_tipologia, subtitulo_tipologia = widget_editor_titulo(
                            clave="colaboradores_tipologia", titulo_auto=titulo_tipologia,
                        )

                        # Crear el gráfico de barras apiladas
                        fig_colab_tipologia = px.bar(
                            df_grafico_colab_tipologia_final,
                            x='Frecuencia',
                            y=col_colaborador,
                            orientation='h',
                            color=col_tipologia,
                            labels={
                                col_colaborador: "Colaborador",
                                'Frecuencia': "Número de publicaciones",
                                col_tipologia: "Tipología textual"
                            },
                            barmode='stack'
                        )
                        fig_colab_tipologia.update_layout(title=construir_titulo_figura(titulo_tipologia, subtitulo_tipologia))

                        # Streamlit sustituye, solo en su propio navegador, los colores por
                        # defecto de esta figura (ver corregir_colores_placeholder_streamlit).
                        # Los resolvemos aquí mismo para que el cálculo de contraste del
                        # contorno de resaltado (más abajo) trabaje sobre el color real, no
                        # sobre el marcador interno que Streamlit todavía no ha traducido.
                        corregir_colores_placeholder_streamlit(fig_colab_tipologia)

                        # Ajustar el layout para que el colaborador con más frecuencia esté arriba
                        fig_colab_tipologia.update_layout(
                            yaxis={'categoryorder': 'total ascending'}, # Ordena las barras por la frecuencia
                            xaxis_title="Número de publicaciones",
                            yaxis_title="Colaborador"
                        )

                        # Resaltar visualmente al colaborador seleccionado con un contorno en sus barras.
                        # No se usa color de relleno porque el color ya codifica la Tipología. El
                        # contorno es siempre oscuro (ver COLOR_BORDE_RESALTADO): la mitad de su
                        # trazo linda con el fondo blanco del gráfico, así que un contorno claro
                        # sería invisible ahí sin importar qué tan oscuro sea el relleno resaltado.
                        if colaborador_a_resaltar_tipologia:
                            for trace in fig_colab_tipologia.data:
                                anchos = [3 if y == colaborador_a_resaltar_tipologia else 0 for y in trace.y]
                                colores = [COLOR_BORDE_RESALTADO if y == colaborador_a_resaltar_tipologia else 'rgba(0,0,0,0)' for y in trace.y]
                                trace.marker.line.width = anchos
                                trace.marker.line.color = colores

                            # Refuerzo adicional: el nombre del colaborador resaltado también se
                            # pone en negrita en el eje, sin depender de ningún color.
                            orden_ascendente_tipologia = list(reversed(list(top_colaboradores_nombres)))
                            resaltar_etiqueta_eje(fig_colab_tipologia, orden_ascendente_tipologia, colaborador_a_resaltar_tipologia, eje='y')

                        aplicar_estilo_legible(fig_colab_tipologia)
                        st.plotly_chart(fig_colab_tipologia, use_container_width=True)
                        mostrar_descarga_publicacion(fig_colab_tipologia, clave="colaboradores_tipologia")
                    else:
                        st.info("No hay suficientes datos para mostrar el gráfico de frecuencia de colaboradores por tipología con los filtros y selecciones actuales.")
                else:
                    st.info("No hay colaboradores para mostrar después de aplicar los filtros (y posiblemente descartar anónimos).")


            except Exception as e:
                st.error(f"Error al generar el gráfico de frecuencia por tipología: {e}")
                st.exception(e)
        else: # Si df_para_grafico_tipologia está vacío después de descartar anónimos (o si df_filtrado original lo estaba)
             st.info("No hay datos para mostrar después de aplicar los filtros (y posiblemente descartar anónimos).")
    else:
        missing_cols_tipologia = []
        if col_colaborador not in df_filtrado.columns:
            missing_cols_tipologia.append(col_colaborador)
        if col_tipologia not in df_filtrado.columns:
            missing_cols_tipologia.append(col_tipologia)
        st.warning(f"Faltan las columnas necesarias ({', '.join(missing_cols_tipologia)}) en los datos seleccionados para este gráfico.")

    # --- FIN PASO 1 ---


    # --- PASO 2: GRÁFICO DE AUTORES MEJOR CONECTADOS (NÚMERO DE REVISTAS) ---
    st.markdown("---")
    st.subheader("2. Colaboradores mejor conectados (por número de revistas distintas en las que aparecen)")

    col_colaborador = "Colaborador"
    col_revista = "Revista"

    if col_colaborador in df_filtrado.columns and col_revista in df_filtrado.columns:   
        try:
            datos_conexiones = calcular_conexiones_autor(df_filtrado, col_autor=col_colaborador, col_revista=col_revista)

            if st.session_state.get('cb_anonimos_tipologia', True):
                datos_conexiones = datos_conexiones[~datos_conexiones[col_colaborador].isin(ETIQUETAS_ANONIMOS)]

            if not datos_conexiones.empty:
                num_autores_disponibles = len(datos_conexiones)

                if num_autores_disponibles == 1:
                    st.info("Solo hay 1 autor conectado disponible para mostrar.")
                    rango_inicio_conectados, rango_fin_conectados = 1, 1
                    autor_a_resaltar = None
                else:
                    # Usamos columnas para poner los controles uno al lado del otro
                    col_control1, col_control2 = st.columns([2, 1])

                    with col_control1:
                        max_slider_val = min(50, num_autores_disponibles)
                        rango_inicio_conectados, rango_fin_conectados = st.slider(
                            "Rango de posiciones a mostrar (por número de revistas distintas):",
                            min_value=1,
                            max_value=max_slider_val,
                            value=(1, min(15, max_slider_val)),
                            key="slider_rango_conectados_v3",
                            help="Mueve ambos extremos para ver, por ejemplo, del puesto 5 al 15 o del 20 al 25."
                        )

                    with col_control2:
                        # Extraemos solo los autores que se van a graficar para el selector
                        autores_en_grafico = datos_conexiones.iloc[rango_inicio_conectados - 1:rango_fin_conectados][col_colaborador].tolist()

                        autor_a_resaltar = st.selectbox(
                            "🔍 Resaltar un autor:",
                            options=["Ninguno"] + autores_en_grafico,
                            index=0,
                            key="resaltar_autor_conexiones"
                        )
                        # Si elige "Ninguno", pasamos None a la función
                        if autor_a_resaltar == "Ninguno":
                            autor_a_resaltar = None

                # 4. Crear y mostrar el gráfico PASANDO el rango y el argumento highlight_item
                if rango_inicio_conectados == 1:
                    titulo_auto_conexiones = f"Top {rango_fin_conectados - rango_inicio_conectados + 1} Colaboradores por número de revistas distintas"
                else:
                    titulo_auto_conexiones = f"Colaboradores del puesto {rango_inicio_conectados} al {rango_fin_conectados} por número de revistas distintas"
                titulo_conexiones, subtitulo_conexiones = widget_editor_titulo(
                    clave="colaboradores_conectados", titulo_auto=titulo_auto_conexiones,
                )
                fig_conexiones = crear_grafico_conexiones(
                    datos_conexiones,
                    rango_inicio=rango_inicio_conectados,
                    rango_fin=rango_fin_conectados,
                    highlight_item=autor_a_resaltar,
                    titulo=titulo_conexiones,
                    subtitulo=subtitulo_conexiones,
                )
                
                if fig_conexiones:
                    st.plotly_chart(fig_conexiones, use_container_width=True)
                    mostrar_descarga_publicacion(fig_conexiones, clave="colaboradores_conectados")
                else:
                    st.info("No hay datos para mostrar en el gráfico de conexiones con la selección actual.")
            
            else:
                st.info("No hay datos de autores conectados para mostrar con los filtros aplicados.")

        except Exception as e:
            st.error(f"Error al generar el gráfico de autores conectados: {e}")
            st.exception(e)
    else:
        st.warning(f"Se necesitan las columnas '{col_colaborador}' y '{col_revista}' para este análisis.")

    # --- FIN PASO 2 ---

    # --- PASO 3: GRÁFICO DE TIPOLOGÍAS TEXTUALES MÁS POPULARES ---
    st.markdown("---")
    st.subheader("3. Tipologías textuales más populares")

    col_tipologia = "Tipología"

    if col_tipologia in df_filtrado.columns:
        try:
            # 1. Procesar los datos
            datos_frecuencia_tipologia = calcular_frecuencia_tipologia(df_filtrado, col_tipologia=col_tipologia)

            if not datos_frecuencia_tipologia.empty:
                num_tipologias_disponibles = len(datos_frecuencia_tipologia)
                num_top_tipologias = 0 # Inicializar

                # 2. Lógica condicional para el widget del "Top N"
                if num_tipologias_disponibles == 1:
                    st.info("Solo hay 1 tipología disponible para mostrar con los filtros actuales.")
                    num_top_tipologias = 1
                elif num_tipologias_disponibles > 1:
                    # Si hay más de una, mostrar el slider con un rango válido
                    max_slider_val = min(25, num_tipologias_disponibles)
                    default_slider_val = min(10, max_slider_val)
                    num_top_tipologias = st.slider(
                        "Número de tipologías a mostrar:",
                        min_value=1,
                        max_value=max_slider_val,
                        value=default_slider_val,
                        key="slider_top_tipologias_v3" # Actualizar clave por si acaso
                    )
                
                # 3. Crear y mostrar el gráfico solo si hay algo que mostrar
                if num_top_tipologias > 0:
                    titulo_grafico = f"Top {num_top_tipologias} Tipologías textuales más populares"
                    titulo_grafico, subtitulo_tipologias_populares = widget_editor_titulo(
                        clave="tipologias_populares", titulo_auto=titulo_grafico,
                    )
                    fig_tipologias = crear_grafico_frecuencia(
                        datos_frecuencia_tipologia,
                        top_n=num_top_tipologias,
                        col_categoria=col_tipologia,
                        titulo=titulo_grafico,
                        subtitulo=subtitulo_tipologias_populares,
                    )
                    if fig_tipologias:
                        st.plotly_chart(fig_tipologias, use_container_width=True)
                        mostrar_descarga_publicacion(fig_tipologias, clave="tipologias_populares")
                # Si num_top_tipologias es 0, no se hace nada, lo cual es correcto.
            
            else:
                st.info("No hay datos de tipologías para mostrar con los filtros aplicados.")

        except Exception as e:
            st.error(f"Error al generar el gráfico de tipologías populares: {e}")
            st.exception(e)
    else:
        st.warning(f"Se necesita la columna '{col_tipologia}' para este análisis.")

    # --- FIN PASO 3 ---

    # --- PASO 4: GRÁFICO DE EVOLUCIÓN DE TIPOLOGÍAS POR AÑO ---
    st.markdown("---")
    st.subheader("4. Evolución de tipologías textuales a lo largo del tiempo")

    col_tipologia = "Tipología"
    col_fecha = "Fecha Publicación"

    if col_tipologia in df_filtrado.columns and col_fecha in df_filtrado.columns:      
        try:
            # 1. Procesar los datos de evolución
            datos_evolucion = calcular_evolucion_tipologia_por_ano(df_filtrado, col_fecha=col_fecha, col_tipologia=col_tipologia)

            if not datos_evolucion.empty:
                # 2. Permitir al usuario filtrar las tipologías a mostrar en el gráfico
                #    para evitar que sea demasiado denso.
                
                # Obtener la lista de todas las tipologías disponibles en los datos filtrados
                lista_tipologias_disponibles = sorted(datos_evolucion[col_tipologia].unique())
                
                # Seleccionar por defecto las 5 más frecuentes en general
                top_5_tipologias = df_filtrado[col_tipologia].value_counts().nlargest(5).index.tolist()
                
                tipologias_seleccionadas = st.multiselect(
                    "Selecciona las tipologías a visualizar en el gráfico de evolución:",
                    options=lista_tipologias_disponibles,
                    default=top_5_tipologias, # Sugerir las 5 más populares por defecto
                    key="multiselect_evolucion_tipologia"
                )

                if tipologias_seleccionadas:
                    # Filtrar los datos de evolución para mostrar solo las tipologías seleccionadas
                    df_grafico_evolucion = datos_evolucion[datos_evolucion[col_tipologia].isin(tipologias_seleccionadas)]

                    # 3. Crear y mostrar el gráfico
                    titulo_evolucion, subtitulo_evolucion = widget_editor_titulo(
                        clave="evolucion_tipologias",
                        titulo_auto="Evolución de tipologías textuales seleccionadas por año",
                    )
                    fig_evolucion = crear_grafico_evolucion(
                        df_grafico_evolucion,
                        col_ano='Año',
                        col_categoria=col_tipologia,
                        titulo=titulo_evolucion,
                        subtitulo=subtitulo_evolucion,
                        huecos=huecos_corpus_revistas,
                    )

                    if fig_evolucion:
                        st.plotly_chart(fig_evolucion, use_container_width=True)
                        mostrar_descarga_publicacion(fig_evolucion, clave="evolucion_tipologias")
                    else:
                        st.info("No hay datos para mostrar en el gráfico de evolución con las tipologías seleccionadas.")
                else:
                    st.info("Por favor, seleccione al menos una tipología para visualizar su evolución.")
            else:
                st.info("No hay datos de evolución de tipologías para mostrar con los filtros aplicados.")

        except Exception as e:
            st.error(f"Error al generar el gráfico de evolución: {e}")
            st.exception(e)
    else:
        st.warning(f"Se necesitan las columnas '{col_tipologia}' y '{col_fecha}' para este análisis.")

    # --- FIN PASO 4 ---

    # --- PASO 5 y 6: ANÁLISIS DE TRADUCCIONES ---
    st.markdown("---")
    st.subheader("5. Análisis de traducciones")

    # Columnas requeridas para estos análisis
    col_traduccion = 'Traducción'
    col_traductor = 'Traductor'
    col_tipologia_trad = 'Tipología'
    col_autor_trad = 'Colaborador'

    # Solo mostrar esta sección si las columnas existen en los datos seleccionados
    if all(col in df_filtrado.columns for col in [col_traduccion, col_traductor, col_tipologia_trad, col_autor_trad]):
        try:
            # 1. Procesar los datos (la función ahora devuelve 3 DataFrames)
            df_frec_traductores, df_frec_tipologias_trad, df_frec_autores_trad = analizar_traducciones(
                df_filtrado,
                col_traduccion=col_traduccion,
                col_traductor=col_traductor,
                col_tipologia=col_tipologia_trad,
                col_autor=col_autor_trad
            )
            
            # Layout en dos columnas para los gráficos sobre personas
            col1, col2 = st.columns(2)

            with col1:
                st.markdown("##### Traductores más frecuentes")
                # Checkbox para anónimos
                descartar_trad_anon = st.checkbox("Descartar traductores anónimos", value=True, key="cb_trad_anon_v2")
                
                df_traductores_filtrado = df_frec_traductores.copy()
                if descartar_trad_anon and not df_traductores_filtrado.empty:
                    filtro_anon = df_traductores_filtrado['Traductor'].isin(ETIQUETAS_ANONIMOS)
                    num_anon = df_traductores_filtrado[filtro_anon]['Frecuencia'].sum()
                    if num_anon > 0:
                        st.metric(label="Traductores anónimos descartadas:", value=int(num_anon))
                    df_traductores_filtrado = df_traductores_filtrado[~filtro_anon]

                if not df_traductores_filtrado.empty:
                    num_traductores = len(df_traductores_filtrado)
                    if num_traductores == 1:
                        st.info("Solo hay 1 traductor para mostrar.")
                        num_top_traductores = 1
                    else:
                        num_top_traductores = st.slider(
                            "Número de traductores a mostrar:", 1, min(25, num_traductores), min(10, num_traductores),
                            key="slider_top_traductores_v2"
                        )
                    titulo_traductores, subtitulo_traductores = widget_editor_titulo(
                        clave="traductores_frecuentes", titulo_auto=f"Top {num_top_traductores} Traductores",
                    )
                    fig_traductores = crear_grafico_frecuencia(
                        df_traductores_filtrado, num_top_traductores, 'Traductor', 'Frecuencia',
                        titulo=titulo_traductores, subtitulo=subtitulo_traductores,
                    )
                    if fig_traductores:
                        st.plotly_chart(fig_traductores, use_container_width=True)
                        mostrar_descarga_publicacion(fig_traductores, clave="traductores_frecuentes")
                else:
                    st.info("No hay datos de traductores para mostrar.")

            with col2:
                st.markdown("##### Autores más traducidos")
                # Checkbox para anónimos
                descartar_autor_anon = st.checkbox("Descartar autores anónimos", value=True, key="cb_autor_anon_v2")

                df_autores_filtrado = df_frec_autores_trad.copy()
                if descartar_autor_anon and not df_autores_filtrado.empty:
                    filtro_anon_autor = df_autores_filtrado['Colaborador'].isin(ETIQUETAS_ANONIMOS)
                    num_anon_autor = df_autores_filtrado[filtro_anon_autor]['Frecuencia'].sum()
                    if num_anon_autor > 0:
                        st.metric(label="Autores anónimos descartados:", value=int(num_anon_autor))
                    df_autores_filtrado = df_autores_filtrado[~filtro_anon_autor]

                if not df_autores_filtrado.empty:
                    num_autores = len(df_autores_filtrado)
                    if num_autores == 1:
                        st.info("Solo hay 1 autor traducido para mostrar.")
                        num_top_autores = 1
                    else:
                        num_top_autores = st.slider(
                            "Número de autores traducidos a mostrar:", 1, min(25, num_autores), min(10, num_autores),
                            key="slider_top_autores_trad"
                        )
                    titulo_autores_trad, subtitulo_autores_trad = widget_editor_titulo(
                        clave="autores_mas_traducidos", titulo_auto=f"Top {num_top_autores} autores más traducidos",
                    )
                    fig_autores_trad = crear_grafico_frecuencia(
                        df_autores_filtrado, num_top_autores, 'Colaborador', 'Frecuencia',
                        titulo=titulo_autores_trad, subtitulo=subtitulo_autores_trad,
                    )
                    if fig_autores_trad:
                        st.plotly_chart(fig_autores_trad, use_container_width=True)
                        mostrar_descarga_publicacion(fig_autores_trad, clave="autores_mas_traducidos")
                else:
                    st.info("No hay datos de autores traducidos para mostrar.")

            st.markdown("---") # Separador antes del último gráfico
            st.markdown("##### Tipologías más traducidas")
            if not df_frec_tipologias_trad.empty:
                num_tipologias = len(df_frec_tipologias_trad)
                if num_tipologias == 1:
                    st.info("Solo hay 1 tipología traducida para mostrar.")
                    num_top_tipos_trad = 1
                else:
                    num_top_tipos_trad = st.slider(
                        "Número de tipologías traducidas a mostrar:", 1, min(25, num_tipologias), min(10, num_tipologias),
                        key="slider_top_tipos_trad_v2"
                    )
                titulo_tipos_trad, subtitulo_tipos_trad = widget_editor_titulo(
                    clave="tipologias_mas_traducidas", titulo_auto=f"Top {num_top_tipos_trad} Tipologías Traducidas",
                )
                fig_tipos_trad = crear_grafico_frecuencia(
                    df_frec_tipologias_trad, num_top_tipos_trad, 'Tipología', 'Frecuencia',
                    titulo=titulo_tipos_trad, subtitulo=subtitulo_tipos_trad,
                )
                if fig_tipos_trad:
                    st.plotly_chart(fig_tipos_trad, use_container_width=True)
                    mostrar_descarga_publicacion(fig_tipos_trad, clave="tipologias_mas_traducidas")
            else:
                st.info("No hay datos de tipologías en las publicaciones marcadas como traducción.")
        
        except Exception as e:
            st.error(f"Error al generar los análisis de traducción: {e}")
            st.exception(e)

        # --- DIAGRAMA ALUVIAL: CIRCUITOS DE MEDIACIÓN DE LAS TRADUCCIONES ---
        st.markdown("---")
        st.markdown("##### Circuitos de mediación de las traducciones (diagrama aluvial)")

        col_idioma_aluvial = 'Idioma Original'
        fig_aluvial_traducciones = None  # Inicializada antes del try

        columnas_requeridas_aluvial = [col_traduccion, col_idioma_aluvial, col_traductor, 'Revista', col_autor_trad]
        if all(col in df_filtrado.columns for col in columnas_requeridas_aluvial):
            try:
                mediacion_df = cargar_mediacion_traductores()
                mapa_mediacion_traductores = dict(zip(mediacion_df['traductor'], mediacion_df['tipo_mediacion']))
                if mediacion_df.empty:
                    st.caption("⚠️ No se encontró (o está vacío) 'data/mediacion_traductores.csv': "
                               "ningún traductor se clasificará como institucional todavía.")

                col_modo, col_autor_chk, col_frac_chk = st.columns(3)
                modo_mediacion_sel = col_modo.radio(
                    "Modo de mediación:", options=['Tipo', 'Traductor'], index=0,
                    key="radio_modo_mediacion_aluvial", horizontal=True,
                    help="'Tipo': Traductor identificado / Revista o redacción / Anónimo o sin dato. "
                         "'Traductor': nombres individuales (top N + 'Otros traductores')."
                )
                incluir_autor_aluvial = col_autor_chk.checkbox(
                    "Mostrar columna 'Autor'", value=True, key="cb_incluir_autor_aluvial",
                    help="Desactívalo para la vista 'Circuito' (Lengua → Mediación → Revista), "
                         "la vista pensada para el artículo."
                )
                separar_multiples_aluvial = col_frac_chk.checkbox(
                    "Repartir fraccionalmente entre varios traductores (1/k)", value=False,
                    key="cb_separar_multiples_aluvial",
                    help="Separadores reconocidos: ';', '/' o ' Y ' en mayúscula como palabra aislada "
                         "(nunca ','). Por defecto (desactivado), cada texto cuenta como un único nodo, "
                         "sin dividir el valor completo de 'Traductor' — más seguro: en la auditoría de "
                         "este corpus no se encontraron separadores fiables de varios traductores."
                )

                idiomas_disponibles_aluvial = sorted(df_filtrado[col_idioma_aluvial].dropna().unique().tolist())
                resaltar_lengua_sel = st.selectbox(
                    "Resaltar una lengua original (atenúa el resto de bandas):",
                    options=['(Ninguna)'] + idiomas_disponibles_aluvial, index=0,
                    key="sel_resaltar_lengua_aluvial"
                )
                resaltar_valor_aluvial = None if resaltar_lengua_sel == '(Ninguna)' else resaltar_lengua_sel

                with st.expander("⚙️ Parámetros avanzados (tamaño de categorías, umbral y periodo propio)"):
                    col_n1, col_n2, col_n3, col_n4 = st.columns(4)
                    top_n_autores_sel = col_n1.number_input(
                        "Nº autores:", min_value=1, max_value=50, value=12, key="num_top_autores_aluvial"
                    )
                    top_n_traductores_sel = col_n2.number_input(
                        "Nº traductores:", min_value=0, max_value=50, value=12, key="num_top_traductores_aluvial",
                        help="Solo se usa en modo 'Traductor'."
                    )
                    top_n_revistas_sel = col_n3.number_input(
                        "Nº revistas:", min_value=1, max_value=50, value=15, key="num_top_revistas_aluvial"
                    )
                    umbral_minimo_aluvial = col_n4.number_input(
                        "Umbral mínimo por combinación:", min_value=0, max_value=200, value=0,
                        key="umbral_min_aluvial", help="Combinaciones con menos traducciones que este valor se descartan."
                    )

                    fecha_desde_aluvial, fecha_hasta_aluvial = None, None
                    if columna_fecha in df_filtrado.columns and not df_filtrado[columna_fecha].empty:
                        min_fecha_aluvial = df_filtrado[columna_fecha].min()
                        max_fecha_aluvial = df_filtrado[columna_fecha].max()
                        if pd.notna(min_fecha_aluvial) and pd.notna(max_fecha_aluvial):
                            st.markdown("###### Periodo propio de este gráfico (independiente del filtro de la barra lateral):")
                            col_p1, col_p2 = st.columns(2)
                            fecha_desde_aluvial = col_p1.date_input(
                                "Desde:", value=min_fecha_aluvial, min_value=min_fecha_aluvial,
                                max_value=max_fecha_aluvial, key="fecha_desde_aluvial"
                            )
                            fecha_hasta_aluvial = col_p2.date_input(
                                "Hasta:", value=max_fecha_aluvial, min_value=min_fecha_aluvial,
                                max_value=max_fecha_aluvial, key="fecha_hasta_aluvial"
                            )

                datos_aluvial = preparar_datos_aluvial(
                    df_filtrado,
                    col_idioma_original=col_idioma_aluvial,
                    col_colaborador=col_autor_trad,
                    col_traductor=col_traductor,
                    col_revista='Revista',
                    col_traduccion=col_traduccion,
                    col_fecha=columna_fecha,
                    etiquetas_anonimos=ETIQUETAS_ANONIMOS,
                    modo_mediacion='traductor' if modo_mediacion_sel == 'Traductor' else 'tipo',
                    incluir_autor=incluir_autor_aluvial,
                    top_n_autores=int(top_n_autores_sel),
                    top_n_traductores=int(top_n_traductores_sel),
                    top_n_revistas=int(top_n_revistas_sel),
                    umbral_minimo=int(umbral_minimo_aluvial),
                    separar_multiples=separar_multiples_aluvial,
                    mapa_mediacion=mapa_mediacion_traductores,
                    fecha_desde=fecha_desde_aluvial,
                    fecha_hasta=fecha_hasta_aluvial,
                    normalizacion_idioma=NORMALIZACION_IDIOMA_ORIGINAL_TRADUCCIONES,
                )

                columnas_dim_aluvial = (
                    ['Lengua original', 'Autor', 'Mediación', 'Revista'] if incluir_autor_aluvial
                    else ['Lengua original', 'Mediación', 'Revista']
                )

                if not datos_aluvial.empty:
                    st.info(f"Mostrando **{int(round(datos_aluvial['n'].sum()))}** traducciones representadas "
                            f"en **{len(datos_aluvial)}** combinaciones distintas.")

                titulo_aluvial, subtitulo_aluvial = widget_editor_titulo(
                    clave="aluvial_traducciones",
                    titulo_auto="Circuitos de mediación de las traducciones",
                    subtitulo_auto="Barra: combinación real de valores (lengua, mediación y revista) · "
                                   "Color: lengua original · Fuente: elaboración con Hemerograph",
                )
                fig_aluvial_traducciones = crear_grafico_aluvial_traducciones(
                    datos_aluvial, columnas_dimension=columnas_dim_aluvial, resaltar_valor=resaltar_valor_aluvial,
                    titulo=titulo_aluvial, subtitulo=subtitulo_aluvial,
                )

                if fig_aluvial_traducciones:
                    st.plotly_chart(fig_aluvial_traducciones, use_container_width=True)

                    st.caption("📥 Descargas para publicación")
                    mostrar_descarga_publicacion(fig_aluvial_traducciones, clave="aluvial_traducciones")
                    mostrar_descargas_estaticas(fig_aluvial_traducciones, clave="aluvial_traducciones", scale=3)

                    csv_aluvial = preparar_csv_para_descarga(datos_aluvial)
                    if csv_aluvial:
                        st.download_button(
                            "Descargar tabla agregada como CSV", data=csv_aluvial,
                            file_name="aluvial_traducciones.csv", mime="text/csv",
                            key="dl_csv_aluvial_traducciones"
                        )
                else:
                    st.info("No hay traducciones suficientes con los filtros/controles actuales para construir el diagrama.")
            except Exception as e:
                st.error(f"Error al generar el diagrama aluvial de traducciones: {e}")
                st.exception(e)
        else:
            st.info(f"Este diagrama requiere las columnas '{col_traduccion}', '{col_idioma_aluvial}', "
                    f"'{col_traductor}', 'Revista' y '{col_autor_trad}'.")
        # --- FIN DIAGRAMA ALUVIAL ---

    else:
        st.info("Para ver el análisis de traducciones, asegúrate de que las columnas 'Traducción', 'Traductor', 'Tipología' y 'Colaborador' estén seleccionadas en la página de Inicio y presentes en los datos.")

        # --- FIN PASO 5 y 6 ---

    st.markdown("---")
    st.subheader("Análisis de traducciones por revista")

    col_revista_trad = 'Revista'
    col_traduccion_trad = 'Traducción'
    col_tipologia_trad = 'Tipología'

    if all(col in df_filtrado.columns for col in [col_revista_trad, col_traduccion_trad, col_tipologia_trad]):
        try:
            df_traducciones_revista = calcular_traducciones_por_revista(
                df_filtrado, 
                col_revista=col_revista_trad, 
                col_traduccion=col_traduccion_trad,
                col_tipologia=col_tipologia_trad
            )
            
            if not df_traducciones_revista.empty:
                # 1. Obtener la lista de revistas únicas, ya ordenadas por la función de procesamiento
                revistas_disponibles = df_traducciones_revista['Revista'].unique()
                num_revistas_disponibles = len(revistas_disponibles)
                
                num_top_revistas = 0 # Inicializar
                
                # 2. Lógica para mostrar el slider solo si hay más de una revista
                if num_revistas_disponibles > 1:
                    slider_max_val = min(50, num_revistas_disponibles)
                    default_slider_val = min(10, slider_max_val)
                    num_top_revistas = st.slider(
                        "Número de revistas a mostrar:", 1, slider_max_val, default_slider_val,
                        key="slider_top_revistas_traducciones_stacked"
                    )
                elif num_revistas_disponibles == 1:
                    # Si solo hay una revista, la mostramos sin slider
                    num_top_revistas = 1

                # 3. Filtrar el DataFrame para mostrar solo las N revistas seleccionadas
                if num_top_revistas > 0:
                    # Seleccionar los nombres de las N revistas top
                    revistas_top_n = revistas_disponibles[:num_top_revistas]
                    # Filtrar el DataFrame original para incluir solo esas revistas
                    df_para_grafico = df_traducciones_revista[df_traducciones_revista['Revista'].isin(revistas_top_n)]

                # 4. Crear y mostrar el gráfico
                titulo_traducciones_revista, subtitulo_traducciones_revista = widget_editor_titulo(
                    clave="traducciones_por_revista", titulo_auto='Total de Traducciones por Revista y Tipología',
                )
                fig_traducciones_revista = crear_grafico_barras_apiladas_h(
                    df_para_grafico,
                    col_x='Total_Traducciones',
                    col_y='Revista',
                    col_color='Tipología',
                    titulo=titulo_traducciones_revista,
                    subtitulo=subtitulo_traducciones_revista,
                    label_x='Número de Traducciones',
                    label_y='Revista'
                )
                if fig_traducciones_revista:
                    st.plotly_chart(fig_traducciones_revista, use_container_width=True)
                    mostrar_descarga_publicacion(fig_traducciones_revista, clave="traducciones_por_revista")

            else:
                st.info("No se encontraron publicaciones marcadas como 'Traducción' con los filtros actuales.")

        except Exception as e:
            st.error(f"Ocurrió un error al generar el gráfico de traducciones por revista: {e}")
    else:
        st.warning(f"Para este análisis se requieren las columnas '{col_revista_trad}' y '{col_traduccion_trad}'.")


# --- GRÁFICO DE EVOLUCIÓN DE TRADUCCIONES POR TIPOLOGÍA ---
st.markdown("---")
st.subheader("Evolución de traducciones por tipología a lo largo del tiempo")

col_tipologia_trad_evo = "Tipología"
col_fecha_trad_evo = "Fecha Publicación"
col_traduccion_trad_evo = "Traducción"

if all(col in df_filtrado.columns for col in [col_tipologia_trad_evo, col_fecha_trad_evo, col_traduccion_trad_evo]):      
    try:
        # 1. Procesar los datos con la nueva función
        datos_evolucion_trad = calcular_evolucion_traducciones_por_tipologia(
            df_filtrado, 
            col_fecha=col_fecha_trad_evo, 
            col_tipologia=col_tipologia_trad_evo,
            col_traduccion=col_traduccion_trad_evo
        )

        if not datos_evolucion_trad.empty:
            # 2. Permitir al usuario filtrar las tipologías a mostrar
            lista_tipologias_trad_disponibles = sorted(datos_evolucion_trad[col_tipologia_trad_evo].unique())
            
            # Seleccionar por defecto las 5 más frecuentes
            top_5_tipologias_trad = datos_evolucion_trad.groupby(col_tipologia_trad_evo)['Frecuencia'].sum().nlargest(5).index.tolist()
            
            tipologias_seleccionadas_trad = st.multiselect(
                "Selecciona las tipologías a visualizar en el gráfico de evolución de traducciones:",
                options=lista_tipologias_trad_disponibles,
                default=top_5_tipologias_trad,
                key="multiselect_evolucion_traducciones"
            )

            if tipologias_seleccionadas_trad:
                df_grafico_evolucion_trad = datos_evolucion_trad[datos_evolucion_trad[col_tipologia_trad_evo].isin(tipologias_seleccionadas_trad)]

                # 3. Reutilizar la función de visualización existente
                titulo_evolucion_trad, subtitulo_evolucion_trad = widget_editor_titulo(
                    clave="evolucion_traducciones",
                    titulo_auto="Evolución de tipologías en traducciones por año",
                )
                fig_evolucion_trad = crear_grafico_evolucion(
                    df_grafico_evolucion_trad,
                    col_ano='Año',
                    col_categoria=col_tipologia_trad_evo,
                    titulo=titulo_evolucion_trad,
                    subtitulo=subtitulo_evolucion_trad,
                    huecos=huecos_corpus_revistas,
                )

                if fig_evolucion_trad:
                    st.plotly_chart(fig_evolucion_trad, use_container_width=True)
                    mostrar_descarga_publicacion(fig_evolucion_trad, clave="evolucion_traducciones")
            else:
                st.info("Por favor, selecciona al menos una tipología para visualizar su evolución en las traducciones.")
        else:
            st.info("No hay datos de evolución de traducciones para mostrar con los filtros aplicados.")

    except Exception as e:
        st.error(f"Error al generar el gráfico de evolución de traducciones: {e}")
else:
    st.warning(f"Se necesitan las columnas '{col_tipologia_trad_evo}', '{col_fecha_trad_evo}' y '{col_traduccion_trad_evo}' para este análisis.")

# --- FIN DEL NUEVO GRÁFICO ---


# --- NUEVO GRÁFICO: IDIOMAS MÁS TRADUCIDOS POR TIPOLOGÍA ---
st.markdown("---")
st.subheader("Idiomas originales más traducidos por tipología textual")

col_idioma_orig = 'Idioma Original'
col_tipologia = 'Tipología'
col_traduccion = 'Traducción'

if all(c in df_filtrado.columns for c in [col_idioma_orig, col_tipologia, col_traduccion]):
    try:
        df_idioma_tipologia = calcular_traducciones_idioma_por_tipologia(
            df_filtrado,
            col_idioma=col_idioma_orig,
            col_tipologia=col_tipologia,
            col_traduccion=col_traduccion
        )

        if not df_idioma_tipologia.empty:
            idiomas_disponibles = df_idioma_tipologia[col_idioma_orig].unique()
            num_idiomas_disponibles = len(idiomas_disponibles)
            num_top_idiomas = 0
            
            if num_idiomas_disponibles > 1:
                num_top_idiomas = st.slider("Número de idiomas a mostrar:", 1, min(25, num_idiomas_disponibles), min(10, num_idiomas_disponibles), key="slider_idiomas_tipologia")
            elif num_idiomas_disponibles == 1:
                num_top_idiomas = 1

            if num_top_idiomas > 0:
                idiomas_top_n = idiomas_disponibles[:num_top_idiomas]
                df_grafico_idioma = df_idioma_tipologia[df_idioma_tipologia[col_idioma_orig].isin(idiomas_top_n)]
                
                titulo_idioma_tipologia, subtitulo_idioma_tipologia = widget_editor_titulo(
                    clave="idiomas_por_tipologia", titulo_auto='Distribución de tipologías por idioma original traducido',
                )
                fig_idioma_tipologia = crear_grafico_barras_apiladas_h(
                    df_grafico_idioma,
                    col_x='Frecuencia',
                    col_y='Idioma Original',
                    col_color='Tipología',
                    titulo=titulo_idioma_tipologia,
                    subtitulo=subtitulo_idioma_tipologia,
                    label_x='Número de traducciones',
                    label_y='Idioma original'
                )
                if fig_idioma_tipologia:
                    st.plotly_chart(fig_idioma_tipologia, use_container_width=True)
                    mostrar_descarga_publicacion(fig_idioma_tipologia, clave="idiomas_por_tipologia")
        else:
            st.info("No hay datos de idiomas en las publicaciones marcadas como traducción.")
    except Exception as e:
        st.error(f"Error al generar el gráfico de idiomas por tipología: {e}")
else:
    st.info(f"Para este análisis se requieren las columnas '{col_idioma_orig}', '{col_tipologia}' y '{col_traduccion}'.")

st.markdown("---")
st.header("Navegar a otras visualizaciones")
st.markdown("Continúa tu análisis explorando otras perspectivas de los datos.")

col_nav1, col_nav2 = st.columns(2)

with col_nav1:
    st.page_link("views/mapas.py", label="**Análisis geográfico y mapas**", icon="🗺️", use_container_width=True)

with col_nav2:
    st.page_link("views/redes.py", label="**Análisis de redes**", icon="🕸️", use_container_width=True)
