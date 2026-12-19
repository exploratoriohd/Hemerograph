# -*- coding: utf-8 -*-
"""
Resolución del país de publicación de cada revista del corpus.

Prioridad (de mayor a menor): columna presente en los propios datos
(país o ciudad de publicación) > asignaciones hechas por el usuario en esta
sesión (o subidas como CSV) > catálogo de referencia `data/catalogo_revistas.csv`
> sin resolver.

Funciones puras sobre DataFrames (sin llamadas a `st.*`).
"""
import re

import numpy as np
import pandas as pd
from unidecode import unidecode

from components.maps import nombre_pais_a_iso

ARTICULOS_INICIALES = ('el ', 'la ', 'los ', 'las ', 'revista ')


def normalizar_nombre_revista(nombre):
    """Minúsculas, sin tildes, sin signos de puntuación y sin artículo/«revista» inicial."""
    if pd.isna(nombre):
        return None
    texto = unidecode(str(nombre)).casefold().strip()
    texto = re.sub(r'[^\w\s]', ' ', texto)
    texto = re.sub(r'\s+', ' ', texto).strip()

    quitado = True
    while quitado:
        quitado = False
        for articulo in ARTICULOS_INICIALES:
            if texto.startswith(articulo):
                texto = texto[len(articulo):].strip()
                quitado = True
    return texto


def normalizar_serie_revista(serie):
    return serie.apply(normalizar_nombre_revista)


def _mapa_ciudad_a_iso_sin_ambiguedad(df_ciudades, col_ciudad='ciudad', col_iso='ISO3'):
    """
    Construye {ciudad_normalizada: ISO3}, excluyendo ciudades homónimas que
    aparecen con más de un país en `df_ciudades` (p. ej. Córdoba, Argentina/España):
    para esas, es más seguro no resolver automáticamente que adivinar mal.
    """
    tabla = df_ciudades.copy()
    tabla['_ciudad_norm'] = tabla[col_ciudad].apply(lambda v: unidecode(str(v)).strip().casefold() if pd.notna(v) else None)
    paises_por_ciudad = tabla.groupby('_ciudad_norm')[col_iso].nunique()
    ciudades_sin_ambiguedad = paises_por_ciudad[paises_por_ciudad == 1].index
    tabla_unica = tabla[tabla['_ciudad_norm'].isin(ciudades_sin_ambiguedad)].drop_duplicates(subset=['_ciudad_norm'])
    return dict(zip(tabla_unica['_ciudad_norm'], tabla_unica[col_iso]))


def _resolver_desde_catalogo(revista_norm, catalogo, serie_ano=None):
    catalogo_norm = catalogo.copy()
    catalogo_norm['_revista_norm'] = normalizar_serie_revista(catalogo_norm['Revista'])
    catalogo_norm = catalogo_norm.dropna(subset=['_revista_norm'])

    tiene_anios = serie_ano is not None and {'anio_inicio', 'anio_fin'}.issubset(catalogo_norm.columns)
    if not tiene_anios:
        catalogo_unico = catalogo_norm.drop_duplicates(subset=['_revista_norm'], keep='first')
        mapa = dict(zip(catalogo_unico['_revista_norm'], catalogo_unico['PaisRevista_ISO3']))
        return revista_norm.map(mapa)

    sedes_por_revista = {
        nombre_norm: list(zip(grupo['anio_inicio'], grupo['anio_fin'], grupo['PaisRevista_ISO3']))
        for nombre_norm, grupo in catalogo_norm.groupby('_revista_norm')
    }

    def resolver_combinacion(nombre_norm, anio):
        sedes = sedes_por_revista.get(nombre_norm)
        if not sedes:
            return None
        if pd.notna(anio):
            for inicio, fin, iso in sedes:
                if pd.notna(inicio) and pd.notna(fin) and inicio <= anio <= fin:
                    return iso
        return sedes[0][2]

    combinaciones = pd.DataFrame({'_revista_norm': revista_norm.values, '_anio': pd.Series(serie_ano).values}).drop_duplicates()
    combinaciones['_pais'] = combinaciones.apply(lambda fila: resolver_combinacion(fila['_revista_norm'], fila['_anio']), axis=1)

    df_temporal = pd.DataFrame({'_revista_norm': revista_norm.values, '_anio': pd.Series(serie_ano).values})
    resultado = df_temporal.merge(combinaciones, on=['_revista_norm', '_anio'], how='left')['_pais']
    resultado.index = revista_norm.index
    return resultado


def resolver_pais_revista(df, catalogo=None, asignaciones_usuario=None, col_pais_revista=None, *,
                           col_revista='Revista', col_ciudad_revista=None, col_ano=None,
                           df_ciudades=None, df_world=None, df_alias=None):
    """
    Resuelve el país de publicación (ISO3) de cada fila de `df`.

    Args:
        df (pd.DataFrame): Datos de colaboraciones, con al menos `col_revista`.
        catalogo (pd.DataFrame): Catálogo de referencia
            (columnas `Revista`, `PaisRevista_ISO3`, opcionalmente
            `anio_inicio`/`anio_fin` para revistas con varias sedes).
        asignaciones_usuario (pd.DataFrame): Asignaciones manuales de esta
            sesión (columnas `Revista`, `PaisRevista_ISO3`).
        col_pais_revista (str): Columna de `df` con el país de publicación,
            si los propios datos ya la traen (máxima prioridad).
        col_ciudad_revista (str): Alternativa a `col_pais_revista`: columna
            con la ciudad de publicación, resuelta vía `df_ciudades`.
        col_ano (str): Columna de año, para elegir la sede correcta de
            revistas que cambiaron de país (ver `catalogo`).
        df_ciudades, df_world, df_alias: tablas auxiliares de apoyo (ver
            `components/maps.py`).

    Returns:
        tuple: (df_resultado con columnas `PaisRevista` y
                `fuente_pais_revista` ('datos'|'usuario'|'catalogo'|None),
                lista ordenada de revistas sin resolver).
    """
    df_resultado = df.copy()
    n = len(df_resultado)
    indice = df_resultado.index

    pais_datos = pd.Series([None] * n, index=indice, dtype='object')
    if col_pais_revista and col_pais_revista in df_resultado.columns and df_world is not None:
        # La columna puede traer nombres de país o de ciudad (es un único
        # selector en la interfaz): primero se intenta como país y, para lo
        # que quede sin resolver, como ciudad.
        pais_datos = nombre_pais_a_iso(df_resultado[col_pais_revista], df_world, df_alias=df_alias)
        if df_ciudades is not None and not df_ciudades.empty:
            mapa_ciudad = _mapa_ciudad_a_iso_sin_ambiguedad(df_ciudades)
            ciudad_norm = df_resultado[col_pais_revista].apply(lambda v: unidecode(str(v)).strip().casefold() if pd.notna(v) else None)
            pais_datos = pais_datos.fillna(ciudad_norm.map(mapa_ciudad))
    elif col_ciudad_revista and col_ciudad_revista in df_resultado.columns and df_ciudades is not None and not df_ciudades.empty:
        mapa_ciudad = _mapa_ciudad_a_iso_sin_ambiguedad(df_ciudades)
        ciudad_norm = df_resultado[col_ciudad_revista].apply(lambda v: unidecode(str(v)).strip().casefold() if pd.notna(v) else None)
        pais_datos = ciudad_norm.map(mapa_ciudad)

    if col_revista in df_resultado.columns:
        revista_norm = normalizar_serie_revista(df_resultado[col_revista])
    else:
        revista_norm = pd.Series([None] * n, index=indice)

    pais_usuario = pd.Series([None] * n, index=indice, dtype='object')
    if asignaciones_usuario is not None and not asignaciones_usuario.empty and {'Revista', 'PaisRevista_ISO3'}.issubset(asignaciones_usuario.columns):
        asign_norm = asignaciones_usuario.copy()
        asign_norm['_revista_norm'] = normalizar_serie_revista(asign_norm['Revista'])
        asign_norm = asign_norm.dropna(subset=['PaisRevista_ISO3', '_revista_norm']).drop_duplicates(subset=['_revista_norm'], keep='last')
        mapa_usuario = dict(zip(asign_norm['_revista_norm'], asign_norm['PaisRevista_ISO3']))
        pais_usuario = revista_norm.map(mapa_usuario)

    pais_catalogo = pd.Series([None] * n, index=indice, dtype='object')
    if catalogo is not None and not catalogo.empty and {'Revista', 'PaisRevista_ISO3'}.issubset(catalogo.columns):
        serie_ano = df_resultado[col_ano] if (col_ano and col_ano in df_resultado.columns) else None
        pais_catalogo = _resolver_desde_catalogo(revista_norm, catalogo, serie_ano)

    pais_final = pais_datos.combine_first(pais_usuario).combine_first(pais_catalogo)

    fuente = np.select(
        [pais_datos.notna(), pais_usuario.notna(), pais_catalogo.notna()],
        ['datos', 'usuario', 'catalogo'],
        default='',
    )
    fuente = pd.Series(fuente, index=indice).replace('', None)
    fuente[pais_final.isna()] = None

    df_resultado['PaisRevista'] = pais_final
    df_resultado['fuente_pais_revista'] = fuente

    if col_revista in df_resultado.columns:
        revistas_sin_resolver = sorted(df_resultado.loc[df_resultado['PaisRevista'].isna(), col_revista].dropna().unique().tolist())
    else:
        revistas_sin_resolver = []

    return df_resultado, revistas_sin_resolver


def calcular_pista_pais_frecuente(df, revistas_sin_resolver, col_revista='Revista', col_pais_colab='PaisOrigen'):
    """
    Para cada revista sin país de publicación resuelto: nº de colaboraciones y
    el país de origen más frecuente entre sus colaboradores, con su
    porcentaje. Es solo informativo (una "pista"); no se usa para rellenar el
    país de publicación automáticamente, porque hay revistas publicadas fuera
    del país de origen de sus colaboradores (p. ej., de exilio).
    """
    if col_revista not in df.columns or not revistas_sin_resolver:
        return pd.DataFrame(columns=['Revista', 'Colaboraciones', 'pais_mas_frecuente', 'pct_pais_mas_frecuente'])

    df_relevante = df[df[col_revista].isin(revistas_sin_resolver)]
    filas = []
    for revista, grupo in df_relevante.groupby(col_revista):
        conteo = grupo[col_pais_colab].dropna().value_counts() if col_pais_colab in grupo.columns else pd.Series(dtype='int64')
        if conteo.empty:
            filas.append({'Revista': revista, 'Colaboraciones': len(grupo), 'pais_mas_frecuente': None, 'pct_pais_mas_frecuente': None})
        else:
            filas.append({
                'Revista': revista,
                'Colaboraciones': len(grupo),
                'pais_mas_frecuente': conteo.index[0],
                'pct_pais_mas_frecuente': round(100 * conteo.iloc[0] / conteo.sum(), 1),
            })
    return pd.DataFrame(filas).sort_values('Colaboraciones', ascending=False)
