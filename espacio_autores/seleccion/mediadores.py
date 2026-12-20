# -*- coding: utf-8 -*-
"""
Mediadores: autores (y, si hay datos, traductores) que conectan partes
distintas del espacio.

Criterios combinables (cada uno se convierte en percentil entre los
candidatos y la puntuación es la media de los percentiles elegidos):
    participacion   coeficiente de participación de Guimerà–Amaral respecto a las comunidades
    paises          nº de países distintos de las revistas en que publica
    decadas         nº de décadas distintas con textos
    intermediacion  betweenness en la proyección ponderada completa

La tabla incluye además el grado dentro de la comunidad (z) y el rol de
Guimerà–Amaral (R1–R7), calculados al construir el mapa.

Los traductores se evalúan con las revistas y décadas de sus traducciones;
la participación y la intermediación solo existen si además son autores del
mapa. Un criterio que no se puede calcular para un candidato cuenta como
percentil neutro (0,5): ignorarlo favorecería a quien se evalúa con menos
criterios.

Funciones puras, sin `st.*`.
"""
import numpy as np
import pandas as pd

from espacio_autores.mapa.comunidades import ROLES_GA
from espacio_autores.mapa.construir import POSICION_LAYOUT

CRITERIOS_MEDIADORES = ("participacion", "paises", "decadas", "intermediacion")


def _texto_rol(rol):
    """'R3' -> 'R3 · conector no central' (roles de Guimerà–Amaral)."""
    return f"{rol} · {ROLES_GA[rol]}" if rol in ROLES_GA else ""


def _instituciones(contexto):
    tabla = contexto.mediacion_traductores
    if tabla is None or tabla.empty or "traductor" not in tabla.columns:
        return set()
    if "tipo_mediacion" in tabla.columns:
        tabla = tabla[tabla["tipo_mediacion"].astype(str).str.casefold().str.contains("revista|redacci", regex=True)]
    return set(tabla["traductor"].astype(str).str.strip())


def tabla_candidatos(contexto, min_textos=5, incluir_traductores=True):
    """Métricas de mediación para autores del layout con >= `min_textos` textos y, opcionalmente, traductores."""
    corpus = contexto.corpus
    coords = contexto.coordenadas[contexto.coordenadas["posicion"] == POSICION_LAYOUT]
    candidatos = coords[coords["textos"] >= min_textos]
    textos = corpus[corpus["autor"].isin(candidatos.index)]
    agrupado = textos.groupby("autor")
    tabla = pd.DataFrame({
        "autor": candidatos.index,
        "es_traductor": False,
        "en_mapa": True,
        "textos": candidatos["textos"].astype(int).values,
        "participacion": candidatos["participacion"].values,
        "z_comunidad": candidatos["z_comunidad"].values if "z_comunidad" in candidatos.columns else np.nan,
        "rol": candidatos["rol"].map(_texto_rol).values if "rol" in candidatos.columns else "",
        "intermediacion": candidatos["intermediacion"].values,
        "paises": agrupado["pais_revista"].nunique().reindex(candidatos.index).fillna(0).astype(int).values,
        "decadas": agrupado["decada"].nunique().reindex(candidatos.index).fillna(0).astype(int).values,
        "revistas": agrupado["revista"].nunique().reindex(candidatos.index).fillna(0).astype(int).values,
        "comunidad": candidatos["comunidad"].astype(int).values,
    })

    if incluir_traductores and corpus["traductor"].notna().any():
        traducciones = corpus[(corpus["tipo_texto"] == "traduccion") & corpus["traductor"].notna()].copy()
        traducciones["traductor"] = traducciones["traductor"].astype(str).str.strip()
        excluir = _instituciones(contexto) | set(contexto.revistas["revista"])
        traducciones = traducciones[~traducciones["traductor"].isin(excluir) & (traducciones["traductor"] != "")]
        por_traductor = traducciones.groupby("traductor")
        traductores = pd.DataFrame({
            "autor": por_traductor.size().index,
            "es_traductor": True,
            "textos": por_traductor.size().values.astype(int),
            "paises": por_traductor["pais_revista"].nunique().values.astype(int),
            "decadas": por_traductor["decada"].nunique().values.astype(int),
            "revistas": por_traductor["revista"].nunique().values.astype(int),
        })
        traductores = traductores[traductores["textos"] >= min_textos]
        # Un traductor que también es autor del mapa: se fusiona en su fila.
        ya = traductores["autor"].isin(tabla["autor"])
        tabla.loc[tabla["autor"].isin(traductores.loc[ya, "autor"]), "es_traductor"] = True
        nuevos = traductores[~ya].copy()
        if not nuevos.empty:
            en_coords = nuevos["autor"].isin(contexto.coordenadas.index)
            nuevos["en_mapa"] = en_coords.values
            nuevos["participacion"] = np.nan
            nuevos["z_comunidad"] = np.nan
            nuevos["rol"] = ""
            nuevos["intermediacion"] = np.nan
            nuevos["comunidad"] = [int(contexto.coordenadas.at[a, "comunidad"]) if a in contexto.coordenadas.index else -1 for a in nuevos["autor"]]
            tabla = pd.concat([tabla, nuevos[tabla.columns]], ignore_index=True)
    return tabla.sort_values("autor", kind="mergesort").reset_index(drop=True)


def puntuar_mediadores(tabla, criterios=CRITERIOS_MEDIADORES):
    """Añade un percentil por criterio (0–1, empates promediados; 0,5 si falta el dato) y la puntuación media."""
    desconocidos = set(criterios) - set(CRITERIOS_MEDIADORES)
    if desconocidos:
        raise ValueError(f"Criterios desconocidos: {sorted(desconocidos)}")
    tabla = tabla.copy()
    columnas = []
    for criterio in criterios:
        columna = f"pct_{criterio}"
        tabla[columna] = tabla[criterio].rank(pct=True, method="average").fillna(0.5)
        columnas.append(columna)
    tabla["puntuacion"] = tabla[columnas].mean(axis=1).round(6)
    return tabla


def seleccionar_mediadores(contexto, criterios=CRITERIOS_MEDIADORES, min_textos=5, n=50, incluir_traductores=True):
    """
    Los `n` candidatos con mayor puntuación (empates: más textos, luego nombre).

    Returns:
        pd.DataFrame: tabla de mediadores para el apéndice, ordenada por puntuación.
    """
    tabla = puntuar_mediadores(tabla_candidatos(contexto, min_textos, incluir_traductores), criterios)
    tabla = tabla.sort_values(["puntuacion", "textos", "autor"], ascending=[False, False, True], kind="mergesort")
    return tabla.head(n).reset_index(drop=True)
