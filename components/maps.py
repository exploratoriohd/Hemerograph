# -*- coding: utf-8 -*-
"""
Procesamiento de datos geográficos y regionales para la página de mapas.

Funciones puras sobre DataFrames (sin construir figuras). Los únicos usos de
`st.*` son los decoradores `@st.cache_data` sobre los cargadores de CSV, igual
que en `components/data_processing_networks.py`.
"""
import numpy as np
import pandas as pd
import streamlit as st
from unidecode import unidecode

COLUMNA_PAIS_ORIGEN_POR_DEFECTO = 'PaisOrigen'
ETIQUETA_SIN_PAIS = 'Sin país identificado'

# Un color fijo por región del corpus, reutilizado en todos los mapas,
# barras y matrices de la página para que una misma región se vea siempre
# del mismo color.
COLORES_REGION = {
    'Nacional': '#2c7fb8',
    'Hispanoamérica': '#41ab5d',
    'Brasil': '#addd8e',
    'Caribe no hispano': '#78c679',
    'España': '#fdae61',
    'Portugal': '#fee08b',
    'Francia': '#e6ab02',
    'Italia': '#d95f02',
    'Reino Unido e Irlanda': '#7570b3',
    'Alemania y Europa central': '#e7298a',
    'Resto de Europa': '#f781bf',
    'EE. UU. y Canadá': '#377eb8',
    'Resto del mundo': '#999999',
    ETIQUETA_SIN_PAIS: '#cccccc',
}


# ------------------------------------------------------------------
# Normalización de texto y carga de catálogos auxiliares (cacheada)
# ------------------------------------------------------------------
def _normalizar_texto(serie):
    """Minúsculas, sin tildes/diacríticos y sin espacios al borde, para comparar nombres de país de forma robusta."""
    return serie.apply(lambda v: unidecode(str(v)).strip().casefold() if pd.notna(v) else None)


@st.cache_data
def cargar_tabla_mundo(ruta='data/world.csv'):
    """Carga `world.csv` y deduplica por `NAME_ES` (se queda con la primera fila de cada país)."""
    try:
        df_mundo = pd.read_csv(ruta, encoding='utf-8')
    except FileNotFoundError:
        return pd.DataFrame(columns=['NAME_ES', 'ISO_A3_EH', 'REGION_WB'])
    return df_mundo.dropna(subset=['NAME_ES']).drop_duplicates(subset=['NAME_ES'], keep='first')


@st.cache_data
def cargar_alias_paises(ruta='data/alias_paises.csv'):
    """Carga el CSV opcional de alias de país (`alias,NAME_ES`). Devuelve un DataFrame vacío si no existe."""
    try:
        return pd.read_csv(ruta, encoding='utf-8')
    except FileNotFoundError:
        return pd.DataFrame(columns=['alias', 'NAME_ES'])


@st.cache_data
def cargar_ciudades_pais(ruta='data/ciudades_pais.csv'):
    """Carga el CSV opcional de ciudades editoriales (`ciudad,ISO3`). Devuelve un DataFrame vacío si no existe."""
    try:
        return pd.read_csv(ruta, encoding='utf-8')
    except FileNotFoundError:
        return pd.DataFrame(columns=['ciudad', 'ISO3'])


@st.cache_data
def cargar_regiones_corpus(ruta='data/regiones_corpus.csv'):
    """Carga el CSV de regiones propias del corpus (`ISO3,region_corpus`). Devuelve un DataFrame vacío si no existe."""
    try:
        return pd.read_csv(ruta, encoding='utf-8')
    except FileNotFoundError:
        return pd.DataFrame(columns=['ISO3', 'region_corpus'])


@st.cache_data
def cargar_catalogo_revistas(ruta='data/catalogo_revistas.csv'):
    """Carga el catálogo de referencia de revistas (ver `components/revistas_pais.py`)."""
    try:
        return pd.read_csv(ruta, encoding='utf-8')
    except FileNotFoundError:
        return pd.DataFrame(columns=['Revista', 'Ciudad', 'PaisRevista_ISO3', 'anio_inicio', 'anio_fin', 'fuente', 'notas'])


def nombre_pais_a_iso(serie_nombres, df_world, df_alias=None, col_pais_world='NAME_ES', col_iso_world='ISO_A3_EH'):
    """
    Convierte una serie de nombres de país (en español, con posibles variantes)
    a su código ISO3, usando `df_world` y, opcionalmente, un CSV de alias.
    Los valores sin correspondencia quedan en `None`.
    """
    df_mundo = df_world[[col_pais_world, col_iso_world]].dropna(subset=[col_pais_world]).drop_duplicates(subset=[col_pais_world], keep='first')
    mapa_iso = dict(zip(_normalizar_texto(df_mundo[col_pais_world]), df_mundo[col_iso_world]))

    normalizados = _normalizar_texto(serie_nombres)
    if df_alias is not None and not df_alias.empty:
        mapa_alias = dict(zip(_normalizar_texto(df_alias['alias']), _normalizar_texto(df_alias['NAME_ES'])))
        normalizados = normalizados.replace(mapa_alias)

    return normalizados.map(mapa_iso)


# ------------------------------------------------------------------
# Enriquecimiento geográfico del dataset de colaboradores
# ------------------------------------------------------------------
def enriquecer_con_geo_info(df_datos, df_world, col_pais_datos=COLUMNA_PAIS_ORIGEN_POR_DEFECTO,
                             col_pais_world='NAME_ES', col_iso_world='ISO_A3_EH', col_region_world='REGION_WB',
                             df_alias=None):
    """
    Enriquece `df_datos` con el geocódigo (`geocode`) y la región base
    (`Region_Base`) de cada colaborador, cruzando `col_pais_datos` contra
    `df_world` por nombre de país normalizado (sin tildes, sin mayúsculas,
    sin espacios al borde) y, opcionalmente, un CSV de alias de país.

    A diferencia de la versión anterior, no descarta filas sin correspondencia:
    quedan con `geocode` y `Region_Base` nulos para que la vista decida cómo
    mostrarlas (ver `paises_no_mapeados`).
    """
    if col_pais_datos not in df_datos.columns:
        return df_datos.copy()

    df_mundo = (
        df_world[[col_pais_world, col_iso_world, col_region_world]]
        .dropna(subset=[col_pais_world])
        .drop_duplicates(subset=[col_pais_world], keep='first')
        .copy()
    )
    df_mundo['_pais_normalizado'] = _normalizar_texto(df_mundo[col_pais_world])

    df_resultado = df_datos.copy()
    df_resultado['_pais_normalizado'] = _normalizar_texto(df_resultado[col_pais_datos])

    if df_alias is not None and not df_alias.empty:
        mapa_alias = dict(zip(_normalizar_texto(df_alias['alias']), _normalizar_texto(df_alias['NAME_ES'])))
        df_resultado['_pais_normalizado'] = df_resultado['_pais_normalizado'].replace(mapa_alias)

    df_resultado = df_resultado.merge(
        df_mundo[['_pais_normalizado', col_iso_world, col_region_world]],
        on='_pais_normalizado', how='left',
    )
    df_resultado = df_resultado.drop(columns=['_pais_normalizado'])
    df_resultado = df_resultado.rename(columns={col_iso_world: 'geocode', col_region_world: 'Region_Base'})
    return df_resultado


def paises_no_mapeados(df_enriquecido, col_pais_datos=COLUMNA_PAIS_ORIGEN_POR_DEFECTO, col_geocodigo='geocode', col_colaborador='Colaborador'):
    """
    Resumen de los valores de `col_pais_datos` que no encontraron geocódigo:
    cuántas colaboraciones y, si existe la columna, cuántos colaboradores
    únicos corresponden a cada valor sin mapear.
    """
    columnas = [col_pais_datos, col_geocodigo]
    if not all(c in df_enriquecido.columns for c in columnas):
        return pd.DataFrame(columns=[col_pais_datos, 'n_colaboraciones'])

    df_sin_mapear = df_enriquecido[df_enriquecido[col_geocodigo].isnull()]
    if df_sin_mapear.empty:
        return pd.DataFrame(columns=[col_pais_datos, 'n_colaboraciones'])

    if col_colaborador in df_sin_mapear.columns:
        resumen = df_sin_mapear.groupby(col_pais_datos, dropna=False).agg(
            n_colaboraciones=(col_colaborador, 'size'),
        ).reset_index()
    else:
        resumen = df_sin_mapear.groupby(col_pais_datos, dropna=False).size().reset_index(name='n_colaboraciones')

    return resumen.sort_values('n_colaboraciones', ascending=False)


# ------------------------------------------------------------------
# Clasificación regional dinámica (pestaña "Análisis regional")
# ------------------------------------------------------------------
def aplicar_clasificacion_dinamica(df_enriquecido, col_pais_datos=COLUMNA_PAIS_ORIGEN_POR_DEFECTO, pais_central=None,
                                    paises_a_aislar=None, grupos_personalizados=None):
    """
    Aplica la jerarquía de clasificación regional (país central > países
    aislados > grupos personalizados > región base) de forma vectorizada
    (sin `df.apply(..., axis=1)`).
    """
    if paises_a_aislar is None:
        paises_a_aislar = []
    if grupos_personalizados is None:
        grupos_personalizados = {}

    df_resultado = df_enriquecido.copy()
    serie_pais = df_resultado[col_pais_datos]

    pais_a_grupo = {pais: nombre for nombre, paises in grupos_personalizados.items() for pais in paises}
    serie_grupo = serie_pais.map(pais_a_grupo)

    if 'Region_Base' in df_resultado.columns:
        region_base = df_resultado['Region_Base'].fillna('Sin Región Asignada')
    else:
        region_base = pd.Series('Sin Región Asignada', index=df_resultado.index)

    es_central = serie_pais.notna() & (serie_pais == pais_central) if pais_central is not None else pd.Series(False, index=df_resultado.index)
    es_aislado = serie_pais.notna() & serie_pais.isin(paises_a_aislar)
    tiene_grupo = serie_grupo.notna()

    condiciones = [es_central, es_aislado, tiene_grupo]
    valores = ['CENTRAL: ' + serie_pais.astype(str), serie_pais, serie_grupo]

    df_resultado['Region'] = np.select(condiciones, valores, default=region_base)
    return df_resultado


def calcular_metricas_por_region(df, col_region='Region', col_colaborador='Colaborador'):
    """Calcula el número de colaboradores únicos y colaboraciones totales por región."""
    if col_region not in df.columns or col_colaborador not in df.columns:
        return pd.DataFrame()
    return df.groupby(col_region).agg(
        Colaboradores_Unicos=(col_colaborador, 'nunique'),
        Colaboraciones_Totales=(col_colaborador, 'size'),
    ).reset_index().sort_values(by='Colaboraciones_Totales', ascending=False)


def calcular_distribucion_geo_variable(df, col_categorica, valor_seleccionado, col_pais=COLUMNA_PAIS_ORIGEN_POR_DEFECTO, col_geocodigo='geocode'):
    """Filtra un DataFrame por un valor de una variable categórica y calcula la frecuencia de esa ocurrencia por país."""
    if not all(c in df.columns for c in [col_categorica, col_pais, col_geocodigo]):
        return pd.DataFrame()
    df_filtrado = df[df[col_categorica] == valor_seleccionado]
    if df_filtrado.empty:
        return pd.DataFrame()
    resultado = df_filtrado.groupby([col_geocodigo, col_pais]).size().reset_index(name='Valor')
    return resultado.sort_values(by='Valor', ascending=False)


# ------------------------------------------------------------------
# Perspectiva relativa por país de publicación (Fases 3-5)
# ------------------------------------------------------------------
def clasificar_relacion(df, col_pais_colab_iso='geocode', col_pais_revista_iso='PaisRevista', df_regiones=None, col_region_corpus='region_corpus'):
    """
    Clasifica cada colaboración como 'Nacional' (el colaborador es del mismo
    país que publica la revista), la región del corpus a la que pertenece el
    país del colaborador (si es distinto), o 'Sin país identificado' si no se
    conoce el país del colaborador. No hace excepciones por país: si la
    revista se publica en España, los colaboradores españoles son 'Nacional'.
    """
    df_resultado = df.copy()
    pais_colab = df_resultado[col_pais_colab_iso]
    pais_revista = df_resultado[col_pais_revista_iso] if col_pais_revista_iso in df_resultado.columns else pd.Series(None, index=df_resultado.index)

    if col_region_corpus in df_resultado.columns:
        region_colab = df_resultado[col_region_corpus]
    elif df_regiones is not None and not df_regiones.empty:
        mapa_region = dict(zip(df_regiones['ISO3'], df_regiones[col_region_corpus]))
        region_colab = pais_colab.map(mapa_region)
    else:
        region_colab = pd.Series(None, index=df_resultado.index)

    sin_pais = pais_colab.isna()
    es_nacional = (~sin_pais) & pais_colab.eq(pais_revista) & pais_revista.notna()

    condiciones = [sin_pais, es_nacional]
    valores = [ETIQUETA_SIN_PAIS, 'Nacional']
    df_resultado['Relacion'] = np.select(condiciones, valores, default=region_colab.fillna(ETIQUETA_SIN_PAIS))
    return df_resultado


def calcular_numero_efectivo_paises(serie_paises):
    """
    Número efectivo de países (exp de la entropía de Shannon) de una
    distribución categórica. Un valor de 1 significa que todo proviene de un
    solo país; cuanto más alto, más repartida está la distribución.
    """
    conteos = serie_paises.dropna().value_counts()
    if conteos.empty:
        return 0.0
    proporciones = conteos / conteos.sum()
    entropia = -(proporciones * np.log(proporciones)).sum()
    return float(np.exp(entropia))


def calcular_colaboradores_transnacionales(df, col_colaborador='Colaborador', col_pais_revista='PaisRevista'):
    """
    Colaboradores que publican en revistas de 2 o más países de publicación
    distintos dentro del corpus filtrado actual. Devuelve (n, lista_colaboradores).
    """
    if col_colaborador not in df.columns or col_pais_revista not in df.columns:
        return 0, []
    paises_por_colaborador = df.dropna(subset=[col_pais_revista]).groupby(col_colaborador)[col_pais_revista].nunique()
    transnacionales = sorted(paises_por_colaborador[paises_por_colaborador >= 2].index.tolist())
    return len(transnacionales), transnacionales


def calcular_indicadores_pais_publicacion(df, pais_publicacion_iso, col_pais_revista='PaisRevista', col_geocode='geocode', col_colaborador='Colaborador', col_revista='Revista'):
    """
    Indicadores de la pestaña "Perspectiva por país de publicación" para un
    país de publicación concreto (ya filtrado sobre `df`): % nacional/extranjera,
    número de países de procedencia, número efectivo de países y colaboradores
    transnacionales (estos últimos, sobre todo el corpus filtrado, no solo
    sobre este país).
    """
    df_pais = df[df[col_pais_revista] == pais_publicacion_iso]
    n_total = len(df_pais)
    if n_total == 0:
        return {
            'n_colaboraciones': 0, 'n_revistas': 0, 'pct_nacional': 0.0, 'pct_extranjera': 0.0,
            'n_paises_procedencia': 0, 'n_efectivo_paises': 0.0, 'n_transnacionales': 0,
        }

    n_nacional = int((df_pais[col_geocode] == pais_publicacion_iso).sum())
    n_sin_pais = int(df_pais[col_geocode].isna().sum())
    n_extranjera = n_total - n_nacional - n_sin_pais

    paises_extranjeros = df_pais.loc[(df_pais[col_geocode].notna()) & (df_pais[col_geocode] != pais_publicacion_iso), col_geocode]
    n_transnacionales, _ = calcular_colaboradores_transnacionales(df, col_colaborador=col_colaborador, col_pais_revista=col_pais_revista)

    return {
        'n_colaboraciones': n_total,
        'n_revistas': int(df_pais[col_revista].nunique()) if col_revista in df_pais.columns else None,
        'pct_nacional': 100 * n_nacional / n_total,
        'pct_extranjera': 100 * n_extranjera / n_total,
        'n_paises_procedencia': int(paises_extranjeros.nunique()),
        'n_efectivo_paises': calcular_numero_efectivo_paises(paises_extranjeros),
        'n_transnacionales': n_transnacionales,
    }


def construir_matriz_origen_destino(df, col_pais_revista='PaisRevista', col_pais_colab='geocode', top_n=15, excluir_sin_pais=True):
    """
    Matriz origen-destino por fila: filas = país de publicación, columnas =
    país del colaborador (los `top_n` más frecuentes, en orden descendente,
    + 'Otros' y, si `excluir_sin_pais` es False, 'Sin país identificado' al final).

    Args:
        excluir_sin_pais (bool): si True (por defecto), los colaboradores sin
            país identificado no entran en el cálculo (ni como columna ni en
            el denominador de cada fila) — la columna "Sin país identificado"
            no puede competir con el resto en la escala de color. Si False,
            se incluyen como una columna más (su % sí cuenta en el 100 % de
            la fila; quien dibuje la matriz debe darle un tratamiento visual
            aparte, ver `pct_sin_pais_por_fila`).

    Returns:
        dict con 'normalizada' (fracción 0-1 por celda), 'conteos' (mismas
        celdas en conteos absolutos), 'orden_columnas' (list[str], ISO3 o
        'Otros'/'Sin país identificado'), 'n_total_por_fila' (pd.Series, N
        total de cada país de publicación, incluyendo sin país identificado
        sea cual sea `excluir_sin_pais`) y 'pct_sin_pais_por_fila' (pd.Series,
        % de cada fila sin país identificado, siempre calculado).
    """
    vacio = {
        'normalizada': pd.DataFrame(), 'conteos': pd.DataFrame(), 'orden_columnas': [],
        'n_total_por_fila': pd.Series(dtype='int64'), 'pct_sin_pais_por_fila': pd.Series(dtype='float64'),
    }
    df_valido = df.dropna(subset=[col_pais_revista])
    if df_valido.empty:
        return vacio

    col_colab = df_valido[col_pais_colab]
    es_sin_pais = col_colab.isna()

    n_total_por_fila = df_valido.groupby(col_pais_revista).size()
    n_sin_pais_por_fila = df_valido.loc[es_sin_pais].groupby(df_valido.loc[es_sin_pais, col_pais_revista]).size().reindex(n_total_por_fila.index, fill_value=0)
    pct_sin_pais_por_fila = 100 * n_sin_pais_por_fila / n_total_por_fila

    paises_frecuentes = col_colab[~es_sin_pais].value_counts().head(top_n).index.tolist()

    col_colab_agrupada = col_colab.copy()
    col_colab_agrupada[(~es_sin_pais) & (~col_colab.isin(paises_frecuentes))] = 'Otros'
    col_colab_agrupada[es_sin_pais] = ETIQUETA_SIN_PAIS

    if excluir_sin_pais:
        tabla_conteos = pd.crosstab(df_valido.loc[~es_sin_pais, col_pais_revista], col_colab_agrupada[~es_sin_pais])
        orden_columnas = [p for p in paises_frecuentes if p in tabla_conteos.columns]
        orden_columnas += ['Otros'] if 'Otros' in tabla_conteos.columns else []
    else:
        tabla_conteos = pd.crosstab(df_valido[col_pais_revista], col_colab_agrupada)
        orden_columnas = [p for p in paises_frecuentes if p in tabla_conteos.columns]
        orden_columnas += ['Otros'] if 'Otros' in tabla_conteos.columns else []
        orden_columnas += [ETIQUETA_SIN_PAIS] if ETIQUETA_SIN_PAIS in tabla_conteos.columns else []

    tabla_conteos = tabla_conteos.reindex(columns=orden_columnas, fill_value=0).reindex(index=n_total_por_fila.index, fill_value=0)
    denominador = tabla_conteos.sum(axis=1).replace(0, np.nan)
    matriz_normalizada = tabla_conteos.div(denominador, axis=0)

    return {
        'normalizada': matriz_normalizada, 'conteos': tabla_conteos, 'orden_columnas': orden_columnas,
        'n_total_por_fila': n_total_por_fila, 'pct_sin_pais_por_fila': pct_sin_pais_por_fila,
    }
