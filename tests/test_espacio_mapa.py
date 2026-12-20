# -*- coding: utf-8 -*-
"""Tests del mapa de fondo del espacio de autores: datos, proyección, esqueleto, layout, comunidades y roles."""
import os

import numpy as np
import pandas as pd
import pytest

from espacio_autores.config import cargar_config
from espacio_autores.datos import (
    TIPOS_TEXTO, clasificar_tipo_texto, derivar_tipo_texto, preparar_corpus, tipos_para_proximidad,
)
from espacio_autores.mapa.comunidades import alinear_comunidades, coeficiente_participacion, roles_guimera_amaral
from espacio_autores.mapa.construir import (
    POSICION_LAYOUT, POSICION_TRADUCCION, cargar_mapa, construir_mapa, construir_mapa_periodo, guardar_mapa, red_de_proximidad,
    textos_en_rango,
)
from espacio_autores.mapa.esqueleto import (
    construir_esqueleto, esqueleto_umbral, filtro_disparidad, probabilidades_bicm, pvalores_sdsm, union_arboles_maximos,
)
from espacio_autores.mapa.layout import calcular_layout, layout_incremental
from espacio_autores.mapa.proximidad import calcular_proximidad, matriz_presencia


def _corpus(filas):
    """filas: (autor, revista, anio, tipo_texto)"""
    df = pd.DataFrame(filas, columns=["autor", "revista", "anio", "tipo_texto"])
    df["anio"] = df["anio"].astype("Int64")
    df["decada"] = (df["anio"] // 10 * 10).astype("Int64")
    for col in ("traductor", "lengua_original", "pais_autor", "pais_revista", "ciudad_revista", "fasciculo"):
        df[col] = None
    return df


# --- Tipo de texto ---

@pytest.mark.parametrize("valor", [None, "", np.nan, "quizá", "N/D"])
def test_desconocido_nunca_es_original(valor):
    assert clasificar_tipo_texto(None, valor) == "desconocido"


def test_clasificacion_basica():
    assert clasificar_tipo_texto(None, "Sí") == "traduccion"
    assert clasificar_tipo_texto(None, "sí") == "traduccion"
    assert clasificar_tipo_texto(None, "No") == "original"
    # La columna tipo_texto tiene prioridad sobre Traducción.
    assert clasificar_tipo_texto("reproduccion", "No") == "reproduccion"
    assert clasificar_tipo_texto("Reproducción", None) == "reproduccion"


def test_derivar_tipo_texto_sin_columnas():
    df = pd.DataFrame({"x": [1, 2]})
    assert derivar_tipo_texto(df).tolist() == ["desconocido", "desconocido"]


def test_tipos_para_proximidad_por_defecto_excluye_traducciones():
    config = cargar_config()
    tipos = tipos_para_proximidad(config["mapa"]["textos_proximidad"])
    assert "traduccion" not in tipos
    assert "desconocido" in tipos  # decisión del proyecto: originales + desconocidos
    assert tipos_para_proximidad("originales") == ("original",)
    assert set(tipos_para_proximidad("todos")) == set(TIPOS_TEXTO)


def test_firmas_de_iniciales_se_excluyen_por_defecto():
    df = pd.DataFrame({"Colaborador": ["J.", "V. E.", "Contributor name unreadable", "Yo", "Dalí, S."],
                       "Revista": ["R1"] * 5, "Fecha Publicación": ["1920"] * 5, "Traducción": ["No"] * 5})
    assert preparar_corpus(df, cargar_config())["autor"].tolist() == ["Yo", "Dalí, S."]
    sin_filtro = cargar_config(cambios={"filtros": {"excluir_iniciales": False}})
    assert "J." in preparar_corpus(df, sin_filtro)["autor"].tolist()


def test_preparar_corpus_conserva_desconocido_y_quita_anonimos():
    config = cargar_config()
    df = pd.DataFrame({
        "Colaborador": ["Ana", "Berta", "Anónimo", "Clara"],
        "Revista": ["R1", "R1", "R1", "R2"],
        "Fecha Publicación": ["1910-01-01", "1911", None, "1912-05-01"],
        "Traducción": ["No", "Sí", "No", None],
        "PaisOrigen": ["Colombia", "Spain", None, None],
    })
    mundo = pd.DataFrame({"NAME_ES": ["Colombia", "España"], "NAME_EN": ["Colombia", "Spain"], "ISO_A3_EH": ["COL", "ESP"]})
    corpus = preparar_corpus(df, config, df_world=mundo)
    assert corpus["autor"].tolist() == ["Ana", "Berta", "Clara"]
    assert corpus["tipo_texto"].tolist() == ["original", "traduccion", "desconocido"]
    assert corpus["anio"].tolist() == [1910, 1911, 1912]
    assert corpus["pais_autor"].tolist()[:2] == ["COL", "ESP"]  # nombres en español y en inglés


# --- Proximidad ---

def test_proximidad_minimo_condicional():
    # A en R1,R2; B en R1; C en R1,R2,R3
    corpus = _corpus([("A", "R1", 1900, "original"), ("A", "R2", 1900, "original"),
                      ("B", "R1", 1900, "original"),
                      ("C", "R1", 1900, "original"), ("C", "R2", 1900, "original"), ("C", "R3", 1900, "original")])
    presencia, unidades = matriz_presencia(corpus, ["A", "B", "C"])
    assert unidades == ["R1", "R2", "R3"]
    prox = calcular_proximidad(presencia, "min_condicional").set_index(["i", "j"])["proximidad"]
    assert prox[(0, 1)] == pytest.approx(1 / 2)   # comparten 1; max(nA=2, nB=1)
    assert prox[(0, 2)] == pytest.approx(2 / 3)   # comparten 2; max(2, 3)
    assert prox[(1, 2)] == pytest.approx(1 / 3)   # el omnipresente C queda lejos de B

    jac = calcular_proximidad(presencia, "jaccard").set_index(["i", "j"])["proximidad"]
    assert jac[(0, 2)] == pytest.approx(2 / 3)
    cos = calcular_proximidad(presencia, "coseno").set_index(["i", "j"])["proximidad"]
    assert cos[(0, 1)] == pytest.approx(1 / np.sqrt(2))


def test_proyeccion_newman():
    # R1: A, B, C (pesa 1/2); R2: A, C (pesa 1); R3: solo C (no aporta).
    corpus = _corpus([("A", "R1", 1900, "original"), ("A", "R2", 1900, "original"),
                      ("B", "R1", 1900, "original"),
                      ("C", "R1", 1900, "original"), ("C", "R2", 1900, "original"), ("C", "R3", 1900, "original")])
    presencia, _ = matriz_presencia(corpus, ["A", "B", "C"])
    prox = calcular_proximidad(presencia, "newman").set_index(["i", "j"])
    assert prox.loc[(0, 1), "proximidad"] == pytest.approx(0.5)
    assert prox.loc[(0, 2), "proximidad"] == pytest.approx(1.5)
    assert prox.loc[(1, 2), "proximidad"] == pytest.approx(0.5)
    assert prox.loc[(0, 2), "comunes"] == 2


def test_proximidad_por_defecto_ignora_traducciones():
    config = cargar_config(cambios={"mapa": {"min_textos": 1, "medida": "min_condicional", "excluir_exclusivos": False}})
    # A y B solo coinciden en R2 a través de una traducción de B.
    corpus = _corpus([("A", "R1", 1900, "original"), ("A", "R2", 1900, "original"),
                      ("B", "R1", 1900, "desconocido"), ("B", "R2", 1900, "traduccion"),
                      ("B", "R3", 1900, "original")])
    red = red_de_proximidad(corpus, config)
    prox = red["proximidad"].set_index(["i", "j"])["proximidad"]
    assert prox[(0, 1)] == pytest.approx(1 / 2)  # comparten solo R1; nB = 2 (R1, R3)

    config["mapa"]["textos_proximidad"] = "todos"
    prox_todos = red_de_proximidad(corpus, config)["proximidad"].set_index(["i", "j"])["proximidad"]
    assert prox_todos[(0, 1)] == pytest.approx(2 / 3)


# --- Esqueleto ---

def _proximidad_aleatoria(n, semilla=0):
    generador = np.random.default_rng(semilla)
    i, j = np.triu_indices(n, k=1)
    return pd.DataFrame({"i": i, "j": j, "comunes": 1, "proximidad": generador.uniform(0.01, 1, len(i))})


def test_esqueleto_arbol_conectado_y_con_n_menos_1_aristas():
    import igraph as ig
    n = 40
    prox = _proximidad_aleatoria(n)
    esqueleto, _ = esqueleto_umbral(prox, n, umbral=2.0, max_vecinos=None)  # umbral inalcanzable: solo el árbol
    assert len(esqueleto) == n - 1
    assert esqueleto["en_arbol"].all()
    grafo = ig.Graph(n=n, edges=list(zip(esqueleto["i"], esqueleto["j"])))
    assert grafo.is_connected()


def test_esqueleto_es_arbol_maximo():
    from scipy.sparse.csgraph import minimum_spanning_tree
    from scipy import sparse
    n = 25
    prox = _proximidad_aleatoria(n, semilla=3)
    esqueleto, _ = esqueleto_umbral(prox, n, umbral=2.0, max_vecinos=None)
    # Comparación con la fuerza bruta: el MST de -proximidad tiene la misma suma.
    matriz = sparse.csr_matrix((-prox["proximidad"], (prox["i"], prox["j"])), shape=(n, n))
    assert esqueleto["proximidad"].sum() == pytest.approx(-minimum_spanning_tree(matriz).sum())


def test_esqueleto_umbral_y_tope_de_vecinos():
    n = 30
    prox = _proximidad_aleatoria(n, semilla=1)
    sin_tope, _ = esqueleto_umbral(prox, n, umbral=0.8, max_vecinos=None)
    extra = sin_tope[~sin_tope["en_arbol"]]
    arbol = set(zip(sin_tope.loc[sin_tope["en_arbol"], "i"], sin_tope.loc[sin_tope["en_arbol"], "j"]))
    sobre_umbral = prox[prox["proximidad"] >= 0.8]
    esperadas = sum((i, j) not in arbol for i, j in zip(sobre_umbral["i"], sobre_umbral["j"]))
    assert len(extra) == esperadas
    assert (extra["proximidad"] >= 0.8).all()

    con_tope, _ = esqueleto_umbral(prox, n, umbral=0.8, max_vecinos=1)
    extra_tope = con_tope[~con_tope["en_arbol"]]
    assert len(extra_tope) <= n  # cada nodo propone como mucho 1
    assert len(con_tope) >= n - 1


def test_regla_anterior_cuenta_desempates_por_orden():
    # Grafo completo de 5 nodos, todo a proximidad 1, tope de 1 vecino extra: los cortes caen dentro de empates.
    i, j = np.triu_indices(5, k=1)
    prox = pd.DataFrame({"i": i, "j": j, "comunes": 1, "proximidad": 1.0})
    _, info = esqueleto_umbral(prox, 5, umbral=0.5, max_vecinos=1)
    assert info["desempates_por_orden"] >= 1
    assert info["arbol_alternativas_por_empates"] > 0


# Caso de referencia: matriz autores × revistas con tres bloques. ARISTAS_R y
# P_R son la salida de backbone::backbone_from_projection(B, model = "sdsm",
# alpha = 0.05) y backbone:::.sdsm del paquete de R (v3.0.4).
FILAS_SDSM = [
    "000100100000100000000100000001", "010010010010010010100010000000", "001000000000000000000001001011",
    "000100000100100100000110100100", "010010000110010000010000000010", "001001001011000001001000001001",
    "100100100100100100100000100100", "010010000010000000010010010010", "001001011001000001000001000001",
    "100100100100000100100100010000", "010110000010000100010010010010", "001001001000000000001001001001",
    "100110100000100100000000100010", "010010010010010001010010000010", "000001001000000011001001000000",
    "000100000010000100000000100100", "000000010000010010010000010010", "001001010001001001000001001001",
    "110100100010100000000100100000", "010010010000010110000000010010", "001001001001001001001000000000",
    "100100100100100100100000100100", "010010010010010010010010010000", "001001001001000001011000000001",
]
ARISTAS_R = [(1, 13), (1, 22), (2, 11), (3, 6), (3, 21), (4, 7), (4, 13), (5, 8), (5, 11), (5, 20), (5, 23), (6, 9), (6, 12),
             (6, 21), (7, 10), (7, 13), (7, 22), (8, 17), (8, 23), (9, 21), (12, 21), (13, 22), (16, 19), (16, 22), (19, 22), (20, 23)]
P_R = {(6, 21): 0.0009274148448, (7, 10): 0.004976832414, (1, 22): 0.01143893455, (5, 10): 0.9447312034}


def _matriz_referencia():
    from scipy import sparse
    return sparse.csr_matrix(np.array([[int(c) for c in fila] for fila in FILAS_SDSM]))


def test_bicm_reproduce_los_grados_en_promedio():
    presencia = _matriz_referencia()
    p = probabilidades_bicm(presencia)
    np.testing.assert_allclose(p.sum(axis=1), np.asarray(presencia.sum(axis=1)).ravel(), atol=1e-6)
    np.testing.assert_allclose(p.sum(axis=0), np.asarray(presencia.sum(axis=0)).ravel(), atol=1e-6)


def test_sdsm_coincide_con_el_paquete_backbone_de_r():
    presencia = _matriz_referencia()
    pares = calcular_proximidad(presencia, "newman")
    p = pd.Series(pvalores_sdsm(presencia, pares), index=pd.MultiIndex.from_frame(pares[["i", "j"]]))
    for par, valor in P_R.items():
        assert p[par] == pytest.approx(valor, abs=1e-8)
    assert sorted(p[p < 0.05].index.tolist()) == ARISTAS_R


def test_esqueleto_sdsm_conectado_y_sin_desempates():
    presencia = _matriz_referencia()
    pares = calcular_proximidad(presencia, "newman")
    esqueleto, info = construir_esqueleto(pares, presencia.shape[0], "sdsm", 0.05, presencia, correccion="ninguna")
    assert info["aristas_metodo"] == len(ARISTAS_R)
    assert info["componentes"] == info["componentes_proyeccion"]   # el árbol añadido lo conecta
    assert info["aristas_aportadas_por_arbol"] == int((esqueleto["en_arbol"] & ~esqueleto["en_metodo"]).sum())
    assert info["desempates_por_orden"] == 0
    assert set(zip(esqueleto.loc[esqueleto["en_metodo"], "i"], esqueleto.loc[esqueleto["en_metodo"], "j"])) == set(ARISTAS_R)


def test_union_de_arboles_maximos_no_depende_del_orden():
    # Ciclo de 4 nodos con pesos iguales: cualquier 3 aristas forman un árbol máximo; entran las 4.
    aristas = pd.DataFrame({"i": [0, 1, 2, 0], "j": [1, 2, 3, 3], "proximidad": [1.0, 1.0, 1.0, 1.0]})
    elegidas, exceso = union_arboles_maximos(aristas, 4, ["proximidad"])
    assert elegidas.all() and exceso == 1
    # Con una arista más fuerte, el árbol máximo es único salvo el empate entre las otras.
    aristas["proximidad"] = [2.0, 1.0, 1.0, 1.0]
    elegidas, exceso = union_arboles_maximos(aristas, 4, ["proximidad"])
    assert elegidas.all() and exceso == 1
    aristas["proximidad"] = [2.0, 2.0, 2.0, 1.0]
    elegidas, exceso = union_arboles_maximos(aristas, 4, ["proximidad"])
    assert elegidas.tolist() == [True, True, True, False] and exceso == 0
    # Permutar las filas no cambia el resultado.
    permutadas = aristas.iloc[[3, 1, 0, 2]]
    elegidas_perm, _ = union_arboles_maximos(permutadas, 4, ["proximidad"])
    assert dict(zip(permutadas.index, elegidas_perm)) == dict(zip(aristas.index, elegidas))


def test_union_de_arboles_solo_conecta_componentes():
    # Dos triángulos ya unidos por el método; entre ellos, dos puentes posibles: entra solo el más fuerte.
    aristas = pd.DataFrame({"i": [0, 1, 0, 3, 4, 3, 2, 0], "j": [1, 2, 2, 4, 5, 5, 3, 5],
                            "proximidad": [1, 1, 1, 1, 1, 1, 0.5, 0.2]})
    ya = np.array([True] * 6 + [False, False])
    elegidas, exceso = union_arboles_maximos(aristas, 6, ["proximidad"], ya_unidas=ya)
    assert elegidas.tolist() == [False] * 6 + [True, False] and exceso == 0


def test_filtro_de_disparidad():
    # Nodo 0 con fuerza 10 repartida 8/1/1: solo la arista de 8 es significativa a 0.05.
    aristas = pd.DataFrame({"i": [0, 0, 0, 1], "j": [1, 2, 3, 2], "proximidad": [8.0, 1.0, 1.0, 1.0]})
    alfa = filtro_disparidad(aristas, 4)
    assert alfa[0] == pytest.approx(min((1 - 8 / 10) ** 2, (1 - 8 / 9) ** 1))
    assert alfa[0] < 0.05 and (alfa[1:] > 0.05).all()


# --- Comunidades y métricas ---

def test_roles_guimera_amaral():
    # Comunidad 0: estrella con centro 0 (hojas 1-5); comunidad 1: triángulo 6-7-8; 5 conecta con 6.
    i = [0, 0, 0, 0, 0, 6, 7, 6, 5]
    j = [1, 2, 3, 4, 5, 7, 8, 8, 6]
    aristas = pd.DataFrame({"i": i, "j": j, "proximidad": 1.0})
    membresia = np.array([0, 0, 0, 0, 0, 0, 1, 1, 1])
    roles = roles_guimera_amaral(9, aristas, membresia)
    assert roles.loc[0, "z_comunidad"] > 2   # el centro de la estrella
    assert roles.loc[0, "participacion"] == pytest.approx(0.0)
    assert roles.loc[5, "participacion"] == pytest.approx(0.5)   # una arista dentro y otra fuera
    assert roles.loc[1, "rol"] == "R1"   # hoja: ultraperiférico
    assert roles.loc[5, "rol"] == "R2"
    assert set(roles["rol"]) <= {f"R{k}" for k in range(1, 8)}


def test_alinear_comunidades_conserva_etiquetas_globales():
    nuevas = np.array([0, 0, 0, 1, 1, 2])
    referencia = np.array([3, 3, 1, 0, 0, np.nan])
    alineadas = alinear_comunidades(nuevas, referencia)
    assert alineadas.tolist() == [3, 3, 3, 0, 0, 4]   # la sin referencia recibe una etiqueta nueva


def test_coeficiente_participacion():
    # Nodo 0 conectado por igual a las comunidades 0 y 1; nodo 1 solo a la suya.
    aristas = pd.DataFrame({"i": [0, 0, 1], "j": [1, 2, 3], "proximidad": [1.0, 1.0, 1.0]})
    membresia = np.array([0, 0, 1, 0])
    p = coeficiente_participacion(4, aristas, membresia)
    assert p[0] == pytest.approx(0.5)   # 1 - (0.5² + 0.5²)
    assert p[1] == pytest.approx(0.0)   # sus dos aristas van a la comunidad 0
    assert p[2] == pytest.approx(0.0)


# --- Layout ---

def test_layout_determinista_y_normalizado():
    n = 50
    prox = _proximidad_aleatoria(n, semilla=2)
    esqueleto, _ = esqueleto_umbral(prox, n, umbral=0.9, max_vecinos=3)
    a = calcular_layout(n, esqueleto, iteraciones=300, semilla=5)
    b = calcular_layout(n, esqueleto, iteraciones=300, semilla=5)
    np.testing.assert_array_equal(a, b)
    assert np.abs(a).max() == pytest.approx(1.0)


def test_layout_incremental_no_mueve_los_existentes():
    n = 40
    prox = _proximidad_aleatoria(n, semilla=4)
    esqueleto, _ = esqueleto_umbral(prox, n, umbral=0.9, max_vecinos=3)
    base = calcular_layout(n, esqueleto, iteraciones=300, semilla=1)
    fijas = {k: tuple(base[k]) for k in range(30)}
    nuevo = layout_incremental(n, esqueleto, fijas, iteraciones=200, semilla=1)
    np.testing.assert_array_equal(nuevo[:30], base[:30])
    assert np.isfinite(nuevo).all()


# --- Mapa completo ---

def test_reproduccion_y_solo_traducidos_con_datos_sinteticos():
    config = cargar_config()
    config["mapa"].update({"min_textos": 2, "iteraciones": 200})
    filas = []
    for k in range(12):
        revista = f"R{k % 3}"
        filas += [(f"A{k}", revista, 1900 + k, "original"), (f"A{k}", f"R{(k + 1) % 3}", 1901 + k, "reproduccion"),
                  (f"A{k}", revista, 1902 + k, "desconocido")]
    filas += [("Extranjero", "R0", 1905, "traduccion"), ("Extranjero", "R1", 1906, "traduccion")]
    mapa = construir_mapa(_corpus(filas), config)
    coords = mapa.coordenadas.set_index("autor")
    assert mapa.exclusivos.empty   # cada autor publica en dos revistas
    assert coords.loc["Extranjero", "posicion"] == POSICION_TRADUCCION
    assert (coords.drop("Extranjero")["posicion"] == POSICION_LAYOUT).all()
    assert coords["textos_reproduccion"].sum() == 12
    assert mapa.informe["textos_por_tipo"]["reproduccion"] == 12
    assert np.isfinite(coords[["x", "y"]].to_numpy()).all()


def test_autores_exclusivos_fuera_del_layout(tmp_path):
    config = cargar_config()
    config["mapa"].update({"min_textos": 2, "iteraciones": 200})
    filas = []
    for k in range(12):
        filas += [(f"A{k}", f"R{k % 3}", 1900 + k, "original"), (f"A{k}", f"R{(k + 1) % 3}", 1901 + k, "desconocido")]
    # Exclusivos: todos sus textos de proximidad en una revista (una traducción en otra no cuenta).
    filas += [("Solo1", "R0", 1903, "original"), ("Solo1", "R0", 1904, "original"),
              ("Solo2", "R1", 1905, "desconocido"), ("Solo2", "R1", 1906, "original"), ("Solo2", "R2", 1906, "traduccion")]
    mapa = construir_mapa(_corpus(filas), config)
    assert set(mapa.exclusivos["autor"]) == {"Solo1", "Solo2"}
    assert dict(zip(mapa.exclusivos["autor"], mapa.exclusivos["revista"])) == {"Solo1": "R0", "Solo2": "R1"}
    assert not set(mapa.coordenadas["autor"]) & {"Solo1", "Solo2"}
    assert mapa.informe["autores_exclusivos"] == 2
    assert {"z_comunidad", "participacion", "rol"} <= set(mapa.coordenadas.columns)
    guardar_mapa(mapa, tmp_path)
    cargado = cargar_mapa(tmp_path)
    assert cargado.exclusivos["autor"].tolist() == mapa.exclusivos["autor"].tolist()

    # Para comparar: con excluir_exclusivos = False vuelven al layout.
    config["mapa"]["excluir_exclusivos"] = False
    assert {"Solo1", "Solo2"} <= set(construir_mapa(_corpus(filas), config).coordenadas["autor"])


def test_textos_sin_anio_quedan_fuera_del_rango():
    corpus = _corpus([("A", "R1", 1905, "original"), ("A", "R1", None, "original"), ("B", "R1", 1920, "original")])
    assert textos_en_rango(corpus, (1900, 1910)).tolist() == [True, False, False]
    assert textos_en_rango(corpus, (1800, 2000)).tolist() == [True, False, True]


def test_mapa_de_periodo(tmp_path):
    from espacio_autores.sintetico import generar_corpus_sintetico
    datos, catalogo = generar_corpus_sintetico(n_revistas=10, n_autores=500, n_comunidades=3, semilla=3)
    config = cargar_config(cambios={"mapa": {"iteraciones": 150, "min_autores_periodo": 0}})
    corpus = preparar_corpus(datos, config, catalogo)
    global_ = construir_mapa(corpus, config)
    anios = corpus["anio"].dropna()
    rango = (int(anios.quantile(0.25)), int(anios.quantile(0.75)))
    periodo = construir_mapa_periodo(corpus, config, rango, global_)
    assert periodo.informe["rango"] == list(rango)
    en_layout = periodo.coordenadas[periodo.coordenadas["posicion"] == POSICION_LAYOUT]
    # Solo autores con textos en el rango, todos presentes en el mapa global.
    autores_rango = set(corpus.loc[textos_en_rango(corpus, rango), "autor"])
    assert set(en_layout["autor"]) <= autores_rango
    assert set(en_layout["autor"]) <= set(global_.coordenadas["autor"])
    # Las posiciones son las del mapa global, sin relajar (también las de los colocados por traducción).
    globales = global_.coordenadas.set_index("autor")
    comunes = periodo.coordenadas[periodo.coordenadas["autor"].isin(globales.index)]
    assert np.allclose(globales.loc[comunes["autor"], ["x", "y"]].to_numpy(), comunes[["x", "y"]].to_numpy())
    # Con el mínimo por encima de los autores del periodo, error explicativo.
    from espacio_autores.mapa.construir import PeriodoInsuficiente
    config["mapa"]["min_autores_periodo"] = periodo.informe["autores_layout"] + 1
    with pytest.raises(PeriodoInsuficiente, match="modo global"):
        construir_mapa_periodo(corpus, config, rango, global_)
    guardar_mapa(periodo, tmp_path, f"mapa_{rango[0]}_{rango[1]}")
    assert (tmp_path / f"mapa_{rango[0]}_{rango[1]}.csv").exists()
    assert cargar_mapa(tmp_path, f"mapa_{rango[0]}_{rango[1]}").informe["rango"] == list(rango)


# Corrección por comparaciones múltiples: salida de backbone_from_projection(B2, model = "sdsm",
# alpha = 0.05, mtc = "fdr" / "holm") del paquete de R (v3.0.4); sin corrección, 161 aristas.
FILAS_MTC = [
    "100110000000100010000000100000001000100010000001100010001000",
    "100001000100010000000000010001000100000001000100010000000100",
    "001000100000000000000010000000100010001000100010001100000010",
    "000100010001000000000001000100010001000100010001000100010001",
    "100011000000000010000000000010000000100010001000100000001000",
    "000100000110000011000100000001000100000001000000110001000100",
    "001000110000001000100010001000100000000000100000001000100000",
    "000000010001000000010001000000010011000000010001010100000001",
    "100010011000000010001000000000001000100010001000100010001000",
    "010001000100000000000000000001000100000000000000010001000100",
    "001000100010001000000010001000000010000000100100001000000010",
    "000100010000000100000001000100000001000100010000000000010001",
    "100001001000100010001000100010001000000010001000100010001000",
    "010001000100010001000000010001000100010001000100010001010000",
    "001000001010001000100010000000100010000000000110000000100011",
    "000100000001000100010001000100000001000010000000000000010001",
    "100010001000000010000000100010000001000001001000000000001000",
    "010001000000010001000100000001000000000001000100010011000000",
    "011010100010001000100000001000010010001000100000001000100000",
    "000100010001000000000000000100010000000000100001000100010000",
    "000010001000100010001000000010001000100010000000000000001000",
    "010001000100000001000000010001000100010001000100010001010100",
    "001000000010001001000010001000100010001000000000001010100000",
    "000100010000000100010001001100010001000100010001000100110000",
    "000010000000100000000000100010001000100100001000100010001000",
    "010000000000010000000000000001000000000011000100010000000100",
    "000000100010001000100010000000100010001010000010001000100010",
    "000100010001000100010001001000010000000000010001000100010001",
    "100010001000100011100000100010001010000010001000000000001000",
    "010101000100010001000100110001000100010001000100000001000100",
    "001000001010001000100010001000100000001000100010001000100010",
    "100100000001000000010001000100000001000000010000000100010101",
    "000000001000100000011000010010001000100010000000100000100000",
    "000000000100010000000100010000000000010001000101100001000100",
    "001100100000001000100010000000100000011000100010001000100010",
    "000100010001000100000001000000000000000000010000000100010001",
    "000000001010100000000000100010001000100010001000000010001000",
    "010001000100010001000100010001000000010000000100010001000100",
    "000000100001000000100010000000100010000000000110001000100010",
    "000100000001000100010001000100000001000100000000000100000001",
]
ARISTAS_R_FDR = [
    (0, 4), (0, 8), (0, 12), (0, 20), (0, 24), (1, 9), (1, 13), (1, 21), (1, 25), (1, 29), (1, 37), (2, 10), (2, 26),
    (2, 30), (2, 34), (2, 38), (3, 7), (3, 11), (3, 15), (3, 19), (3, 23), (3, 27), (3, 31), (3, 35), (3, 39),
    (4, 8), (4, 12), (4, 16), (4, 20), (4, 28), (5, 9), (5, 29), (6, 10), (6, 18), (6, 22), (6, 30), (6, 34),
    (7, 27), (8, 12), (8, 20), (9, 13), (9, 21), (9, 29), (9, 37), (10, 18), (10, 22), (10, 30), (11, 15), (11, 23),
    (11, 27), (11, 31), (11, 35), (11, 39), (12, 16), (12, 20), (12, 24), (12, 28), (12, 36), (13, 17), (13, 21),
    (13, 29), (13, 37), (14, 26), (14, 30), (14, 38), (15, 27), (15, 31), (15, 35), (15, 39), (16, 28), (17, 21),
    (17, 25), (17, 29), (17, 37), (18, 22), (18, 30), (19, 23), (19, 27), (20, 28), (20, 32), (20, 36), (21, 29),
    (21, 37), (22, 26), (22, 30), (23, 27), (23, 35), (23, 39), (24, 36), (25, 37), (26, 30), (26, 34), (26, 38),
    (27, 31), (27, 35), (27, 39), (28, 36), (29, 33), (29, 37), (30, 34), (31, 35), (31, 39), (33, 37), (34, 38),
    (35, 39),
]
ARISTAS_R_HOLM = [
    (3, 11), (13, 21), (13, 37), (15, 39), (21, 37), (27, 35), (29, 37),
]


def test_corregir_pvalores_como_p_adjust_de_r():
    from espacio_autores.mapa.esqueleto import corregir_pvalores
    p = [0.001, 0.02, 0.02, 0.04, 0.3, 0.3, 0.9]
    # p.adjust(p, "BH", n = 12) y p.adjust(p, "holm", n = 12) en R
    np.testing.assert_allclose(corregir_pvalores(p, 12, "fdr"), [0.012, 0.08, 0.08, 0.12, 0.6, 0.6, 1.0])
    np.testing.assert_allclose(corregir_pvalores(p, 12, "holm"), [0.012, 0.22, 0.22, 0.36, 1.0, 1.0, 1.0])
    np.testing.assert_allclose(corregir_pvalores(p, 12, "ninguna"), p)
    # Permutar no cambia el valor de cada prueba (empates incluidos).
    orden = [6, 2, 0, 5, 1, 4, 3]
    np.testing.assert_allclose(corregir_pvalores(np.array(p)[orden], 12, "fdr"), corregir_pvalores(p, 12, "fdr")[orden])


@pytest.mark.parametrize("correccion, esperadas", [("fdr", ARISTAS_R_FDR), ("holm", ARISTAS_R_HOLM)])
def test_sdsm_con_correccion_coincide_con_r(correccion, esperadas):
    from scipy import sparse
    presencia = sparse.csr_matrix(np.array([[int(c) for c in fila] for fila in FILAS_MTC]))
    pares = calcular_proximidad(presencia, "newman")
    esqueleto, info = construir_esqueleto(pares, presencia.shape[0], "sdsm", 0.05, presencia, correccion=correccion)
    metodo = esqueleto[esqueleto["en_metodo"]]
    assert sorted(zip(metodo["i"].tolist(), metodo["j"].tolist())) == esperadas
    assert info["correccion"] == correccion
    sin, _ = construir_esqueleto(pares, presencia.shape[0], "sdsm", 0.05, presencia, correccion="ninguna")
    assert int(sin["en_metodo"].sum()) == 161


def test_estabilidad_de_resoluciones():
    from espacio_autores.sintetico import generar_corpus_sintetico
    from espacio_autores.validacion import describir_particion, estabilidad_resoluciones
    datos, catalogo = generar_corpus_sintetico(n_revistas=10, n_autores=400, n_comunidades=3, semilla=2)
    config = cargar_config()
    corpus = preparar_corpus(datos, config, catalogo)
    tabla, particiones, red = estabilidad_resoluciones(corpus, config, [0.5, 1.0], n_semillas=4)
    assert list(tabla["resolucion"]) == [0.5, 1.0]
    assert ((tabla["estabilidad_nmi"] > 0) & (tabla["estabilidad_nmi"] <= 1)).all()
    assert (tabla["comunidades_min"] <= tabla["comunidades"]).all() and (tabla["comunidades"] <= tabla["comunidades_max"]).all()
    descripcion = describir_particion(corpus, red["autores_layout"], particiones[1.0], n=3)
    assert descripcion["autores"].sum() == len(red["autores_layout"])
    assert (descripcion["revistas_principales"].str.count(";") <= 2).all()


def test_carpeta_por_huella_y_adopcion_del_mapa_comun(tmp_path):
    from espacio_autores.mapa.construir import adoptar_mapa_existente, carpeta_por_huella, existe_mapa, huella_corpus
    from espacio_autores.sintetico import generar_corpus_sintetico
    config = cargar_config(cambios={"mapa": {"iteraciones": 100}})
    corpus_a = preparar_corpus(generar_corpus_sintetico(n_revistas=8, n_autores=300, n_comunidades=2, semilla=1)[0], config)
    corpus_b = preparar_corpus(generar_corpus_sintetico(n_revistas=8, n_autores=300, n_comunidades=2, semilla=2)[0], config)
    huella_a, huella_b = huella_corpus(corpus_a), huella_corpus(corpus_b)
    assert huella_a != huella_b
    assert carpeta_por_huella(str(tmp_path), huella_a) != carpeta_por_huella(str(tmp_path), huella_b)
    # Carpeta común antigua con el mapa del corpus A y nombres de comunidad.
    comun = tmp_path / "mapa"
    guardar_mapa(construir_mapa(corpus_a, config), str(comun))
    (comun / "comunidades.yaml").write_text("C1: Uno\n", encoding="utf-8")
    assert not list(comun.glob("*.tmp"))   # escritura atómica: no quedan temporales
    destino_a = carpeta_por_huella(str(tmp_path), huella_a)
    destino_b = carpeta_por_huella(str(tmp_path), huella_b)
    assert not adoptar_mapa_existente(str(comun), destino_b, huella_b)   # otro corpus: no se copia
    assert not existe_mapa(destino_b)
    assert adoptar_mapa_existente(str(comun), destino_a, huella_a)
    assert existe_mapa(destino_a) and os.path.exists(os.path.join(destino_a, "comunidades.yaml"))
    assert cargar_mapa(destino_a).informe["huella_corpus"] == huella_a
    assert not adoptar_mapa_existente(str(comun), destino_a, huella_a)   # ya tiene mapa: no se sobrescribe
