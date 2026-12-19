# -*- coding: utf-8 -*-
"""
Esquema común de columnas y alineación de datasets heterogéneos.

Único punto donde se traducen los nombres de columna de cada fuente al
esquema `CORE_COLUMNS` (ver CLAUDE.md). Lo usan tanto `views/inicio.py`
como el CLI `figuras_publicacion.py`, para que la app y las figuras impresas
partan exactamente de los mismos datos normalizados.

Funciones puras sobre DataFrames (sin llamadas a `st.*`).
"""
import pandas as pd

CORE_COLUMNS = [
    "Colaborador", "Título", "Revista",
    "Fecha Publicación", "Fascículo",
    "Tipología", "Idioma", "Idioma Original", "Traducción", "Traductor"
]

RENAMING_MAP = {
    # Colaborador
    "Autor": "Colaborador", "Author": "Colaborador", "Nombre del Autor": "Colaborador", "AUTOR": "Colaborador", "Contributor": "Colaborador",
    # Título Artículo
    "Título": "Título", "Title": "Título", "Artículo": "Título", "TITULO": "Título", "Titulo": "Título",
    # Nombre Revista
    "Magazine": "Revista", "Journal": "Revista", "NombreR": "Revista", "Revista": "Revista",
    # Fecha de publicación (si la columna original es solo el año, se conserva igual)
    "Año": "Fecha Publicación", "Year": "Fecha Publicación", "ANIO": "Fecha Publicación", "Fecha-ISO": "Fecha Publicación", "Calculable_Issue_Date": "Fecha Publicación", "Fecha.ISO": "Fecha Publicación",
    # Número
    "Fasciculo": "Fascículo", "Issue": "Fascículo", "NumFasciculo": "Fascículo",
    # Tipo de publicación
    "Tipología": "Tipo Publicación", "Género Textual": "Tipo Publicación", "Categoría": "Tipo Publicación", "Tipo": "Tipología", "Type": "Tipología",
    "Lengua": "Idioma", "Language": "Idioma",
    "Lengua Original": "Idioma Original", "Original Language": "Idioma Original", "LenguaOriginal": "Idioma Original",
    "Traduccion": "Traducción",
    "Translator": "Traductor", "Traductor": "Traductor",
}


def alinear_esquema(df_original, conservar_no_mapeadas=True):
    """
    Devuelve una copia de `df_original` con las columnas de `CORE_COLUMNS`
    (renombradas según `RENAMING_MAP`; las que no existan quedan vacías) y,
    si `conservar_no_mapeadas`, también el resto de columnas originales.
    """
    df_alineado = pd.DataFrame(index=df_original.index)
    columnas_originales = {col: df_original[col] for col in df_original.columns}
    usadas = set()

    for col_core in CORE_COLUMNS:
        encontrada = False
        for col_origen, col_destino in RENAMING_MAP.items():
            if col_destino == col_core and col_origen in columnas_originales and col_origen not in usadas:
                df_alineado[col_core] = columnas_originales[col_origen]
                usadas.add(col_origen)
                encontrada = True
                break
        if not encontrada and col_core in columnas_originales and col_core not in usadas:
            df_alineado[col_core] = columnas_originales[col_core]
            usadas.add(col_core)
            encontrada = True
        if not encontrada:
            df_alineado[col_core] = pd.NA

    if conservar_no_mapeadas:
        for col_extra, serie in columnas_originales.items():
            if col_extra in usadas:
                continue
            nombre_final = RENAMING_MAP.get(col_extra, col_extra)
            if nombre_final not in df_alineado.columns:
                df_alineado[nombre_final] = serie
            elif nombre_final == col_extra and col_extra not in df_alineado.columns:
                df_alineado[col_extra] = serie

    return df_alineado.reset_index(drop=True)
