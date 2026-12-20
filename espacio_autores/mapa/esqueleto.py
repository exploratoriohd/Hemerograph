# -*- coding: utf-8 -*-
"""
Esqueleto del mapa: la red que se dibuja y sobre la que se calcula el layout.

Métodos (`mapa.esqueleto`):

- "sdsm" (por defecto): modelo estocástico de secuencia de grados (SDSM;
  Neal 2014; Neal, Domagalski y Sagan 2021). Se conserva la arista A–B si A
  y B coinciden en más revistas de lo que esperaría un modelo nulo que solo
  conserva, en promedio, cuántas revistas tiene cada autor y cuántos autores
  tiene cada revista. Reimplementa `backbone_from_projection(model = "sdsm")`
  del paquete `backbone` de R (v3.0.4), que no existe para Python:
  probabilidades del modelo BiCM (máxima entropía) y cola superior de una
  Poisson-binomial con la aproximación normal refinada (RNA) que usa ese
  paquete. Cada arista se contrasta por separado: no hay que ordenar ni
  desempatar nada. Corrección por comparaciones múltiples (`mapa.correccion`):
  "fdr" (Benjamini–Hochberg, por defecto), "holm" o "ninguna", como el
  argumento `mtc` de `backbone`: sobre los pares que comparten al menos una
  revista (los demás no se contrastan; `backbone` los deja en NA y no entran
  en el nº de pruebas).
- "disparidad": filtro de disparidad (Serrano, Boguñá y Vespignani 2009) sobre
  la proyección ponderada: se conserva una arista si, para al menos uno de
  sus extremos, su peso es improbable bajo un reparto uniforme de su fuerza
  entre sus k aristas, alfa_ij = (1 - w_ij / s_i)^(k_i - 1) < alfa. También se
  contrasta arista por arista.
- "umbral": la regla anterior (árbol + proximidad >= umbral, con tope de
  vecinos y desempates por índice). Solo para comparar con mapas antiguos.

Conexión: si el esqueleto queda desconectado se le añaden, del árbol de
expansión máxima de la proyección ponderada, las aristas que unen sus
componentes (`union_arboles_maximos` con `ya_unidas`): el árbol máximo entre
componentes, no un árbol completo, que repetiría miles de aristas ya
presentes. Ese árbol no es único cuando hay pesos empatados (autores con
exactamente las mismas revistas tienen pesos idénticos); en vez de elegir uno
por el orden de los nodos, se desempata por significación SDSM y los empates
que quedan no se resuelven: entran todas las aristas empatadas que pertenecen
a algún árbol máximo. El resultado no depende del orden de los autores.

Funciones puras (numpy/scipy), sin `st.*`.
"""
import numpy as np
import pandas as pd
from scipy import sparse
from scipy.sparse.csgraph import connected_components, minimum_spanning_tree
from scipy.stats import norm

METODOS_ESQUELETO = ("sdsm", "disparidad", "umbral")
CORRECCIONES = ("fdr", "holm", "ninguna")
COLUMNAS = ["i", "j", "proximidad", "comunes", "p_sdsm", "en_arbol", "en_metodo"]


# --- Modelo nulo y SDSM ---

def probabilidades_bicm(presencia, tolerancia=1e-10, max_iteraciones=20000):
    """
    Probabilidades p_ik del modelo de configuración bipartito (BiCM): matriz de
    máxima entropía cuyas sumas por fila y por columna coinciden, en promedio,
    con los grados observados. p_ik = x_i y_k / (1 + x_i y_k).

    Filas o columnas vacías tienen probabilidad 0 y las completas 1 (como
    `backbone::bicm`). Se resuelve por iteración de punto fijo sobre los grados
    distintos, que converge de forma monótona.

    Returns:
        np.ndarray: matriz densa del tamaño de `presencia`.
    """
    matriz = sparse.csr_matrix(presencia, dtype=float)
    n_filas, n_columnas = matriz.shape
    grado_fila = np.asarray(matriz.sum(axis=1)).ravel()
    grado_columna = np.asarray(matriz.sum(axis=0)).ravel()
    probabilidades = np.zeros((n_filas, n_columnas))

    filas = np.flatnonzero((grado_fila > 0) & (grado_fila < n_columnas))
    columnas = np.flatnonzero((grado_columna > 0) & (grado_columna < n_filas))
    probabilidades[np.ix_(grado_fila == n_columnas, np.arange(n_columnas))] = 1.0
    probabilidades[:, grado_columna == n_filas] = 1.0
    if len(filas) == 0 or len(columnas) == 0:
        return probabilidades

    # Grados restantes una vez quitadas las filas/columnas completas.
    sub = matriz[filas][:, columnas]
    r = np.asarray(sub.sum(axis=1)).ravel()
    c = np.asarray(sub.sum(axis=0)).ravel()
    valores_r, inversa_r, multiplicidad_r = np.unique(r, return_inverse=True, return_counts=True)
    valores_c, inversa_c, multiplicidad_c = np.unique(c, return_inverse=True, return_counts=True)
    total = r.sum()
    x = valores_r / np.sqrt(total)
    y = valores_c / np.sqrt(total)
    for _ in range(max_iteraciones):
        producto = np.outer(x, y)
        x_nuevo = valores_r / ((y[None, :] / (1 + producto)) * multiplicidad_c[None, :]).sum(axis=1)
        producto = np.outer(x_nuevo, y)
        y_nuevo = valores_c / ((x_nuevo[:, None] / (1 + producto)) * multiplicidad_r[:, None]).sum(axis=0)
        cambio = max(np.max(np.abs(x_nuevo - x) / x), np.max(np.abs(y_nuevo - y) / y))
        x, y = x_nuevo, y_nuevo
        if cambio < tolerancia:
            break
    producto = np.outer(x[inversa_r], y[inversa_c])
    probabilidades[np.ix_(filas, columnas)] = producto / (1 + producto)
    return probabilidades


def pvalores_sdsm(presencia, pares, bloque=100_000):
    """
    p-valor (cola superior) de la co-presencia observada de cada par bajo el
    SDSM. La co-presencia de i y j es una suma de Bernoulli independientes con
    q_k = p_ik p_jk (una por revista): una Poisson-binomial, aproximada como
    en `backbone:::.pb` (normal con corrección de asimetría):

        mu = sum q, sigma^2 = sum q(1 - q), gamma = sum q(1 - q)(1 - 2q)
        x = (C_ij - 1 + 0.5 - mu) / sigma
        p = 1 - Phi(x) - gamma / (6 sigma^3) (1 - x^2) phi(x), recortado a [0, 1]

    Las tres sumas se calculan con productos de matrices (sum q, sum q^2, sum q^3).

    Args:
        presencia: matriz binaria autores × unidades.
        pares (pd.DataFrame): columnas i, j, comunes.

    Returns:
        np.ndarray: un p-valor por fila de `pares`.
    """
    if len(pares) == 0:
        return np.zeros(0)
    p = probabilidades_bicm(presencia)
    p2, p3 = p ** 2, p ** 3
    i = pares["i"].to_numpy()
    j = pares["j"].to_numpy()
    k = pares["comunes"].to_numpy(dtype=float)
    mu, s2, s3 = np.zeros(len(pares)), np.zeros(len(pares)), np.zeros(len(pares))
    for inicio in range(0, len(pares), bloque):  # por tramos, para no crear matrices pares × unidades enormes
        tramo = slice(inicio, inicio + bloque)
        a, b = i[tramo], j[tramo]
        mu[tramo] = np.einsum("ij,ij->i", p[a], p[b])
        s2[tramo] = np.einsum("ij,ij->i", p2[a], p2[b])
        s3[tramo] = np.einsum("ij,ij->i", p3[a], p3[b])
    varianza = mu - s2
    gamma = mu - 3 * s2 + 2 * s3
    sigma = np.sqrt(np.clip(varianza, 0, None))
    with np.errstate(divide="ignore", invalid="ignore"):
        x = (k - 1 + 0.5 - mu) / sigma
        cola = norm.sf(x) - gamma / (6 * sigma ** 3) * (1 - x ** 2) * norm.pdf(x)
    # Varianza nula: la co-presencia es segura (o imposible) en el modelo nulo; nada que contrastar.
    cola = np.where(sigma > 0, cola, np.where(k > mu, 0.0, 1.0))
    return np.clip(cola, 0.0, 1.0)


def filtro_disparidad(proyeccion, n_nodos):
    """
    alfa de disparidad de cada arista: el mínimo de los alfa de sus dos
    extremos, alfa_i = (1 - w / s_i)^(k_i - 1). Un extremo de grado 1 da
    alfa = 1 (una sola arista no se puede contrastar).

    Returns:
        np.ndarray: un alfa por fila de `proyeccion`.
    """
    if len(proyeccion) == 0:
        return np.zeros(0)
    i = proyeccion["i"].to_numpy()
    j = proyeccion["j"].to_numpy()
    w = proyeccion["proximidad"].to_numpy(dtype=float)
    fuerza = np.bincount(i, weights=w, minlength=n_nodos) + np.bincount(j, weights=w, minlength=n_nodos)
    grado = np.bincount(i, minlength=n_nodos) + np.bincount(j, minlength=n_nodos)

    def alfa(extremo):
        base = np.clip(1.0 - w / fuerza[extremo], 0.0, 1.0)
        return np.where(grado[extremo] > 1, base ** (grado[extremo] - 1), 1.0)

    return np.minimum(alfa(i), alfa(j))


# --- Conexión sin desempates por orden ---

def union_arboles_maximos(aristas, n_nodos, claves, ya_unidas=None):
    """
    Aristas que pertenecen a ALGÚN bosque de expansión máxima según `claves`
    (lista de columnas: mayor es mejor en todas; se comparan en orden).

    Con `ya_unidas` (máscara de aristas que ya están en el esqueleto), sus
    extremos cuentan como unidos desde el principio y solo se buscan las
    aristas que conectan componentes distintas del esqueleto: el árbol máximo
    de la red de componentes, no un árbol completo.

    Kruskal por niveles: las aristas con la misma clave se examinan juntas; de
    un nivel entran todas las que unen dos componentes distintas de las aristas
    estrictamente mejores (Kruskal podría escoger cualquiera de ellas). Así no
    hace falta elegir entre empatadas y el resultado no depende del orden.

    Returns:
        tuple: (np.ndarray[bool] por fila de `aristas`, nº de aristas que exceden
                un bosque, es decir, las que entran solo por empates)
    """
    if len(aristas) == 0:
        return np.zeros(0, dtype=bool), 0
    padre = np.arange(n_nodos)

    def raiz(nodo):
        while padre[nodo] != nodo:
            padre[nodo] = padre[padre[nodo]]
            nodo = padre[nodo]
        return nodo

    candidatas = aristas
    if ya_unidas is not None:
        for a, b in zip(aristas.loc[ya_unidas, "i"], aristas.loc[ya_unidas, "j"]):
            ra, rb = raiz(a), raiz(b)
            if ra != rb:
                padre[max(ra, rb)] = min(ra, rb)
        candidatas = aristas[~np.asarray(ya_unidas)]
    orden = candidatas.sort_values(claves, ascending=False, kind="mergesort")
    valores = orden[claves].to_numpy()
    i_ordenado = orden["i"].to_numpy()
    j_ordenado = orden["j"].to_numpy()
    filas = orden.index.to_numpy()
    elegida = pd.Series(False, index=aristas.index)
    componentes_unidas = 0
    inicio = 0
    while inicio < len(orden):
        fin = inicio + 1
        while fin < len(orden) and np.array_equal(valores[fin], valores[inicio]):
            fin += 1
        nivel = range(inicio, fin)
        cruzan = [k for k in nivel if raiz(i_ordenado[k]) != raiz(j_ordenado[k])]
        for k in cruzan:
            elegida.at[filas[k]] = True
        for k in cruzan:
            a, b = raiz(i_ordenado[k]), raiz(j_ordenado[k])
            if a != b:
                padre[max(a, b)] = min(a, b)
                componentes_unidas += 1
        inicio = fin
    exceso = int(elegida.sum()) - componentes_unidas
    return elegida.reindex(aristas.index).to_numpy(), exceso


def n_componentes(aristas, n_nodos):
    if n_nodos == 0:
        return 0
    matriz = sparse.csr_matrix((np.ones(len(aristas)), (aristas["i"].to_numpy(), aristas["j"].to_numpy())), shape=(n_nodos, n_nodos))
    return int(connected_components(matriz, directed=False)[0])


def corregir_pvalores(pvalores, n_pruebas, metodo="fdr"):
    """
    P-valores corregidos por comparaciones múltiples, como `stats::p.adjust`
    de R con `n = n_pruebas` (las pruebas no listadas tienen p = 1 y quedan
    al final del orden). Los p-valores iguales reciben el mismo valor
    corregido: el resultado no depende del orden de las filas.

    Args:
        pvalores (array): p-valores de las pruebas listadas.
        n_pruebas (int): nº total de pruebas (>= len(pvalores)).
        metodo (str): "fdr" (Benjamini–Hochberg), "holm" o "ninguna".
    """
    if metodo not in CORRECCIONES:
        raise ValueError(f"Corrección desconocida: {metodo!r}. Opciones: {CORRECCIONES}")
    p = np.asarray(pvalores, dtype=float)
    if metodo == "ninguna" or len(p) == 0:
        return p.copy()
    m = max(int(n_pruebas), len(p))
    orden = np.argsort(p, kind="mergesort")
    ordenados = p[orden]
    rangos = np.arange(1, len(p) + 1)
    if metodo == "fdr":
        # Las m - len(p) pruebas no listadas (p = 1) van detrás: su valor corregido es 1.
        corregidos = np.minimum.accumulate((ordenados * m / rangos)[::-1])[::-1]
    else:
        corregidos = np.maximum.accumulate(ordenados * (m - rangos + 1))
    resultado = np.empty_like(p)
    resultado[orden] = np.minimum(corregidos, 1.0)
    return resultado


def construir_esqueleto(proyeccion, n_nodos, metodo="sdsm", alfa=0.05, presencia=None, umbral=0.5, max_vecinos=4,
                        correccion="fdr"):
    """
    Args:
        proyeccion (pd.DataFrame): todos los pares con co-presencia (i, j,
            proximidad = peso de la proyección, comunes), de `calcular_proximidad`.
        metodo (str): uno de `METODOS_ESQUELETO`.
        alfa (float): nivel de significación (sdsm y disparidad).
        correccion (str): corrección por comparaciones múltiples de SDSM (`CORRECCIONES`).
        presencia: matriz binaria autores × unidades (necesaria para sdsm, y
            para desempatar el árbol de conexión por significación).

    Returns:
        tuple: (esqueleto, info). El esqueleto tiene columnas `COLUMNAS`, en
        orden (i, j): `en_metodo` = la arista la conserva el método;
        `en_arbol` = pertenece a algún árbol máximo añadido para conectar.
        `info` resume aristas, componentes y empates.
    """
    if metodo not in METODOS_ESQUELETO:
        raise ValueError(f"Esqueleto desconocido: {metodo!r}. Opciones: {METODOS_ESQUELETO}")
    if proyeccion.empty:
        return pd.DataFrame(columns=COLUMNAS), {"metodo": metodo, "aristas": 0}
    if metodo == "umbral":
        return esqueleto_umbral(proyeccion, n_nodos, umbral, max_vecinos)

    proyeccion = proyeccion.reset_index(drop=True).copy()
    proyeccion["p_sdsm"] = pvalores_sdsm(presencia, proyeccion) if presencia is not None else np.nan
    if metodo == "sdsm":
        proyeccion["p_sdsm_corregido"] = corregir_pvalores(proyeccion["p_sdsm"], len(proyeccion), correccion)
        en_metodo = proyeccion["p_sdsm_corregido"].to_numpy() < alfa
    else:
        proyeccion["alfa_disparidad"] = filtro_disparidad(proyeccion, n_nodos)
        en_metodo = proyeccion["alfa_disparidad"].to_numpy() < alfa
    proyeccion["en_metodo"] = en_metodo

    componentes_metodo = n_componentes(proyeccion[en_metodo], n_nodos)
    componentes_proyeccion = n_componentes(proyeccion, n_nodos)
    proyeccion["en_arbol"] = False
    exceso = 0
    if componentes_metodo > componentes_proyeccion:
        proyeccion["_significacion"] = -proyeccion["p_sdsm"].fillna(1.0)
        en_arbol, exceso = union_arboles_maximos(proyeccion, n_nodos, ["proximidad", "_significacion"], ya_unidas=en_metodo)
        proyeccion["en_arbol"] = en_arbol
    esqueleto = proyeccion[proyeccion["en_metodo"] | proyeccion["en_arbol"]]
    info = {
        "metodo": metodo,
        "alfa": alfa,
        "correccion": correccion if metodo == "sdsm" else "ninguna",
        "pares_proyeccion": int(len(proyeccion)),
        "aristas_metodo": int(en_metodo.sum()),
        "componentes_metodo": componentes_metodo,
        "componentes_proyeccion": componentes_proyeccion,
        "aristas_aportadas_por_arbol": int((proyeccion["en_arbol"] & ~proyeccion["en_metodo"]).sum()),
        "aristas_arbol_por_empates": int(exceso),
        "aristas": int(len(esqueleto)),
        "componentes": n_componentes(esqueleto, n_nodos),
        "desempates_por_orden": 0,
    }
    return esqueleto[COLUMNAS].sort_values(["i", "j"], kind="mergesort").reset_index(drop=True), info


# --- Regla anterior (solo para comparar) ---

def arbol_expansion_maxima(proximidad, n_nodos):
    """
    Aristas (i, j) de UN bosque de expansión máxima (el que devuelve scipy:
    entre pesos empatados, el que decide su implementación). Distancia
    2 - proximidad (siempre > 0, para que scipy no confunda 1 con "sin arista").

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


def esqueleto_umbral(proximidad, n_nodos, umbral=0.5, max_vecinos=4):
    """
    Regla anterior: árbol de expansión máxima + aristas con proximidad >= `umbral`;
    de estas, cada nodo propone sus `max_vecinos` más fuertes (empates: por
    índice del vecino, es decir, por orden alfabético) y se conserva una
    arista si al menos un extremo la propone. `max_vecinos=None`: todas.

    `info["desempates_por_orden"]` cuenta los nodos cuyo corte de
    `max_vecinos` cae dentro de un grupo de aristas empatadas (los vecinos
    elegidos dependen del orden alfabético).
    """
    if proximidad.empty:
        return pd.DataFrame(columns=COLUMNAS), {"metodo": "umbral", "aristas": 0}
    proximidad = proximidad.reset_index(drop=True)
    arbol = arbol_expansion_maxima(proximidad, n_nodos)
    clave = list(zip(proximidad["i"].tolist(), proximidad["j"].tolist()))
    en_arbol = np.array([par in arbol for par in clave])

    sobre_umbral = proximidad[(proximidad["proximidad"] >= umbral) & ~en_arbol]
    desempates = 0
    if max_vecinos is not None and not sobre_umbral.empty:
        # Cada arista aparece dos veces (una por extremo) y cada extremo se queda con sus k mejores.
        dobles = pd.concat([
            pd.DataFrame({"nodo": sobre_umbral["i"], "vecino": sobre_umbral["j"], "p": sobre_umbral["proximidad"], "fila": sobre_umbral.index}),
            pd.DataFrame({"nodo": sobre_umbral["j"], "vecino": sobre_umbral["i"], "p": sobre_umbral["proximidad"], "fila": sobre_umbral.index}),
        ])
        dobles = dobles.sort_values(["nodo", "p", "vecino"], ascending=[True, False, True], kind="mergesort")
        posicion = dobles.groupby("nodo", sort=False).cumcount()
        corte = dobles[posicion == max_vecinos - 1].set_index("nodo")["p"]
        siguiente = dobles[posicion == max_vecinos].set_index("nodo")["p"]
        desempates = int((corte.reindex(siguiente.index) == siguiente).sum())
        elegidas = dobles[posicion < max_vecinos]["fila"].unique()
        sobre_umbral = sobre_umbral.loc[np.sort(elegidas)]

    esqueleto = pd.concat([proximidad[en_arbol].assign(en_arbol=True, en_metodo=False),
                           sobre_umbral.assign(en_arbol=False, en_metodo=True)])
    esqueleto["p_sdsm"] = np.nan
    _, alternativas = union_arboles_maximos(proximidad, n_nodos, ["proximidad"])
    info = {
        "metodo": "umbral", "umbral": umbral, "max_vecinos": max_vecinos,
        "pares_proyeccion": int(len(proximidad)),
        "aristas_metodo": int(len(sobre_umbral)),
        "aristas_aportadas_por_arbol": int(en_arbol.sum()),
        "aristas": int(len(esqueleto)),
        "componentes": n_componentes(esqueleto, n_nodos),
        "desempates_por_orden": desempates,
        # Aristas que también podrían estar en el árbol por empate de proximidad (scipy elige una sin criterio).
        "arbol_alternativas_por_empates": int(alternativas),
    }
    return esqueleto[COLUMNAS].sort_values(["i", "j"], kind="mergesort").reset_index(drop=True), info
