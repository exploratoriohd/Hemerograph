# -*- coding: utf-8 -*-
"""
Construcción del mapa de fondo, de una vez, con todo el corpus.

`construir_mapa` encadena: tabla de autores -> autores exclusivos (fuera) ->
proyección ponderada (Newman) -> esqueleto (SDSM) -> layout -> comunidades ->
métricas y roles de Guimerà–Amaral, y coloca aparte (sin que influyan en el
layout) a los autores que solo entran por traducciones.

Autores exclusivos: los que tienen todos sus textos de proximidad en una sola
revista. No aportan información sobre la cercanía entre revistas o autores
(solo pueden colgar de su revista) y en el layout formaban rejillas y
"dientes de león" alrededor de un autor puente. Se guardan aparte
(`mapa_exclusivos.csv`) y las vistas los representan a través de su revista.

`guardar_mapa` escribe `mapa_coordenadas.csv`, `mapa_aristas.csv`,
`mapa_exclusivos.csv` y `mapa_informe.json`; todo lo demás (figuras y web)
lee esos archivos con `cargar_mapa` y nunca recalcula posiciones.

`construir_mapa_periodo` (modo de rango "periodo") repite el cálculo solo con
los textos de un rango de años, con las posiciones del mapa global (sin relajar).

Funciones puras, sin `st.*`.
"""
import hashlib
import json
import os
import shutil
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from espacio_autores.datos import TIPOS_TEXTO, resumen_tipos, tipos_para_proximidad
from espacio_autores.mapa.comunidades import (
    alinear_comunidades, detectar_comunidades, grafo_ponderado, metricas_nodos, roles_guimera_amaral,
)
from espacio_autores.mapa.esqueleto import construir_esqueleto
from espacio_autores.mapa.layout import calcular_layout, layout_incremental
from espacio_autores.mapa.proximidad import calcular_proximidad, matriz_presencia

ARCHIVO_COORDENADAS = "mapa_coordenadas.csv"
ARCHIVO_ARISTAS = "mapa_aristas.csv"
ARCHIVO_INFORME = "mapa_informe.json"
ARCHIVO_EXCLUSIVOS = "mapa_exclusivos.csv"

# Valores de la columna `posicion` de mapa_coordenadas.csv.
POSICION_LAYOUT = "layout"          # entra en el cálculo del layout
POSICION_TRADUCCION = "traduccion"  # colocado en el centro de gravedad de las revistas que lo traducen


COLUMNAS_EXCLUSIVOS = ["autor", "revista", "textos", "textos_proximidad", "anio_min", "anio_max", "pais_autor"]


@dataclass
class ResultadoMapa:
    coordenadas: pd.DataFrame
    aristas: pd.DataFrame
    informe: dict = field(default_factory=dict)
    exclusivos: pd.DataFrame = field(default_factory=lambda: pd.DataFrame(columns=COLUMNAS_EXCLUSIVOS))


def archivos_mapa(prefijo=None):
    """Nombres de los archivos de un mapa. Sin prefijo, los del mapa global; con prefijo ("mapa_1906_1915"), los de un periodo."""
    if prefijo is None:
        return {"coordenadas": ARCHIVO_COORDENADAS, "aristas": ARCHIVO_ARISTAS, "informe": ARCHIVO_INFORME,
                "exclusivos": ARCHIVO_EXCLUSIVOS}
    return {"coordenadas": f"{prefijo}.csv", "aristas": f"{prefijo}_aristas.csv", "informe": f"{prefijo}_informe.json",
            "exclusivos": f"{prefijo}_exclusivos.csv"}


def prefijo_periodo(rango):
    return f"mapa_{int(rango[0])}_{int(rango[1])}"


def textos_en_rango(corpus, rango):
    """Máscara de los textos con año dentro de `rango` (inclusive). Los textos sin año quedan siempre fuera."""
    anios = corpus["anio"]
    return (anios.notna() & (anios >= int(rango[0])) & (anios <= int(rango[1]))).fillna(False).astype(bool)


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


def autores_exclusivos(corpus, tipos):
    """
    Revista única de cada autor cuyos textos de los `tipos` dados están todos
    en una sola revista.

    Returns:
        pd.Series: autor -> revista (solo los exclusivos).
    """
    del_tipo = corpus[corpus["tipo_texto"].isin(tipos)]
    revistas = del_tipo.groupby("autor")["revista"].agg(["nunique", "first"])
    return revistas.loc[revistas["nunique"] == 1, "first"].rename("revista")


def red_de_proximidad(corpus, config):
    """
    Autores que entran en el layout y proyección ponderada entre todos sus pares.

    Entran los autores con >= `min_textos` textos de los tipos que cuentan para
    la proximidad y, si `excluir_exclusivos`, que además los tengan en al menos
    dos revistas.

    Returns:
        dict: autores (tabla de todos), en_layout (máscara), autores_layout
              (lista, define los índices i/j), proximidad (todos los pares con
              co-presencia), presencia (matriz binaria autores × unidades),
              unidades, exclusivos (tabla de los que quedan fuera por exclusivos).
    """
    cfg = config["mapa"]
    tipos = tipos_para_proximidad(cfg["textos_proximidad"])
    autores = tabla_autores(corpus)
    textos_proximidad = autores[[f"textos_{t}" for t in tipos]].sum(axis=1)
    candidatos = textos_proximidad >= cfg["min_textos"]
    revista_unica = autores["autor"].map(autores_exclusivos(corpus, tipos))
    es_exclusivo = candidatos & revista_unica.notna() & bool(cfg.get("excluir_exclusivos", True))
    en_layout = candidatos & ~es_exclusivo
    autores_layout = autores.loc[en_layout, "autor"].tolist()
    presencia, unidades = matriz_presencia(corpus[corpus["tipo_texto"].isin(tipos)], autores_layout, cfg["unidad"])
    exclusivos = autores.loc[es_exclusivo].assign(revista=revista_unica[es_exclusivo], textos_proximidad=textos_proximidad[es_exclusivo])
    exclusivos = exclusivos[COLUMNAS_EXCLUSIVOS].sort_values(["revista", "textos", "autor"], ascending=[True, False, True], kind="mergesort")
    return {
        "autores": autores, "en_layout": en_layout, "autores_layout": autores_layout,
        "proximidad": calcular_proximidad(presencia, cfg["medida"]), "presencia": presencia, "unidades": unidades,
        "exclusivos": exclusivos.reset_index(drop=True),
    }


def pesos_layout(esqueleto):
    """
    Pesos para el layout, en [0, 1]: peso / percentil 95 del esqueleto, recortado
    a 1. La proyección de Newman no está acotada y unos pocos pares con muchas
    revistas pequeñas en común aplastarían al resto si se usara el máximo.
    """
    pesos = esqueleto["proximidad"].astype(float)
    tope = float(np.percentile(pesos, 95)) if len(pesos) else 1.0
    return esqueleto.assign(proximidad=np.clip(pesos / tope, 1e-6, 1.0) if tope > 0 else pesos)


def construir_mapa(corpus, config, mapa_previo=None, posiciones_iniciales=None, comunidades_referencia=None):
    """
    Construye el mapa de fondo.

    Args:
        corpus (pd.DataFrame): Salida de `espacio_autores.datos.preparar_corpus`.
        config (dict): Configuración completa (se usa la sección `mapa`).
        mapa_previo (pd.DataFrame): `mapa_coordenadas.csv` de una ejecución
            anterior. Si se da, sus autores conservan posición y comunidad y
            solo se colocan los nuevos (modo incremental).
        posiciones_iniciales (dict): autor -> (x, y). Si se da, el layout parte
            de esas posiciones y solo se relaja (mapa de un periodo).
        comunidades_referencia (dict): autor -> comunidad de otro mapa, para
            renombrar las comunidades nuevas con las de ese mapa.

    Returns:
        ResultadoMapa
    """
    cfg = config["mapa"]
    red = red_de_proximidad(corpus, config)
    autores, en_layout, autores_layout, proximidad = red["autores"], red["en_layout"], red["autores_layout"], red["proximidad"]
    n_nodos = len(autores_layout)
    esqueleto, info_esqueleto = construir_esqueleto(
        proximidad, n_nodos, cfg["esqueleto"], cfg["alfa"], red["presencia"], cfg["umbral"], cfg["max_vecinos"],
        cfg.get("correccion", "ninguna"),
    )
    para_layout = pesos_layout(esqueleto)
    red_comunidades = esqueleto if cfg["red_comunidades"] == "esqueleto" else proximidad

    previas = {}
    if mapa_previo is not None and not mapa_previo.empty:
        anteriores = mapa_previo[mapa_previo["posicion"] == POSICION_LAYOUT].set_index("autor")
        indice = {a: k for k, a in enumerate(autores_layout)}
        previas = {indice[a]: (fila["x"], fila["y"]) for a, fila in anteriores.iterrows() if a in indice}

    if previas:
        posiciones = layout_incremental(n_nodos, para_layout, previas, iteraciones=min(cfg["iteraciones"], 1000), semilla=cfg["semilla"])
        membresia_previa = np.full(n_nodos, np.nan)
        etiquetas_previas = mapa_previo.set_index("autor")["comunidad"]
        for k, autor in enumerate(autores_layout):
            if k in previas:
                membresia_previa[k] = etiquetas_previas[autor]
        membresia = _comunidades_heredadas(n_nodos, esqueleto, membresia_previa)
        grafo = grafo_ponderado(n_nodos, red_comunidades)
        modularidad = float(grafo.modularity(membresia.tolist(), weights="weight")) if grafo.ecount() else 0.0
    else:
        if posiciones_iniciales:
            # Mapa de periodo: las posiciones del mapa global, sin relajar (los autores del periodo son un
            # subconjunto de los del global; si faltara alguno, se coloca sin mover a los demás).
            fijas = {k: posiciones_iniciales[a] for k, a in enumerate(autores_layout) if a in posiciones_iniciales}
            if len(fijas) == n_nodos:
                posiciones = np.array([fijas[k] for k in range(n_nodos)], dtype=float).reshape(n_nodos, 2)
            else:
                posiciones = layout_incremental(n_nodos, para_layout, fijas, iteraciones=min(cfg["iteraciones"], 1000),
                                                semilla=cfg["semilla"])
        else:
            posiciones = calcular_layout(n_nodos, para_layout, cfg["layout"], cfg["iteraciones"], cfg["semilla"])
        membresia, modularidad = detectar_comunidades(n_nodos, red_comunidades, cfg["comunidades"], cfg["semilla"], cfg["resolucion"])
        if comunidades_referencia:
            referencia = [comunidades_referencia.get(a, np.nan) for a in autores_layout]
            membresia = alinear_comunidades(membresia, referencia)

    # El esqueleto solo sirve para dibujar: grado, fuerza e intermediación, como las comunidades y los
    # roles, se calculan sobre la proyección ponderada completa (`mapa.red_comunidades`).
    metricas = metricas_nodos(n_nodos, red_comunidades, membresia).drop(columns=["participacion"])
    roles = roles_guimera_amaral(n_nodos, red_comunidades, membresia)

    coordenadas = autores.loc[en_layout].reset_index(drop=True)
    coordenadas["x"], coordenadas["y"] = posiciones[:, 0], posiciones[:, 1]
    coordenadas["comunidad"] = membresia
    coordenadas["posicion"] = POSICION_LAYOUT
    coordenadas = pd.concat([coordenadas, metricas, roles], axis=1)

    # Autores que no tienen textos de proximidad suficientes pero sí traducciones.
    sin_proximidad = ~en_layout & ~autores["autor"].isin(red["exclusivos"]["autor"])
    candidatos = autores.loc[sin_proximidad & (autores["textos_traduccion"] >= cfg["min_textos"]), "autor"].tolist()
    colocados = _colocar_por_traduccion(corpus, autores_layout, posiciones, candidatos, cfg["semilla"]) if n_nodos else {}
    if colocados:
        extra = autores[autores["autor"].isin(colocados)].reset_index(drop=True)
        extra["x"] = [colocados[a][0] for a in extra["autor"]]
        extra["y"] = [colocados[a][1] for a in extra["autor"]]
        # Comunidad del nodo del layout más cercano (solo a efectos de color).
        distancias = (extra["x"].values[:, None] - posiciones[None, :, 0]) ** 2 + (extra["y"].values[:, None] - posiciones[None, :, 1]) ** 2
        extra["comunidad"] = membresia[np.argmin(distancias, axis=1)]
        extra["posicion"] = POSICION_TRADUCCION
        for col in ("grado", "fuerza", "intermediacion", "z_comunidad", "participacion"):
            extra[col] = 0
        extra["rol"] = ""
        coordenadas = pd.concat([coordenadas, extra[coordenadas.columns]], ignore_index=True)

    coordenadas["x"] = coordenadas["x"].round(6)
    coordenadas["y"] = coordenadas["y"].round(6)
    columnas = ["autor", "x", "y", "comunidad", "posicion", "textos"] + [f"textos_{t}" for t in TIPOS_TEXTO] + [
        "n_revistas", "anio_min", "anio_max", "decada_primera", "pais_autor",
        "grado", "fuerza", "intermediacion", "z_comunidad", "participacion", "rol",
    ]
    coordenadas = coordenadas[columnas]

    aristas = esqueleto.copy()
    aristas.insert(0, "autor_j", [autores_layout[j] for j in aristas["j"]])
    aristas.insert(0, "autor_i", [autores_layout[i] for i in aristas["i"]])
    aristas = aristas.drop(columns=["i", "j"])
    aristas["proximidad"] = aristas["proximidad"].astype(float).round(8)
    aristas["p_sdsm"] = aristas["p_sdsm"].astype(float).round(10)

    informe = _informe(corpus, config, autores, coordenadas, esqueleto, proximidad, n_nodos, modularidad, membresia,
                       red["unidades"], bool(previas), info_esqueleto, red["exclusivos"])
    return ResultadoMapa(coordenadas=coordenadas, aristas=aristas, informe=informe, exclusivos=red["exclusivos"])


class PeriodoInsuficiente(ValueError):
    """El rango no tiene autores suficientes para un mapa de periodo (`mapa.min_autores_periodo`)."""


def autores_mapa_periodo(corpus, config, rango):
    """Nº de autores que tendría el mapa del periodo `rango` (sin calcular esqueleto ni layout)."""
    return len(red_de_proximidad(corpus[textos_en_rango(corpus, rango)], config)["autores_layout"])


def mensaje_periodo_insuficiente(n_autores, minimo, rango):
    return (f"El periodo {int(rango[0])}–{int(rango[1])} solo tendría {n_autores} autores en su mapa (mínimo: {minimo}, "
            f"`mapa.min_autores_periodo`): con tan pocos autores la proximidad y las comunidades no son fiables. "
            f"Usa el modo global (mismo mapa, autores encendidos por el rango) o amplía el rango.")


def construir_mapa_periodo(corpus, config, rango, mapa_global):
    """
    Mapa de un periodo (modo de rango "periodo"): proximidad, esqueleto,
    comunidades y autores exclusivos calculados solo con los textos de
    `rango` (los textos sin año quedan fuera). Las posiciones son las del
    mapa global, sin relajar (un layout propio del periodo queda pendiente);
    las comunidades se renombran con las del mapa global para conservar
    color y nombre.

    Raises:
        PeriodoInsuficiente: si el periodo tiene menos de
        `mapa.min_autores_periodo` autores en el mapa.
    """
    minimo = int(config["mapa"].get("min_autores_periodo", 0))
    n_autores = autores_mapa_periodo(corpus, config, rango)
    if n_autores < minimo:
        raise PeriodoInsuficiente(mensaje_periodo_insuficiente(n_autores, minimo, rango))
    en_rango = corpus[textos_en_rango(corpus, rango)]
    global_layout = mapa_global.coordenadas[mapa_global.coordenadas["posicion"] == POSICION_LAYOUT].set_index("autor")
    resultado = construir_mapa(
        en_rango, config,
        posiciones_iniciales={a: (f["x"], f["y"]) for a, f in global_layout.iterrows()},
        comunidades_referencia=global_layout["comunidad"].astype(int).to_dict(),
    )
    # También los autores colocados por traducción conservan su posición global.
    globales = mapa_global.coordenadas.set_index("autor")[["x", "y"]]
    en_global = resultado.coordenadas["autor"].isin(globales.index)
    resultado.coordenadas.loc[en_global, ["x", "y"]] = globales.loc[resultado.coordenadas.loc[en_global, "autor"]].to_numpy()
    resultado.informe["rango"] = [int(rango[0]), int(rango[1])]
    resultado.informe["textos_sin_anio_excluidos"] = int(corpus["anio"].isna().sum())
    resultado.informe["huella_corpus_global"] = huella_corpus(corpus)
    return resultado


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


def _informe(corpus, config, autores, coordenadas, esqueleto, proximidad, n_nodos, modularidad, membresia, unidades, incremental,
             info_esqueleto, exclusivos):
    tamanos = pd.Series(membresia).value_counts().sort_index()
    return {
        "esqueleto": info_esqueleto,
        "autores_exclusivos": int(len(exclusivos)),
        "revistas_con_exclusivos": int(exclusivos["revista"].nunique()) if len(exclusivos) else 0,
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
        "aristas_arbol": int((esqueleto["en_arbol"] & ~esqueleto["en_metodo"]).sum()) if len(esqueleto) else 0,
        "componentes_esqueleto": int(_componentes(n_nodos, esqueleto)),
        "grado_medio": round(2 * len(esqueleto) / n_nodos, 3) if n_nodos else 0,
        "modularidad_Q": round(modularidad, 4),
        "n_comunidades": int(len(tamanos)),
        "tamanos_comunidades": [int(v) for v in tamanos.values],
        "comunidades": describir_comunidades(corpus, coordenadas),
    }


def carpeta_por_huella(base, huella):
    """
    Carpeta del mapa de un corpus: `<base>/corpus_<huella>`. En la web, cada
    corpus tiene la suya, así que dos sesiones con corpus distintos no se pisan
    el mapa (ni `comunidades.yaml`, ni los mapas de periodo).
    """
    return os.path.join(base, f"corpus_{huella}")


def adoptar_mapa_existente(origen, destino, huella):
    """
    Si `destino` no tiene mapa y `origen` (p. ej., la antigua carpeta común
    `salida_espacio/mapa`) tiene uno del mismo corpus, copia sus archivos (mapa
    global, mapas de periodo y `comunidades.yaml`) a `destino`. Devuelve True
    si copió algo. Los mapas de otro corpus no se tocan.
    """
    if existe_mapa(destino) or not existe_mapa(origen):
        return False
    try:
        informe = cargar_mapa(origen).informe
    except (OSError, ValueError, KeyError):
        return False
    if informe.get("huella_corpus") != huella:
        return False
    os.makedirs(destino, exist_ok=True)
    for nombre in sorted(os.listdir(origen)):
        if nombre.startswith("mapa") or nombre == "comunidades.yaml":
            temporal = os.path.join(destino, f".{nombre}.tmp")
            shutil.copyfile(os.path.join(origen, nombre), temporal)
            os.replace(temporal, os.path.join(destino, nombre))
    return True


def _escribir_atomico(ruta, escribir):
    """Escribe en un temporal de la misma carpeta y lo renombra: quien lee nunca ve un archivo a medias."""
    temporal = f"{ruta}.{os.getpid()}.tmp"
    try:
        escribir(temporal)
        os.replace(temporal, ruta)
    finally:
        if os.path.exists(temporal):
            os.remove(temporal)


def guardar_mapa(resultado, carpeta, prefijo=None):
    """
    Escribe los archivos del mapa de forma determinista (sin marcas de tiempo).
    Ver `archivos_mapa`. Cada archivo se escribe de forma atómica y las
    coordenadas van al final: si existen, el resto del mapa ya está completo.
    """
    os.makedirs(carpeta, exist_ok=True)
    nombres = archivos_mapa(prefijo)
    opciones = dict(index=False, encoding="utf-8", lineterminator="\n")

    def informe(ruta):
        with open(ruta, "w", encoding="utf-8", newline="\n") as archivo:
            json.dump(resultado.informe, archivo, ensure_ascii=False, indent=2, sort_keys=True, default=_a_json)

    _escribir_atomico(os.path.join(carpeta, nombres["informe"]), informe)
    _escribir_atomico(os.path.join(carpeta, nombres["aristas"]), lambda r: resultado.aristas.to_csv(r, **opciones))
    _escribir_atomico(os.path.join(carpeta, nombres["exclusivos"]), lambda r: resultado.exclusivos.to_csv(r, **opciones))
    _escribir_atomico(os.path.join(carpeta, nombres["coordenadas"]), lambda r: resultado.coordenadas.to_csv(r, **opciones))


def _a_json(valor):
    if isinstance(valor, (np.integer,)):
        return int(valor)
    if isinstance(valor, (np.floating,)):
        return float(valor)
    if isinstance(valor, (np.bool_,)):
        return bool(valor)
    return str(valor)


def existe_mapa(carpeta, prefijo=None):
    return os.path.exists(os.path.join(carpeta, archivos_mapa(prefijo)["coordenadas"]))


def cargar_mapa(carpeta, prefijo=None):
    """Lee el mapa guardado por `guardar_mapa`."""
    nombres = archivos_mapa(prefijo)
    coordenadas = pd.read_csv(os.path.join(carpeta, nombres["coordenadas"]), encoding="utf-8",
                              dtype={"pais_autor": "string", "rol": "string"}, keep_default_na=True)
    for col in ("anio_min", "anio_max", "decada_primera"):
        coordenadas[col] = coordenadas[col].astype("Int64")
    if "rol" in coordenadas.columns:
        coordenadas["rol"] = coordenadas["rol"].fillna("")
    aristas = pd.read_csv(os.path.join(carpeta, nombres["aristas"]), encoding="utf-8")
    ruta_exclusivos = os.path.join(carpeta, nombres["exclusivos"])
    exclusivos = (pd.read_csv(ruta_exclusivos, encoding="utf-8", dtype={"pais_autor": "string"})
                  if os.path.exists(ruta_exclusivos) else pd.DataFrame(columns=COLUMNAS_EXCLUSIVOS))
    ruta_informe = os.path.join(carpeta, nombres["informe"])
    informe = {}
    if os.path.exists(ruta_informe):
        with open(ruta_informe, encoding="utf-8") as archivo:
            informe = json.load(archivo)
    return ResultadoMapa(coordenadas=coordenadas, aristas=aristas, informe=informe, exclusivos=exclusivos)
