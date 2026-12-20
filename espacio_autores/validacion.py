# -*- coding: utf-8 -*-
"""
Validación del mapa de fondo (paso previo a construir las demás figuras).

Para cada nivel de significación de `validacion.alfas` (esqueleto SDSM) y,
si `comparar_disparidad`, para el filtro de disparidad, construye el mapa, lo
guarda y dibuja la figura de validación (comunidad / país / década). Además:
- barrido de resoluciones de Leiden (nº de comunidades y Q) y, aparte
  (`estabilidad_resoluciones`), su estabilidad entre semillas;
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
import pandas as pd
from scipy.spatial import procrustes

from espacio_autores.config import _fusionar
from espacio_autores.dibujo.estilo import configurar_matplotlib
from espacio_autores.dibujo.validacion import figura_comparacion, figura_validacion
from espacio_autores.exportar import guardar_figura
from espacio_autores.mapa.comunidades import detectar_comunidades
from espacio_autores.mapa.construir import POSICION_LAYOUT, construir_mapa, guardar_mapa, red_de_proximidad
from espacio_autores.publicacion import NOTA_ESQUELETO, texto_textos_proximidad

ETIQUETAS_TEXTOS = {
    "no_traducciones": "Originales + sin clasificar",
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


def estabilidad_resoluciones(corpus, config, resoluciones, n_semillas=20):
    """
    Para cada resolución de Leiden, `n_semillas` particiones con semillas
    distintas (0 … n-1) sobre la red de comunidades del mapa: nº de
    comunidades (de la semilla del mapa y rango entre semillas), Q (de la
    semilla del mapa y media) y estabilidad = NMI media entre todos los pares
    de semillas (1 = siempre la misma partición).

    Returns:
        tuple: (tabla por resolución, {resolución: membresía con la semilla del mapa}, red de proximidad)
    """
    red = red_de_proximidad(corpus, config)
    cfg = config["mapa"]
    n_nodos = len(red["autores_layout"])
    filas, particiones = [], {}
    for resolucion in resoluciones:
        membresias, qs = [], []
        for semilla in range(n_semillas):
            membresia, q = detectar_comunidades(n_nodos, red["proximidad"], cfg["comunidades"], semilla, resolucion)
            membresias.append(membresia)
            qs.append(q)
        nmis = [_nmi(membresias[a], membresias[b]) for a in range(n_semillas) for b in range(a + 1, n_semillas)]
        principal, q_principal = detectar_comunidades(n_nodos, red["proximidad"], cfg["comunidades"], cfg["semilla"], resolucion)
        particiones[resolucion] = principal
        n_com = [int(m.max() + 1) for m in membresias]
        filas.append({
            "resolucion": resolucion,
            "comunidades": int(principal.max() + 1),
            "comunidades_min": min(n_com), "comunidades_max": max(n_com),
            "Q": round(q_principal, 4), "Q_media": round(float(np.mean(qs)), 4),
            "estabilidad_nmi": round(float(np.mean(nmis)), 4) if nmis else 1.0,
            "nmi_min": round(float(np.min(nmis)), 4) if nmis else 1.0,
            "tamanos": sorted(np.bincount(principal).tolist(), reverse=True),
        })
    return pd.DataFrame(filas), particiones, red


def describir_particion(corpus, autores_layout, membresia, n=10):
    """Por comunidad: tamaño, las `n` revistas con más autores de la comunidad y sus `n` autores con más textos."""
    comunidad_de = pd.Series(membresia, index=autores_layout)
    textos = corpus[corpus["autor"].isin(comunidad_de.index)]
    textos_por_autor = textos.groupby("autor").size()
    filas = []
    for comunidad in range(int(membresia.max()) + 1):
        autores = comunidad_de.index[comunidad_de == comunidad]
        revistas = textos[textos["autor"].isin(autores)].groupby("revista")["autor"].nunique()
        revistas = revistas.sort_index().sort_values(ascending=False, kind="mergesort").head(n)
        principales = textos_por_autor.reindex(autores).sort_index().sort_values(ascending=False, kind="mergesort").head(n)
        filas.append({
            "comunidad": f"C{comunidad + 1}", "autores": len(autores),
            "revistas_principales": "; ".join(f"{r} ({k})" for r, k in revistas.items()),
            "autores_principales": "; ".join(f"{a} ({k})" for a, k in principales.items()),
        })
    return pd.DataFrame(filas)


def informe_resoluciones(corpus, config, carpeta, resoluciones=None, n_semillas=None, n_mas_estables=3):
    """Escribe `resoluciones.md` y `resoluciones.csv` (y las comunidades de las más estables) en `carpeta`."""
    os.makedirs(carpeta, exist_ok=True)
    val = config["validacion"]
    resoluciones = resoluciones or val["resoluciones"]
    n_semillas = n_semillas or val["semillas_estabilidad"]
    tabla, particiones, red = estabilidad_resoluciones(corpus, config, resoluciones, n_semillas)
    tabla.to_csv(os.path.join(carpeta, "resoluciones.csv"), index=False, encoding="utf-8", lineterminator="\n")
    actual = config["mapa"]["resolucion"]
    # Más estables: mayor NMI media; empates por menor resolución (más gruesa).
    estables = tabla.sort_values(["estabilidad_nmi", "resolucion"], ascending=[False, True], kind="mergesort")
    elegidas = estables["resolucion"].head(n_mas_estables).tolist()
    lineas = [
        "# Resolución de Leiden: comunidades, Q y estabilidad", "",
        f"Red: proyección de Newman completa ({len(red['autores_layout'])} autores, {len(red['proximidad'])} pares). "
        f"{n_semillas} semillas por resolución; estabilidad = NMI media entre todos los pares de semillas "
        f"(1 = la partición no depende de la semilla). Comunidades y Q: con la semilla del mapa ({config['mapa']['semilla']}); "
        f"entre paréntesis, el rango de nº de comunidades entre semillas. Resolución actual del mapa: {actual}.", "",
        "| Resolución | Comunidades | Q | Q media | Estabilidad (NMI media) | NMI mínima | Tamaños |",
        "|---|---|---|---|---|---|---|",
    ]
    for _, f in tabla.iterrows():
        rango = f" ({f['comunidades_min']}–{f['comunidades_max']})" if f["comunidades_min"] != f["comunidades_max"] else ""
        marca = " (actual)" if f["resolucion"] == actual else ""
        tamanos = ", ".join(map(str, f["tamanos"][:12])) + (" …" if len(f["tamanos"]) > 12 else "")
        lineas.append(f"| {f['resolucion']}{marca} | {f['comunidades']}{rango} | {f['Q']} | {f['Q_media']} | {f['estabilidad_nmi']} | "
                      f"{f['nmi_min']} | {tamanos} |")
    for resolucion in elegidas:
        descripcion = describir_particion(corpus, red["autores_layout"], particiones[resolucion])
        descripcion.to_csv(os.path.join(carpeta, f"comunidades_resolucion_{resolucion}.csv"), index=False, encoding="utf-8",
                           lineterminator="\n")
        fila = tabla.set_index("resolucion").loc[resolucion]
        lineas += ["", f"## Resolución {resolucion} (estabilidad {fila['estabilidad_nmi']}, Q = {fila['Q']}, "
                       f"{fila['comunidades']} comunidades)", ""]
        for _, c in descripcion.iterrows():
            lineas += [f"**{c['comunidad']}** ({c['autores']} autores)", "",
                       f"- Revistas (nº de autores de la comunidad): {c['revistas_principales']}",
                       f"- Autores (nº de textos): {c['autores_principales']}", ""]
    with open(os.path.join(carpeta, "resoluciones.md"), "w", encoding="utf-8", newline="\n") as archivo:
        archivo.write("\n".join(lineas) + "\n")
    return tabla, elegidas


def ejecutar_validacion(corpus, config, carpeta, nombres_pais=None, verdad=None, titulo_corpus=""):
    """
    Args:
        corpus: salida de `preparar_corpus`.
        config: configuración completa.
        carpeta: carpeta de salida (una subcarpeta `<método>_<alfa>/` por variante).
        nombres_pais (dict): ISO3 -> nombre, para las leyendas.
        verdad (pd.Series): autor -> grupo verdadero (solo datos sintéticos).

    Returns:
        dict: mapas por (método, alfa), comparación y barrido (también escrito en validacion.md).
    """
    os.makedirs(carpeta, exist_ok=True)
    fig_cfg = config["figura"]
    configurar_matplotlib(fig_cfg["fuente"], fig_cfg["tamano_letra"])
    val = config["validacion"]

    cfg_mapa = config["mapa"]
    correccion = cfg_mapa.get("correccion", "fdr")
    variantes = [("sdsm", alfa, correccion) for alfa in val["alfas"]]
    variantes += [("sdsm", cfg_mapa["alfa"], otra) for otra in val.get("correcciones", []) if otra != correccion]
    if val.get("comparar_disparidad"):
        variantes.append(("disparidad", cfg_mapa["alfa"], "ninguna"))
    principal = (cfg_mapa["esqueleto"], cfg_mapa["alfa"], correccion if cfg_mapa["esqueleto"] == "sdsm" else "ninguna")
    if principal not in variantes:
        variantes.insert(0, principal)

    mapas = {}
    for metodo, alfa, corr in variantes:
        nombre = f"{metodo}_{alfa}" + (f"_{corr}" if metodo == "sdsm" else "")
        mapa = construir_mapa(corpus, _fusionar(config, {"mapa": {"esqueleto": metodo, "alfa": alfa, "correccion": corr}}))
        guardar_mapa(mapa, os.path.join(carpeta, nombre))
        texto = ETIQUETAS_TEXTOS.get(config["mapa"]["textos_proximidad"], config["mapa"]["textos_proximidad"])
        figura = figura_validacion(
            mapa, ancho_mm=fig_cfg["ancho_mm"], max_paises=val["max_paises"], nombres_pais=nombres_pais,
            titulo=f"{titulo_corpus} · esqueleto {metodo}, α = {alfa}{', ' + corr if metodo == 'sdsm' else ''} · {texto}".strip(" ·"),
        )
        guardar_figura(figura, os.path.join(carpeta, f"validacion_{nombre}"), formatos=("png",), dpi=fig_cfg["dpi"])
        plt.close(figura)
        if verdad is not None:
            en_layout = mapa.coordenadas[mapa.coordenadas["posicion"] == POSICION_LAYOUT]
            mapa.informe["nmi_verdad"] = round(_nmi(en_layout["comunidad"], verdad.loc[en_layout["autor"]].to_numpy()), 3)
        mapas[(metodo, alfa, corr)] = mapa

    mapa_principal = mapas[principal]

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
    _escribir_informe(os.path.join(carpeta, "validacion.md"), config, mapas, comparacion, barrido, titulo_corpus, principal)
    return {"mapas": mapas, "comparacion": comparacion, "barrido": barrido}


def _escribir_informe(ruta, config, mapas, comparacion, barrido, titulo_corpus, principal):
    cfg = config["mapa"]
    lineas = [f"# Validación del mapa de fondo{(' — ' + titulo_corpus) if titulo_corpus else ''}", ""]
    primero = mapas[principal].informe
    tipos = primero["textos_por_tipo"]
    lineas += [
        f"- Textos: {sum(tipos.values())} ({', '.join(f'{k}: {v}' for k, v in tipos.items())}).",
        f"- Proximidad: `{cfg['medida']}` sobre `{cfg['unidad']}`, con textos `{cfg['textos_proximidad']}`; "
        f"mínimo {cfg['min_textos']} textos; autores exclusivos (una sola revista) "
        + ("fuera del layout" if cfg.get("excluir_exclusivos", True) else "dentro del layout")
        + f"; layout `{cfg['layout']}` ({cfg['iteraciones']} iteraciones, semilla {cfg['semilla']}).",
        f"- Textos de la proyección: {texto_textos_proximidad(cfg['textos_proximidad'])}",
        f"- Esqueleto: `{cfg['esqueleto']}`, α = {cfg['alfa']}, corrección `{cfg.get('correccion', 'ninguna')}`. "
        + NOTA_ESQUELETO,
        f"- Comunidades: `{cfg['comunidades']}` sobre la red `{cfg['red_comunidades']}`, resolución {cfg['resolucion']}.",
        f"- Autores: {primero['autores_corpus']} en el corpus; {primero['autores_layout']} en el layout; "
        f"{primero.get('autores_exclusivos', 0)} exclusivos de una revista; "
        f"{primero['autores_colocados_por_traduccion']} colocados por traducción; {primero['autores_fuera_del_mapa']} fuera del mapa (solo en tablas).",
        "",
        "## Esqueleto",
        "",
        "| Método | α | Corrección | Aristas del método | Componentes | Del árbol (por empates) | Aristas | Grado medio | Q | Comunidades | Tamaños |"
        + (" NMI verdad |" if "nmi_verdad" in primero else ""),
        "|---|---|---|---|---|---|---|---|---|---|---|" + ("---|" if "nmi_verdad" in primero else ""),
    ]
    for (metodo, alfa, corr), mapa in mapas.items():
        inf = mapa.informe
        esq = inf.get("esqueleto", {})
        tamanos = ", ".join(map(str, inf["tamanos_comunidades"][:10])) + (" …" if len(inf["tamanos_comunidades"]) > 10 else "")
        fila = (f"| {metodo}{' (principal)' if (metodo, alfa, corr) == principal else ''} | {alfa} | {corr} | {esq.get('aristas_metodo', '—')} | "
                f"{esq.get('componentes_metodo', '—')} | {esq.get('aristas_aportadas_por_arbol', '—')} ({esq.get('aristas_arbol_por_empates', '—')}) | "
                f"{inf['aristas_esqueleto']} | {inf['grado_medio']} | {inf['modularidad_Q']} | {inf['n_comunidades']} | {tamanos} |")
        if "nmi_verdad" in inf:
            fila += f" {inf['nmi_verdad']} |"
        lineas.append(fila)
    lineas += ["", "Si el esqueleto del método queda desconectado, se le añade la unión de todos los árboles de expansión máxima "
               "de la proyección ponderada que unen sus componentes (entre parejas empatadas no se elige: entran todas; la "
               "columna «por empates» cuenta las que sobran respecto de un único árbol). Nunca se desempata por orden de aparición.", ""]
    lineas += ["El esqueleto solo cambia el layout; las comunidades, los roles y las métricas (grado, fuerza, intermediación) se calculan "
               f"sobre la red `{cfg['red_comunidades']}`" + (", que no depende del esqueleto." if cfg["red_comunidades"] == "proximidad" else "."), ""]

    lineas += ["## Resolución de Leiden", "", "| Resolución | Comunidades | Q | Tamaños |" + (" NMI verdad |" if barrido and "nmi_verdad" in barrido[0] else ""),
               "|---|---|---|---|" + ("---|" if barrido and "nmi_verdad" in barrido[0] else "")]
    for fila in barrido:
        texto = f"| {fila['resolucion']} | {fila['n_comunidades']} | {fila['Q']} | {', '.join(map(str, fila['tamanos'][:10]))} |"
        if "nmi_verdad" in fila:
            texto += f" {fila['nmi_verdad']} |"
        lineas.append(texto)

    lineas += ["", f"## Comunidades ({principal[0]}, α = {principal[1]}, {principal[2]})", "", "| Comunidad | Autores | País principal | Década mediana | Revistas principales (textos) |", "|---|---|---|---|---|"]
    for c in mapas[principal].informe["comunidades"]:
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
