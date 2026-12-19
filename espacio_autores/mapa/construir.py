# -*- coding: utf-8 -*-
"""
Construcción del mapa de fondo, de una vez, con todo el corpus.

`construir_mapa` encadena: tabla de autores -> presencia -> proximidad ->
esqueleto -> layout -> comunidades -> métricas, y coloca aparte (sin que
influyan en el layout) a los autores que solo entran por traducciones.

`guardar_mapa` escribe `mapa_coordenadas.csv`, `mapa_aristas.csv` y
`mapa_informe.json`; todo lo demás (figuras y web) lee esos archivos con
`cargar_mapa` y nunca recalcula posiciones.

Funciones puras, sin `st.*`.
"""
import hashlib
import json
import os
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from espacio_autores.datos import TIPOS_TEXTO, resumen_tipos, tipos_para_proximidad
from espacio_autores.mapa.comunidades import detectar_comunidades, grafo_ponderado, metricas_nodos
from espacio_autores.mapa.esqueleto import construir_esqueleto
from espacio_autores.mapa.layout import calcular_layout, layout_incremental
from espacio_autores.mapa.proximidad import calcular_proximidad, matriz_presencia

ARCHIVO_COORDENADAS = "mapa_coordenadas.csv"
ARCHIVO_ARISTAS = "mapa_aristas.csv"
ARCHIVO_INFORME = "mapa_informe.json"

# Valores de la columna `posicion` de mapa_coordenadas.csv.
POSICION_LAYOUT = "layout"          # entra en el cálculo del layout
POSICION_TRADUCCION = "traduccion"  # colocado en el centro de gravedad de las revistas que lo traducen


@dataclass
class ResultadoMapa:
    coordenadas: pd.DataFrame
    aristas: pd.DataFrame
    informe: dict = field(default_factory=dict)


def tabla_autores(corpus):
    """Una fila por autor del corpus (todos, entren o no en el mapa), con conteos por tipo y años."""
    por_tipo = corpus.pivot_table(index="autor", columns="tipo_texto", values="revista", aggfunc="size", fill_value=0)
    for tipo in TIPOS_TEXTO:
        if tipo not in por_tipo.columns:
            por_tipo[tipo] = 0
    tabla = pd.DataFrame(index=por_tipo.index.sort_values())
    tabla["textos"] = por_tipo[list(TIPOS_TEXTO)].sum(axis=1)
    for tipo in TIPOS_TEXTO:
        tabla[f"textos_{tipo}"] = por_tipo[tipo]
    agrupado = corpus.groupby("autor")
    tabla["n_revistas"] = agrupado["revista"].nunique()
    tabla["anio_min"] = agrupado["anio"].min()
    tabla["anio_max"] = agrupado["anio"].max()
    tabla["decada_primera"] = (tabla["anio_min"] // 10 * 10).astype("Int64")
    tabla["pais_autor"] = agrupado["pais_autor"].first()
    return tabla.reset_index().rename(columns={"index": "autor"})


def _colocar_por_traduccion(corpus, autores_layout, posiciones, autores_traducidos, semilla):
    """
    Posición de cada autor traducido = media (ponderada por nº de traducciones)
    de los centros de gravedad de las revistas que lo traducen. El centro de
    una revista es la media de sus autores del layout, ponderada por textos.
    """
    pos_autor = pd.DataFrame(posiciones, index=autores_layout, columns=["x", "y"])
    presentes = corpus[corpus["autor"].isin(pos_autor.index)]
    pesos = presentes.groupby(["revista", "autor"]).size().rename("w").reset_index()
    pesos = pesos.join(pos_autor, on="autor")
    centros = pesos.groupby("revista").apply(
        lambda g: pd.Series({"x": np.average(g["x"], weights=g["w"]), "y": np.average(g["y"], weights=g["w"])}),
        include_groups=False,
    )

    traducciones = corpus[(corpus["tipo_texto"] == "traduccion") & corpus["autor"].isin(autores_traducidos)]
    conteo = traducciones.groupby(["autor", "revista"]).size().rename("w").reset_index().join(centros, on="revista").dropna(subset=["x"])
    generador = np.random.default_rng(semilla)
    resultado = {}
    for autor in sorted(autores_traducidos):
        filas = conteo[conteo["autor"] == autor]
        if filas.empty:
            continue  # ninguna revista que lo traduzca tiene autores en el mapa
        x = np.average(filas["x"], weights=filas["w"])
        y = np.average(filas["y"], weights=filas["w"])
        resultado[autor] = (x + generador.normal(0, 0.012), y + generador.normal(0, 0.012))
    return resultado


def _comunidades_heredadas(n_nodos, esqueleto, membresia_previa):
    """Conserva las etiquetas previas; cada nodo nuevo toma la comunidad con más fuerza entre sus vecinos."""
    membresia = np.array(membresia_previa, dtype=float)
    for _ in range(n_nodos):  # propagación hasta que no queden huecos alcanzables
        faltan = np.flatnonzero(np.isnan(membresia))
        if len(faltan) == 0:
            break
        cambios = 0
        for indice in faltan:
            aristas = esqueleto[(esqueleto["i"] == indice) | (esqueleto["j"] == indice)]
            vecinos = np.where(aristas["i"] == indice, aristas["j"], aristas["i"])
            etiquetas = membresia[vecinos]
            validas = ~np.isnan(etiquetas)
            if validas.any():
                fuerza = pd.Series(aristas["proximidad"].values[validas]).groupby(etiquetas[validas]).sum()
                membresia[indice] = fuerza.sort_index().idxmax()
                cambios += 1
        if cambios == 0:
            break
    siguiente = np.nanmax(membresia) + 1 if np.isfinite(membresia).any() else 0
    membresia[np.isnan(membresia)] = siguiente
    return membresia.astype(int)


def red_de_proximidad(corpus, config):
    """
    Autores que entran en el layout (>= `min_textos` textos de los tipos que
    cuentan para la proximidad) y proximidad entre todos sus pares.

    Returns:
        dict: autores (tabla de todos), en_layout (máscara), autores_layout
              (lista, define los índices i/j), proximidad, unidades.
    """
    cfg = config["mapa"]
    tipos = tipos_para_proximidad(cfg["textos_proximidad"])
    autores = tabla_autores(corpus)
    en_layout = autores[[f"textos_{t}" for t in tipos]].sum(axis=1) >= cfg["min_textos"]
    autores_layout = autores.loc[en_layout, "autor"].tolist()
    presencia, unidades = matriz_presencia(corpus[corpus["tipo_texto"].isin(tipos)], autores_layout, cfg["unidad"])
    return {
        "autores": autores, "en_layout": en_layout, "autores_layout": autores_layout,
        "proximidad": calcular_proximidad(presencia, cfg["medida"]), "unidades": unidades,
    }


def construir_mapa(corpus, config, mapa_previo=None):
    """
    Construye el mapa de fondo.

    Args:
        corpus (pd.DataFrame): Salida de `espacio_autores.datos.preparar_corpus`.
        config (dict): Configuración completa (se usa la sección `mapa`).
        mapa_previo (pd.DataFrame): `mapa_coordenadas.csv` de una ejecución
            anterior. Si se da, sus autores conservan posición y comunidad y
            solo se colocan los nuevos (modo incremental).

    Returns:
        ResultadoMapa
    """
    cfg = config["mapa"]
    red = red_de_proximidad(corpus, config)
    autores, en_layout, autores_layout, proximidad, unidades = (
        red["autores"], red["en_layout"], red["autores_layout"], red["proximidad"], red["unidades"],
    )
    n_nodos = len(autores_layout)
    esqueleto = construir_esqueleto(proximidad, n_nodos, cfg["umbral"], cfg["max_vecinos"])

    previas = {}
    if mapa_previo is not None and not mapa_previo.empty:
        anteriores = mapa_previo[mapa_previo["posicion"] == POSICION_LAYOUT].set_index("autor")
        indice = {a: k for k, a in enumerate(autores_layout)}
        previas = {indice[a]: (fila["x"], fila["y"]) for a, fila in anteriores.iterrows() if a in indice}

    if previas:
        posiciones = layout_incremental(n_nodos, esqueleto, previas, iteraciones=min(cfg["iteraciones"], 1000), semilla=cfg["semilla"])
        membresia_previa = np.full(n_nodos, np.nan)
        etiquetas_previas = mapa_previo.set_index("autor")["comunidad"]
        for k, autor in enumerate(autores_layout):
            if k in previas:
                membresia_previa[k] = etiquetas_previas[autor]
        membresia = _comunidades_heredadas(n_nodos, esqueleto, membresia_previa)
        grafo = grafo_ponderado(n_nodos, esqueleto)
        modularidad = float(grafo.modularity(membresia.tolist(), weights="weight")) if grafo.ecount() else 0.0
    else:
        posiciones = calcular_layout(n_nodos, esqueleto, cfg["layout"], cfg["iteraciones"], cfg["semilla"])
        red_comunidades = esqueleto if cfg["red_comunidades"] == "esqueleto" else proximidad
        membresia, modularidad = detectar_comunidades(n_nodos, red_comunidades, cfg["comunidades"], cfg["semilla"], cfg["resolucion"])

    metricas = metricas_nodos(n_nodos, esqueleto, membresia)

    coordenadas = autores.loc[en_layout].reset_index(drop=True)
    coordenadas["x"], coordenadas["y"] = posiciones[:, 0], posiciones[:, 1]
    coordenadas["comunidad"] = membresia
    coordenadas["posicion"] = POSICION_LAYOUT
    coordenadas = pd.concat([coordenadas, metricas], axis=1)

    # Autores que no entran en el layout pero tienen suficientes traducciones.
    candidatos = autores.loc[~en_layout & (autores["textos_traduccion"] >= cfg["min_textos"]), "autor"].tolist()
    colocados = _colocar_por_traduccion(corpus, autores_layout, posiciones, candidatos, cfg["semilla"]) if n_nodos else {}
    if colocados:
        extra = autores[autores["autor"].isin(colocados)].reset_index(drop=True)
        extra["x"] = [colocados[a][0] for a in extra["autor"]]
        extra["y"] = [colocados[a][1] for a in extra["autor"]]
        # Comunidad del nodo del layout más cercano (solo a efectos de color).
        distancias = (extra["x"].values[:, None] - posiciones[None, :, 0]) ** 2 + (extra["y"].values[:, None] - posiciones[None, :, 1]) ** 2
        extra["comunidad"] = membresia[np.argmin(distancias, axis=1)]
        extra["posicion"] = POSICION_TRADUCCION
        for col in ("grado", "fuerza", "intermediacion", "participacion"):
            extra[col] = 0
        coordenadas = pd.concat([coordenadas, extra[coordenadas.columns]], ignore_index=True)

    coordenadas["x"] = coordenadas["x"].round(6)
    coordenadas["y"] = coordenadas["y"].round(6)
    columnas = ["autor", "x", "y", "comunidad", "posicion", "textos"] + [f"textos_{t}" for t in TIPOS_TEXTO] + [
        "n_revistas", "anio_min", "anio_max", "decada_primera", "pais_autor",
        "grado", "fuerza", "intermediacion", "participacion",
    ]
    coordenadas = coordenadas[columnas]

    aristas = esqueleto.copy()
    aristas.insert(0, "autor_j", [autores_layout[j] for j in aristas["j"]])
    aristas.insert(0, "autor_i", [autores_layout[i] for i in aristas["i"]])
    aristas = aristas.drop(columns=["i", "j"])
    aristas["proximidad"] = aristas["proximidad"].round(6)

    informe = _informe(corpus, config, autores, coordenadas, esqueleto, proximidad, n_nodos, modularidad, membresia, unidades, bool(previas))
    return ResultadoMapa(coordenadas=coordenadas, aristas=aristas, informe=informe)


def huella_corpus(corpus):
    """Resumen estable del corpus (autor, revista, tipo y nº de textos), para saber si un mapa guardado sigue valiendo."""
    conteo = corpus.groupby(["autor", "revista", "tipo_texto"]).size().reset_index(name="n")
    texto = conteo.sort_values(["autor", "revista", "tipo_texto"]).to_csv(index=False, lineterminator="\n")
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()[:16]


def _componentes(n_nodos, esqueleto):
    grafo = grafo_ponderado(n_nodos, esqueleto)
    return len(grafo.connected_components()) if n_nodos else 0


def describir_comunidades(corpus, coordenadas, n_revistas=3):
    """Para cada comunidad: tamaño, revistas con más textos de sus autores, país más frecuente, década mediana."""
    filas = []
    en_mapa = coordenadas[coordenadas["posicion"] == POSICION_LAYOUT]
    comunidad_de = en_mapa.set_index("autor")["comunidad"]
    textos = corpus[corpus["autor"].isin(comunidad_de.index)].assign(comunidad=lambda d: d["autor"].map(comunidad_de))
    for comunidad, grupo in en_mapa.groupby("comunidad"):
        sus_textos = textos[textos["comunidad"] == comunidad]
        revistas = sus_textos["revista"].value_counts()
        revistas = revistas.sort_index().sort_values(ascending=False, kind="mergesort").head(n_revistas)
        paises = grupo["pais_autor"].dropna().value_counts()
        filas.append({
            "comunidad": int(comunidad),
            "autores": int(len(grupo)),
            "revistas_principales": [f"{r} ({n})" for r, n in revistas.items()],
            "pais_principal": (sorted(paises[paises == paises.max()].index)[0] if not paises.empty else None),
            "decada_mediana": (int(grupo["decada_primera"].dropna().median() // 10 * 10) if grupo["decada_primera"].notna().any() else None),
        })
    return filas


def _informe(corpus, config, autores, coordenadas, esqueleto, proximidad, n_nodos, modularidad, membresia, unidades, incremental):
    tamanos = pd.Series(membresia).value_counts().sort_index()
    return {
        "parametros": dict(config["mapa"]),
        "huella_corpus": huella_corpus(corpus),
        "incremental": incremental,
        "textos_por_tipo": resumen_tipos(corpus),
        "autores_corpus": int(len(autores)),
        "autores_layout": int(n_nodos),
        "autores_colocados_por_traduccion": int((coordenadas["posicion"] == POSICION_TRADUCCION).sum()),
        "autores_fuera_del_mapa": int(len(autores) - len(coordenadas)),
        "unidades_copresencia": int(len(unidades)),
        "pares_con_proximidad": int(len(proximidad)),
        "aristas_esqueleto": int(len(esqueleto)),
        "aristas_arbol": int(esqueleto["en_arbol"].sum()) if len(esqueleto) else 0,
        "componentes_esqueleto": int(_componentes(n_nodos, esqueleto)),
        "grado_medio": round(2 * len(esqueleto) / n_nodos, 3) if n_nodos else 0,
        "modularidad_Q": round(modularidad, 4),
        "n_comunidades": int(len(tamanos)),
        "tamanos_comunidades": [int(v) for v in tamanos.values],
        "comunidades": describir_comunidades(corpus, coordenadas),
    }


def guardar_mapa(resultado, carpeta):
    """Escribe los tres archivos del mapa de forma determinista (sin marcas de tiempo)."""
    os.makedirs(carpeta, exist_ok=True)
    resultado.coordenadas.to_csv(os.path.join(carpeta, ARCHIVO_COORDENADAS), index=False, encoding="utf-8", lineterminator="\n")
    resultado.aristas.to_csv(os.path.join(carpeta, ARCHIVO_ARISTAS), index=False, encoding="utf-8", lineterminator="\n")
    with open(os.path.join(carpeta, ARCHIVO_INFORME), "w", encoding="utf-8", newline="\n") as archivo:
        json.dump(resultado.informe, archivo, ensure_ascii=False, indent=2, sort_keys=True, default=_a_json)


def _a_json(valor):
    if isinstance(valor, (np.integer,)):
        return int(valor)
    if isinstance(valor, (np.floating,)):
        return float(valor)
    return str(valor)


def cargar_mapa(carpeta):
    """Lee el mapa guardado por `guardar_mapa`."""
    coordenadas = pd.read_csv(os.path.join(carpeta, ARCHIVO_COORDENADAS), encoding="utf-8", dtype={"pais_autor": "string"})
    for col in ("anio_min", "anio_max", "decada_primera"):
        coordenadas[col] = coordenadas[col].astype("Int64")
    aristas = pd.read_csv(os.path.join(carpeta, ARCHIVO_ARISTAS), encoding="utf-8")
    ruta_informe = os.path.join(carpeta, ARCHIVO_INFORME)
    informe = {}
    if os.path.exists(ruta_informe):
        with open(ruta_informe, encoding="utf-8") as archivo:
            informe = json.load(archivo)
    return ResultadoMapa(coordenadas=coordenadas, aristas=aristas, informe=informe)
