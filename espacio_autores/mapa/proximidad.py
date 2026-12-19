# -*- coding: utf-8 -*-
"""
Proximidad entre autores por co-presencia, al estilo del Product Space.

Si n_A es el nº de unidades (revistas, por defecto) en las que aparece A y
C_AB el nº de unidades que comparten A y B:

- min_condicional: min(P(B|A), P(A|B)) = C_AB / max(n_A, n_B). Es la medida
  de Hidalgo et al. (2007): un autor omnipresente tiene P(A|B) alta con todos,
  pero P(B|A) baja, así que el mínimo no lo conecta con todo.
- jaccard: C_AB / (n_A + n_B - C_AB).
- coseno: C_AB / sqrt(n_A * n_B).

Funciones puras (numpy/scipy), sin `st.*`.
"""
import numpy as np
import pandas as pd
from scipy import sparse

MEDIDAS = ("min_condicional", "jaccard", "coseno")


def clave_unidad(corpus, unidad="revista"):
    """Serie con la unidad de co-presencia de cada texto."""
    if unidad == "revista":
        return corpus["revista"].astype(str)
    if unidad == "revista_anio":
        return corpus["revista"].astype(str) + "|" + corpus["anio"].astype("string").fillna("s.f.")
    if unidad == "fasciculo":
        return (corpus["revista"].astype(str) + "|" + corpus["anio"].astype("string").fillna("s.f.")
                + "|" + corpus["fasciculo"].astype("string").fillna("s.n."))
    raise ValueError(f"Unidad de co-presencia desconocida: {unidad!r}")


def matriz_presencia(corpus, autores, unidad="revista"):
    """
    Matriz binaria dispersa autores × unidades (1 = el autor tiene al menos un
    texto en la unidad). Solo incluye los `autores` dados, en ese orden.

    Returns:
        tuple: (matriz CSR float64 de forma (len(autores), n_unidades), lista de unidades)
    """
    indice_autor = {a: i for i, a in enumerate(autores)}
    sub = corpus[corpus["autor"].isin(indice_autor)]
    claves = clave_unidad(sub, unidad)
    unidades = sorted(claves.unique())
    indice_unidad = {u: j for j, u in enumerate(unidades)}
    pares = pd.DataFrame({"i": sub["autor"].map(indice_autor).values, "j": claves.map(indice_unidad).values}).drop_duplicates()
    matriz = sparse.csr_matrix(
        (np.ones(len(pares)), (pares["i"].values, pares["j"].values)),
        shape=(len(autores), len(unidades)),
    )
    return matriz, unidades


def calcular_proximidad(presencia, medida="min_condicional"):
    """
    Proximidad entre todos los pares de autores con al menos una unidad en común.

    Args:
        presencia (sparse matrix): Salida de `matriz_presencia`.
        medida (str): Una de `MEDIDAS`.

    Returns:
        pd.DataFrame: columnas i, j (i < j), comunes, proximidad; ordenado por (i, j).
    """
    if medida not in MEDIDAS:
        raise ValueError(f"Medida desconocida: {medida!r}. Opciones: {MEDIDAS}")
    presencia = sparse.csr_matrix(presencia, dtype=np.float64)
    n_unidades = np.asarray(presencia.sum(axis=1)).ravel()
    coocurrencia = sparse.triu(presencia @ presencia.T, k=1).tocoo()
    i, j, comunes = coocurrencia.row, coocurrencia.col, coocurrencia.data
    n_i, n_j = n_unidades[i], n_unidades[j]

    if medida == "min_condicional":
        valores = comunes / np.maximum(n_i, n_j)
    elif medida == "jaccard":
        valores = comunes / (n_i + n_j - comunes)
    else:
        valores = comunes / np.sqrt(n_i * n_j)

    tabla = pd.DataFrame({"i": i.astype(np.int64), "j": j.astype(np.int64), "comunes": comunes.astype(np.int64), "proximidad": valores})
    return tabla.sort_values(["i", "j"], kind="mergesort").reset_index(drop=True)
