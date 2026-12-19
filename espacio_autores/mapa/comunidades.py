# -*- coding: utf-8 -*-
"""
Comunidades y métricas de nodo sobre el mapa.

Las comunidades de la página Redes (`components/data_processing_networks.py`)
se calculan sobre la red bipartita revista–colaborador (Leiden) o sobre su
proyección de colaboradores sin pesos, y solo sobre el subconjunto filtrado.
No son la red de proximidad de este mapa, así que aquí se calculan de nuevo:
Leiden (o Louvain) con semilla fija sobre el esqueleto ponderado por
proximidad, o sobre la red de proximidad completa (`red_comunidades`).

Funciones puras, sin `st.*`.
"""
import random

import igraph as ig
import numpy as np
import pandas as pd


def grafo_ponderado(n_nodos, aristas):
    grafo = ig.Graph(n=n_nodos, edges=list(zip(aristas["i"].tolist(), aristas["j"].tolist())), directed=False)
    grafo.es["weight"] = aristas["proximidad"].astype(float).tolist()
    return grafo


def detectar_comunidades(n_nodos, aristas, algoritmo="leiden", semilla=42, resolucion=1.0):
    """
    Comunidades por modularidad con semilla fija.

    Las etiquetas se renumeran por tamaño (0 = la más grande; empates por el
    menor índice de nodo), para que sean estables entre ejecuciones.

    Returns:
        tuple: (np.ndarray de etiquetas, modularidad Q ponderada)
    """
    grafo = grafo_ponderado(n_nodos, aristas)
    if algoritmo == "leiden":
        import leidenalg as la
        particion = la.find_partition(
            grafo, la.RBConfigurationVertexPartition, weights="weight",
            resolution_parameter=resolucion, seed=semilla, n_iterations=-1,
        )
        membresia = np.array(particion.membership)
    elif algoritmo == "louvain":
        random.seed(semilla)
        membresia = np.array(grafo.community_multilevel(weights="weight", resolution=resolucion).membership)
    else:
        raise ValueError(f"Algoritmo de comunidades desconocido: {algoritmo!r}")

    membresia = renumerar_por_tamano(membresia)
    modularidad = grafo.modularity(membresia.tolist(), weights="weight") if grafo.ecount() else 0.0
    return membresia, float(modularidad)


def renumerar_por_tamano(membresia):
    membresia = np.asarray(membresia)
    etiquetas, conteos = np.unique(membresia, return_counts=True)
    primer_nodo = np.array([np.flatnonzero(membresia == e)[0] for e in etiquetas])
    orden = sorted(range(len(etiquetas)), key=lambda k: (-conteos[k], primer_nodo[k]))
    nueva = {etiquetas[k]: posicion for posicion, k in enumerate(orden)}
    return np.array([nueva[e] for e in membresia])


def coeficiente_participacion(n_nodos, aristas, membresia):
    """
    Coeficiente de participación de Guimerà–Amaral (con pesos):
    P_i = 1 - sum_s (k_is / k_i)^2, donde k_is es la fuerza de i hacia la
    comunidad s. 0 = todas sus conexiones dentro de una comunidad; cerca de 1 =
    repartidas entre muchas. Nodos sin aristas: 0.
    """
    membresia = np.asarray(membresia)
    n_comunidades = int(membresia.max()) + 1 if len(membresia) else 0
    fuerza = np.zeros((n_nodos, n_comunidades))
    i, j, w = aristas["i"].to_numpy(), aristas["j"].to_numpy(), aristas["proximidad"].to_numpy(dtype=float)
    np.add.at(fuerza, (i, membresia[j]), w)
    np.add.at(fuerza, (j, membresia[i]), w)
    total = fuerza.sum(axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        participacion = 1.0 - np.sum((fuerza / total[:, None]) ** 2, axis=1)
    return np.where(total > 0, participacion, 0.0)


def metricas_nodos(n_nodos, esqueleto, membresia):
    """Grado, fuerza, intermediación (distancia = 1/proximidad) y participación en el esqueleto."""
    grafo = grafo_ponderado(n_nodos, esqueleto)
    distancia = [1.0 / max(w, 1e-9) for w in grafo.es["weight"]]
    intermediacion = np.array(grafo.betweenness(weights=distancia, directed=False)) if grafo.ecount() else np.zeros(n_nodos)
    normalizador = (n_nodos - 1) * (n_nodos - 2) / 2 if n_nodos > 2 else 1
    return pd.DataFrame({
        "grado": grafo.degree(),
        "fuerza": np.round(grafo.strength(weights="weight"), 6),
        "intermediacion": np.round(intermediacion / normalizador, 8),
        "participacion": np.round(coeficiente_participacion(n_nodos, esqueleto, membresia), 6),
    })
