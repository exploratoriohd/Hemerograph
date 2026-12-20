# -*- coding: utf-8 -*-
"""
Figuras impresas. Todas, salvo E y F, son vistas del mismo mapa de fondo.

- A: mapa general por comunidad, con rótulos de comunidad sobre el mapa.
- B: paneles por década (small multiples).
- C: paneles por revista.
- D: mediadores, todos con nombre.
- E: diagrama de arcos cronológico entre revistas (complementaria, sin mapa).
- F: proporción de tipos de texto por revista y por década (contexto).
- Vista única: una selección cualquiera (la usan la web y el CLI).

Cada función devuelve la figura de matplotlib; el pie lo compone quien llama
a partir de `Seleccion.pie` y de los datos devueltos.
"""
import numpy as np
import pandas as pd
from matplotlib.patches import Arc, Patch

from espacio_autores.datos import TIPOS_TEXTO
from espacio_autores.dibujo.estilo import COLOR_TEXTO, GRIS_OTROS, OKABE_ITO, PERFIL_IMPRESION, mm_a_pulgadas, tamano_nodo
from espacio_autores.dibujo.mapa_base import (
    dibujar_aristas, dibujar_nodos, preparar_eje, relacion_aspecto, texto_con_halo,
)
from espacio_autores.dibujo.rejilla import figura_paneles
from espacio_autores.dibujo.vista import ORDEN_FORMAS, dibujar_leyenda, dibujar_vista
from espacio_autores.mapa.construir import POSICION_TRADUCCION

ALTO_LEYENDA_MM = 32
# Por debajo de este ancho la leyenda parte sus textos en más líneas y necesita más alto.
ANCHO_ESTRECHO_MM = 120
ALTO_LEYENDA_ESTRECHA_MM = 44


def alto_leyenda(ancho_mm):
    return ALTO_LEYENDA_ESTRECHA_MM if ancho_mm < ANCHO_ESTRECHO_MM else ALTO_LEYENDA_MM
PT_A_MM = 25.4 / 72


def _titulo_ajustado(eje, texto, tamano_letra, n=None):
    """
    Título de panel en dos líneas: el nombre en negrita (recortado con '…'
    si invadiría el panel vecino; medido con el renderer, así que es
    determinista) y debajo, en gris, las fechas del paréntesis final y el nº
    de encendidos. Dentro del panel el nº lo tapaban los rótulos.
    """
    import re
    coincidencia = re.match(r"^(.*?)(?:\s\(([^()]*)\))?$", texto)
    nombre, fechas = coincidencia.group(1), coincidencia.group(2)
    detalle = " · ".join(p for p in (fechas, None if n is None else f"n = {n}") if p)
    letra_detalle = max(6.0, tamano_letra - 1)
    alto_detalle = letra_detalle * 1.25 if detalle else 0
    titulo = eje.annotate(nombre, (0, 1), xycoords="axes fraction", xytext=(0, 2 + alto_detalle), textcoords="offset points",
                          ha="left", va="bottom", fontweight="bold", fontsize=tamano_letra, color=COLOR_TEXTO)
    titulo.set_gid("titulo-panel")
    if detalle:
        eje.annotate(detalle, (0, 1), xycoords="axes fraction", xytext=(0, 2), textcoords="offset points", ha="left", va="bottom",
                     fontsize=letra_detalle, color=GRIS_OTROS).set_gid("detalle-panel")
    renderer = eje.figure.canvas.get_renderer()
    ancho_max = eje.get_window_extent(renderer).width * 0.98
    while titulo.get_window_extent(renderer).width > ancho_max and len(nombre) > 3:
        nombre = nombre.rstrip("…")[:-1].rstrip() + "…"
        titulo.set_text(nombre)
    return titulo


def titulo_de_vista(titulo, pregunta):
    """
    Título de una vista: `False`/`None`/"" = sin título (la pregunta va en el
    pie); `True` = la pregunta generada; un texto = ese texto (título editado).
    """
    if titulo is True:
        return pregunta
    if not titulo:
        return None
    return str(titulo).strip() or None


def _titulo_figura(figura, texto, tamano_letra):
    """Título de figura arriba a la izquierda (texto editable en el SVG)."""
    figura.text(0, 1, texto, ha="left", va="top", fontweight="bold", fontsize=tamano_letra + 1, color=COLOR_TEXTO,
                transform=figura.transFigure, gid="titulo-figura")


def figura_vista(contexto, seleccion, ancho_mm=180, color_por="comunidad", tamano_letra=7, titulo=False,
                 mostrar_exclusivos=False, n_cercanas=5, mostrar_revistas=True):
    """
    Una selección a ancho completo, con leyenda debajo. El título es opcional
    (en impresión la pregunta suele ir en el pie): ver `titulo_de_vista`.
    """
    titulo = titulo_de_vista(titulo, seleccion.pregunta)
    aspecto = relacion_aspecto(contexto.mapa.coordenadas)
    figura, ejes, eje_leyenda = figura_paneles(
        1, 1, ancho_mm, aspecto, alto_titulo_panel_mm=1, alto_titulo_mm=6 if titulo else 0, alto_leyenda_mm=alto_leyenda(ancho_mm),
    )
    info = dibujar_vista(ejes[0], contexto, seleccion, color_por, tamano_letra=tamano_letra - 1,
                         mostrar_exclusivos=mostrar_exclusivos, n_cercanas=n_cercanas, mostrar_revistas=mostrar_revistas)
    if titulo:
        _titulo_figura(figura, titulo, tamano_letra)
    dibujar_leyenda(eje_leyenda, info, seleccion.etiqueta_tamano)
    return figura


def figura_paneles_selecciones(contexto, selecciones, titulos, ancho_mm=180, columnas=3, color_por="comunidad",
                               tamano_letra=7, n_etiquetas=6, mostrar_revistas=True, contextos=None, titulo_figura=None):
    """
    Small multiples (Fig. B y C, y rangos de años): un panel por selección,
    misma escala de tamaño en todos los paneles para que sean comparables.
    `contextos`: un contexto por panel (mapas de periodo); por defecto, el mismo.
    `titulo_figura`: título común encima de los paneles (opcional).
    """
    aspecto = relacion_aspecto(contexto.mapa.coordenadas)
    figura, ejes, eje_leyenda = figura_paneles(
        len(selecciones), columnas, ancho_mm, aspecto, alto_titulo_panel_mm=7.5, alto_leyenda_mm=alto_leyenda(ancho_mm),
        alto_titulo_mm=6 if titulo_figura else 0,
    )
    if titulo_figura:
        _titulo_figura(figura, titulo_figura, tamano_letra)
    maximos = [s.nodos["tamano"].max() for s in selecciones if s.nodos is not None and not s.nodos.empty]
    escala = float(max(maximos)) if maximos else 1.0
    formas, entradas = [], {}
    union = {"caracteristicos": False, "no_caracteristicos": False, "revistas": False, "exclusivos": False}
    contextos = contextos or [contexto] * len(selecciones)
    for eje, seleccion, titulo, contexto_panel in zip(ejes, selecciones, titulos, contextos):
        if seleccion.nodos is not None and not seleccion.nodos.empty:
            seleccion.nodos["etiqueta"] = seleccion.nodos.index < n_etiquetas
        info = dibujar_vista(eje, contexto_panel, seleccion, color_por, escala_max=escala, tamano_letra=max(6.0, tamano_letra - 1),
                             max_pt2=18.0, mostrar_revistas=mostrar_revistas, n_cercanas=3)
        for clave in union:
            union[clave] = union[clave] or bool(info.get(clave))
        n = 0 if seleccion.nodos is None else len(seleccion.nodos)
        # El nº de encendidos va en el título: dentro del panel lo tapaban los rótulos.
        _titulo_ajustado(eje, titulo, tamano_letra, n=n)
        if n == 0:
            vacio = "sin traducciones registradas" if seleccion.filtro_tipo == "traduccion" else "sin autores del mapa"
            eje.text(0.5, 0.5, vacio, transform=eje.transAxes, ha="center", va="center", fontsize=max(6.0, tamano_letra - 1),
                     color=COLOR_TEXTO, style="italic").set_gid("panel-vacio")
        formas += [f for f in info["formas"] if f not in formas]
        for nombre, color in info["entradas"]:
            entradas.setdefault(nombre, color)
    # Una sola leyenda para todos los paneles: si los rangos de años difieren, el texto no nombra ninguno.
    criterio, etiqueta = selecciones[0].criterio_presencia, selecciones[0].etiqueta_tamano
    rangos = {getattr(sel, "rango", None) for sel in selecciones}
    rango = getattr(selecciones[0], "rango", None)
    if len(rangos) > 1 and rango:
        quitar = lambda texto: texto.replace(f"entre {int(rango[0])} y {int(rango[1])}", "en el rango del panel") if texto else texto
        criterio, etiqueta = (tuple(quitar(t) for t in criterio) if criterio else criterio), quitar(etiqueta)
    dibujar_leyenda(eje_leyenda, {"formas": [f for f in ORDEN_FORMAS if f in formas], "entradas": _unir_entradas(entradas),
                                  "escala_max": escala, "criterio_presencia": criterio, **union},
                    etiqueta, max_pt2=18.0)
    return figura


def _unir_entradas(entradas, maximo=12):
    """Entradas de color de varios paneles: en orden natural (C2 antes que C10) y un solo gris para las comunidades sin color."""
    import re
    def clave(nombre):
        numero = re.match(r"C(\d+)", nombre)
        return (int(numero.group(1)) if numero else 10 ** 6, nombre)
    con_color = sorted((n for n, c in entradas.items() if c != GRIS_OTROS), key=clave)[:maximo]
    unidas = [(n, entradas[n]) for n in con_color]
    if any(c == GRIS_OTROS for c in entradas.values()):
        grises = [n for n, c in entradas.items() if c == GRIS_OTROS]
        unidas.append((grises[0] if len(grises) == 1 else "Otras comunidades", GRIS_OTROS))
    return unidas


def figura_mapa_general(contexto, ancho_mm=180, tamano_letra=7):
    """Fig. A: todos los nodos por comunidad; rótulo de cada comunidad sobre su región."""
    coords = contexto.mapa.coordenadas
    aspecto = relacion_aspecto(coords)
    figura, ejes, _ = figura_paneles(1, 1, ancho_mm, aspecto, alto_titulo_panel_mm=1)
    eje = ejes[0]
    preparar_eje(eje, coords)
    fondo = PERFIL_IMPRESION["arista_fondo"]
    dibujar_aristas(eje, coords, contexto.aristas, alfa=fondo["alfa"], grosor=fondo["grosor"], color=fondo["color"])
    orden = coords.sort_values(["textos", "autor"], ascending=[False, True], kind="mergesort")
    colores = [contexto.colores_comunidad[int(c)] for c in orden["comunidad"]]
    tamanos = tamano_nodo(orden["textos"], maximo=coords["textos"].max(), minimo_pt2=1.0, maximo_pt2=26)
    en_layout = (orden["posicion"] != POSICION_TRADUCCION).to_numpy()
    colores = np.array(colores, dtype=object)
    dibujar_nodos(eje, orden["x"][en_layout], orden["y"][en_layout], list(colores[en_layout]), tamanos[en_layout],
                  gid="nodos", grosor_borde=0.15)
    dibujar_nodos(eje, orden["x"][~en_layout], orden["y"][~en_layout], list(colores[~en_layout]), tamanos[~en_layout],
                  forma="anillo", gid="nodos-solo-traducidos", zorder=4)
    rotular_comunidades(eje, contexto, tamano_letra)
    return figura


def rotular_comunidades(eje, contexto, tamano_letra=7, minimo=10):
    """Rótulo 'C1 · Revista' en el centro de la región de cada comunidad (mediana de sus nodos del layout)."""
    from adjustText import adjust_text
    coords = contexto.mapa.coordenadas
    coords = coords[coords["posicion"] != POSICION_TRADUCCION]
    textos = []
    for comunidad, filas in coords.groupby("comunidad", sort=True):
        if len(filas) < minimo:
            continue
        texto = texto_con_halo(eje, filas["x"].median(), filas["y"].median(), contexto.nombres_comunidad[int(comunidad)],
                               tamano=tamano_letra, peso="bold")
        texto.set_gid(f"etiquetas-comunidad-{int(comunidad) + 1}")
        textos.append(texto)
    if len(textos) > 1:
        adjust_text(textos, ax=eje, iter_lim=200, time_lim=20, only_move={"text": "xy"}, expand=(1.05, 1.2))
    return textos


def figura_arcos(contexto, min_compartidos=3, ancho_mm=180, tamano_letra=7, max_arcos=None):
    """
    Fig. E: revistas en orden cronológico (año del primer texto) sobre una
    línea; un arco por par de revistas con al menos `min_compartidos` autores
    en común (grosor = autores compartidos); color = comunidad dominante de la
    revista de la izquierda (la de más textos de sus autores del mapa).
    Con `max_arcos` solo se dibujan los pares más fuertes (si no, con decenas
    de revistas el diagrama es ilegible).
    """
    revistas = contexto.revistas.reset_index(drop=True)
    posicion = {r: k for k, r in enumerate(revistas["revista"])}
    corpus = contexto.corpus
    autores_revista = corpus.groupby("revista")["autor"].agg(lambda s: set(s.unique()))
    comunidad = contexto.coordenadas["comunidad"]
    con_comunidad = corpus[corpus["autor"].isin(comunidad.index)].assign(comunidad=lambda d: d["autor"].map(comunidad))
    dominante = con_comunidad.groupby("revista")["comunidad"].agg(lambda s: int(s.value_counts().sort_index().idxmax()))

    pares = []
    nombres = list(revistas["revista"])
    for a in range(len(nombres)):
        for b in range(a + 1, len(nombres)):
            compartidos = len(autores_revista[nombres[a]] & autores_revista[nombres[b]])
            if compartidos >= min_compartidos:
                pares.append((a, b, compartidos))
    if max_arcos is not None and len(pares) > max_arcos:
        pares = sorted(pares, key=lambda p: (-p[2], p[0], p[1]))[:max_arcos]
    letra = max(5.0, min(tamano_letra - 1, 180 / max(len(nombres), 1) * 1.6))
    rotulos = [f"{r[:28]}" + (f" ({int(a)})" if pd.notna(a) else "") for r, a in zip(revistas["revista"], revistas["anio_min"])]
    alto_rotulos_mm = max(len(t) for t in rotulos) * letra * 0.56 * PT_A_MM + 3 if rotulos else 10
    alto_arcos_mm = max(45.0, ancho_mm * 0.32)
    alto_mm = alto_arcos_mm + alto_rotulos_mm
    import matplotlib.pyplot as plt
    figura = plt.figure(figsize=(mm_a_pulgadas(ancho_mm), mm_a_pulgadas(alto_mm)))
    fraccion = alto_rotulos_mm / alto_mm
    eje = figura.add_axes([0.01, fraccion, 0.98, 1 - fraccion - 0.01])
    maximo = max((p[2] for p in pares), default=1)
    altura_max = 0
    for a, b, compartidos in sorted(pares, key=lambda p: p[2]):
        ancho = b - a
        color = contexto.colores_comunidad.get(dominante.get(nombres[a], -1), GRIS_OTROS)
        arco = Arc(((a + b) / 2, 0), ancho, ancho, theta1=0, theta2=180, lw=0.3 + 2.7 * compartidos / maximo,
                   color=color, alpha=0.65)
        arco.set_gid(f"arco-{a}-{b}")
        eje.add_patch(arco)
        altura_max = max(altura_max, ancho / 2)
    eje.scatter(range(len(nombres)), [0] * len(nombres), s=6, color=COLOR_TEXTO, zorder=3).set_gid("revistas")
    eje.set_xlim(-1, len(nombres))
    eje.set_ylim(0, altura_max * 1.05 + 0.5)
    eje.set_aspect("auto")
    eje.set_axis_off()
    eje_texto = figura.add_axes([0.01, 0.0, 0.98, fraccion])
    eje_texto.set_xlim(-1, len(nombres))
    eje_texto.set_ylim(0, 1)
    eje_texto.set_axis_off()
    for k, rotulo in enumerate(rotulos):
        eje_texto.text(k, 0.98, rotulo, rotation=90, ha="center", va="top", fontsize=letra).set_gid(f"revista-{k}")
    return figura, len(pares)


def figura_tipos(contexto, ancho_mm=180, tamano_letra=7, catalogo=None):
    """
    Fig. F: proporción de original / traducción / reproducción / sin clasificar,
    por revista (ordenadas por año de fundación) y por década. Barras apiladas
    al 100 %; la traducción lleva además trama para leerse en escala de grises.
    """
    import matplotlib.pyplot as plt
    revistas = contexto.revistas.copy()
    if catalogo is not None and {"Revista", "anio_inicio"}.issubset(catalogo.columns):
        from components.revistas_pais import normalizar_serie_revista
        cat = catalogo.assign(_n=normalizar_serie_revista(catalogo["Revista"])).drop_duplicates("_n").set_index("_n")["anio_inicio"]
        fundacion = normalizar_serie_revista(revistas["revista"]).map(cat)
        revistas["fundacion"] = fundacion.fillna(revistas["anio_min"]).values
    else:
        revistas["fundacion"] = revistas["anio_min"]
    revistas = revistas.sort_values(["fundacion", "revista"], kind="mergesort").reset_index(drop=True)

    colores = {"original": "#0072B2", "traduccion": "#E69F00", "reproduccion": "#009E73", "desconocido": "#d9d9d9"}
    tramas = {"original": None, "traduccion": "////", "reproduccion": "....", "desconocido": None}
    nombres = {"original": "Original", "traduccion": "Traducción", "reproduccion": "Reproducción", "desconocido": "Sin clasificar"}
    tipos = [t for t in TIPOS_TEXTO if revistas[f"textos_{t}"].sum() > 0]

    decadas = contexto.corpus.dropna(subset=["decada"]).pivot_table(index="decada", columns="tipo_texto", values="autor",
                                                                    aggfunc="size", fill_value=0).sort_index()
    n_rev, n_dec = len(revistas), len(decadas)
    fila_mm = 3.0
    alto_mm = (n_rev + n_dec) * fila_mm + 32
    figura = plt.figure(figsize=(mm_a_pulgadas(ancho_mm), mm_a_pulgadas(alto_mm)))
    izquierda = 0.40
    alto_rev = n_rev * fila_mm / alto_mm
    alto_dec = n_dec * fila_mm / alto_mm
    eje_rev = figura.add_axes([izquierda, 1 - (8 / alto_mm) - alto_rev, 0.55, alto_rev])
    eje_dec = figura.add_axes([izquierda, 14 / alto_mm, 0.55, alto_dec])

    def barras(eje, etiquetas, conteos, titulo):
        totales = conteos.sum(axis=1).replace(0, np.nan)
        base = np.zeros(len(conteos))
        y = np.arange(len(conteos))[::-1]
        for tipo in tipos:
            valores = (conteos[tipo] / totales * 100).fillna(0).to_numpy() if tipo in conteos.columns else np.zeros(len(conteos))
            barras_tipo = eje.barh(y, valores, left=base, color=colores[tipo], hatch=tramas[tipo], edgecolor="white",
                                   linewidth=0.3, height=0.8, label=nombres[tipo])
            for k, barra in enumerate(barras_tipo.patches):
                barra.set_gid(f"barras-{tipo}-{k}")
            base += valores
        eje.set_yticks(y, etiquetas, fontsize=tamano_letra - 1)
        eje.set_xlim(0, 100)
        eje.set_ylim(-0.6, len(conteos) - 0.4)
        eje.tick_params(axis="x", labelsize=tamano_letra - 1, length=2)
        eje.tick_params(axis="y", length=0)
        for lado in ("top", "right", "left"):
            eje.spines[lado].set_visible(False)
        eje.set_title(titulo, loc="left", fontweight="bold", fontsize=tamano_letra, x=-0.72)
        for k, total in enumerate(conteos.sum(axis=1)):
            eje.text(101, y[k], f"{int(total)}", va="center", fontsize=tamano_letra - 1.5, color=GRIS_OTROS)

    etiquetas_rev = [f"{r[:38]} ({int(f)})" if pd.notna(f) else r[:38] for r, f in zip(revistas["revista"], revistas["fundacion"])]
    conteos_rev = revistas[[f"textos_{t}" for t in tipos]].rename(columns=lambda c: c.replace("textos_", ""))
    barras(eje_rev, etiquetas_rev, conteos_rev, "a) Por revista (orden de fundación) · % de textos; a la derecha, nº de textos")
    barras(eje_dec, [f"{int(d)}s" for d in decadas.index], decadas.reindex(columns=tipos, fill_value=0), "b) Por década")
    eje_dec.set_xlabel("% de textos", fontsize=tamano_letra - 1)
    figura.legend(handles=[Patch(facecolor=colores[t], hatch=tramas[t], edgecolor="white", label=nombres[t]) for t in tipos],
                  loc="lower left", bbox_to_anchor=(0.0, 0.0), ncol=len(tipos), frameon=False, fontsize=tamano_letra - 0.5).set_gid("leyenda")
    return figura
