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
        "anonimos": ["Anónimo", "Anonymous", "Anonym", "n.I.", "Redacción", "Anónimos", "Contributor name unreadable"],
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
        # "min_condicional" (Product Space), "jaccard" o "coseno".
        "medida": "min_condicional",
        "min_textos": 2,
        "umbral": 0.5,
        # Tope de aristas extra (además del árbol) por nodo, para que los
        # empates de proximidad (p. ej. grupos de autores de una sola revista,
        # todos a proximidad 1) no generen cliques enormes.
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
        "resolucion": 1.0,
    },
    "validacion": {
        "umbrales": [0.3, 0.5, 0.7],
        "resoluciones": [1.0, 1.5],
        "comparar_todos_los_textos": True,
        "max_paises": 7,
    },
    "figura": {
        "ancho_mm": 180,
        "fuente": "DejaVu Sans",
        "tamano_letra": 7,
        "formatos": ["png", "svg", "pdf"],
        "dpi": 300,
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
