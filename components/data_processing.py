import pandas as pd

def calcular_frecuencia_colaboradores(df):
    """
    Calcula la frecuencia de colaboradores en el conjunto de datos.
    
    Args:
        df (pd.DataFrame): DataFrame con la columna "Colaborador".
    
    Returns:
        pd.DataFrame: Tabla con columnas "Colaborador" y "Frecuencia", ordenada en orden descendente.
    """
    # Contar la frecuencia de cada colaborador
    colaboradores_freq = df["Colaborador"].value_counts().reset_index()
    
    # Renombrar las columnas para mayor claridad
    colaboradores_freq.columns = ["Colaborador", "Frecuencia"]
    
    return colaboradores_freq


# DELETE ANONYMS
def eliminar_anonimos(df, anonimo_label="Anónimo"):
    """
    Filtra y elimina las entradas de colaboradores anónimos.

    Args:
        df (pd.DataFrame): DataFrame con las columnas "Colaborador" y "Frecuencia".
        anonimo_label (str): Nombre que identifica a los colaboradores anónimos (por defecto, "Anónimo").

    Returns:
        pd.DataFrame, int: DataFrame sin colaboradores anónimos y la frecuencia total de los anónimos eliminados.
    """
    # Extraer la frecuencia total de los anónimos
    anonimos_frecuencia = df.loc[df["Colaborador"] == anonimo_label, "Frecuencia"].sum()

    # Filtrar el DataFrame eliminando los anónimos
    df_filtrado = df[df["Colaborador"] != anonimo_label].reset_index(drop=True)

    return df_filtrado, anonimos_frecuencia


def obtener_mejores_conectados(revistas_datos_bio, output_file="top_75_mejor_conectados.csv"):
    # Seleccionar columnas relevantes
    colaboradores_conecciones = revistas_datos_bio[['Colaborador', 'PaisOrigen_x', 'NombreR', 'Tipo']].copy()

    # Filtrar "Anónimo" y contar conexiones por colaborador, revista y país
    colaboradores_conecciones = (
        colaboradores_conecciones[colaboradores_conecciones["Colaborador"] != "Anónimo"]
        .groupby(['Colaborador', 'NombreR', 'PaisOrigen_x'])
        .size()
        .reset_index(name='count')
    )

    # Contar el número de revistas distintas en las que aparece cada colaborador
    total_conecciones = (
        colaboradores_conecciones.groupby("Colaborador")["NombreR"]
        .nunique()
        .reset_index(name="Conecciones")
    )

    # Seleccionar los 75 colaboradores mejor conectados
    top_75_mejor_conectados = total_conecciones.nlargest(75, "Conecciones")["Colaborador"]

    # Filtrar solo los mejor conectados
    top_mejor_conectados = colaboradores_conecciones[
        colaboradores_conecciones["Colaborador"].isin(top_75_mejor_conectados)
    ]

    # Fusionar con total de conexiones y ordenar por número de conexiones
    top_mejor_conectados = (
        top_mejor_conectados.merge(total_conecciones, on="Colaborador")
        .sort_values(by=["Conecciones", "Colaborador"], ascending=[False, True])
    )

    # Guardar el resultado en un archivo CSV
    top_mejor_conectados.to_csv(output_file, encoding="utf-8", index=False)

    return top_mejor_conectados


def obtener_colaboradores_mejor_conectados(revistas_datos_bio):
    """
    Filtra y obtiene los 25 colaboradores con más conexiones en distintas revistas.
    """
    # Seleccionamos las columnas necesarias
    colaboradores_completo = revistas_datos_bio[['Colaborador', 'NombreR']].copy()

    # Contamos en cuántas publicaciones aparece cada autor en cada revista
    conexion_colaborador_revistas = (
        colaboradores_completo.groupby(['Colaborador', 'NombreR'])
        .size()
        .reset_index(name='count')
    )

    # Agrupamos por colaborador, sumando total de revistas en las que apareció
    conexion_colaborador_revistas = (
        conexion_colaborador_revistas.groupby("Colaborador")["NombreR"]
        .nunique()
        .reset_index(name="Nro_conexiones")
    )

    # Ordenamos los datos en orden descendente según el número de conexiones
    conexion_colaborador_revistas = conexion_colaborador_revistas.sort_values(
        by="Nro_conexiones", ascending=False
    )

    # Eliminamos a los colaboradores anónimos
    conexion_colaborador_revistas = conexion_colaborador_revistas.query("Colaborador != 'Anónimo'")

    # Extraemos los 25 colaboradores mejor conectados
    colaboradores_mejor_conectados = conexion_colaborador_revistas.head(25)

    return colaboradores_mejor_conectados


def calcular_conexiones_autor(df, col_autor='Colaborador', col_revista='Revista'):
    """
    Calcula el número de revistas únicas en las que cada colaborador ha participado.

    Args:
        df (pd.DataFrame): El DataFrame de entrada.
        col_autor (str): El nombre de la columna del autor/colaborador.
        col_revista (str): El nombre de la columna de la revista.

    Returns:
        pd.DataFrame: Un DataFrame con las columnas [col_autor, 'Nro_Conexiones'],
                      ordenado por el número de conexiones en orden descendente.
    """
    # Verificar que las columnas necesarias existan
    if col_autor not in df.columns or col_revista not in df.columns:
        # Devolver un DataFrame vacío con la estructura esperada si faltan columnas
        return pd.DataFrame({col_autor: [], 'Nro_Conexiones': []})
    
    # Eliminar filas donde el autor o la revista sean nulos para evitar contarlos
    df_valid = df.dropna(subset=[col_autor, col_revista])
    
    if df_valid.empty:
        return pd.DataFrame({col_autor: [], 'Nro_Conexiones': []})
        
    # Agrupar por colaborador y contar el número de revistas únicas
    conexiones = (
        df_valid.groupby(col_autor)[col_revista]
        .nunique()
        .reset_index(name="Nro_Conexiones")
        .sort_values(by="Nro_Conexiones", ascending=False)
    )
    
    return conexiones


def calcular_frecuencia_tipologia(df, col_tipologia='Tipología'):
    """
    Calcula la frecuencia de cada valor en una columna de tipología textual.

    Args:
        df (pd.DataFrame): El DataFrame de entrada.
        col_tipologia (str): El nombre de la columna que contiene las tipologías.

    Returns:
        pd.DataFrame: Un DataFrame con las columnas [col_tipologia, 'Frecuencia'],
                      ordenado por frecuencia en orden descendente.
    """
    if col_tipologia not in df.columns:
        return pd.DataFrame({col_tipologia: [], 'Frecuencia': []})

    df_valid = df.dropna(subset=[col_tipologia])
    
    if df_valid.empty:
        return pd.DataFrame({col_tipologia: [], 'Frecuencia': []})

    frecuencia = (
        df_valid[col_tipologia]
        .value_counts()
        .reset_index()
    )
    # value_counts() nombra las columnas como el nombre de la serie y 'count'. Estandarizamos.
    frecuencia.columns = [col_tipologia, 'Frecuencia']
    
    return frecuencia


def calcular_evolucion_tipologia_por_ano(df, col_fecha='Fecha Publicación', col_tipologia='Tipología'):
    """
    Calcula la frecuencia de cada tipología textual para cada año, extrayendo el año
    de una columna de fecha (que puede estar en formato ISO YYYY-MM-DD).

    Args:
        df (pd.DataFrame): El DataFrame de entrada.
        col_fecha (str): El nombre de la columna que contiene la fecha.
        col_tipologia (str): El nombre de la columna de la tipología.

    Returns:
        pd.DataFrame: Un DataFrame con las columnas ['Año', 'Tipología', 'Frecuencia'].
    """
    # Verificar que las columnas necesarias existan
    if col_fecha not in df.columns or col_tipologia not in df.columns:
        return pd.DataFrame({'Año': [], col_tipologia: [], 'Frecuencia': []})

    # Crear una copia para evitar modificar el DataFrame original (SettingWithCopyWarning)
    df_valid = df.copy()

    # 1. Convertir la columna de fecha a formato datetime de Pandas.
    #    'errors=coerce' convertirá cualquier fecha con formato incorrecto en NaT (Not a Time).
    df_valid[col_fecha] = pd.to_datetime(df_valid[col_fecha], errors='coerce')
    
    # 2. Eliminar filas donde la fecha no se pudo convertir (NaT) o la tipología es nula.
    df_valid.dropna(subset=[col_fecha, col_tipologia], inplace=True)

    if df_valid.empty:
        return pd.DataFrame({'Año': [], col_tipologia: [], 'Frecuencia': []})

    # 3. Extraer el año de la columna de fecha y crear una nueva columna 'Año'.
    df_valid['Año'] = df_valid[col_fecha].dt.year
    
    # 4. Agrupar por el nuevo 'Año' y por tipología, y contar las ocurrencias.
    evolucion = (
        df_valid.groupby(['Año', col_tipologia])
        .size()
        .reset_index(name="Frecuencia")
        .sort_values(by='Año') # Ordenar por año para el gráfico de líneas
    )
    
    return evolucion


def analizar_traducciones(df, col_traduccion='Traducción', col_traductor='Traductor', col_tipologia='Tipología', col_autor='Colaborador'):
    """
    Analiza datos para obtener frecuencia de traductores, tipologías traducidas y autores traducidos.

    Args:
        df (pd.DataFrame): El DataFrame de entrada.
        col_traduccion (str): Columna que indica si es traducción.
        col_traductor (str): Columna de traductores.
        col_tipologia (str): Columna de tipologías.
        col_autor (str): Columna de autores/colaboradores.

    Returns:
        tuple: (df_frec_traductores, df_frec_tipologias, df_frec_autores_traducidos)
    """
    # DataFrames vacíos para devolver en caso de que no se pueda procesar
    df_frec_traductores_vacio = pd.DataFrame({'Traductor': [], 'Frecuencia': []})
    df_frec_tipologias_vacio = pd.DataFrame({'Tipología': [], 'Frecuencia': []})
    df_frec_autores_vacio = pd.DataFrame({'Colaborador': [], 'Frecuencia': []})

    # Verificar que las columnas clave existan
    if col_traduccion not in df.columns:
        return df_frec_traductores_vacio, df_frec_tipologias_vacio, df_frec_autores_vacio

    # Identificar las traducciones de forma robusta
    mascara_traduccion = df[col_traduccion].astype(str).str.strip().str.lower() == 'sí'
    df_traducciones = df[mascara_traduccion]

    if df_traducciones.empty:
        return df_frec_traductores_vacio, df_frec_tipologias_vacio, df_frec_autores_vacio
    
    # --- 1. Frecuencia de Traductores ---
    if col_traductor in df_traducciones.columns:
        df_validos = df_traducciones.dropna(subset=[col_traductor])
        df_validos = df_validos[df_validos[col_traductor].astype(str).str.strip() != '']
        frec_traductores = df_validos[col_traductor].value_counts().reset_index()
        frec_traductores.columns = ['Traductor', 'Frecuencia']
    else:
        frec_traductores = df_frec_traductores_vacio

    # --- 2. Frecuencia de Tipologías Traducidas ---
    if col_tipologia in df_traducciones.columns:
        df_validos = df_traducciones.dropna(subset=[col_tipologia])
        frec_tipologias = df_validos[col_tipologia].value_counts().reset_index()
        frec_tipologias.columns = ['Tipología', 'Frecuencia']
    else:
        frec_tipologias = df_frec_tipologias_vacio
        
    # --- 3. Frecuencia de Autores más Traducidos (NUEVO) ---
    if col_autor in df_traducciones.columns:
        df_validos = df_traducciones.dropna(subset=[col_autor])
        df_validos = df_validos[df_validos[col_autor].astype(str).str.strip() != '']
        frec_autores_traducidos = df_validos[col_autor].value_counts().reset_index()
        frec_autores_traducidos.columns = ['Colaborador', 'Frecuencia']
    else:
        frec_autores_traducidos = df_frec_autores_vacio

    return frec_traductores, frec_tipologias, frec_autores_traducidos


def calcular_traducciones_por_revista(df, col_revista='Revista', col_traduccion='Traducción', col_tipologia='Tipología'):
    """
    Calcula el número de traducciones por revista, desglosado por tipología textual.
    """
    # Verificar que las columnas necesarias existan
    if not all(col in df.columns for col in [col_revista, col_traduccion, col_tipologia]):
        return pd.DataFrame()

    # Filtrar solo las traducciones
    mascara_traduccion = df[col_traduccion].astype(str).str.strip().str.lower() == 'sí'
    df_traducciones = df[mascara_traduccion]

    if df_traducciones.empty:
        return pd.DataFrame()

    # Contar traducciones agrupando por revista Y tipología
    traducciones_por_revista = df_traducciones.groupby([col_revista, col_tipologia]).size().reset_index(name='Total_Traducciones')
    
    # Calcular el total por revista para poder ordenar
    total_por_revista = traducciones_por_revista.groupby(col_revista)['Total_Traducciones'].sum().sort_values(ascending=False).index
    
    # Reordenar el DataFrame principal según el total de la revista
    traducciones_por_revista['Revista'] = pd.Categorical(traducciones_por_revista['Revista'], categories=total_por_revista, ordered=True)
    
    return traducciones_por_revista.sort_values('Revista')


def calcular_evolucion_traducciones_por_tipologia(df, col_fecha='Fecha Publicación', col_tipologia='Tipología', col_traduccion='Traducción'):
    """
    Calcula la frecuencia de cada tipología textual para cada año, pero solo para las publicaciones
    que están marcadas como traducción.
    """
    # Verificar que las columnas necesarias existan
    if not all(col in df.columns for col in [col_fecha, col_tipologia, col_traduccion]):
        return pd.DataFrame({'Año': [], 'Tipología': [], 'Frecuencia': []})

    # 1. Filtrar solo las traducciones de forma robusta
    mascara_traduccion = df[col_traduccion].astype(str).str.strip().str.lower() == 'sí'
    df_traducciones = df[mascara_traduccion].copy()

    # 2. Convertir la columna de fecha a datetime y eliminar filas con fechas inválidas
    df_traducciones[col_fecha] = pd.to_datetime(df_traducciones[col_fecha], errors='coerce')
    df_traducciones.dropna(subset=[col_fecha, col_tipologia], inplace=True)

    if df_traducciones.empty:
        return pd.DataFrame({'Año': [], 'Tipología': [], 'Frecuencia': []})

    # 3. Extraer el año y crear una nueva columna 'Año'
    df_traducciones['Año'] = df_traducciones[col_fecha].dt.year
    
    # 4. Agrupar por 'Año' y 'Tipología' y contar las ocurrencias
    evolucion = (
        df_traducciones.groupby(['Año', col_tipologia])
        .size()
        .reset_index(name="Frecuencia")
        .sort_values(by='Año')
    )
    
    return evolucion

def calcular_traducciones_idioma_por_tipologia(df, col_idioma='Idioma Original', col_tipologia='Tipología', col_traduccion='Traducción'):
    """
    Calcula la frecuencia de traducciones por idioma original, desglosado por tipología textual.
    """
    # Verificar que las columnas necesarias existan
    if not all(col in df.columns for col in [col_idioma, col_tipologia, col_traduccion]):
        return pd.DataFrame()

    # Filtrar solo las traducciones
    mascara_traduccion = df[col_traduccion].astype(str).str.strip().str.lower() == 'sí'
    df_traducciones = df[mascara_traduccion]

    if df_traducciones.empty:
        return pd.DataFrame()

    # Contar traducciones agrupando por idioma y tipología
    df_agrupado = df_traducciones.groupby([col_idioma, col_tipologia]).size().reset_index(name='Frecuencia')
    
    # Calcular el total por idioma para poder ordenar
    total_por_idioma = df_agrupado.groupby(col_idioma)['Frecuencia'].sum().sort_values(ascending=False).index
    
    # Reordenar el DataFrame principal según el total del idioma
    df_agrupado['Idioma Original'] = pd.Categorical(df_agrupado['Idioma Original'], categories=total_por_idioma, ordered=True)
    
    return df_agrupado.sort_values('Idioma Original')


def contar_registros_fecha_invalida(df, col_fecha='Fecha Publicación'):
    """
    Cuenta cuántos registros de `df` tienen una fecha no interpretable en
    `col_fecha` (NaN, vacía, o un valor que `pd.to_datetime` no puede
    parsear). Pensado para avisar al usuario cuántos registros quedarán
    excluidos de los cálculos de vigencia por fecha antes de calcularlos.

    Args:
        df (pd.DataFrame): DataFrame de entrada.
        col_fecha (str): Nombre de la columna de fecha de publicación.

    Returns:
        int: Cantidad de registros con fecha inválida (0 si la columna no existe).
    """
    if col_fecha not in df.columns:
        return 0
    return int(pd.to_datetime(df[col_fecha], errors='coerce').isna().sum())


def calcular_vigencia_revistas(df, col_revista='Revista', col_fecha='Fecha Publicación', col_fasciculo='Fascículo', ancho_min_dias=120, titulos_cortos=None):
    """
    Calcula, para cada revista, su vigencia en el corpus: la fecha de su
    primer y de su último número registrados, la cantidad de registros, y la
    cantidad de números distintos (fascículos distintos si `col_fasciculo`
    existe en los datos; si no, fechas distintas). Pensado para alimentar un
    diagrama de barras temporal tipo cronología.

    Incluye además una fecha de inicio/fin "visual" con un ancho mínimo de
    `ancho_min_dias` días, centrada en el rango real: sirve para que las
    revistas efímeras (un solo número, o un rango de días muy corto) sigan
    siendo visibles como una barra en el gráfico, sin alterar las fechas
    reales (que se conservan en 'Fecha Inicio'/'Fecha Fin' para el tooltip y
    para el cálculo de huecos).

    Args:
        df (pd.DataFrame): DataFrame de entrada (ya filtrado, si corresponde).
        col_revista (str): Nombre de la columna de la revista.
        col_fecha (str): Nombre de la columna de fecha de publicación.
        col_fasciculo (str): Nombre de la columna del fascículo/número.
        ancho_min_dias (int): Ancho mínimo, en días, de la barra visual.
        titulos_cortos (dict): Mapeo opcional {título completo: título corto}
                                aplicado antes de agrupar, para que las
                                revistas se muestren (y se agrupen) por su
                                nombre corto. El título completo se conserva
                                en la columna 'Revista (completo)'. Si varios
                                títulos completos distintos mapean al mismo
                                título corto, se agrupan como una sola fila
                                (se queda con el primer título completo que
                                aparezca) — decidir eso es responsabilidad de
                                quien define el diccionario, no de esta función.

    Returns:
        pd.DataFrame: Columnas [col_revista, 'Revista (completo)',
                      'Fecha Inicio', 'Fecha Fin', 'Fecha Inicio Visual',
                      'Fecha Fin Visual', 'Registros', 'Números'],
                      ordenado por 'Fecha Inicio' ascendente (la revista más
                      antigua primero).
    """
    columnas_vacias = {
        col_revista: [], 'Revista (completo)': [], 'Fecha Inicio': [], 'Fecha Fin': [],
        'Fecha Inicio Visual': [], 'Fecha Fin Visual': [], 'Registros': [], 'Números': [],
    }

    if col_revista not in df.columns or col_fecha not in df.columns:
        return pd.DataFrame(columnas_vacias)

    df_valido = df.copy()
    df_valido[col_fecha] = pd.to_datetime(df_valido[col_fecha], errors='coerce')
    df_valido.dropna(subset=[col_revista, col_fecha], inplace=True)

    if df_valido.empty:
        return pd.DataFrame(columnas_vacias)

    if titulos_cortos is None:
        titulos_cortos = {}

    df_valido['Revista (completo)'] = df_valido[col_revista]
    df_valido[col_revista] = df_valido[col_revista].map(lambda titulo: titulos_cortos.get(titulo, titulo))

    # Números distintos: por fascículo si la columna existe y tiene datos
    # utilizables; si no, se usa el conteo de fechas distintas (calculado
    # más abajo) como alternativa.
    if col_fasciculo in df_valido.columns:
        numeros_por_revista = (
            df_valido.dropna(subset=[col_fasciculo])
            .groupby(col_revista)[col_fasciculo]
            .nunique()
        )
    else:
        numeros_por_revista = pd.Series(dtype='int64')

    vigencia = (
        df_valido.groupby(col_revista)
        .agg(**{
            'Revista (completo)': ('Revista (completo)', 'first'),
            'Fecha Inicio': (col_fecha, 'min'),
            'Fecha Fin': (col_fecha, 'max'),
            'Registros': (col_fecha, 'size'),
            'Fechas Distintas': (col_fecha, 'nunique'),
        })
        .reset_index()
    )

    vigencia['Números'] = (
        vigencia[col_revista].map(numeros_por_revista)
        .fillna(vigencia['Fechas Distintas'])
        .astype(int)
    )
    vigencia = vigencia.drop(columns='Fechas Distintas')

    # Ancho visual mínimo: evita que las revistas efímeras (un solo número
    # registrado, o un rango de pocos días) se dibujen como una barra de
    # ancho prácticamente cero y desaparezcan del gráfico.
    duracion_dias = (vigencia['Fecha Fin'] - vigencia['Fecha Inicio']).dt.days.clip(lower=ancho_min_dias)
    centro = vigencia['Fecha Inicio'] + (vigencia['Fecha Fin'] - vigencia['Fecha Inicio']) / 2
    vigencia['Fecha Inicio Visual'] = centro - pd.to_timedelta(duracion_dias / 2, unit='D')
    vigencia['Fecha Fin Visual'] = centro + pd.to_timedelta(duracion_dias / 2, unit='D')

    vigencia = vigencia.sort_values('Fecha Inicio').reset_index(drop=True)

    return vigencia


def calcular_numeros_por_revista(df, col_revista='Revista', col_fecha='Fecha Publicación', titulos_cortos=None):
    """
    Devuelve una fila por cada combinación distinta (revista, fecha)
    registrada en el corpus — es decir, una fecha por cada número/edición
    con fecha propia — para marcar en el gráfico de vigencia los números
    efectivamente presentes y así revelar interrupciones e irregularidad de
    periodicidad. Aplica el mismo mapeo `titulos_cortos` que
    `calcular_vigencia_revistas`, para que ambas tablas comparen las mismas
    categorías de revista.

    Args:
        df (pd.DataFrame): DataFrame de entrada.
        col_revista (str): Nombre de la columna de la revista.
        col_fecha (str): Nombre de la columna de fecha de publicación.
        titulos_cortos (dict): Mapeo opcional {título completo: título corto},
                                idéntico al pasado a `calcular_vigencia_revistas`.

    Returns:
        pd.DataFrame: Columnas [col_revista, col_fecha], sin duplicados.
    """
    columnas_vacias = {col_revista: [], col_fecha: []}

    if col_revista not in df.columns or col_fecha not in df.columns:
        return pd.DataFrame(columnas_vacias)

    df_valido = df.copy()
    df_valido[col_fecha] = pd.to_datetime(df_valido[col_fecha], errors='coerce')
    df_valido.dropna(subset=[col_revista, col_fecha], inplace=True)

    if df_valido.empty:
        return pd.DataFrame(columnas_vacias)

    if titulos_cortos:
        df_valido[col_revista] = df_valido[col_revista].map(lambda titulo: titulos_cortos.get(titulo, titulo))

    return (
        df_valido[[col_revista, col_fecha]]
        .drop_duplicates()
        .reset_index(drop=True)
    )


def calcular_huecos_corpus(df_vigencia, min_anios=3, col_inicio='Fecha Inicio', col_fin='Fecha Fin'):
    """
    Detecta los periodos, dentro del rango cubierto por el corpus, en los que
    ninguna revista está activa: tramos entre el fin de la vigencia
    acumulada hasta el momento y el inicio de la siguiente revista (por
    orden de inicio), con una duración de al menos `min_anios` años.

    Args:
        df_vigencia (pd.DataFrame): Salida de `calcular_vigencia_revistas`
                                     (se reordena por `col_inicio` por si acaso).
        min_anios (float): Duración mínima, en años, para reportar un hueco.
        col_inicio (str): Nombre de la columna de fecha de inicio por revista.
        col_fin (str): Nombre de la columna de fecha de fin por revista.

    Returns:
        list[tuple[pd.Timestamp, pd.Timestamp]]: Pares (inicio, fin) de cada
        hueco detectado, en orden cronológico. Lista vacía si hay menos de
        dos revistas o no se detecta ningún hueco.
    """
    if df_vigencia.empty or len(df_vigencia) < 2:
        return []

    df_ordenado = df_vigencia.sort_values(col_inicio).reset_index(drop=True)

    huecos = []
    fin_acumulado = df_ordenado[col_fin].iloc[0]
    for _, fila in df_ordenado.iloc[1:].iterrows():
        duracion_anios = (fila[col_inicio] - fin_acumulado).days / 365.25
        if duracion_anios >= min_anios:
            huecos.append((fin_acumulado, fila[col_inicio]))
        fin_acumulado = max(fin_acumulado, fila[col_fin])

    return huecos


def preparar_csv_para_descarga(df):
    """
    Convierte un DataFrame a formato CSV (bytes) para ser usado con st.download_button.

    Args:
        df (pd.DataFrame): El DataFrame a convertir.

    Returns:
        bytes: Los datos del DataFrame como CSV en formato bytes, o None si el df está vacío o no es válido.
    """
    if isinstance(df, pd.DataFrame) and not df.empty:
        return df.to_csv(index=False).encode('utf-8')
    return None
