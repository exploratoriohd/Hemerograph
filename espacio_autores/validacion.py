# -*- coding: utf-8 -*-
"""
Validación del mapa de fondo (paso previo a construir las demás figuras).

Para cada umbral de `validacion.umbrales` construye el mapa, lo guarda y
dibuja la figura de validación (comunidad / país / década). Además:
- barrido de resoluciones de Leiden (nº de comunidades y Q);
- comparación entre la proximidad por defecto y la calculada con todos los
  textos (¿cambian las regiones?): NMI entre comunidades y disparidad de
  Procrustes entre posiciones, sobre los autores comunes;
- si se dan etiquetas verdaderas (datos sintéticos), NMI contra ellas.

Escribe `validacion.md` con el informe.
"""
import os

import igraph as ig
import matplotlib.pyplot as plt
import numpy as np
from scipy.spatial import procrustes

from espacio_autores.config import _fusionar
from espacio_autores.dibujo.estilo import configurar_matplotlib
from espacio_autores.dibujo.validacion import figura_comparacion, figura_validacion
from espacio_autores.exportar import guardar_figura
from espacio_autores.mapa.comunidades import detectar_comunidades
from espacio_autores.mapa.construir import POSICION_LAYOUT, construir_mapa, guardar_mapa, red_de_proximidad

ETIQUETAS_TEXTOS = {
    "no_traducciones": "Originales + desconocidos",
    "originales": "Solo originales",
    "todos": "Todos los textos",
}


def _nmi(a, b):
    return float(ig.compare_communities(list(map(int, a)), list(map(int, b)), method="nmi"))


def comparar_mapas(mapa_a, mapa_b):
    """NMI de comunidades y disparidad de Procrustes de posiciones, sobre autores comunes del layout."""
    a = mapa_a.coordenadas[mapa_a.coordenadas["posicion"] == POSICION_LAYOUT].set_index("autor")
    b = mapa_b.coordenadas[mapa_b.coordenadas["posicion"] == POSICION_LAYOUT].set_index("autor")
    comunes = sorted(set(a.index) & set(b.index))
    if len(comunes) < 3:
        return {"autores_comunes": len(comunes), "nmi_comunidades": None, "disparidad_procrustes": None}
    _, _, disparidad = procrustes(a.loc[comunes, ["x", "y"]].to_numpy(), b.loc[comunes, ["x", "y"]].to_numpy())
    return {
        "autores_comunes": len(comunes),
        "solo_en_a": len(set(a.index) - set(b.index)),
        "solo_en_b": len(set(b.index) - set(a.index)),
        "nmi_comunidades": round(_nmi(a.loc[comunes, "comunidad"], b.loc[comunes, "comunidad"]), 3),
        "disparidad_procrustes": round(float(disparidad), 3),
    }


def barrido_resoluciones(corpus, config, resoluciones, verdad=None):
    red = red_de_proximidad(corpus, config)
    cfg = config["mapa"]
    filas = []
    for resolucion in resoluciones:
        membresia, q = detectar_comunidades(len(red["autores_layout"]), red["proximidad"], cfg["comunidades"], cfg["semilla"], resolucion)
        fila = {"resolucion": resolucion, "n_comunidades": int(membresia.max() + 1), "Q": round(q, 3),
                "tamanos": sorted(np.bincount(membresia).tolist(), reverse=True)}
        if verdad is not None:
            fila["nmi_verdad"] = round(_nmi(membresia, verdad.loc[red["autores_layout"]].to_numpy()), 3)
        filas.append(fila)
    return filas


def ejecutar_validacion(corpus, config, carpeta, nombres_pais=None, verdad=None, titulo_corpus=""):
    """
    Args:
        corpus: salida de `preparar_corpus`.
        config: configuración completa.
        carpeta: carpeta de salida (se crean subcarpetas `umbral_X/`).
        nombres_pais (dict): ISO3 -> nombre, para las leyendas.
        verdad (pd.Series): autor -> grupo verdadero (solo datos sintéticos).

    Returns:
        dict: mapas por umbral, comparación y barrido (también escrito en validacion.md).
    """
    os.makedirs(carpeta, exist_ok=True)
    fig_cfg = config["figura"]
    configurar_matplotlib(fig_cfg["fuente"], fig_cfg["tamano_letra"])
    val = config["validacion"]

    mapas = {}
    for umbral in val["umbrales"]:
        config_umbral = _fusionar(config, {"mapa": {"umbral": umbral}})
        mapa = construir_mapa(corpus, config_umbral)
        guardar_mapa(mapa, os.path.join(carpeta, f"umbral_{umbral}"))
        texto = ETIQUETAS_TEXTOS.get(config["mapa"]["textos_proximidad"], config["mapa"]["textos_proximidad"])
        figura = figura_validacion(
            mapa, ancho_mm=fig_cfg["ancho_mm"], max_paises=val["max_paises"], nombres_pais=nombres_pais,
            titulo=f"{titulo_corpus} · umbral de proximidad {umbral} · {texto}".strip(" ·"),
        )
        guardar_figura(figura, os.path.join(carpeta, f"validacion_umbral_{umbral}"), formatos=("png",), dpi=fig_cfg["dpi"])
        plt.close(figura)
        if verdad is not None:
            en_layout = mapa.coordenadas[mapa.coordenadas["posicion"] == POSICION_LAYOUT]
            mapa.informe["nmi_verdad"] = round(_nmi(en_layout["comunidad"], verdad.loc[en_layout["autor"]].to_numpy()), 3)
        mapas[umbral] = mapa

    umbral_principal = config["mapa"]["umbral"]
    mapa_principal = mapas.get(umbral_principal) or construir_mapa(corpus, config)

    comparacion = None
    if val["comparar_todos_los_textos"] and config["mapa"]["textos_proximidad"] != "todos":
        mapa_todos = construir_mapa(corpus, _fusionar(config, {"mapa": {"textos_proximidad": "todos"}}))
        comparacion = comparar_mapas(mapa_principal, mapa_todos)
        figura = figura_comparacion(
            mapa_principal, mapa_todos, ETIQUETAS_TEXTOS[config["mapa"]["textos_proximidad"]], ETIQUETAS_TEXTOS["todos"],
            ancho_mm=fig_cfg["ancho_mm"],
        )
        guardar_figura(figura, os.path.join(carpeta, "validacion_comparacion_textos"), formatos=("png",), dpi=fig_cfg["dpi"])
        plt.close(figura)

    barrido = barrido_resoluciones(corpus, config, val["resoluciones"], verdad)
    _escribir_informe(os.path.join(carpeta, "validacion.md"), config, mapas, comparacion, barrido, titulo_corpus, umbral_principal)
    return {"mapas": mapas, "comparacion": comparacion, "barrido": barrido}


def _escribir_informe(ruta, config, mapas, comparacion, barrido, titulo_corpus, umbral_principal):
    cfg = config["mapa"]
    lineas = [f"# Validación del mapa de fondo{(' — ' + titulo_corpus) if titulo_corpus else ''}", ""]
    primero = next(iter(mapas.values())).informe
    tipos = primero["textos_por_tipo"]
    lineas += [
        f"- Textos: {sum(tipos.values())} ({', '.join(f'{k}: {v}' for k, v in tipos.items())}).",
        f"- Proximidad: `{cfg['medida']}` sobre `{cfg['unidad']}`, con textos `{cfg['textos_proximidad']}`; "
        f"mínimo {cfg['min_textos']} textos; hasta {cfg['max_vecinos']} aristas extra por nodo; "
        f"layout `{cfg['layout']}` ({cfg['iteraciones']} iteraciones, semilla {cfg['semilla']}).",
        f"- Comunidades: `{cfg['comunidades']}` sobre la red `{cfg['red_comunidades']}`, resolución {cfg['resolucion']}.",
        f"- Autores: {primero['autores_corpus']} en el corpus; {primero['autores_layout']} en el layout; "
        f"{primero['autores_colocados_por_traduccion']} colocados por traducción; {primero['autores_fuera_del_mapa']} fuera del mapa (solo en tablas).",
        "",
        "## Efecto del umbral",
        "",
        "| Umbral | Aristas esqueleto | Del árbol | Grado medio | Componentes | Q | Comunidades | Tamaños |" + (" NMI verdad |" if "nmi_verdad" in primero else ""),
        "|---|---|---|---|---|---|---|---|" + ("---|" if "nmi_verdad" in primero else ""),
    ]
    for umbral, mapa in mapas.items():
        inf = mapa.informe
        tamanos = ", ".join(map(str, inf["tamanos_comunidades"][:10])) + (" …" if len(inf["tamanos_comunidades"]) > 10 else "")
        fila = (f"| {umbral}{' (principal)' if umbral == umbral_principal else ''} | {inf['aristas_esqueleto']} | {inf['aristas_arbol']} | "
                f"{inf['grado_medio']} | {inf['componentes_esqueleto']} | {inf['modularidad_Q']} | {inf['n_comunidades']} | {tamanos} |")
        if "nmi_verdad" in inf:
            fila += f" {inf['nmi_verdad']} |"
        lineas.append(fila)
    lineas += ["", f"Con `max_vecinos = {cfg['max_vecinos']}`, cada nodo conserva como mucho esa cantidad de aristas extra "
               "(las más fuertes); si casi todos los nodos ya tienen ese número de vecinos por encima del umbral más bajo "
               "(típico cuando hay grupos de autores de una sola revista, todos a proximidad 1), el umbral apenas cambia el esqueleto "
               "y lo que manda es el tope.", ""]
    lineas += ["El umbral solo cambia el esqueleto (y por tanto el layout); las comunidades se calculan "
               f"sobre la red `{cfg['red_comunidades']}`" + (", que no depende del umbral." if cfg["red_comunidades"] == "proximidad" else "."), ""]

    lineas += ["## Resolución de Leiden", "", "| Resolución | Comunidades | Q | Tamaños |" + (" NMI verdad |" if barrido and "nmi_verdad" in barrido[0] else ""),
               "|---|---|---|---|" + ("---|" if barrido and "nmi_verdad" in barrido[0] else "")]
    for fila in barrido:
        texto = f"| {fila['resolucion']} | {fila['n_comunidades']} | {fila['Q']} | {', '.join(map(str, fila['tamanos'][:10]))} |"
        if "nmi_verdad" in fila:
            texto += f" {fila['nmi_verdad']} |"
        lineas.append(texto)

    principal = mapas.get(umbral_principal) or next(iter(mapas.values()))
    lineas += ["", f"## Comunidades (umbral {umbral_principal})", "", "| Comunidad | Autores | País principal | Década mediana | Revistas principales (textos) |", "|---|---|---|---|---|"]
    for c in principal.informe["comunidades"]:
        lineas.append(f"| C{c['comunidad'] + 1} | {c['autores']} | {c['pais_principal'] or '—'} | {c['decada_mediana'] or '—'} | {'; '.join(c['revistas_principales'])} |")

    if comparacion:
        lineas += ["", "## Solo no-traducciones frente a todos los textos", "",
                   f"- Autores comunes en el layout: {comparacion['autores_comunes']} "
                   f"(solo en el mapa por defecto: {comparacion.get('solo_en_a', 0)}; solo con todos los textos: {comparacion.get('solo_en_b', 0)}).",
                   f"- NMI entre comunidades: {comparacion['nmi_comunidades']} (1 = idénticas).",
                   f"- Disparidad de Procrustes entre posiciones: {comparacion['disparidad_procrustes']} (0 = misma forma tras rotar/escalar; 1 = sin relación).",
                   "- Figura: `validacion_comparacion_textos.png`."]
    with open(ruta, "w", encoding="utf-8", newline="\n") as archivo:
        archivo.write("\n".join(lineas) + "\n")
