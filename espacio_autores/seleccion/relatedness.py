# -*- coding: utf-8 -*-
"""
Relatedness (cercanía) de cada autor a un conjunto de autores encendidos:
la media de sus proximidades a ellos, con la misma medida que el mapa.

Para una revista, se calcula para los autores que NUNCA publican en ella:
los más cercanos a quienes sí publican son "ausencias" a explicar.

Funciones puras, sin `st.*`.
"""
import numpy as np
import pandas as pd


def relatedness_con(contexto, autores_encendidos, excluir=()):
    """
    Media de proximidades de cada autor del layout a `autores_encendidos`.

    Returns:
        pd.Series: autor -> relatedness (solo autores del layout que no
                   están encendidos ni en `excluir`), ordenada de mayor a menor.
    """
    proximidad, destino = contexto.proximidad_a_conjunto(sorted(set(autores_encendidos)))
    if not destino:
        return pd.Series(dtype=float)
    valores = pd.Series(proximidad.mean(axis=1), index=contexto.autores_layout)
    fuera = set(destino) | set(excluir)
    valores = valores[~valores.index.isin(fuera)].round(6)
    return valores.sort_index().sort_values(ascending=False, kind="mergesort")


def tabla_relatedness_revista(contexto, revista, encendidos, n=None):
    """
    Tabla de autores que nunca publican en `revista`, por cercanía a sus
    autores encendidos: autor, relatedness, comunidad, textos, n_revistas,
    revistas principales del autor.
    """
    publicados = set(contexto.corpus.loc[contexto.corpus["revista"] == revista, "autor"])
    valores = relatedness_con(contexto, encendidos, excluir=publicados)
    if n is not None:
        valores = valores.head(n)
    coords = contexto.coordenadas
    textos = contexto.corpus[contexto.corpus["autor"].isin(valores.index)]
    principales = (
        textos.groupby(["autor", "revista"]).size().rename("n").reset_index()
        .sort_values(["autor", "n", "revista"], ascending=[True, False, True], kind="mergesort")
        .groupby("autor").head(3)
        .groupby("autor").apply(lambda g: "; ".join(f"{r} ({k})" for r, k in zip(g["revista"], g["n"])), include_groups=False)
    )
    return pd.DataFrame({
        "autor": valores.index,
        "relatedness": valores.values,
        "comunidad": [contexto.nombres_comunidad.get(int(coords.at[a, "comunidad"])) for a in valores.index],
        "textos": [int(coords.at[a, "textos"]) for a in valores.index],
        "n_revistas": [int(coords.at[a, "n_revistas"]) for a in valores.index],
        "revistas_principales": [principales.get(a, "") for a in valores.index],
    })
