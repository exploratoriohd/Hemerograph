# -*- coding: utf-8 -*-
"""
Presencia de autores en un grupo de textos (revista, lugar, década...).

- Presencia significativa, análoga al RCA de Balassa / Product Space:
      RCA = (textos del autor en el grupo / textos del grupo)
          / (textos del autor en el corpus / textos del corpus)
  Encendido si RCA >= 1. Con un filtro de tipo (original / traducción), los
  cuatro conteos se restringen a ese tipo.
- Presencia simple: encendido si tiene al menos un texto en el grupo.
- Forma del marcador según los tipos de texto del autor en el grupo.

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


def presencia_en_grupo(corpus, mascara_grupo, tipos, modo="rca"):
    """
    Args:
        corpus (pd.DataFrame): textos (salida de `preparar_corpus`).
        mascara_grupo (pd.Series[bool]): textos que forman el grupo.
        tipos (tuple): tipos de texto considerados (filtro de la selección).
        modo (str): "rca" (presencia significativa) o "simple".

    Returns:
        pd.DataFrame: una fila por autor con algún texto en el grupo:
            autor, textos_grupo, textos_corpus, rca, encendido, forma.
    """
    del_tipo = corpus["tipo_texto"].isin(tipos)
    grupo = corpus[mascara_grupo & del_tipo]
    if grupo.empty:
        return pd.DataFrame(columns=["autor", "textos_grupo", "textos_corpus", "rca", "encendido", "forma"])

    total_corpus = int(del_tipo.sum())
    total_grupo = len(grupo)
    en_grupo = grupo.groupby("autor").size()
    en_corpus = corpus[del_tipo].groupby("autor").size().reindex(en_grupo.index)
    rca = (en_grupo / total_grupo) / (en_corpus / total_corpus)

    tabla = pd.DataFrame({
        "autor": en_grupo.index,
        "textos_grupo": en_grupo.values.astype(int),
        "textos_corpus": en_corpus.values.astype(int),
        "rca": np.round(rca.values, 6),
    })
    tabla["encendido"] = tabla["rca"] >= 1 if modo == "rca" else True
    tabla["forma"] = tabla["autor"].map(formas_por_autor(grupo))
    return tabla.sort_values(["textos_grupo", "autor"], ascending=[False, True], kind="mergesort").reset_index(drop=True)


def resumen_tipos_grupo(corpus, mascara_grupo):
    """Nº de textos por tipo en el grupo (sin filtro de tipo), para los pies de figura."""
    from espacio_autores.datos import TIPOS_TEXTO
    conteo = corpus.loc[mascara_grupo, "tipo_texto"].value_counts()
    return {tipo: int(conteo.get(tipo, 0)) for tipo in TIPOS_TEXTO}
