# -*- coding: utf-8 -*-
"""
Layout del mapa: force-directed sobre el esqueleto, con semilla fija.

- `calcular_layout`: posiciones de todos los nodos desde cero.
- `layout_incremental`: fija las posiciones existentes y coloca solo los
  nodos nuevos (para cuando el corpus crece sin querer redibujar el mapa).
- `normalizar_orientacion`: centra, rota al eje principal (horizontal) y
  escala a [-1, 1], con signo determinista, para que dos ejecuciones con los
  mismos datos den exactamente las mismas coordenadas.

Funciones puras, sin `st.*`.
"""
import random

import igraph as ig
import numpy as np

ALGORITMOS_LAYOUT = ("fruchterman_reingold", "forceatlas2")


def _grafo_igraph(n_nodos, esqueleto):
    grafo = ig.Graph(n=n_nodos, edges=list(zip(esqueleto["i"].tolist(), esqueleto["j"].tolist())), directed=False)
    grafo.es["weight"] = esqueleto["proximidad"].astype(float).tolist()
    return grafo


def normalizar_orientacion(posiciones):
    """Centra, rota al eje principal, fija el signo y escala a [-1, 1] (relación de aspecto conservada)."""
    pos = np.asarray(posiciones, dtype=float)
    if len(pos) < 2:
        return np.zeros_like(pos)
    pos = pos - pos.mean(axis=0)
    covarianza = np.cov(pos.T)
    valores, vectores = np.linalg.eigh(covarianza)
    vectores = vectores[:, np.argsort(valores)[::-1]]
    pos = pos @ vectores
    # Signo determinista: la cola más larga de cada eje va hacia el lado positivo.
    for eje in range(2):
        if np.sum(pos[:, eje] ** 3) < 0:
            pos[:, eje] = -pos[:, eje]
    escala = np.abs(pos).max()
    return pos / escala if escala > 0 else pos


def calcular_layout(n_nodos, esqueleto, algoritmo="fruchterman_reingold", iteraciones=3000, semilla=42):
    """
    Posiciones (n_nodos × 2) calculadas sobre el esqueleto.

    Ambos algoritmos parten de las mismas posiciones iniciales aleatorias,
    generadas con `semilla`, así que el resultado es reproducible.
    """
    if algoritmo not in ALGORITMOS_LAYOUT:
        raise ValueError(f"Layout desconocido: {algoritmo!r}. Opciones: {ALGORITMOS_LAYOUT}")
    if n_nodos == 0:
        return np.zeros((0, 2))

    generador = np.random.default_rng(semilla)
    inicial = generador.uniform(-1, 1, size=(n_nodos, 2)) * np.sqrt(n_nodos)

    if algoritmo == "fruchterman_reingold":
        grafo = _grafo_igraph(n_nodos, esqueleto)
        random.seed(semilla)  # igraph usa el módulo `random` de Python como generador
        layout = grafo.layout_fruchterman_reingold(
            weights="weight", niter=iteraciones, seed=inicial.tolist(), grid="nogrid",
        )
        posiciones = np.array(layout.coords)
    else:
        import networkx as nx
        grafo = nx.Graph()
        grafo.add_nodes_from(range(n_nodos))
        grafo.add_weighted_edges_from(zip(esqueleto["i"], esqueleto["j"], esqueleto["proximidad"]))
        pos = nx.forceatlas2_layout(
            grafo, pos={k: inicial[k] for k in range(n_nodos)}, max_iter=iteraciones,
            weight="weight", seed=semilla, dissuade_hubs=True,
        )
        posiciones = np.array([pos[k] for k in range(n_nodos)])

    return normalizar_orientacion(posiciones)


def layout_incremental(n_nodos, esqueleto, posiciones_fijas, iteraciones=500, semilla=42):
    """
    Coloca solo los nodos nuevos, sin mover los existentes.

    Args:
        posiciones_fijas (dict[int, tuple]): índice -> (x, y) de los nodos que
            no deben moverse (coordenadas de un `mapa_coordenadas.csv` previo).

    Cada nodo nuevo empieza en la media (ponderada por proximidad) de sus
    vecinos fijos en el esqueleto, y luego Fruchterman–Reingold lo ajusta con
    las posiciones fijas como restricción dura (minx = maxx = x, etc.).
    """
    generador = np.random.default_rng(semilla)
    inicial = np.zeros((n_nodos, 2))
    fijos = np.zeros(n_nodos, dtype=bool)
    for indice, (x, y) in posiciones_fijas.items():
        inicial[indice] = (x, y)
        fijos[indice] = True

    for indice in np.flatnonzero(~fijos):
        aristas = esqueleto[(esqueleto["i"] == indice) | (esqueleto["j"] == indice)]
        vecinos = np.where(aristas["i"] == indice, aristas["j"], aristas["i"])
        pesos = aristas["proximidad"].values
        mascara = fijos[vecinos]
        if mascara.any():
            inicial[indice] = np.average(inicial[vecinos[mascara]], axis=0, weights=pesos[mascara])
        inicial[indice] += generador.normal(0, 0.01, size=2)

    # Las coordenadas guardadas están en [-1, 1]; Fruchterman–Reingold trabaja
    # en una escala del orden de sqrt(n). Se amplía para simular y se reduce después.
    escala = np.sqrt(n_nodos)
    inicio_escalado = inicial * escala
    libre = 1e9
    minimo_x = [float(inicio_escalado[k, 0]) if fijos[k] else -libre for k in range(n_nodos)]
    maximo_x = [float(inicio_escalado[k, 0]) if fijos[k] else libre for k in range(n_nodos)]
    minimo_y = [float(inicio_escalado[k, 1]) if fijos[k] else -libre for k in range(n_nodos)]
    maximo_y = [float(inicio_escalado[k, 1]) if fijos[k] else libre for k in range(n_nodos)]

    grafo = _grafo_igraph(n_nodos, esqueleto)
    random.seed(semilla)
    layout = grafo.layout_fruchterman_reingold(
        weights="weight", niter=iteraciones, seed=inicio_escalado.tolist(), grid="nogrid",
        start_temp=escala / 20, minx=minimo_x, maxx=maximo_x, miny=minimo_y, maxy=maximo_y,
    )
    posiciones = np.array(layout.coords) / escala
    posiciones[fijos] = inicial[fijos]  # garantía explícita: los fijos no se mueven
    return posiciones
