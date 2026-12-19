# -*- coding: utf-8 -*-
"""
Capa de selección, común a las figuras impresas y a la web.

Cada criterio recibe un `Contexto` (mapa guardado + corpus) y devuelve una
`Seleccion`: qué autores del mapa se encienden, con qué tamaño, forma y
etiqueta, más la pregunta-título y un pie de figura que explica el criterio.
Ningún criterio mueve posiciones: x/y salen siempre de mapa_coordenadas.csv
(los traductores que no son autores del mapa se colocan en el centro de
gravedad de las revistas donde traducen, calculado sobre esas mismas posiciones).

Funciones puras, sin `st.*`.
"""
from dataclasses import dataclass, field

import pandas as pd

from espacio_autores.mapa.construir import POSICION_TRADUCCION
from espacio_autores.seleccion.contexto import tipos_de_filtro
from espacio_autores.seleccion.mediadores import CRITERIOS_MEDIADORES, seleccionar_mediadores
from espacio_autores.seleccion.presencia import (
    FORMA_TRADUCTOR, forma_por_tipos, presencia_en_grupo, resumen_tipos_grupo,
)

CRITERIOS = ("revista", "decada", "pais", "ciudad", "comunidad", "autor", "traductor", "mediadores")

NOMBRE_TIPO = {"original": "originales", "traduccion": "traducciones", "reproduccion": "reproducciones", "desconocido": "sin clasificar"}
TEXTO_FILTRO = {"todos": "", "original": " (solo textos originales)", "traduccion": " (solo traducciones)"}
TEXTO_MODO = {
    "rca": "presencia significativa (la proporción de sus textos en el grupo es al menos su proporción en el corpus, RCA ≥ 1)",
    "simple": "al menos un texto en el grupo",
}


@dataclass
class Seleccion:
    criterio: str
    valor: object
    nodos: pd.DataFrame            # autor, x, y, comunidad, tamano, forma, rca, etiqueta, es_traductor
    pregunta: str
    pie: str
    etiqueta_tamano: str = "nº de textos"
    filtro_tipo: str = "todos"
    tabla: pd.DataFrame = None     # tabla asociada (mediadores, revistas del autor...)
    fuera_del_mapa: int = 0        # autores que cumplen el criterio pero no están en el mapa
    resumen_tipos: dict = field(default_factory=dict)


def _texto_tipos(resumen):
    total = sum(resumen.values())
    partes = [f"{v} {NOMBRE_TIPO[k]}" for k, v in resumen.items() if v or k in ("original", "traduccion", "desconocido")]
    return f"{total} textos ({', '.join(partes)})"


def _rango(anios):
    anios = pd.Series(anios).dropna()
    if anios.empty:
        return ""
    inicio, fin = int(anios.min()), int(anios.max())
    return f" ({inicio})" if inicio == fin else f" ({inicio}–{fin})"


def _marcar_etiquetas(nodos, n_etiquetas):
    nodos = nodos.sort_values(["tamano", "autor"], ascending=[False, True], kind="mergesort").reset_index(drop=True)
    nodos["etiqueta"] = nodos.index < n_etiquetas if n_etiquetas is not None else True
    return nodos


def _nodos_desde_tabla(contexto, tabla, n_etiquetas):
    """Cruza la tabla de presencia (encendidos) con las posiciones del mapa."""
    encendidos = tabla[tabla["encendido"].astype(bool)] if not tabla.empty else tabla
    en_mapa = encendidos[encendidos["autor"].isin(contexto.coordenadas.index)]
    coords = contexto.coordenadas.loc[en_mapa["autor"]]
    nodos = pd.DataFrame({
        "autor": en_mapa["autor"].values,
        "x": coords["x"].values, "y": coords["y"].values,
        "comunidad": coords["comunidad"].astype(int).values,
        "tamano": en_mapa["textos_grupo"].values,
        "forma": en_mapa["forma"].values,
        "rca": en_mapa["rca"].values,
        "es_traductor": False,
        "colocado_por_traduccion": (coords["posicion"] == POSICION_TRADUCCION).values,
    })
    return _marcar_etiquetas(nodos, n_etiquetas), int(len(encendidos) - len(en_mapa))


def _pie_comun(contexto, seleccion_texto, resumen, n_encendidos, fuera, filtro, extra=""):
    min_textos = contexto.config["mapa"]["min_textos"]
    pie = (f"{seleccion_texto}{TEXTO_FILTRO[filtro]}. {_texto_tipos(resumen)}. "
           f"Encendidos: {n_encendidos} autores del mapa")
    if fuera:
        pie += f"; otros {fuera} cumplen el criterio pero no están en el mapa (menos de {min_textos} textos)"
    pie += ". En gris, el resto del espacio de autores; las posiciones son las mismas en todas las vistas."
    return pie + (f" {extra}" if extra else "")


# --- Criterios ---

def por_grupo_de_textos(contexto, mascara, descripcion, pregunta, filtro="todos", modo="rca", n_etiquetas=15, criterio="grupo", valor=None):
    tipos = tipos_de_filtro(filtro)
    tabla = presencia_en_grupo(contexto.corpus, mascara, tipos, modo)
    nodos, fuera = _nodos_desde_tabla(contexto, tabla, n_etiquetas)
    resumen = resumen_tipos_grupo(contexto.corpus, mascara)
    pie = _pie_comun(contexto, f"{descripcion}: autores con {TEXTO_MODO[modo]}", resumen, len(nodos), fuera, filtro,
                     "Tamaño: nº de textos en el grupo.")
    return Seleccion(criterio, valor, nodos, pregunta, pie, "nº de textos en el grupo", filtro, tabla, fuera, resumen)


def por_revista(contexto, revista, filtro="todos", modo="rca", n_etiquetas=15):
    corpus = contexto.corpus
    mascara = corpus["revista"] == revista
    rango = _rango(corpus.loc[mascara, "anio"])
    if filtro == "traduccion":
        pregunta = f"¿Qué autores hace circular {revista}{rango} en traducción?"
    elif filtro == "original":
        pregunta = f"¿Qué autores publican originales en {revista}{rango}?"
    else:
        pregunta = f"¿Qué autores sostienen {revista}{rango}?"
    sel = por_grupo_de_textos(contexto, mascara, f"{revista}{rango}", pregunta, filtro, modo, n_etiquetas, "revista", revista)
    sel.etiqueta_tamano = "nº de textos en la revista"
    sel.pie = sel.pie.replace("Tamaño: nº de textos en el grupo.", "Tamaño: nº de textos en la revista.")
    return sel


def por_decada(contexto, decada, filtro="todos", n_etiquetas=15):
    corpus = contexto.corpus
    mascara = corpus["decada"] == int(decada)
    if filtro == "traduccion":
        pregunta = f"¿Qué autores circulan traducidos en la década de {decada}?"
    else:
        pregunta = f"¿Quiénes publican en la década de {decada}?"
    sel = por_grupo_de_textos(contexto, mascara, f"Década de {decada}", pregunta, filtro, "simple", n_etiquetas, "decada", int(decada))
    sel.etiqueta_tamano = "nº de textos en la década"
    sel.pie = sel.pie.replace("Tamaño: nº de textos en el grupo.", "Tamaño: nº de textos en la década.")
    return sel


def por_lugar(contexto, pais=None, ciudad=None, filtro="todos", modo="rca", n_etiquetas=15, nombre=None):
    corpus = contexto.corpus
    if ciudad is not None:
        mascara = corpus["ciudad_revista"] == ciudad
        lugar, criterio, valor = ciudad, "ciudad", ciudad
    else:
        mascara = corpus["pais_revista"] == pais
        lugar, criterio, valor = (nombre or contexto.nombres_pais.get(pais, pais)), "pais", pais
    revistas = corpus.loc[mascara, "revista"].nunique()
    pregunta = f"¿Qué autores sostienen las revistas de {lugar}?" if filtro != "traduccion" else f"¿Qué autores circulan traducidos en las revistas de {lugar}?"
    sel = por_grupo_de_textos(contexto, mascara, f"Revistas publicadas en {lugar} ({revistas})", pregunta, filtro, modo, n_etiquetas, criterio, valor)
    sel.etiqueta_tamano = "nº de textos en esas revistas"
    sel.pie = sel.pie.replace("Tamaño: nº de textos en el grupo.", "Tamaño: nº de textos en esas revistas.")
    return sel


def por_comunidad(contexto, comunidad, n_etiquetas=15):
    coords = contexto.coordenadas[contexto.coordenadas["comunidad"] == int(comunidad)]
    nombre = contexto.nombres_comunidad.get(int(comunidad), f"C{int(comunidad) + 1}")
    textos = contexto.corpus[contexto.corpus["autor"].isin(coords.index)]
    formas = textos.groupby("autor")["tipo_texto"].agg(forma_por_tipos)
    nodos = pd.DataFrame({
        "autor": coords.index, "x": coords["x"].values, "y": coords["y"].values,
        "comunidad": coords["comunidad"].astype(int).values, "tamano": coords["textos"].astype(int).values,
        "forma": formas.reindex(coords.index).values, "rca": float("nan"), "es_traductor": False,
        "colocado_por_traduccion": (coords["posicion"] == POSICION_TRADUCCION).values,
    })
    nodos = _marcar_etiquetas(nodos, n_etiquetas)
    resumen = resumen_tipos_grupo(contexto.corpus, contexto.corpus["autor"].isin(coords.index))
    pie = (f"Comunidad {nombre}: {len(nodos)} autores, detectados por modularidad (Leiden) sobre la red de proximidad. "
           f"{_texto_tipos(resumen)}. Tamaño: nº total de textos del autor. En gris, el resto del espacio de autores.")
    return Seleccion("comunidad", int(comunidad), nodos, f"¿Quiénes forman {nombre}?", pie, "nº total de textos", "todos", None, 0, resumen)


def por_autor(contexto, autor, n_etiquetas=15):
    if autor not in contexto.coordenadas.index:
        raise ValueError(f"{autor!r} no está en el mapa")
    aristas = contexto.aristas
    vecinos = set(aristas.loc[aristas["autor_i"] == autor, "autor_j"]) | set(aristas.loc[aristas["autor_j"] == autor, "autor_i"])
    autores = [autor] + sorted(vecinos)
    coords = contexto.coordenadas.loc[autores]
    textos = contexto.corpus[contexto.corpus["autor"].isin(autores)]
    formas = textos.groupby("autor")["tipo_texto"].agg(forma_por_tipos)
    nodos = pd.DataFrame({
        "autor": autores, "x": coords["x"].values, "y": coords["y"].values,
        "comunidad": coords["comunidad"].astype(int).values, "tamano": coords["textos"].astype(int).values,
        "forma": formas.reindex(autores).values, "rca": float("nan"), "es_traductor": False,
        "colocado_por_traduccion": (coords["posicion"] == POSICION_TRADUCCION).values,
    })
    nodos = _marcar_etiquetas(nodos, n_etiquetas)
    nodos.loc[nodos["autor"] == autor, "etiqueta"] = True
    propias = contexto.corpus[contexto.corpus["autor"] == autor]
    revistas = (propias.groupby("revista").agg(textos=("autor", "size"), desde=("anio", "min"), hasta=("anio", "max"))
                .sort_values(["textos"], ascending=False, kind="mergesort").reset_index())
    pie = (f"{autor} y sus {len(vecinos)} vecinos en el esqueleto del mapa (los autores con los que tiene mayor proximidad por "
           f"co-presencia en revistas). Publica {len(propias)} textos en {len(revistas)} revistas. Tamaño: nº total de textos.")
    return Seleccion("autor", autor, nodos, f"¿Con quiénes comparte espacio {autor}?", pie, "nº total de textos", "todos", revistas, 0,
                     resumen_tipos_grupo(contexto.corpus, contexto.corpus["autor"] == autor))


def por_traductor(contexto, traductor, n_etiquetas=15):
    corpus = contexto.corpus
    mascara = (corpus["traductor"] == traductor) & (corpus["tipo_texto"] == "traduccion")
    pregunta = f"¿A quiénes traduce {traductor}?"
    sel = por_grupo_de_textos(contexto, mascara, f"Autores traducidos por {traductor}", pregunta, "traduccion", "simple",
                              n_etiquetas, "traductor", traductor)
    sel.etiqueta_tamano = "nº de textos que traduce"
    sel.pie = sel.pie.replace("Tamaño: nº de textos en el grupo.", "Tamaño: nº de textos de ese autor que traduce.")
    return sel


def mediadores(contexto, criterios=CRITERIOS_MEDIADORES, min_textos=5, n=50, incluir_traductores=True):
    tabla = seleccionar_mediadores(contexto, criterios, min_textos, n, incluir_traductores)
    coords = contexto.coordenadas
    centros = contexto.centros_revistas
    filas = []
    for _, fila in tabla.iterrows():
        autor = fila["autor"]
        if autor in coords.index:
            x, y, forma = coords.at[autor, "x"], coords.at[autor, "y"], None
        else:
            # Traductor que no es autor del mapa: centro de gravedad de las revistas donde traduce.
            revistas = contexto.corpus.loc[(contexto.corpus["traductor"] == autor) & (contexto.corpus["tipo_texto"] == "traduccion"), "revista"]
            pesos = revistas.value_counts()
            pesos = pesos[pesos.index.isin(centros.index)]
            if pesos.empty:
                continue
            x = float((centros.loc[pesos.index, "x"] * pesos).sum() / pesos.sum())
            y = float((centros.loc[pesos.index, "y"] * pesos).sum() / pesos.sum())
            forma = FORMA_TRADUCTOR
        filas.append({"autor": autor, "x": x, "y": y, "comunidad": int(fila["comunidad"]), "tamano": int(fila["textos"]),
                      "forma": forma, "rca": float("nan"), "es_traductor": bool(fila["es_traductor"]),
                      "colocado_por_traduccion": bool(autor in coords.index and coords.at[autor, "posicion"] == POSICION_TRADUCCION)})
    columnas = ["autor", "x", "y", "comunidad", "tamano", "forma", "rca", "es_traductor", "colocado_por_traduccion"]
    nodos = pd.DataFrame(filas, columns=columnas)
    textos = contexto.corpus[contexto.corpus["autor"].isin(nodos["autor"])]
    formas = textos.groupby("autor")["tipo_texto"].agg(forma_por_tipos)
    nodos["forma"] = [f if f else formas.get(a, "desconocido") for a, f in zip(nodos["autor"], nodos["forma"])]
    nodos = _marcar_etiquetas(nodos, None)  # en la figura de mediadores, todos con nombre
    n_trad = int(nodos["es_traductor"].sum())
    nombres = {"participacion": "coeficiente de participación (Guimerà–Amaral)", "paises": "nº de países de sus revistas",
               "decadas": "nº de décadas con textos", "intermediacion": "intermediación en el esqueleto"}
    pie = (f"Mediadores: los {len(nodos)} autores con mayor puntuación combinada (media de percentiles) en "
           f"{', '.join(nombres[c] for c in criterios)}, entre los que tienen al menos {min_textos} textos"
           + (f"; {n_trad} son traductores (cuadrado si no son autores del mapa: se colocan en el centro de las revistas donde traducen)" if n_trad else "")
           + ". Tamaño: nº de textos. En gris, el resto del espacio de autores.")
    return Seleccion("mediadores", tuple(criterios), nodos, "¿Quiénes conectan regiones distintas del espacio?", pie,
                     "nº de textos", "todos", tabla, 0, {})


def seleccionar(contexto, criterio, valor=None, **opciones):
    """Punto de entrada único (lo usan el CLI y la web)."""
    if criterio == "revista":
        return por_revista(contexto, valor, **opciones)
    if criterio == "decada":
        return por_decada(contexto, valor, **opciones)
    if criterio == "pais":
        return por_lugar(contexto, pais=valor, **opciones)
    if criterio == "ciudad":
        return por_lugar(contexto, ciudad=valor, **opciones)
    if criterio == "comunidad":
        return por_comunidad(contexto, valor, **opciones)
    if criterio == "autor":
        return por_autor(contexto, valor, **opciones)
    if criterio == "traductor":
        return por_traductor(contexto, valor, **opciones)
    if criterio == "mediadores":
        return mediadores(contexto, **opciones)
    raise ValueError(f"Criterio desconocido: {criterio!r}. Opciones: {CRITERIOS}")
