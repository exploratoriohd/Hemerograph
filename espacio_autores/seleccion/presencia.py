# -*- coding: utf-8 -*-
"""
Presencia de autores en un grupo de textos (revista, lugar, rango de años...).

Criterios (`modo`):
- "minimo" (por defecto): al menos N textos en el grupo (N = 2).
- "caracteristico": al menos N textos en el grupo y al menos una proporción P
  (1/3) de sus textos en el grupo. Es el autor característico: no solo
  publica allí, sino que una parte sustancial de su obra en el corpus está
  allí. En los otros modos se marca igualmente (`caracteristico`), y las
  vistas lo dibujan con el color pleno de su comunidad y al resto de
  encendidos con el mismo color más claro.
- "simple": al menos un texto en el grupo.

La proporción se calcula sobre los textos del autor en la `referencia`: todo
el corpus o, con un filtro de años, solo los textos del rango. Con un filtro
de tipo (original / traducción) todos los conteos se restringen a ese tipo.

El RCA de Balassa (proporción del autor en el grupo / su proporción en el
corpus) se conserva como dato para el tooltip, no como criterio: con decenas
de revistas, cada una pesa poco en el corpus y casi cualquier autor presente
tiene RCA >= 1.

Forma del marcador según los tipos de texto del autor en el grupo.

Funciones puras, sin `st.*`.
"""
import numpy as np
import pandas as pd

# Forma de cada autor encendido según los tipos de sus textos en la selección.
FORMA_ORIGINAL = "original"          # círculo relleno
FORMA_TRADUCCION = "traduccion"      # anillo
FORMA_AMBOS = "ambos"                # relleno con anillo exterior
FORMA_DESCONOCIDO = "desconocido"    # punto gris pequeño
FORMA_REPRODUCCION = "reproduccion"  # rombo (reservado)
FORMA_TRADUCTOR = "traductor"        # cuadrado: traductor fuera del mapa (solo mediadores)
FORMAS = (FORMA_ORIGINAL, FORMA_AMBOS, FORMA_TRADUCCION, FORMA_REPRODUCCION, FORMA_DESCONOCIDO, FORMA_TRADUCTOR)


def forma_por_tipos(tipos):
    """Forma de marcador para un conjunto de tipos de texto."""
    tipos = set(tipos)
    if "original" in tipos and "traduccion" in tipos:
        return FORMA_AMBOS
    if "original" in tipos:
        return FORMA_ORIGINAL
    if "traduccion" in tipos:
        return FORMA_TRADUCCION
    if "reproduccion" in tipos:
        return FORMA_REPRODUCCION
    return FORMA_DESCONOCIDO


def formas_por_autor(textos_grupo):
    """Serie autor -> forma, a partir de los textos del grupo."""
    return textos_grupo.groupby("autor")["tipo_texto"].agg(forma_por_tipos)


MODOS_PRESENCIA = ("minimo", "caracteristico", "simple")
COLUMNAS_PRESENCIA = ["autor", "textos_grupo", "textos_referencia", "proporcion", "rca", "caracteristico", "encendido", "forma"]


def presencia_en_grupo(corpus, mascara_grupo, tipos, modo="minimo", min_textos=2, proporcion=1 / 3, mascara_referencia=None):
    """
    Args:
        corpus (pd.DataFrame): textos (salida de `preparar_corpus`).
        mascara_grupo (pd.Series[bool]): textos que forman el grupo (ya
            restringidos al rango de años, si lo hay).
        tipos (tuple): tipos de texto considerados (filtro de la selección).
        modo (str): uno de `MODOS_PRESENCIA`.
        min_textos (int): N.
        proporcion (float): P.
        mascara_referencia (pd.Series[bool]): textos sobre los que se calcula
            la proporción (y el RCA). Por defecto, todo el corpus.

    Returns:
        pd.DataFrame: una fila por autor con algún texto en el grupo, columnas
        `COLUMNAS_PRESENCIA`, ordenada por textos en el grupo.
    """
    if modo not in MODOS_PRESENCIA:
        raise ValueError(f"Criterio de presencia desconocido: {modo!r}. Opciones: {MODOS_PRESENCIA}")
    del_tipo = corpus["tipo_texto"].isin(tipos)
    referencia = del_tipo if mascara_referencia is None else (del_tipo & mascara_referencia)
    grupo = corpus[mascara_grupo & referencia]
    if grupo.empty:
        return pd.DataFrame(columns=COLUMNAS_PRESENCIA)

    total_referencia = int(referencia.sum())
    en_grupo = grupo.groupby("autor").size()
    en_referencia = corpus[referencia].groupby("autor").size().reindex(en_grupo.index)
    parte = en_grupo / en_referencia
    rca = parte / (len(grupo) / total_referencia)

    tabla = pd.DataFrame({
        "autor": en_grupo.index,
        "textos_grupo": en_grupo.values.astype(int),
        "textos_referencia": en_referencia.values.astype(int),
        "proporcion": np.round(parte.values, 6),
        "rca": np.round(rca.values, 6),
    })
    # Sobre la proporción sin redondear y con tolerancia: 1 de 3 textos debe contar como 1/3.
    tabla["caracteristico"] = (tabla["textos_grupo"] >= min_textos) & (parte.values >= proporcion - 1e-9)
    if modo == "minimo":
        tabla["encendido"] = tabla["textos_grupo"] >= min_textos
    elif modo == "caracteristico":
        tabla["encendido"] = tabla["caracteristico"]
    else:
        tabla["encendido"] = True
    tabla["forma"] = tabla["autor"].map(formas_por_autor(grupo))
    return tabla.sort_values(["textos_grupo", "autor"], ascending=[False, True], kind="mergesort").reset_index(drop=True)


def resumen_tipos_grupo(corpus, mascara_grupo):
    """Nº de textos por tipo en el grupo (sin filtro de tipo), para los pies de figura."""
    from espacio_autores.datos import TIPOS_TEXTO
    conteo = corpus.loc[mascara_grupo, "tipo_texto"].value_counts()
    return {tipo: int(conteo.get(tipo, 0)) for tipo in TIPOS_TEXTO}
