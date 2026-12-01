# -*- coding: utf-8 -*-
"""
Funciones puras (sin Streamlit) para preparar los datos del diagrama aluvial
de traducciones: Lengua original -> [Autor] -> Mediación -> Revista.

Separadas de components/visualization_traducciones.py (que solo dibuja) para
poder testear la lógica de normalización/clasificación/agrupación sin
levantar la app ni Plotly.
"""
import re
import pandas as pd

# Separadores reconocidos para dividir un campo "Traductor" con varios
# nombres, cuando se activa el reparto fraccional. Deliberadamente NO
# incluye la coma: en este proyecto los nombres se escriben "Apellido,
# Nombre" (igual que en 'Colaborador'), así que partir por coma destrozaría
# nombres individuales en dos fragmentos falsos. Tampoco se reconoce " y "
# en minúscula: en el corpus de auditoría, "Fulano y Mengano" resultó ser
# casi siempre un apellido compuesto de una sola persona (p. ej. "Mejía y
# Mejía"), no dos traductores. Solo se parte por ';', '/' o ' Y ' en
# mayúscula como palabra aislada (más próxima a una enumeración explícita).
PATRON_SEPARADOR_TRADUCTORES = re.compile(r'\s*;\s*|\s*/\s*|\s+Y\s+')


def separar_traductores_multiples(valor, patron=PATRON_SEPARADOR_TRADUCTORES):
    """
    Divide un valor de 'Traductor' en la lista de nombres que contiene,
    usando `patron` como separador. Si no hay coincidencias, devuelve una
    lista de un solo elemento con el valor original (sin tocar).

    Args:
        valor (str): Valor de la columna 'Traductor' para un registro.
        patron (re.Pattern): Expresión regular de separación.

    Returns:
        list[str]: Nombres resultantes, sin espacios sobrantes ni
                    fragmentos vacíos.
    """
    if valor is None or (isinstance(valor, float) and pd.isna(valor)):
        return [valor]

    fragmentos = [frag.strip() for frag in patron.split(str(valor))]
    fragmentos = [frag for frag in fragmentos if frag]
    return fragmentos if fragmentos else [valor]


def cargar_mediacion_traductores(path='data/mediacion_traductores.csv'):
    """
    Carga el archivo editable de correspondencias traductor -> tipo de
    mediación (columnas 'traductor', 'tipo_mediacion', 'nota'). Si el
    archivo no existe o está vacío, devuelve un DataFrame vacío con esas
    columnas (no lanza excepción): el resto del pipeline trata eso como
    "no hay traductores institucionales clasificados todavía".

    Args:
        path (str): Ruta del CSV de correspondencias.

    Returns:
        pd.DataFrame: Columnas ['traductor', 'tipo_mediacion', 'nota'].
    """
    columnas_vacias = pd.DataFrame({'traductor': [], 'tipo_mediacion': [], 'nota': []})
    try:
        df_mediacion = pd.read_csv(path)
    except (FileNotFoundError, pd.errors.EmptyDataError):
        return columnas_vacias

    for col in ['traductor', 'tipo_mediacion', 'nota']:
        if col not in df_mediacion.columns:
            return columnas_vacias

    return df_mediacion


def _marcar_anonimos(serie, etiquetas_anonimos, etiqueta_anonimo='Anónimo'):
    """
    Devuelve `serie` con los valores vacíos/nulos y los que estén en
    `etiquetas_anonimos` reemplazados por `etiqueta_anonimo`. Usado tanto
    para 'Colaborador' (dimensión Autor) como para 'Traductor' en el modo
    "Traductor" de mediación, para que un campo vacío cuente como anónimo
    en vez de perderse silenciosamente como NaN en la agregación final.
    """
    vacio = serie.isna() | (serie.astype(str).str.strip() == '')
    es_anonimo = vacio | serie.isin(etiquetas_anonimos)
    return serie.where(~es_anonimo, etiqueta_anonimo)


def normalizar_idioma_original(serie, etiqueta_vacio='No declarada', normalizacion=None):
    """
    Reemplaza valores vacíos/nulos de una columna de idioma por una
    etiqueta visible (en vez de descartar esos registros del diagrama), y
    aplica opcionalmente un diccionario de normalización manual (p. ej.
    {"Francés (posiblemente)": "Francés"}) para valores libres que en los
    datos de origen aparecen como anotaciones distintas de una misma lengua
    -- frecuente en 'Idioma Original', que no es un vocabulario controlado.
    Sin `normalizacion`, no se fusiona nada automáticamente.

    Args:
        serie (pd.Series): Columna de idioma original.
        etiqueta_vacio (str): Etiqueta a usar para los valores vacíos.
        normalizacion (dict): Mapeo opcional {valor crudo: valor normalizado}.

    Returns:
        pd.Series: Misma longitud, sin nulos.
    """
    vacio = serie.isna() | (serie.astype(str).str.strip().isin(['', 'NA', 'nan', 'None']))
    resultado = serie.where(~vacio, etiqueta_vacio)
    if normalizacion:
        resultado = resultado.map(lambda valor: normalizacion.get(valor, valor))
    return resultado


def clasificar_tipo_mediacion(serie_traductor, mapa_mediacion=None, etiquetas_anonimos=None):
    """
    Clasifica cada valor de una columna 'Traductor' (ya normalizada a un
    nombre por fila) en una de las categorías del modo "Tipo" de mediación:
    'Anónimo o sin dato', el `tipo_mediacion` correspondiente si el nombre
    está en `mapa_mediacion` (p. ej. 'Revista o redacción'), o 'Traductor
    identificado' en cualquier otro caso.

    Args:
        serie_traductor (pd.Series): Columna 'Traductor' (un nombre por fila).
        mapa_mediacion (dict): {traductor: tipo_mediacion}, del CSV de
                                correspondencias (ver `cargar_mediacion_traductores`).
        etiquetas_anonimos (list): Etiquetas que cuentan como anónimo/sin dato.

    Returns:
        pd.Series: Misma longitud/índice, con la categoría de mediación.
    """
    if etiquetas_anonimos is None:
        etiquetas_anonimos = []
    if mapa_mediacion is None:
        mapa_mediacion = {}

    vacio = serie_traductor.isna() | (serie_traductor.astype(str).str.strip() == '')
    es_anonimo = vacio | serie_traductor.isin(etiquetas_anonimos)

    resultado = serie_traductor.map(lambda valor: mapa_mediacion.get(valor, 'Traductor identificado'))
    resultado = resultado.where(~es_anonimo, 'Anónimo o sin dato')
    return resultado


def agrupar_en_otros(serie, top_n, etiqueta_otros, categorias_excluidas=None):
    """
    Agrupa los valores menos frecuentes de `serie` bajo `etiqueta_otros`,
    manteniendo tal cual las `top_n` categorías más frecuentes (por número
    de apariciones). Las `categorias_excluidas` (p. ej. 'Anónimo', o
    traductores institucionales) nunca se agrupan en "otros" ni cuentan
    para decidir el top_n: se devuelven siempre sin cambios, como nodos
    propios, sin importar su volumen.

    Args:
        serie (pd.Series): Columna categórica a agrupar.
        top_n (int): Cantidad de categorías (no excluidas) a conservar.
                     Si es None o <= 0, no se agrupa nada.
        etiqueta_otros (str): Etiqueta para las categorías agrupadas.
        categorias_excluidas (iterable): Valores que se devuelven siempre
                                          sin cambios.

    Returns:
        pd.Series: Misma longitud/índice que `serie`.
    """
    if categorias_excluidas is None:
        categorias_excluidas = set()
    else:
        categorias_excluidas = set(categorias_excluidas)

    if not top_n or top_n <= 0:
        return serie.copy()

    es_excluida = serie.isin(categorias_excluidas)
    conteo = serie[~es_excluida].value_counts()
    categorias_a_conservar = set(conteo.head(top_n).index)

    def mapear(valor):
        if valor in categorias_excluidas or valor in categorias_a_conservar:
            return valor
        return etiqueta_otros

    return serie.map(mapear)


def preparar_datos_aluvial(
    df,
    col_idioma_original='Idioma Original',
    col_colaborador='Colaborador',
    col_traductor='Traductor',
    col_revista='Revista',
    col_traduccion='Traducción',
    etiquetas_anonimos=None,
    modo_mediacion='tipo',
    incluir_autor=True,
    top_n_autores=12,
    top_n_traductores=12,
    top_n_revistas=15,
    umbral_minimo=0,
    separar_multiples=False,
    mapa_mediacion=None,
    fecha_desde=None,
    fecha_hasta=None,
    col_fecha='Fecha Publicación',
    normalizacion_idioma=None,
):
    """
    Prepara la tabla agregada para el diagrama aluvial de traducciones:
    Lengua original -> [Autor ->] Mediación -> Revista, con el número de
    traducciones (o el reparto fraccional) por cada combinación distinta.

    Args:
        df (pd.DataFrame): DataFrame de entrada (ya filtrado por la vista,
                            si corresponde).
        col_idioma_original, col_colaborador, col_traductor, col_revista,
        col_traduccion, col_fecha (str): Nombres de columna relevantes.
        etiquetas_anonimos (list): Etiquetas que cuentan como colaborador/
                                    traductor anónimo (p. ej. "Anónimo").
        modo_mediacion (str): 'tipo' (Traductor identificado / <tipo del
                               CSV> / Anónimo o sin dato) o 'traductor'
                               (nombres de traductor, agrupados en "Otros
                               traductores" salvo anónimos/institucionales).
        incluir_autor (bool): Si se incluye la dimensión 'Autor' (vista
                               completa) o no (vista "Circuito").
        top_n_autores, top_n_traductores, top_n_revistas (int): Cuántas
            categorías conservar tal cual en cada dimensión; el resto se
            agrupa en "Otros...".
        umbral_minimo (int): Combinaciones con un total menor a este valor
                              se descartan (limpieza de ruido visual).
        separar_multiples (bool): Si se divide un 'Traductor' con varios
            nombres (ver `separar_traductores_multiples`) en un flujo por
            nombre, con peso 1/k cada uno (reparto fraccional). Si es
            False (por defecto), el valor completo de 'Traductor' se trata
            como un único nombre/nodo, con peso 1 - más seguro dado que en
            los datasets auditados no se encontraron separadores fiables.
        mapa_mediacion (dict): {traductor: tipo_mediacion}, del CSV de
                                correspondencias.
        fecha_desde, fecha_hasta: Límites opcionales (coercionables a fecha)
            para un selector de periodo propio de este gráfico, aplicado
            ANTES de agregar (acota qué traducciones entran al diagrama).
        normalizacion_idioma (dict): Mapeo opcional de valores libres de
            'Idioma Original' a una forma normalizada (ver `normalizar_idioma_original`).

    Returns:
        pd.DataFrame: Columnas ['Lengua original', 'Autor' (si
                      incluir_autor), 'Mediación', 'Revista', 'n'],
                      agregado por combinación única, ordenado por 'n'
                      descendente. Vacío (con esas columnas) si no hay
                      traducciones que cumplan los filtros.
    """
    if etiquetas_anonimos is None:
        etiquetas_anonimos = []
    if mapa_mediacion is None:
        mapa_mediacion = {}

    columnas_dimension = (['Lengua original', 'Autor', 'Mediación', 'Revista']
                           if incluir_autor else ['Lengua original', 'Mediación', 'Revista'])
    columnas_vacias = {col: [] for col in columnas_dimension}
    columnas_vacias['n'] = []

    columnas_requeridas = [col_traduccion, col_idioma_original, col_traductor, col_revista]
    if incluir_autor:
        columnas_requeridas.append(col_colaborador)
    if not all(col in df.columns for col in columnas_requeridas):
        return pd.DataFrame(columnas_vacias)

    mascara_traduccion = df[col_traduccion].astype(str).str.strip().str.lower() == 'sí'
    df_trad = df.loc[mascara_traduccion].copy()

    if fecha_desde is not None or fecha_hasta is not None:
        if col_fecha in df_trad.columns:
            fechas = pd.to_datetime(df_trad[col_fecha], errors='coerce')
            if fecha_desde is not None:
                df_trad = df_trad[fechas >= pd.to_datetime(fecha_desde)]
                fechas = fechas[df_trad.index]
            if fecha_hasta is not None:
                df_trad = df_trad[fechas <= pd.to_datetime(fecha_hasta)]

    if df_trad.empty:
        return pd.DataFrame(columnas_vacias)

    # --- Lengua original: vacíos -> "No declarada" (visible, no se descarta) ---
    df_trad['Lengua original'] = normalizar_idioma_original(
        df_trad[col_idioma_original], normalizacion=normalizacion_idioma
    )

    # --- Autor: anónimos -> "Anónimo"; resto, top_n + "Otros autores" ---
    if incluir_autor:
        autor = _marcar_anonimos(df_trad[col_colaborador], etiquetas_anonimos)
        df_trad['Autor'] = agrupar_en_otros(autor, top_n_autores, 'Otros autores', categorias_excluidas={'Anónimo'})

    # --- Mediación: separar traductores múltiples (opcional) y clasificar ---
    traductor_col = df_trad[col_traductor]
    if separar_multiples:
        nombres_por_fila = traductor_col.map(separar_traductores_multiples)
        pesos_por_fila = nombres_por_fila.map(len).map(lambda k: 1.0 / k if k else 1.0)
        df_expandido = df_trad.loc[df_trad.index.repeat(nombres_por_fila.map(len))].copy()
        df_expandido['_traductor_individual'] = [nombre for lista in nombres_por_fila for nombre in lista]
        df_expandido['_peso'] = [pesos_por_fila[idx] for idx, lista in zip(df_trad.index, nombres_por_fila) for _ in lista]
        df_trad = df_expandido
        traductor_col = df_trad['_traductor_individual']
    else:
        df_trad['_peso'] = 1.0

    if modo_mediacion == 'traductor':
        traductor_normalizado = _marcar_anonimos(traductor_col, etiquetas_anonimos)
        traductores_institucionales = set(mapa_mediacion.keys())
        df_trad['Mediación'] = agrupar_en_otros(
            traductor_normalizado, top_n_traductores, 'Otros traductores',
            categorias_excluidas={'Anónimo'} | traductores_institucionales,
        )
    else:
        df_trad['Mediación'] = clasificar_tipo_mediacion(traductor_col, mapa_mediacion, etiquetas_anonimos)

    # --- Revista: top_n_revistas + "Otras revistas" ---
    df_trad['Revista'] = agrupar_en_otros(df_trad[col_revista], top_n_revistas, 'Otras revistas')

    # --- Agregación final (suma de pesos = nº de traducciones, o reparto fraccional) ---
    agregado = (
        df_trad.groupby(columnas_dimension, observed=True)['_peso']
        .sum()
        .reset_index()
        .rename(columns={'_peso': 'n'})
    )

    if umbral_minimo and umbral_minimo > 0:
        agregado = agregado[agregado['n'] >= umbral_minimo]

    return agregado.sort_values('n', ascending=False).reset_index(drop=True)
