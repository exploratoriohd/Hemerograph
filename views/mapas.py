import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from components.maps import (
    COLORES_REGION, ETIQUETA_SIN_PAIS,
    cargar_tabla_mundo, cargar_alias_paises, cargar_ciudades_pais, cargar_regiones_corpus, cargar_catalogo_revistas,
    enriquecer_con_geo_info, paises_no_mapeados, aplicar_clasificacion_dinamica, calcular_metricas_por_region,
    calcular_distribucion_geo_variable, nombre_pais_a_iso, clasificar_relacion, calcular_numero_efectivo_paises,
    calcular_colaboradores_transnacionales, calcular_indicadores_pais_publicacion, construir_matriz_origen_destino,
)
from components.revistas_pais import resolver_pais_revista, calcular_pista_pais_frecuente, normalizar_nombre_revista
from components.maps_viz import crear_mapa_coropletico, crear_mapa_burbujas
from components.visualization import aplicar_estilo_legible, mostrar_descarga_publicacion, construir_titulo_figura, widget_editor_titulo

st.set_page_config(page_title="Hemerograph - Visualizaciones Geoespaciales", layout="wide")
st.title("🗺️ Visualizaciones geoespaciales y regionales")

# --- Carga y Verificación de Datos (Una sola vez para toda la página) ---
df_listo = st.session_state.get('df_listo_para_seleccion_cols')
selected_cols = st.session_state.get('selected_columns_for_analysis')

if df_listo is None or not selected_cols:
    st.warning("Primero debes cargar y configurar los datos en la página de '🏠 Inicio'.")
    st.stop()

df_dashboard_base = df_listo[selected_cols].copy()
COLUMNA_PAIS_ORIGINAL = 'PaisOrigen'
COLUMNA_REVISTA = 'Revista'
COLUMNA_COLABORADOR = 'Colaborador'
COLUMNA_ANO = '_anio_publicacion'

# --- Carga de catálogos auxiliares (cacheada) ---
df_world = cargar_tabla_mundo()
df_alias = cargar_alias_paises()
df_ciudades = cargar_ciudades_pais()
df_regiones_archivo = cargar_regiones_corpus()
df_catalogo = cargar_catalogo_revistas()

if df_world.empty:
    st.error("No se encontró (o está vacío) 'data/world.csv', necesario para todos los mapas de esta página.")
    st.stop()

MAPA_NOMBRE_PAIS = dict(zip(df_world['ISO_A3_EH'], df_world['NAME_ES']))

# --- Filtro Global (Se hace una vez para toda la página) ---
st.sidebar.header("Filtros globales para mapas")
df_filtrado_mapas = df_dashboard_base.copy()
if COLUMNA_REVISTA in df_dashboard_base.columns:
    lista_revistas_global = sorted(df_dashboard_base[COLUMNA_REVISTA].dropna().unique())
    revistas_seleccionadas_global = st.sidebar.multiselect("Filtrar todos los mapas por revista(s):", lista_revistas_global)
    if revistas_seleccionadas_global:
        df_filtrado_mapas = df_dashboard_base[df_dashboard_base[COLUMNA_REVISTA].isin(revistas_seleccionadas_global)]

if 'Fecha Publicación' in df_filtrado_mapas.columns:
    df_filtrado_mapas[COLUMNA_ANO] = pd.to_datetime(df_filtrado_mapas['Fecha Publicación'], errors='coerce').dt.year

# --- Enriquecimiento geográfico del colaborador (país de origen -> geocódigo) ---
df_enriquecido = pd.DataFrame()
if COLUMNA_PAIS_ORIGINAL in df_filtrado_mapas.columns:
    df_enriquecido = enriquecer_con_geo_info(
        df_datos=df_filtrado_mapas, df_world=df_world,
        col_pais_datos=COLUMNA_PAIS_ORIGINAL, col_pais_world='NAME_ES', col_iso_world='ISO_A3_EH', col_region_world='REGION_WB',
        df_alias=df_alias,
    )
else:
    st.error(f"La columna '{COLUMNA_PAIS_ORIGINAL}' no se encuentra en los datos. No se pueden generar mapas.")
    st.stop()

with st.expander("ℹ️ Colaboraciones sin país identificado", expanded=False):
    resumen_sin_mapear = paises_no_mapeados(df_enriquecido, col_pais_datos=COLUMNA_PAIS_ORIGINAL)
    if resumen_sin_mapear.empty:
        st.success("Todas las colaboraciones con país de origen se pudieron ubicar geográficamente.")
    else:
        n_sin_mapear = int(resumen_sin_mapear['n_colaboraciones'].sum())
        st.warning(
            f"{n_sin_mapear} colaboraciones ({len(resumen_sin_mapear)} valores distintos de '{COLUMNA_PAIS_ORIGINAL}') "
            "no se pudieron ubicar en 'data/world.csv' y quedan fuera de los mapas. Las barras e indicadores las "
            f"cuentan como «{ETIQUETA_SIN_PAIS}». Revisa 'data/alias_paises.csv' si reconoces variantes de nombre."
        )
        st.dataframe(resumen_sin_mapear, use_container_width=True, hide_index=True)

if df_enriquecido.empty:
    st.warning("No hay datos geográficos para mostrar con los filtros aplicados.")
    st.stop()

# ==============================================================================
# PAÍS DE PUBLICACIÓN DE LA REVISTA (resolución por capas + editor manual)
# ==============================================================================
columna_pais_revista_datos = st.session_state.get('columna_pais_revista_datos')
asignaciones_usuario = st.session_state.get('asignaciones_pais_revista', pd.DataFrame(columns=['Revista', 'PaisRevista_ISO3', 'Ciudad']))

df_con_pais_revista, revistas_sin_resolver_total = resolver_pais_revista(
    df_enriquecido, catalogo=df_catalogo, asignaciones_usuario=asignaciones_usuario,
    col_pais_revista=columna_pais_revista_datos, col_revista=COLUMNA_REVISTA, col_ano=COLUMNA_ANO,
    df_ciudades=df_ciudades, df_world=df_world, df_alias=df_alias,
)

with st.expander("🏳️ Asignar país de publicación a revistas", expanded=bool(revistas_sin_resolver_total)):
    st.caption(
        "Prioridad: 1) columna de tus datos (configurada en Inicio), 2) lo que asignes aquí, 3) catálogo de "
        "referencia del proyecto. La pista de país más frecuente entre colaboradores NO rellena el valor "
        "automáticamente: algunas revistas se publicaron fuera del país de origen de sus colaboradores (de exilio, por ejemplo)."
    )

    if COLUMNA_REVISTA in df_con_pais_revista.columns:
        fuente_por_revista = df_con_pais_revista.groupby(COLUMNA_REVISTA)['fuente_pais_revista'].first()
        revistas_a_mostrar = sorted(fuente_por_revista[fuente_por_revista != 'datos'].index.tolist())
    else:
        revistas_a_mostrar = []

    if not revistas_a_mostrar:
        st.success("Todas las revistas tienen país de publicación resuelto desde la columna de tus datos.")
        tabla_base = pd.DataFrame(columns=['Revista', 'Colaboraciones', 'Pista', 'País de publicación', 'Ciudad'])
    else:
        pistas = calcular_pista_pais_frecuente(df_con_pais_revista, revistas_a_mostrar, col_revista=COLUMNA_REVISTA, col_pais_colab=COLUMNA_PAIS_ORIGINAL)
        mapa_pista = {
            fila['Revista']: (f"{fila['pais_mas_frecuente']} ({fila['pct_pais_mas_frecuente']:.0f} %)" if pd.notna(fila['pais_mas_frecuente']) else "—")
            for _, fila in pistas.iterrows()
        }
        mapa_colaboraciones = dict(zip(pistas['Revista'], pistas['Colaboraciones']))
        mapa_pais_actual = df_con_pais_revista.groupby(COLUMNA_REVISTA)['PaisRevista'].first()
        mapa_ciudad_catalogo = {}
        if not df_catalogo.empty and {'Revista', 'Ciudad'}.issubset(df_catalogo.columns):
            mapa_ciudad_catalogo = dict(zip(df_catalogo['Revista'].apply(normalizar_nombre_revista), df_catalogo['Ciudad']))

        tabla_base = pd.DataFrame({'Revista': revistas_a_mostrar})
        tabla_base['Colaboraciones'] = tabla_base['Revista'].map(mapa_colaboraciones).fillna(0).astype(int)
        tabla_base['Pista'] = tabla_base['Revista'].map(mapa_pista).fillna("—")
        tabla_base['País de publicación'] = tabla_base['Revista'].map(mapa_pais_actual).map(MAPA_NOMBRE_PAIS).fillna("")
        tabla_base['Ciudad'] = tabla_base['Revista'].apply(lambda r: mapa_ciudad_catalogo.get(normalizar_nombre_revista(r), "")).fillna("")

        opciones_pais = [""] + sorted(df_world['NAME_ES'].dropna().unique().tolist())
        tabla_editada = st.data_editor(
            tabla_base, key="data_editor_pais_revista", hide_index=True, use_container_width=True,
            column_config={
                'Revista': st.column_config.TextColumn(disabled=True),
                'Colaboraciones': st.column_config.NumberColumn(disabled=True),
                'Pista': st.column_config.TextColumn("Pista: país más frecuente entre colaboradores", disabled=True),
                'País de publicación': st.column_config.SelectboxColumn(options=opciones_pais, required=False),
                'Ciudad': st.column_config.TextColumn(),
            },
        )

        comparacion = tabla_editada.merge(tabla_base[['Revista', 'País de publicación']], on='Revista', suffixes=('', '_base'))
        filas_editadas = comparacion[comparacion['País de publicación'] != comparacion['País de publicación_base']]
        if not filas_editadas.empty:
            nuevas_asignaciones = filas_editadas[['Revista', 'País de publicación', 'Ciudad']].copy()
            nuevas_asignaciones['PaisRevista_ISO3'] = nombre_pais_a_iso(nuevas_asignaciones['País de publicación'], df_world, df_alias=df_alias)
            nuevas_asignaciones = nuevas_asignaciones[['Revista', 'PaisRevista_ISO3', 'Ciudad']]
            asignaciones_combinadas = pd.concat([asignaciones_usuario, nuevas_asignaciones], ignore_index=True).drop_duplicates(subset=['Revista'], keep='last')
            if not asignaciones_combinadas.equals(st.session_state.get('asignaciones_pais_revista')):
                st.session_state['asignaciones_pais_revista'] = asignaciones_combinadas
                st.rerun()

    col_descarga, col_carga = st.columns(2)
    with col_descarga:
        asignaciones_para_descarga = asignaciones_usuario.copy()
        for col in ['anio_inicio', 'anio_fin', 'notas']:
            asignaciones_para_descarga[col] = None
        asignaciones_para_descarga['fuente'] = 'usuario'
        asignaciones_para_descarga = asignaciones_para_descarga[['Revista', 'Ciudad', 'PaisRevista_ISO3', 'anio_inicio', 'anio_fin', 'fuente', 'notas']]
        st.download_button(
            "📥 Descargar asignaciones (CSV)", data=asignaciones_para_descarga.to_csv(index=False).encode('utf-8'),
            file_name="asignaciones_pais_revista.csv", mime="text/csv", key="descarga_asignaciones_pais_revista",
        )
    with col_carga:
        archivo_asignaciones = st.file_uploader("Cargar asignaciones previas (mismo formato que el catálogo)", type=["csv"], key="carga_asignaciones_pais_revista")
        if archivo_asignaciones is not None:
            try:
                asignaciones_subidas = pd.read_csv(archivo_asignaciones, encoding='utf-8')[['Revista', 'PaisRevista_ISO3', 'Ciudad']]
                st.session_state['asignaciones_pais_revista'] = pd.concat(
                    [asignaciones_usuario, asignaciones_subidas], ignore_index=True,
                ).drop_duplicates(subset=['Revista'], keep='last')
                st.success(f"{len(asignaciones_subidas)} asignaciones cargadas.")
                st.rerun()
            except Exception as error_carga:
                st.error(f"No se pudo leer el archivo: {error_carga}")

    n_revistas_total = df_con_pais_revista[COLUMNA_REVISTA].nunique() if COLUMNA_REVISTA in df_con_pais_revista.columns else 0
    n_revistas_resueltas = n_revistas_total - len(revistas_sin_resolver_total)
    pct_colaboraciones_resueltas = 100 * df_con_pais_revista['PaisRevista'].notna().mean() if len(df_con_pais_revista) else 0
    st.caption(f"**{n_revistas_resueltas} de {n_revistas_total}** revistas con país de publicación asignado ({pct_colaboraciones_resueltas:.0f} % de las colaboraciones).")

# ==============================================================================
# REGIONES DEL CORPUS (personalizables)
# ==============================================================================
with st.expander("🌍 Personalizar regiones del corpus", expanded=False):
    st.caption("Estas regiones agrupan países para las vistas de 'Perspectiva por país de publicación' y 'Análisis regional'.")
    df_regiones_base = st.session_state.get('regiones_corpus_personalizado', df_regiones_archivo).copy()
    df_regiones_base['NAME_ES'] = df_regiones_base['ISO3'].map(MAPA_NOMBRE_PAIS)
    df_regiones_editado = st.data_editor(
        df_regiones_base[['ISO3', 'NAME_ES', 'region_corpus']], key="data_editor_regiones_corpus",
        hide_index=True, use_container_width=True,
        column_config={
            'ISO3': st.column_config.TextColumn(disabled=True),
            'NAME_ES': st.column_config.TextColumn("País", disabled=True),
            'region_corpus': st.column_config.TextColumn("Región del corpus"),
        },
    )
    if not df_regiones_editado[['ISO3', 'region_corpus']].equals(df_regiones_base[['ISO3', 'region_corpus']]):
        st.session_state['regiones_corpus_personalizado'] = df_regiones_editado[['ISO3', 'region_corpus']]
        st.rerun()

    col_descarga_r, col_carga_r = st.columns(2)
    with col_descarga_r:
        st.download_button(
            "📥 Descargar regiones (CSV)", data=df_regiones_editado[['ISO3', 'region_corpus']].to_csv(index=False).encode('utf-8'),
            file_name="regiones_corpus.csv", mime="text/csv", key="descarga_regiones_corpus",
        )
    with col_carga_r:
        archivo_regiones = st.file_uploader("Cargar regiones personalizadas", type=["csv"], key="carga_regiones_corpus")
        if archivo_regiones is not None:
            try:
                st.session_state['regiones_corpus_personalizado'] = pd.read_csv(archivo_regiones, encoding='utf-8')[['ISO3', 'region_corpus']]
                st.success("Regiones cargadas.")
                st.rerun()
            except Exception as error_carga_r:
                st.error(f"No se pudo leer el archivo: {error_carga_r}")

df_regiones_corpus = st.session_state.get('regiones_corpus_personalizado', df_regiones_archivo)

df_rel = clasificar_relacion(df_con_pais_revista, col_pais_colab_iso='geocode', col_pais_revista_iso='PaisRevista', df_regiones=df_regiones_corpus)


def _color_para_categoria(categoria, mapa_colores_fijos, paleta_respaldo=px.colors.qualitative.Set2, _cache={}):
    """Color fijo si `categoria` está en `mapa_colores_fijos` (regiones del corpus); si no, uno estable de una paleta de respaldo (p. ej. grupos/países personalizados en la pestaña de análisis regional)."""
    if categoria in mapa_colores_fijos:
        return mapa_colores_fijos[categoria]
    if categoria not in _cache:
        _cache[categoria] = paleta_respaldo[len(_cache) % len(paleta_respaldo)]
    return _cache[categoria]


def _etiqueta_barra(df_bar, col_n, col_pct):
    def _formatear(fila):
        n_str = f"{fila[col_n]:,.0f}".replace(',', '.')
        pct_str = f"{fila[col_pct]:.1f}".replace('.', ',')
        return f"{n_str} ({pct_str} %)"
    return df_bar.apply(_formatear, axis=1)


# ==============================================================================
# PESTAÑAS
# ==============================================================================
tab_perspectiva, tab_comparar, tab_estadisticas, tab_regional, tab_playground = st.tabs([
    "Perspectiva por país de publicación", "Comparar países de publicación",
    "Estadísticas generales", "Análisis regional dinámico", "Playground geo-temático",
])

# --- PESTAÑA: PERSPECTIVA POR PAÍS DE PUBLICACIÓN ---
with tab_perspectiva:
    paises_publicacion_disponibles = sorted(df_rel['PaisRevista'].dropna().unique().tolist())
    if not paises_publicacion_disponibles:
        st.info(
            "Ninguna revista tiene país de publicación asignado todavía. Usa el panel "
            "'🏳️ Asignar país de publicación a revistas' más arriba (o la columna de país/ciudad en Inicio)."
        )
    else:
        def _etiqueta_pais_publicacion(iso):
            sub = df_rel[df_rel['PaisRevista'] == iso]
            return f"{MAPA_NOMBRE_PAIS.get(iso, iso)} ({sub[COLUMNA_REVISTA].nunique()} revistas · {len(sub):,} colab.)".replace(',', '.')

        col_sel, col_metrica, col_anio = st.columns([2, 1, 1.2])
        with col_sel:
            pais_publicacion_iso = st.selectbox(
                "País de publicación:", paises_publicacion_disponibles, format_func=_etiqueta_pais_publicacion, key="selector_pais_publicacion",
            )
        with col_metrica:
            metrica_perspectiva = st.radio("Métrica:", ("Colaboraciones totales", "Colaboradores únicos"), key="radio_metrica_perspectiva")
        with col_anio:
            rango_anios_perspectiva = None
            if COLUMNA_ANO in df_rel.columns and df_rel[COLUMNA_ANO].notna().any():
                anio_min, anio_max = int(df_rel[COLUMNA_ANO].min()), int(df_rel[COLUMNA_ANO].max())
                if anio_min < anio_max:
                    rango_anios_perspectiva = st.slider("Rango de años:", anio_min, anio_max, (anio_min, anio_max), key="slider_rango_anios_perspectiva")

        df_rel_rango = df_rel
        if rango_anios_perspectiva:
            df_rel_rango = df_rel[df_rel[COLUMNA_ANO].between(*rango_anios_perspectiva) | df_rel[COLUMNA_ANO].isna()]
        df_pais_pub = df_rel_rango[df_rel_rango['PaisRevista'] == pais_publicacion_iso]

        # `calcular_indicadores_pais_publicacion` recibe todo el corpus filtrado por rango de años (no solo este
        # país) porque los colaboradores "transnacionales" se calculan comparando entre todos los países de publicación.
        indicadores = calcular_indicadores_pais_publicacion(df_rel_rango, pais_publicacion_iso, col_pais_revista='PaisRevista', col_geocode='geocode', col_colaborador=COLUMNA_COLABORADOR, col_revista=COLUMNA_REVISTA)

        c1, c2, c3, c4, c5 = st.columns(5)
        c1.metric("Colaboraciones nacionales", f"{indicadores['pct_nacional']:.1f} %")
        c2.metric("Colaboraciones extranjeras", f"{indicadores['pct_extranjera']:.1f} %")
        c3.metric("Países de procedencia", indicadores['n_paises_procedencia'])
        c4.metric("Nº efectivo de países", f"{indicadores['n_efectivo_paises']:.1f}")
        c5.metric("Colaboradores transnacionales", indicadores['n_transnacionales'])

        st.markdown("##### Mapa relativo: procedencia de los colaboradores extranjeros")
        incluir_nacionales_escala = st.checkbox("Incluir colaboradores nacionales en la escala", value=False, key="check_incluir_nacionales_mapa_relativo")

        df_mapa_relativo = df_pais_pub.dropna(subset=['geocode']).groupby('geocode').agg(
            Valor=(COLUMNA_COLABORADOR, 'size' if metrica_perspectiva == 'Colaboraciones totales' else 'nunique'),
        ).reset_index()
        df_mapa_relativo['NombrePais'] = df_mapa_relativo['geocode'].map(MAPA_NOMBRE_PAIS)
        n_nacional_valor = df_mapa_relativo.loc[df_mapa_relativo['geocode'] == pais_publicacion_iso, 'Valor'].sum()
        denominador_pct = df_mapa_relativo['Valor'].sum() if incluir_nacionales_escala else (df_mapa_relativo['Valor'].sum() - n_nacional_valor)
        df_mapa_relativo['Porcentaje'] = 100 * df_mapa_relativo['Valor'] / max(denominador_pct, 1)

        titulo_mapa_relativo, subtitulo_mapa_relativo = widget_editor_titulo(
            clave="mapa_relativo_pais_publicacion",
            titulo_auto=f"Procedencia de colaboradores extranjeros en revistas de {MAPA_NOMBRE_PAIS.get(pais_publicacion_iso, pais_publicacion_iso)}",
            subtitulo_auto="Color: % del total de extranjeros · país de publicación destacado en gris, fuera de la escala",
        )
        fig_relativo = crear_mapa_coropletico(
            df_mapa_relativo, 'geocode', 'Porcentaje', 'NombrePais', titulo_mapa_relativo, subtitulo=subtitulo_mapa_relativo,
            pais_destacado=pais_publicacion_iso, encuadre='auto',
            labels={'Porcentaje': '% de extranjeros' if not incluir_nacionales_escala else '% del total'},
            columnas_hover_extra=[('Colaboraciones', 'Valor')],
        )
        if fig_relativo:
            st.plotly_chart(fig_relativo, use_container_width=True)
            mostrar_descarga_publicacion(fig_relativo, clave="mapa_relativo_pais_publicacion")
        else:
            st.info("No hay colaboradores extranjeros con país identificado para este país de publicación y rango de años.")

        st.markdown("##### Relación de los colaboradores con el país de publicación")
        eje_log_relacion = st.checkbox("Eje logarítmico", value=False, key="check_log_barras_relacion")
        if metrica_perspectiva == 'Colaboraciones totales':
            df_bar_relacion = df_pais_pub.groupby('Relacion').size().reset_index(name='n')
        else:
            df_bar_relacion = df_pais_pub.groupby('Relacion')[COLUMNA_COLABORADOR].nunique().reset_index(name='n')
        df_bar_relacion['pct'] = 100 * df_bar_relacion['n'] / max(df_bar_relacion['n'].sum(), 1)
        df_bar_relacion['etiqueta'] = _etiqueta_barra(df_bar_relacion, 'n', 'pct')

        titulo_bar_relacion, subtitulo_bar_relacion = widget_editor_titulo(
            clave="barras_relacion_pais_publicacion", titulo_auto="Relación de los colaboradores con el país de publicación",
        )
        fig_bar_relacion = px.bar(
            df_bar_relacion.sort_values('n'), x='n', y='Relacion', orientation='h', text='etiqueta',
            color='Relacion', color_discrete_map={c: _color_para_categoria(c, COLORES_REGION) for c in df_bar_relacion['Relacion'].unique()},
        )
        fig_bar_relacion.update_traces(textposition='outside')
        fig_bar_relacion.update_layout(
            title=construir_titulo_figura(titulo_bar_relacion, subtitulo_bar_relacion),
            yaxis_title=None, xaxis_title=metrica_perspectiva, showlegend=False,
            xaxis_type='log' if eje_log_relacion else 'linear',
            yaxis={'categoryorder': 'total ascending'},
        )
        aplicar_estilo_legible(fig_bar_relacion)
        st.plotly_chart(fig_bar_relacion, use_container_width=True)
        mostrar_descarga_publicacion(fig_bar_relacion, clave="barras_relacion_pais_publicacion")

        if COLUMNA_ANO in df_pais_pub.columns and df_pais_pub[COLUMNA_ANO].notna().any():
            st.markdown("##### Evolución por década")
            df_decadas = df_pais_pub.dropna(subset=[COLUMNA_ANO]).copy()
            df_decadas['Decada'] = (df_decadas[COLUMNA_ANO] // 10 * 10).astype(int)
            tabla_decadas = pd.crosstab(df_decadas['Decada'], df_decadas['Relacion'], normalize='index') * 100
            orden_categorias = [c for c in COLORES_REGION if c in tabla_decadas.columns] + [c for c in tabla_decadas.columns if c not in COLORES_REGION]
            tabla_decadas_larga = tabla_decadas[orden_categorias].reset_index().melt(id_vars='Decada', var_name='Relacion', value_name='pct')

            titulo_decadas, subtitulo_decadas = widget_editor_titulo(clave="evolucion_decadas_pais_publicacion", titulo_auto="Evolución por década (barras apiladas al 100 %)")
            fig_decadas = px.bar(
                tabla_decadas_larga, x='Decada', y='pct', color='Relacion', barmode='stack',
                category_orders={'Relacion': orden_categorias},
                color_discrete_map={c: _color_para_categoria(c, COLORES_REGION) for c in orden_categorias},
            )
            fig_decadas.update_layout(title=construir_titulo_figura(titulo_decadas, subtitulo_decadas), yaxis_title="% de colaboraciones", xaxis_title="Década")
            aplicar_estilo_legible(fig_decadas)
            st.plotly_chart(fig_decadas, use_container_width=True)
            mostrar_descarga_publicacion(fig_decadas, clave="evolucion_decadas_pais_publicacion")

        pct_sin_pais_fig = 100 * df_pais_pub['geocode'].isna().mean() if len(df_pais_pub) else 0
        st.caption(
            f"N = {len(df_pais_pub):,} colaboraciones de {df_pais_pub[COLUMNA_REVISTA].nunique()} revistas "
            f"({pct_sin_pais_fig:.1f} % sin país de origen identificado). Las fronteras representadas son actuales; "
            f"la asignación de país sigue el criterio de la columna {COLUMNA_PAIS_ORIGINAL}.".replace(',', '.')
        )

# --- PESTAÑA: COMPARAR PAÍSES DE PUBLICACIÓN ---
with tab_comparar:
    paises_con_pais_asignado = sorted(df_rel['PaisRevista'].dropna().unique())

    if len(paises_con_pais_asignado) < 2:
        if not paises_con_pais_asignado:
            st.info("Ninguna revista tiene país de publicación asignado todavía.")
        else:
            unico_iso = paises_con_pais_asignado[0]
            df_unico = df_rel[df_rel['PaisRevista'] == unico_iso]
            nombre_unico = MAPA_NOMBRE_PAIS.get(unico_iso, unico_iso)
            st.info(
                f"La comparación requiere revistas de al menos dos países de publicación. Ahora solo hay: "
                f"{nombre_unico} ({df_unico[COLUMNA_REVISTA].nunique()} revistas, {len(df_unico):,} colaboraciones). "
                "Asigna países en 'Asignar país de publicación a revistas' o carga más revistas.".replace(',', '.')
            )

            df_bar_unico = df_unico.groupby('Relacion').size().reset_index(name='n')
            df_bar_unico['pct'] = 100 * df_bar_unico['n'] / max(df_bar_unico['n'].sum(), 1)
            df_bar_unico['PaisEtiqueta'] = nombre_unico
            orden_cat_unico = (
                [c for c in COLORES_REGION if c in df_bar_unico['Relacion'].values]
                + [c for c in df_bar_unico['Relacion'].unique() if c not in COLORES_REGION]
            )

            titulo_unico, subtitulo_unico = widget_editor_titulo(
                clave="barra_unica_pais_publicacion", titulo_auto=f"Relación de los colaboradores con {nombre_unico}",
            )
            fig_unico = px.bar(
                df_bar_unico, x='pct', y='PaisEtiqueta', color='Relacion', orientation='h', barmode='stack',
                category_orders={'Relacion': orden_cat_unico},
                color_discrete_map={c: _color_para_categoria(c, COLORES_REGION) for c in orden_cat_unico},
            )
            fig_unico.update_layout(
                title=construir_titulo_figura(titulo_unico, subtitulo_unico),
                xaxis_title="% de colaboraciones", yaxis_title=None,
            )
            aplicar_estilo_legible(fig_unico)
            st.plotly_chart(fig_unico, use_container_width=True)
            mostrar_descarga_publicacion(fig_unico, clave="barra_unica_pais_publicacion")
    else:
        umbral_n_minimo = st.number_input("Umbral mínimo de colaboraciones para considerar fiable un país (N):", min_value=1, value=50, step=10, key="umbral_n_comparacion")

        st.markdown("##### Matriz origen (país de publicación) → destino (país del colaborador)")
        excluir_sin_pais_matriz = st.checkbox(
            "Calcular % solo sobre colaboraciones con país identificado", value=True, key="check_excluir_sin_pais_matriz",
        )
        resultado_matriz = construir_matriz_origen_destino(
            df_rel, col_pais_revista='PaisRevista', col_pais_colab='geocode', top_n=15, excluir_sin_pais=excluir_sin_pais_matriz,
        )
        matriz_normalizada = resultado_matriz['normalizada']
        if matriz_normalizada.empty:
            st.info("No hay suficientes datos para construir la matriz.")
        else:
            st.caption(
                "Cada fila suma 100 %. Se lee: de todas las colaboraciones publicadas en revistas de cada fila "
                "(país de publicación), qué porcentaje corresponde a colaboradores de cada país."
            )

            orden_columnas = resultado_matriz['orden_columnas']
            n_total_por_fila = resultado_matriz['n_total_por_fila']
            pct_sin_pais_por_fila = resultado_matriz['pct_sin_pais_por_fila']
            filas_iso = list(matriz_normalizada.index)

            etiquetas_columnas = [MAPA_NOMBRE_PAIS.get(c, c) for c in orden_columnas]
            etiquetas_filas = [
                f"{MAPA_NOMBRE_PAIS.get(iso, iso)} (n = {n_total_por_fila.get(iso, 0):,.0f})".replace(',', '.')
                for iso in filas_iso
            ]

            matriz_pct = matriz_normalizada * 100
            col_sin_pais_presente = (not excluir_sin_pais_matriz) and ETIQUETA_SIN_PAIS in orden_columnas

            matriz_color = matriz_pct.copy()
            if col_sin_pais_presente:
                matriz_color[ETIQUETA_SIN_PAIS] = np.nan  # fuera de la escala de color; se dibuja aparte, en gris

            def _texto_celda_pct(valor):
                if pd.isna(valor) or valor == 0:
                    return ""
                if valor < 0.05:
                    return "<0,1 %"
                return f"{valor:.1f}".replace('.', ',') + " %"

            matriz_texto = matriz_pct.map(_texto_celda_pct)

            titulo_matriz, subtitulo_matriz = widget_editor_titulo(
                clave="matriz_origen_destino", titulo_auto="Matriz origen-destino (% por fila)",
                subtitulo_auto="Filas: país de publicación · columnas: país del colaborador (15 más frecuentes + Otros)",
            )

            fig_matriz = go.Figure(go.Heatmap(
                z=matriz_color.values, x=etiquetas_columnas, y=etiquetas_filas,
                colorscale='YlGnBu', zmin=0, text=matriz_texto.values, texttemplate='%{text}',
                colorbar=dict(title='% de la fila'), hovertemplate='<b>%{y}</b><br>%{x}: %{z:.1f} %<extra></extra>',
            ))

            if col_sin_pais_presente:
                idx_col_sin_pais = orden_columnas.index(ETIQUETA_SIN_PAIS)
                matriz_gris = pd.DataFrame(np.nan, index=matriz_pct.index, columns=matriz_pct.columns)
                matriz_gris[ETIQUETA_SIN_PAIS] = matriz_pct[ETIQUETA_SIN_PAIS]
                fig_matriz.add_trace(go.Heatmap(
                    z=matriz_gris.values, x=etiquetas_columnas, y=etiquetas_filas,
                    colorscale=[[0, '#bdbdbd'], [1, '#bdbdbd']], showscale=False, zmin=0, zmax=100,
                    text=matriz_texto.values, texttemplate='%{text}',
                    hovertemplate='<b>%{y}</b><br>Sin país identificado: %{z:.1f} %<extra></extra>',
                ))
                fig_matriz.add_shape(
                    type='line', x0=idx_col_sin_pais - 0.5, x1=idx_col_sin_pais - 0.5, y0=-0.5, y1=len(etiquetas_filas) - 0.5,
                    line=dict(color='#777777', width=1.5, dash='dot'),
                )

            for fila_idx, iso_fila in enumerate(filas_iso):
                if iso_fila in orden_columnas:
                    col_idx = orden_columnas.index(iso_fila)
                    fig_matriz.add_shape(
                        type='rect', x0=col_idx - 0.5, x1=col_idx + 0.5, y0=fila_idx - 0.5, y1=fila_idx + 0.5,
                        line=dict(color='black', width=2),
                    )
                if excluir_sin_pais_matriz:
                    pct_sp_str = f"{pct_sin_pais_por_fila.get(iso_fila, 0):.1f}".replace('.', ',')
                    fig_matriz.add_annotation(
                        text=f"{pct_sp_str} % sin país", x=1.02, xref='paper', y=fila_idx, yref='y',
                        showarrow=False, xanchor='left', font=dict(size=10, color='#888888'),
                    )

            fig_matriz.update_layout(
                title=construir_titulo_figura(titulo_matriz, subtitulo_matriz),
                xaxis_title="País del colaborador", yaxis_title="País de publicación",
                yaxis=dict(autorange='reversed'),
                margin=dict(r=150 if excluir_sin_pais_matriz else 90),
            )
            aplicar_estilo_legible(fig_matriz)
            st.plotly_chart(fig_matriz, use_container_width=True)
            mostrar_descarga_publicacion(fig_matriz, clave="matriz_origen_destino")

        st.markdown("##### Tabla comparativa entre países de publicación")
        filas_tabla = []
        for iso in sorted(df_rel['PaisRevista'].dropna().unique()):
            indicadores_pais = calcular_indicadores_pais_publicacion(df_rel, iso, col_pais_revista='PaisRevista', col_geocode='geocode', col_colaborador=COLUMNA_COLABORADOR, col_revista=COLUMNA_REVISTA)
            filas_tabla.append({
                'País de publicación': MAPA_NOMBRE_PAIS.get(iso, iso), 'N': indicadores_pais['n_colaboraciones'],
                '% nacional': round(indicadores_pais['pct_nacional'], 1), '% extranjera': round(indicadores_pais['pct_extranjera'], 1),
                'Países de procedencia': indicadores_pais['n_paises_procedencia'], 'Nº efectivo de países': round(indicadores_pais['n_efectivo_paises'], 1),
                'N bajo': indicadores_pais['n_colaboraciones'] < umbral_n_minimo,
            })
        tabla_comparativa = pd.DataFrame(filas_tabla).sort_values('N', ascending=False)

        def _resaltar_n_bajo(fila):
            return ['background-color: rgba(255, 193, 7, 0.25)' if fila['N bajo'] else '' for _ in fila]

        tabla_mostrar = tabla_comparativa.drop(columns=['N bajo'])
        try:
            st.dataframe(tabla_comparativa.style.apply(_resaltar_n_bajo, axis=1).hide(axis='columns', subset=['N bajo']), use_container_width=True, hide_index=True)
        except Exception:
            st.dataframe(tabla_mostrar, use_container_width=True, hide_index=True)
        if tabla_comparativa['N bajo'].any():
            st.caption(f"⚠️ Resaltados: países con menos de {umbral_n_minimo} colaboraciones (umbral configurable arriba) — sus porcentajes son poco fiables.")

# --- PESTAÑA: ESTADÍSTICAS GENERALES ---
with tab_estadisticas:
    st.write("Visualiza la distribución geográfica de los colaboradores o de sus contribuciones totales.")
    col_a, col_b, col_c = st.columns([2, 1, 1])
    with col_a:
        metrica_seleccionada_t1 = st.radio("Métrica:", ('Colaboradores Únicos', 'Colaboraciones Totales'), key="radio_mapa1", horizontal=True)
    with col_b:
        usar_log_t1 = st.checkbox("Usar escala logarítmica", value=True, key="check_log_mapa1")
    with col_c:
        representacion_t1 = st.selectbox("Representación:", ("Coroplético", "Burbujas"), key="selector_representacion_mapa1")

    agg_func_t1 = 'nunique' if metrica_seleccionada_t1 == 'Colaboradores Únicos' else 'size'
    df_metricas_t1 = df_enriquecido.dropna(subset=['geocode']).groupby(['geocode', COLUMNA_PAIS_ORIGINAL]).agg(Valor=(COLUMNA_COLABORADOR, agg_func_t1)).reset_index()

    titulo_mapa1, subtitulo_mapa1 = widget_editor_titulo(clave="mapa_estadisticas_generales", titulo_auto=f"{metrica_seleccionada_t1} por país")
    args_mapa1 = dict(
        df_mapa=df_metricas_t1, col_geocodigo='geocode', col_color='Valor', col_pais_hover=COLUMNA_PAIS_ORIGINAL,
        titulo=titulo_mapa1, subtitulo=subtitulo_mapa1, labels={'Valor': metrica_seleccionada_t1},
    )
    if representacion_t1 == "Coroplético":
        fig_mapa1 = crear_mapa_coropletico(**args_mapa1, usar_escala_log=usar_log_t1)
    else:
        fig_mapa1 = crear_mapa_burbujas(**args_mapa1)

    if fig_mapa1:
        st.plotly_chart(fig_mapa1, use_container_width=True)
        mostrar_descarga_publicacion(fig_mapa1, clave="mapa_estadisticas_generales")

# --- PESTAÑA: ANÁLISIS REGIONAL DINÁMICO ---
with tab_regional:
    st.write("Crea tus propias agrupaciones geográficas y visualiza sus métricas agregadas.")
    df_enriquecido_regional = df_enriquecido.copy()
    mapa_region_corpus = dict(zip(df_regiones_corpus['ISO3'], df_regiones_corpus['region_corpus']))
    df_enriquecido_regional['Region_Base'] = df_enriquecido_regional['geocode'].map(mapa_region_corpus)

    hay_pais_revista = df_rel['PaisRevista'].notna().any()
    st.caption(
        "El «país central» se interpreta como país de publicación de la revista." if hay_pais_revista else
        "No hay país de publicación asignado a ninguna revista: el «país central» se refiere, como antes, al país de origen del colaborador."
    )

    lista_iso_disponibles = sorted(df_enriquecido_regional['geocode'].dropna().unique())
    st.markdown("##### 1. Define tus grupos de análisis")
    pais_central_iso = st.selectbox(
        "A. Selecciona un país central:", [None] + lista_iso_disponibles,
        format_func=lambda x: 'Ninguno' if x is None else MAPA_NOMBRE_PAIS.get(x, x), key="selector_pais_central_regional",
    )
    paises_aislados_iso = st.multiselect(
        "B. Aísla otros países:", [p for p in lista_iso_disponibles if p != pais_central_iso],
        format_func=lambda x: MAPA_NOMBRE_PAIS.get(x, x), key="multiselect_paises_aislados_regional",
    )

    with st.expander("C. Crea subgrupos personalizados"):
        st.caption("Añade filas: un nombre de grupo y los países que lo integran, separados por coma (en español, como en 'world.csv').")
        tabla_grupos = st.data_editor(
            pd.DataFrame(columns=['Nombre del grupo', 'Países (separados por coma)']), num_rows='dynamic',
            key="data_editor_grupos_personalizados", use_container_width=True, hide_index=True,
        )

    grupos_personalizados_finales = {}
    mapa_nombre_a_iso = {v: k for k, v in MAPA_NOMBRE_PAIS.items()}
    for _, fila_grupo in tabla_grupos.iterrows():
        nombre_grupo = str(fila_grupo.get('Nombre del grupo') or '').strip()
        paises_texto = str(fila_grupo.get('Países (separados por coma)') or '')
        paises_iso_grupo = [mapa_nombre_a_iso[p.strip()] for p in paises_texto.split(',') if p.strip() in mapa_nombre_a_iso]
        if nombre_grupo and paises_iso_grupo:
            grupos_personalizados_finales[nombre_grupo] = paises_iso_grupo

    st.markdown("##### 2. Selecciona una métrica y visualiza")
    col_metrica_reg, col_log_reg = st.columns(2)
    with col_metrica_reg:
        metrica_regional_seleccionada = st.radio("Métrica a visualizar:", ('Colaboraciones Totales', 'Colaboradores Únicos'), key="radio_mapa2", horizontal=True)
    with col_log_reg:
        eje_log_regional = st.checkbox("Eje logarítmico en las barras", value=False, key="check_log_barras_regional")

    df_con_regiones = aplicar_clasificacion_dinamica(df_enriquecido_regional, 'geocode', pais_central_iso, paises_aislados_iso, grupos_personalizados_finales)
    agg_func_t2 = 'size' if metrica_regional_seleccionada == 'Colaboraciones Totales' else 'nunique'
    col_metrica_region = 'Colaboraciones_Totales' if metrica_regional_seleccionada == 'Colaboraciones Totales' else 'Colaboradores_Unicos'
    stats_por_region = calcular_metricas_por_region(df_con_regiones, col_region='Region', col_colaborador=COLUMNA_COLABORADOR)
    stats_por_region = stats_por_region.rename(columns={col_metrica_region: 'Valor_Region'})[['Region', 'Valor_Region']]
    stats_por_pais = df_con_regiones.dropna(subset=['geocode']).groupby(['geocode', 'Region']).agg(Valor_Pais=(COLUMNA_COLABORADOR, agg_func_t2)).reset_index()
    stats_por_pais['NombrePais'] = stats_por_pais['geocode'].map(MAPA_NOMBRE_PAIS)
    stats_por_region['pct'] = 100 * stats_por_region['Valor_Region'] / max(stats_por_region['Valor_Region'].sum(), 1)
    stats_por_region['etiqueta'] = _etiqueta_barra(stats_por_region, 'Valor_Region', 'pct')

    mapa_colores_regional = {c: _color_para_categoria(c, COLORES_REGION) for c in stats_por_pais['Region'].unique()}

    col_mapa, col_stats = st.columns([3, 2])
    with col_mapa:
        titulo_mapa2, subtitulo_mapa2 = widget_editor_titulo(clave="mapa_regional_dinamico", titulo_auto=f"Regiones del corpus ({metrica_regional_seleccionada} por país en el hover)")
        fig_mapa2 = crear_mapa_coropletico(
            stats_por_pais, 'geocode', 'Region', 'NombrePais', titulo_mapa2, subtitulo=subtitulo_mapa2,
            mapa_color_categorico=mapa_colores_regional, col_valor_hover='Valor_Pais',
            labels={'Valor_Pais': metrica_regional_seleccionada},
        )
        if fig_mapa2:
            st.plotly_chart(fig_mapa2, use_container_width=True)
            mostrar_descarga_publicacion(fig_mapa2, clave="mapa_regional_dinamico")
    with col_stats:
        titulo_stats, subtitulo_stats = widget_editor_titulo(clave="comparativa_regional", titulo_auto=f"Comparativa: {metrica_regional_seleccionada}")
        fig_stats = px.bar(
            stats_por_region.sort_values('Valor_Region'), x='Valor_Region', y='Region', orientation='h', text='etiqueta',
            color='Region', color_discrete_map=mapa_colores_regional,
        )
        fig_stats.update_traces(textposition='outside')
        fig_stats.update_layout(
            title=construir_titulo_figura(titulo_stats, subtitulo_stats),
            yaxis_title=None, xaxis_title=metrica_regional_seleccionada, showlegend=False,
            xaxis_type='log' if eje_log_regional else 'linear',
            yaxis={'categoryorder': 'total ascending'},
        )
        aplicar_estilo_legible(fig_stats)
        st.plotly_chart(fig_stats, use_container_width=True)
        mostrar_descarga_publicacion(fig_stats, clave="comparativa_regional")

# --- PESTAÑA: PLAYGROUND GEO-TEMÁTICO ---
with tab_playground:
    st.write("Explora la distribución geográfica de diferentes variables categóricas de tu dataset.")
    opciones_columnas = [col for col in ['Tipología', 'Sexo', 'Revista'] if col in df_enriquecido.columns]
    if not opciones_columnas:
        st.info("No hay columnas categóricas disponibles ('Tipología', 'Sexo' o 'Revista') para explorar.")
    else:
        col1, col2, col3 = st.columns([1.3, 1.3, 1.2])
        with col1:
            columna_a_analizar = st.selectbox("1. Variable a explorar:", opciones_columnas, key="selector_columna_playground")
        with col2:
            lista_valores = sorted(df_enriquecido[columna_a_analizar].dropna().unique())
            valor_a_mapear = st.selectbox(f"2. Valor de '{columna_a_analizar}':", lista_valores, key="selector_valor_playground")
        with col3:
            representacion_playground = st.radio("3. Representación:", ("Conteo absoluto", "Proporción dentro del país"), key="radio_representacion_playground")

        umbral_playground = 50
        if representacion_playground == "Proporción dentro del país":
            umbral_playground = st.number_input("Ocultar países con menos de N colaboraciones (cualquier valor):", min_value=1, value=50, step=10, key="umbral_playground")

        df_playground = calcular_distribucion_geo_variable(df_enriquecido, columna_a_analizar, valor_a_mapear, COLUMNA_PAIS_ORIGINAL, 'geocode')
        if df_playground.empty:
            st.info(f"No se encontraron registros de '{valor_a_mapear}' para los filtros actuales.")
        else:
            col_valor_playground = 'Valor'
            if representacion_playground == "Proporción dentro del país":
                totales_por_pais = df_enriquecido.dropna(subset=['geocode']).groupby('geocode').size().reset_index(name='TotalPais')
                df_playground = df_playground.merge(totales_por_pais, on='geocode', how='left')
                df_playground = df_playground[df_playground['TotalPais'] >= umbral_playground]
                if not df_playground.empty:
                    df_playground['Proporcion'] = 100 * df_playground['Valor'] / df_playground['TotalPais']
                col_valor_playground = 'Proporcion'

            if df_playground.empty:
                st.info("Ningún país supera el umbral mínimo de colaboraciones con la normalización activa.")
            else:
                titulo_playground, subtitulo_playground = widget_editor_titulo(
                    clave="mapa_playground", titulo_auto=f"Distribución de '{valor_a_mapear}' ({columna_a_analizar})",
                    subtitulo_auto="Proporción dentro de cada país" if representacion_playground == "Proporción dentro del país" else None,
                )
                etiqueta_valor = "% dentro del país" if representacion_playground == "Proporción dentro del país" else "Valor"
                fig_playground = crear_mapa_coropletico(
                    df_playground, 'geocode', col_valor_playground, COLUMNA_PAIS_ORIGINAL, titulo_playground, subtitulo=subtitulo_playground,
                    usar_escala_log=(representacion_playground == "Conteo absoluto"), labels={col_valor_playground: etiqueta_valor},
                    columnas_hover_extra=[('Colaboraciones', 'Valor')] if representacion_playground == "Proporción dentro del país" else None,
                )
                if fig_playground:
                    st.plotly_chart(fig_playground, use_container_width=True)
                    mostrar_descarga_publicacion(fig_playground, clave="mapa_playground")


st.markdown("---")
st.header("Navegar a otras visualizaciones")
st.markdown("Continúa tu análisis explorando otras perspectivas de los datos.")

col_nav1, col_nav2 = st.columns(2)

with col_nav1:
    st.page_link("views/dashboard.py", label="**Dashboard Integrado**", icon="📊", use_container_width=True)

with col_nav2:
    st.page_link("views/redes.py", label="**Espacio de autores**", icon="🕸️", use_container_width=True)
