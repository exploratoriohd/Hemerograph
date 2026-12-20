# -*- coding: utf-8 -*-
"""
Generación de todas las salidas impresas a partir del mapa guardado:
figuras A–F, tablas (mediadores, relatedness, presencia por revista, tipos
de texto, autores traducidos) y `pies_de_figura.md`.

Lo llama el CLI (`figuras_publicacion.py figuras`); la web usa las mismas
funciones de `dibujo.figuras` para su botón de exportación.
"""
import os

import matplotlib.pyplot as plt
import pandas as pd

from espacio_autores.datos import TIPOS_TEXTO
from espacio_autores.dibujo.estilo import configurar_matplotlib
from espacio_autores.dibujo.figuras import (
    figura_arcos, figura_mapa_general, figura_paneles_selecciones, figura_tipos, figura_vista,
)
from espacio_autores.exportar import guardar_figura
from espacio_autores.seleccion.criterios import NOMBRE_TIPO, mediadores, opciones_presencia, por_decada, por_revista, textos_criterio
from espacio_autores.seleccion.presencia import presencia_en_grupo
from espacio_autores.seleccion.relatedness import tabla_relatedness_revista

CONFIG_FIGURAS = {
    "decadas": "auto",          # lista de décadas, o "auto" (hasta `max_decadas` con más autores activos)
    "max_decadas": 8,
    "revistas": [],             # 3–6 revistas para la Fig. C; vacío = las 4 con más textos
    "paneles_traducciones": True,
    "n_etiquetas": 15,
    "n_etiquetas_paneles": 5,
    "color_por": "comunidad",   # o "pais"
    "titulo": False,            # título en forma de pregunta en las vistas únicas
    "mediadores_criterios": ["participacion", "paises", "decadas", "intermediacion"],
    "mediadores_min_textos": 5,
    "mediadores_n": 50,
    "arcos_min_compartidos": 3,
    "arcos_max": "auto",  # "auto" = 3 por revista (los pares más fuertes); un número; o 0 = todos
    "relatedness_n": 30,
}


# Qué textos entran en la proyección (`mapa.textos_proximidad`), explicado para pies y validación.
EXPLICACION_TEXTOS = {
    "no_traducciones": "originales y textos sin clasificar (y reproducciones); quedan fuera solo las traducciones identificadas",
    "originales": "solo los textos marcados como originales; quedan fuera las traducciones y los textos sin clasificar",
    "todos": "todos los textos, también las traducciones",
}
NOTA_ESQUELETO = ("El esqueleto es un recurso de visualización; comunidades y métricas se calculan sobre la proyección "
                  "ponderada completa.")


def texto_textos_proximidad(modo):
    """'originales y textos sin clasificar (…); quedan fuera solo las traducciones identificadas.'"""
    return EXPLICACION_TEXTOS.get(modo, modo) + "."


NOMBRE_CORRECCION = {"fdr": "corrección FDR de Benjamini–Hochberg", "holm": "corrección de Holm", "ninguna": "sin corrección"}


def _texto_esqueleto(esqueleto, total):
    """'5692 aristas: 2167 significativas (SDSM, α = 0.05, corrección FDR…) y 3525 del árbol…'."""
    if not esqueleto or esqueleto.get("metodo") == "umbral":
        return f"{total} aristas"
    metodo = "SDSM" if esqueleto["metodo"] == "sdsm" else "filtro de disparidad"
    correccion = f", {NOMBRE_CORRECCION.get(esqueleto.get('correccion'), esqueleto.get('correccion'))}" if esqueleto["metodo"] == "sdsm" else ""
    texto = f"{total} aristas: {esqueleto['aristas_metodo']} significativas ({metodo}, α = {esqueleto['alfa']}{correccion})"
    if esqueleto.get("aristas_aportadas_por_arbol"):
        texto += (f" y {esqueleto['aristas_aportadas_por_arbol']} de los árboles de expansión máxima que las conectan "
                  f"({esqueleto['aristas_arbol_por_empates']} de ellas porque había aristas empatadas, que entran todas)")
    return texto


def opciones_figuras(config):
    opciones = dict(CONFIG_FIGURAS)
    opciones.update(config.get("figuras", {}))
    return opciones


def _columnas(ancho_mm, n_paneles, pares):
    base = 4 if ancho_mm >= 150 else 2
    if pares and base % 2:
        base -= 1
    return min(base, n_paneles)


def decadas_para_paneles(contexto, opciones):
    if opciones["decadas"] != "auto":
        return [int(d) for d in opciones["decadas"]]
    activos = contexto.corpus.dropna(subset=["decada"]).groupby("decada")["autor"].nunique()
    activos = activos[activos >= 20]
    elegidas = activos.sort_values(ascending=False, kind="mergesort").head(opciones["max_decadas"]).index
    return sorted(int(d) for d in elegidas)


def revistas_para_paneles(contexto, opciones):
    if opciones["revistas"]:
        conocidas = set(contexto.revistas["revista"])
        faltan = [r for r in opciones["revistas"] if r not in conocidas]
        if faltan:
            raise ValueError(f"Revistas de la config que no están en el corpus: {faltan}")
        return list(opciones["revistas"])
    mayores = contexto.revistas.sort_values(["textos", "revista"], ascending=[False, True], kind="mergesort").head(4)
    orden = contexto.revistas[contexto.revistas["revista"].isin(mayores["revista"])]
    return orden["revista"].tolist()  # en orden cronológico


def tabla_tipos(conteos):
    """Nº y % de textos por tipo (una fila por revista o década)."""
    tabla = conteos.reindex(columns=list(TIPOS_TEXTO), fill_value=0).astype(int)
    total = tabla.sum(axis=1)
    for tipo in TIPOS_TEXTO:
        tabla[f"pct_{tipo}"] = (100 * tabla[tipo] / total.where(total > 0)).round(1)
    tabla.insert(0, "total", total)
    return tabla


def _unir_conteos(serie):
    """'Revista A (12); Revista B (3)': valores por frecuencia, empates por orden alfabético."""
    valores = serie.dropna().astype(str).str.strip()
    conteo = valores[valores != ""].value_counts()
    conteo = conteo.sort_index().sort_values(ascending=False, kind="mergesort")
    return "; ".join(f"{v} ({n})" for v, n in conteo.items())


def tabla_sin_clasificar_por_revista(corpus):
    """
    Para revisar a mano: por revista, textos sin clasificar (la fuente no dice
    si son traducción) frente a originales y traducciones, y cuántos autores
    solo tienen textos sin clasificar en ella.
    """
    conteos = corpus.pivot_table(index="revista", columns="tipo_texto", values="autor", aggfunc="size", fill_value=0) \
        .reindex(columns=list(TIPOS_TEXTO), fill_value=0)
    tabla = pd.DataFrame({
        "anio_min": corpus.groupby("revista")["anio"].min(),
        "anio_max": corpus.groupby("revista")["anio"].max(),
        "textos": conteos.sum(axis=1),
        "sin_clasificar": conteos["desconocido"],
        "originales": conteos["original"],
        "traducciones": conteos["traduccion"],
        "reproducciones": conteos["reproduccion"],
    })
    tabla["pct_sin_clasificar"] = (100 * tabla["sin_clasificar"] / tabla["textos"]).round(1)
    tipos_por_autor = corpus.groupby(["revista", "autor"])["tipo_texto"].agg(lambda t: set(t) == {"desconocido"})
    tabla["autores"] = corpus.groupby("revista")["autor"].nunique()
    tabla["autores_solo_sin_clasificar"] = tipos_por_autor.groupby(level="revista").sum().astype(int)
    tabla.index.name = "revista"
    return tabla.reset_index().sort_values(["sin_clasificar", "revista"], ascending=[False, True], kind="mergesort")


def tabla_autores_sin_clasificar(corpus, n=50):
    """
    Los `n` autores con más textos sin clasificar, para revisarlos a mano:
    en qué revistas están esos textos y si el autor tiene originales o
    traducciones en otras revistas (que ayudan a decidir qué son).
    """
    sin = corpus[corpus["tipo_texto"] == "desconocido"]
    conteo = sin.groupby("autor").size()
    conteo = conteo.sort_index().sort_values(ascending=False, kind="mergesort").head(n)
    filas = []
    for autor, cuantos in conteo.items():
        suyos = corpus[corpus["autor"] == autor]
        revistas_sin = set(suyos.loc[suyos["tipo_texto"] == "desconocido", "revista"])
        otras = suyos[~suyos["revista"].isin(revistas_sin)]
        originales, traducciones = suyos[suyos["tipo_texto"] == "original"], suyos[suyos["tipo_texto"] == "traduccion"]
        filas.append({
            "autor": autor,
            "textos_sin_clasificar": int(cuantos),
            "revistas_sin_clasificar": _unir_conteos(suyos.loc[suyos["tipo_texto"] == "desconocido", "revista"]),
            "textos_total": len(suyos),
            "originales": len(originales),
            "traducciones": len(traducciones),
            "originales_en_otras_revistas": int((otras["tipo_texto"] == "original").sum()),
            "traducciones_en_otras_revistas": int((otras["tipo_texto"] == "traduccion").sum()),
            "revistas_con_originales": _unir_conteos(originales["revista"]),
            "revistas_con_traducciones": _unir_conteos(traducciones["revista"]),
            "anio_min": suyos["anio"].min(),
            "anio_max": suyos["anio"].max(),
            "pais_autor": suyos["pais_autor"].dropna().iloc[0] if suyos["pais_autor"].notna().any() else None,
        })
    return pd.DataFrame(filas)


def tabla_autores_traducidos(contexto):
    traducciones = contexto.corpus[contexto.corpus["tipo_texto"] == "traduccion"]
    if traducciones.empty:
        return pd.DataFrame(columns=["autor", "traducciones", "lenguas_origen", "revistas", "desde", "hasta", "traductores", "en_mapa"])
    agrupado = traducciones.groupby("autor")

    def unir(serie):
        valores = serie.dropna().astype(str).str.strip()
        conteo = valores[valores != ""].value_counts()
        conteo = conteo.sort_index().sort_values(ascending=False, kind="mergesort")
        return "; ".join(f"{v} ({n})" for v, n in conteo.items())

    tabla = pd.DataFrame({
        "traducciones": agrupado.size(),
        "lenguas_origen": agrupado["lengua_original"].agg(unir),
        "revistas": agrupado["revista"].agg(unir),
        "desde": agrupado["anio"].min(),
        "hasta": agrupado["anio"].max(),
        "traductores": agrupado["traductor"].agg(unir),
    })
    tabla["en_mapa"] = tabla.index.isin(contexto.coordenadas.index)
    tabla.index.name = "autor"
    return tabla.reset_index().sort_values(["traducciones", "autor"], ascending=[False, True], kind="mergesort")


def _guardar(figura, carpeta, nombre, fig_cfg):
    rutas = guardar_figura(figura, os.path.join(carpeta, nombre), fig_cfg["formatos"], fig_cfg["dpi"])
    plt.close(figura)
    return rutas


def generar_figuras(contexto, config, carpeta, catalogo=None):
    """
    Escribe figuras, tablas y pies en `carpeta`.

    Returns:
        dict: nombre de figura -> pie.
    """
    os.makedirs(carpeta, exist_ok=True)
    fig_cfg = config["figura"]
    opciones = opciones_figuras(config)
    configurar_matplotlib(fig_cfg["fuente"], fig_cfg["tamano_letra"])
    ancho, letra, color_por = fig_cfg["ancho_mm"], fig_cfg["tamano_letra"], opciones["color_por"]
    informe = contexto.mapa.informe
    tipos_corpus = contexto.corpus["tipo_texto"].value_counts()
    texto_tipos = ", ".join(f"{int(tipos_corpus.get(t, 0))} {NOMBRE_TIPO[t]}" for t in TIPOS_TEXTO if tipos_corpus.get(t, 0) or t != "reproduccion")
    base_mapa = (f"Espacio de autores: cada punto es un autor con al menos {config['mapa']['min_textos']} textos en al menos dos "
                 f"revistas; la cercanía refleja la co-presencia en las mismas revistas (proyección de Newman, esqueleto SDSM). "
                 f"Para la proyección cuentan {texto_textos_proximidad(config['mapa']['textos_proximidad'])} "
                 f"Los {informe.get('autores_exclusivos', 0)} autores con todos sus textos en una sola revista no están en el mapa: "
                 f"se cuentan en el tamaño del cuadrado de su revista. Corpus: {len(contexto.corpus)} textos ({texto_tipos}).")
    presencia = opciones_presencia(contexto)
    criterio_decada, caracteristico_decada = textos_criterio(presencia, "la década")
    criterio_revista, caracteristico_revista = textos_criterio(presencia, "la revista")
    pies = {}

    # A — mapa general
    figura = figura_mapa_general(contexto, ancho, letra)
    _guardar(figura, carpeta, "fig_A_mapa_general", fig_cfg)
    pies["fig_A_mapa_general"] = (
        f"{base_mapa} Esqueleto: {_texto_esqueleto(informe.get('esqueleto', {}), informe.get('aristas_esqueleto'))}"
        + f". {NOTA_ESQUELETO} Color: {informe.get('n_comunidades')} comunidades detectadas por modularidad (Leiden, Q = "
        f"{informe.get('modularidad_Q')}, resolución {config['mapa']['resolucion']}), "
        + ("con nombres provisionales (comunidades.yaml). " if contexto.nombres_comunidades_usuario else "nombradas por sus revistas con más autores. ")
        + "Tamaño: nº de textos. "
        f"Anillos: {informe.get('autores_colocados_por_traduccion', 0)} autores que solo entran por traducciones, colocados en el "
        f"centro de gravedad de las revistas que los traducen (no influyen en el layout).")

    # B — décadas
    decadas = decadas_para_paneles(contexto, opciones)
    selecciones, titulos = [], []
    for decada in decadas:
        selecciones.append(por_decada(contexto, decada, "todos", opciones["n_etiquetas_paneles"]))
        titulos.append(f"{decada}s")
        if opciones["paneles_traducciones"]:
            selecciones.append(por_decada(contexto, decada, "traduccion", opciones["n_etiquetas_paneles"]))
            titulos.append(f"{decada}s · traducciones")
    figura = figura_paneles_selecciones(contexto, selecciones, titulos, ancho, _columnas(ancho, len(selecciones), opciones["paneles_traducciones"]),
                                        color_por, letra, opciones["n_etiquetas_paneles"])
    _guardar(figura, carpeta, "fig_B_decadas", fig_cfg)
    pies["fig_B_decadas"] = (
        f"{base_mapa} Cada panel enciende a los autores con {criterio_decada}"
        + (" y, a su derecha, lo mismo contando solo traducciones" if opciones["paneles_traducciones"] else "")
        + f"; color pleno: {caracteristico_decada}; color claro: el resto. Los textos sin año no entran en ninguna década. "
        + "Tamaño: nº de textos en la década (misma escala en todos los paneles). "
        + " ".join(f"{t}: {len(s.nodos)} autores del mapa ({sum(s.resumen_tipos.values())} textos)." for s, t in zip(selecciones, titulos)))

    # C — revistas
    revistas = revistas_para_paneles(contexto, opciones)
    selecciones, titulos = [], []
    for revista in revistas:
        rango = contexto.revistas.set_index("revista").loc[revista]
        etiqueta = f"{revista[:30]} ({int(rango['anio_min'])}–{int(rango['anio_max'])})" if pd.notna(rango["anio_min"]) else revista[:30]
        selecciones.append(por_revista(contexto, revista, "todos", n_etiquetas=opciones["n_etiquetas_paneles"]))
        titulos.append(etiqueta)
        if opciones["paneles_traducciones"]:
            selecciones.append(por_revista(contexto, revista, "traduccion", n_etiquetas=opciones["n_etiquetas_paneles"]))
            titulos.append("traducciones")
    figura = figura_paneles_selecciones(contexto, selecciones, titulos, ancho, _columnas(ancho, len(selecciones), opciones["paneles_traducciones"]),
                                        color_por, letra, opciones["n_etiquetas_paneles"])
    _guardar(figura, carpeta, "fig_C_revistas", fig_cfg)
    pies["fig_C_revistas"] = (
        f"{base_mapa} Cada panel enciende a los autores con {criterio_revista}; color pleno: {caracteristico_revista}; "
        f"color claro: el resto"
        + ("; el panel contiguo, lo mismo calculado solo con traducciones" if opciones["paneles_traducciones"] else "")
        + ". Cuadrado negro: la revista; cuadrados grises: las demás, con nombre las más cercanas por autores compartidos. "
        + "Tamaño: nº de textos en la revista (misma escala en todos los paneles). "
        + " ".join(s.pie.split(". Encendidos")[0].split(": autores con")[0] + f": {len(s.nodos)} autores encendidos"
                   + (" (traducciones)" if s.filtro_tipo == "traduccion" else "") + "." for s in selecciones))

    # D — mediadores
    seleccion_med = mediadores(contexto, opciones["mediadores_criterios"], opciones["mediadores_min_textos"], opciones["mediadores_n"])
    figura = figura_vista(contexto, seleccion_med, ancho, color_por, letra, titulo=opciones["titulo"])
    _guardar(figura, carpeta, "fig_D_mediadores", fig_cfg)
    seleccion_med.tabla.to_csv(os.path.join(carpeta, "tabla_mediadores.csv"), index=False, encoding="utf-8", lineterminator="\n")
    pies["fig_D_mediadores"] = f"{base_mapa} {seleccion_med.pie} Tabla completa: tabla_mediadores.csv."

    # E — arcos
    max_arcos = 3 * len(contexto.revistas) if opciones["arcos_max"] == "auto" else (int(opciones["arcos_max"]) or None)
    figura, n_arcos = figura_arcos(contexto, opciones["arcos_min_compartidos"], ancho, letra, max_arcos)
    _guardar(figura, carpeta, "fig_E_arcos", fig_cfg)
    criterio_arcos = f"los {n_arcos} pares con más autores en común (mínimo {opciones['arcos_min_compartidos']})" if max_arcos \
        else f"todos los pares con al menos {opciones['arcos_min_compartidos']} autores en común ({n_arcos})"
    pies["fig_E_arcos"] = (
        f"Revistas en orden cronológico (año del primer texto del corpus). Se dibujan {criterio_arcos}; grosor = nº de autores compartidos; color = "
        f"comunidad dominante (en el mapa) de la revista de la izquierda. Figura complementaria: no usa el mapa.")

    # F — tipos de texto
    figura = figura_tipos(contexto, ancho, letra, catalogo)
    _guardar(figura, carpeta, "fig_F_tipos_de_texto", fig_cfg)
    pies["fig_F_tipos_de_texto"] = (
        f"Proporción de textos originales, traducciones y sin clasificar (la fuente no indica si el texto es traducción) por "
        f"revista, ordenadas por año de fundación, y por década. Corpus: {len(contexto.corpus)} textos ({texto_tipos}). "
        f"'Sin clasificar' nunca se cuenta como original.")

    # Tablas
    revistas_tabla = contexto.revistas.set_index("revista")
    tabla_tipos(revistas_tabla[[f"textos_{t}" for t in TIPOS_TEXTO]].rename(columns=lambda c: c.replace("textos_", ""))) \
        .to_csv(os.path.join(carpeta, "tabla_tipos_por_revista.csv"), encoding="utf-8", lineterminator="\n")
    por_decada_tipos = contexto.corpus.dropna(subset=["decada"]).pivot_table(index="decada", columns="tipo_texto", values="autor", aggfunc="size", fill_value=0)
    tabla_tipos(por_decada_tipos).to_csv(os.path.join(carpeta, "tabla_tipos_por_decada.csv"), encoding="utf-8", lineterminator="\n")
    tabla_sin_clasificar_por_revista(contexto.corpus).to_csv(os.path.join(carpeta, "tabla_sin_clasificar_por_revista.csv"), index=False,
                                                              encoding="utf-8", lineterminator="\n")
    sin_clasificar = tabla_autores_sin_clasificar(contexto.corpus)
    sin_clasificar["en_mapa"] = sin_clasificar["autor"].isin(contexto.coordenadas.index)
    sin_clasificar["exclusivo_de"] = sin_clasificar["autor"].map(contexto.exclusivos.set_index("autor")["revista"])
    sin_clasificar.to_csv(os.path.join(carpeta, "tabla_autores_sin_clasificar.csv"), index=False, encoding="utf-8", lineterminator="\n")
    tabla_autores_traducidos(contexto).to_csv(os.path.join(carpeta, "tabla_autores_traducidos.csv"), index=False, encoding="utf-8", lineterminator="\n")

    presencias, relacionados = [], []
    for revista in contexto.revistas["revista"]:
        tabla = presencia_en_grupo(contexto.corpus, contexto.corpus["revista"] == revista, TIPOS_TEXTO, presencia["modo"],
                                   presencia["min_textos"], presencia["proporcion"])
        presencias.append(tabla.assign(revista=revista, en_mapa=tabla["autor"].isin(contexto.coordenadas.index),
                                       exclusivo=tabla["autor"].isin(contexto.exclusivos["autor"])))
        encendidos = tabla.loc[tabla["encendido"].astype(bool), "autor"]
        relacion = tabla_relatedness_revista(contexto, revista, encendidos, n=opciones["relatedness_n"])
        relacionados.append(relacion.assign(revista=revista))
    columnas = ["revista", "autor", "textos_grupo", "textos_referencia", "proporcion", "encendido", "caracteristico", "rca", "forma",
                "en_mapa", "exclusivo"]
    pd.concat(presencias)[columnas].rename(columns={"textos_grupo": "textos_revista", "textos_referencia": "textos_autor",
                                                   "encendido": "presencia", "rca": "rca_dato"}) \
        .to_csv(os.path.join(carpeta, "tabla_presencia_por_revista.csv"), index=False, encoding="utf-8", lineterminator="\n")
    relacionados = pd.concat(relacionados)
    relacionados[["revista"] + [c for c in relacionados.columns if c != "revista"]] \
        .to_csv(os.path.join(carpeta, "tabla_relatedness.csv"), index=False, encoding="utf-8", lineterminator="\n")

    with open(os.path.join(carpeta, "pies_de_figura.md"), "w", encoding="utf-8", newline="\n") as archivo:
        archivo.write("# Pies de figura\n\n")
        for nombre, pie in pies.items():
            archivo.write(f"## {nombre}\n\n{pie}\n\n")
    return pies
