# -*- coding: utf-8 -*-
"""
Esqueleto del mapa: árbol (bosque) de expansión máxima sobre la proximidad,
más las aristas con proximidad >= umbral, con un tope de aristas extra por
nodo. Es la única red que se dibuja y sobre la que se calcula el layout.

Funciones puras (numpy/scipy), sin `st.*`.
"""
import numpy as np
import pandas as pd
from scipy import sparse
from scipy.sparse.csgraph import minimum_spanning_tree


def arbol_expansion_maxima(proximidad, n_nodos):
    """
    Aristas (i, j) del bosque de expansión máxima. Se calcula como árbol de
    expansión mínima sobre la distancia 2 - proximidad (siempre > 0, para que
    scipy no confunda una proximidad de 1 con "sin arista").

    Returns:
        set[tuple[int, int]]: pares con i < j.
    """
    if proximidad.empty:
        return set()
    distancia = sparse.csr_matrix(
        (2.0 - proximidad["proximidad"].values, (proximidad["i"].values, proximidad["j"].values)),
        shape=(n_nodos, n_nodos),
    )
    arbol = minimum_spanning_tree(distancia).tocoo()
    return {(min(a, b), max(a, b)) for a, b in zip(arbol.row.tolist(), arbol.col.tolist())}


def construir_esqueleto(proximidad, n_nodos, umbral=0.5, max_vecinos=4):
    """
    Esqueleto = árbol de expansión máxima + aristas con proximidad >= `umbral`.

    De las aristas sobre el umbral, cada nodo propone sus `max_vecinos` más
    fuertes (empates: por índice del vecino, para que sea determinista) y se
    conserva una arista si al menos uno de sus extremos la propone. Con
    `max_vecinos=None` se conservan todas.

    Returns:
        pd.DataFrame: columnas i, j, proximidad, comunes, en_arbol; ordenado por (i, j).
    """
    columnas = ["i", "j", "proximidad", "comunes", "en_arbol"]
    if proximidad.empty:
        return pd.DataFrame(columns=columnas)

    arbol = arbol_expansion_maxima(proximidad, n_nodos)
    clave = list(zip(proximidad["i"].tolist(), proximidad["j"].tolist()))
    en_arbol = np.array([par in arbol for par in clave])

    sobre_umbral = proximidad[(proximidad["proximidad"] >= umbral) & ~en_arbol]
    if max_vecinos is not None and not sobre_umbral.empty:
        # Cada arista aparece dos veces (una por extremo) y cada extremo se queda con sus k mejores.
        dobles = pd.concat([
            pd.DataFrame({"nodo": sobre_umbral["i"], "vecino": sobre_umbral["j"], "p": sobre_umbral["proximidad"], "fila": sobre_umbral.index}),
            pd.DataFrame({"nodo": sobre_umbral["j"], "vecino": sobre_umbral["i"], "p": sobre_umbral["proximidad"], "fila": sobre_umbral.index}),
        ])
        dobles = dobles.sort_values(["nodo", "p", "vecino"], ascending=[True, False, True], kind="mergesort")
        elegidas = dobles.groupby("nodo", sort=False).head(max_vecinos)["fila"].unique()
        sobre_umbral = sobre_umbral.loc[np.sort(elegidas)]

    esqueleto = pd.concat([proximidad[en_arbol].assign(en_arbol=True), sobre_umbral.assign(en_arbol=False)])
    return esqueleto[columnas].sort_values(["i", "j"], kind="mergesort").reset_index(drop=True)
