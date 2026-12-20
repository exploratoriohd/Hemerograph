# -*- coding: utf-8 -*-
"""
Configuración del espacio de autores: valores por defecto y lectura de TOML.

El archivo TOML solo necesita las claves que cambian; el resto se toma de
`CONFIG_POR_DEFECTO` (fusión recursiva por secciones).
"""
import copy
import tomllib

CONFIG_POR_DEFECTO = {
    "datos": {
        # CSV ya normalizado (el que descarga la página Inicio).
        "corpus": "",
        "catalogo_revistas": "data/catalogo_revistas.csv",
        "world": "data/world.csv",
        "alias_paises": "data/alias_paises.csv",
        # Traductores institucionales (revistas, redacciones): no son candidatos a mediador.
        "mediacion_traductores": "data/mediacion_traductores.csv",
        "salida": "salida_espacio",
    },
    "columnas": {
        "autor": "Colaborador",
        "revista": "Revista",
        "fecha": "Fecha Publicación",
        "traduccion": "Traducción",
        # Si existe, tiene prioridad sobre `traduccion` (valores:
        # original, traduccion, reproduccion, desconocido).
        "tipo_texto": "tipo_texto",
        "traductor": "Traductor",
        "lengua_original": "Idioma Original",
        # Se usa la primera columna no vacía de la lista, fila a fila.
        "pais_autor": ["PaisOrigen", "Country", "Origen"],
        "fasciculo": "Fascículo",
    },
    "filtros": {
        # Firmas que no son personas. Para ampliar la lista, revisar `tabla_firmas_no_personales.csv`.
        "anonimos": ["Anónimo", "Anonymous", "Anonym", "n.I.", "Redacción", "Anónimos", "Contributor name unreadable",
                     "Editorial department"],
        # Firmas que son solo iniciales ("J.", "Ch.", "V. E."): juntarían en un nodo a personas
        # distintas de revistas distintas y crearían puentes falsos (y falsos mediadores).
        "excluir_iniciales": True,
    },
    "mapa": {
        # Textos que cuentan para la proximidad. "no_traducciones" = original +
        # desconocido (+ reproduccion); "originales" = solo original;
        # "todos" = también traducciones.
        "textos_proximidad": "no_traducciones",
        # Unidad de co-presencia: "revista", "revista_anio" o "fasciculo".
        "unidad": "revista",
        # Peso de las aristas: "newman" (proyección ponderada: cada revista con
        # n autores aporta 1/(n-1) a cada par que comparte). Las medidas del
        # Product Space ("min_condicional", "jaccard", "coseno") quedan para
        # comparar con mapas anteriores.
        "medida": "newman",
        "min_textos": 2,
        # Autores con todos sus textos de proximidad en una sola revista: fuera
        # del layout; se representan a través de su revista.
        "excluir_exclusivos": True,
        # Esqueleto: "sdsm" (modelo estocástico de secuencia de grados, Neal),
        # "disparidad" (Serrano et al.) o "umbral" (regla anterior: árbol +
        # proximidad >= umbral con tope de vecinos; solo para comparar).
        "esqueleto": "sdsm",
        "alfa": 0.05,
        # Corrección por comparaciones múltiples de SDSM (sobre los pares con
        # co-presencia): "ninguna" (por defecto), "fdr" (Benjamini–Hochberg) o "holm".
        # El esqueleto solo sirve para dibujar; comunidades y métricas usan la
        # proyección ponderada completa.
        "correccion": "ninguna",
        "umbral": 0.5,
        "max_vecinos": 4,
        "layout": "fruchterman_reingold",  # o "forceatlas2"
        "iteraciones": 3000,
        "semilla": 42,
        "comunidades": "leiden",  # o "louvain"
        # Red sobre la que se buscan comunidades: "proximidad" (todos los pares
        # con co-presencia) o "esqueleto". Con datos sintéticos de estructura
        # conocida, la red completa recupera mejor los grupos reales; el
        # esqueleto, muy disperso, los fragmenta en decenas de comunidades.
        "red_comunidades": "proximidad",
        "resolucion": 0.75,
        # Por debajo de este nº de autores en el mapa del periodo, el modo
        # "periodo" no se calcula (la web lo desactiva; el CLI da error).
        "min_autores_periodo": 150,
    },
    # Criterio de presencia en la selección por revista, país o ciudad.
    "presencia": {
        # "minimo" (al menos `min_textos` textos en el grupo), "caracteristico"
        # (además, al menos `proporcion` de sus textos en el grupo) o "simple"
        # (al menos un texto). En "minimo" y "simple" los característicos se
        # distinguen igualmente con el color pleno.
        "modo": "minimo",
        "min_textos": 2,
        # Con un rango de años, N se cuenta dentro del rango y la proporción P
        # siempre sobre todos los textos del autor en el corpus.
        "proporcion": 1 / 3,
    },
    # Vista única y small multiples por rango (CLI `vista`; la web usa los mismos valores por defecto).
    "vista": {
        "criterio": "revista",
        "valor": "",
        "filtro": "todos",
        "rango": [],                # [1906, 1915]; vacío = sin filtro de años
        "rangos": [],               # [[1906, 1915], [1916, 1925]] -> small multiples
        "modo_rango": "global",     # "global" (mismo mapa) o "periodo" (mapa recalculado con el rango)
        "n_etiquetas": 15,          # impresión (10–20)
        "n_etiquetas_web": 10,
        "revistas_cercanas": 5,     # revistas con nombre junto a la seleccionada
        "mostrar_exclusivos": False,
        "titulo": False,
        "color_por": "comunidad",
    },
    "validacion": {
        "alfas": [0.01, 0.05, 0.1],         # niveles de significación del esqueleto que se comparan
        "correcciones": ["fdr", "holm", "ninguna"],   # correcciones de SDSM que se comparan (con el alfa del mapa)
        "comparar_disparidad": True,        # añade el esqueleto por filtro de disparidad (alfa del mapa)
        "resoluciones": [0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0],
        "semillas_estabilidad": 20,       # semillas de Leiden por resolución para medir la estabilidad
        "comparar_todos_los_textos": True,
        "max_paises": 7,
    },
    "figura": {
        "ancho_mm": 180,
        "fuente": "DejaVu Sans",
        "tamano_letra": 7,
        "formatos": ["png", "svg", "pdf"],
        "dpi": 600,                 # PNG (web y CLI); SVG y PDF son vectoriales
    },
}


def _fusionar(base, cambios):
    resultado = copy.deepcopy(base)
    for clave, valor in cambios.items():
        if isinstance(valor, dict) and isinstance(resultado.get(clave), dict):
            resultado[clave] = _fusionar(resultado[clave], valor)
        else:
            resultado[clave] = valor
    return resultado


def cargar_config(ruta=None, cambios=None):
    """Lee el TOML de `ruta` (opcional) y lo fusiona sobre los valores por defecto."""
    config = copy.deepcopy(CONFIG_POR_DEFECTO)
    if ruta:
        with open(ruta, "rb") as archivo:
            config = _fusionar(config, tomllib.load(archivo))
    if cambios:
        config = _fusionar(config, cambios)
    return config
