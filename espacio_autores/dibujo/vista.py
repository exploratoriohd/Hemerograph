# -*- coding: utf-8 -*-
"""
Vista con selección sobre el mapa de fondo, al estilo del Product Space:

- fondo: todos los nodos del mapa, gris claro y pequeños; aristas del
  esqueleto casi invisibles;
- revistas: un cuadrado en el centro de gravedad de sus autores, con área
  según su nº de autores exclusivos (escala acotada). Jerarquía: la revista
  seleccionada, cuadrado oscuro relleno y nombre en negrita
  ("Cyrano · 84 exclusivos"); las demás, gris muy claro y sin nombre, salvo
  las 4–5 más cercanas (por autores compartidos), con nombre en gris medio.
  Sin revista seleccionada, todas con nombre en gris medio. Con un rango de
  años, las revistas sin textos en el rango casi desaparecen;
- encendidos: color de su comunidad (o país); pleno si son autores
  característicos del grupo, más claro si solo cumplen el mínimo de textos;
- forma según el tipo de texto (se lee en escala de grises): original =
  círculo relleno; traducción = anillo; original y traducción = círculo
  relleno dentro de un anillo; sin clasificar = triángulo; reproducción =
  rombo; traductor fuera del mapa = pentágono;
- rótulos de los encendidos con más textos, separados por repulsión, con
  líneas guía, y que nunca tapan el cuadrado de la revista seleccionada.

Solo dibuja: recibe un `Contexto` y una `Seleccion` ya calculados.
"""
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.lines import Line2D

from espacio_autores.dibujo.estilo import (
    ALFA_REVISTA_INACTIVA, BORDE_REVISTA, ESCALA_SIN_CLASIFICAR, GRIS_SIN_CLASIFICAR, PERFIL_IMPRESION, COLOR_REVISTA_SELECCIONADA, COLOR_TEXTO, GRIS_FONDO, GRIS_NOMBRE_REVISTA,
    GRIS_OTROS, GRIS_REVISTA, aclarar, colores_por_grupo, tamano_nodo, tamano_revista,
)
from espacio_autores.dibujo.mapa_base import dibujar_aristas, dibujar_fondo, dibujar_nodos, preparar_eje, texto_con_halo
from espacio_autores.dibujo.rotulos import colocar_rotulos
from espacio_autores.seleccion.presencia import (
    FORMA_AMBOS, FORMA_DESCONOCIDO, FORMA_ORIGINAL, FORMA_REPRODUCCION, FORMA_TRADUCCION, FORMA_TRADUCTOR,
)

ITERACIONES_ETIQUETAS = 3000   # tope; la repulsión se detiene antes en cuanto nada se mueve
COLOR_EXCLUSIVOS = "#555555"

TEXTO_FORMA = {
    FORMA_ORIGINAL: "Original",
    FORMA_TRADUCCION: "Traducción",
    FORMA_AMBOS: "Original y traducción",
    FORMA_DESCONOCIDO: "Sin clasificar",
    FORMA_REPRODUCCION: "Reproducción",
    FORMA_TRADUCTOR: "Traductor (fuera del mapa)",
}
ORDEN_FORMAS = list(TEXTO_FORMA)


def etiqueta_corta(nombre):
    """'Gómez de la Serna, Ramón' -> 'Gómez de la Serna, R.'"""
    if "," not in str(nombre):
        return str(nombre)
    apellidos, nombres = [p.strip() for p in str(nombre).split(",", 1)]
    iniciales = " ".join(f"{n[0]}." for n in nombres.split() if n)
    return f"{apellidos}, {iniciales}" if iniciales else apellidos


def colores_nodos(contexto, nodos, color_por="comunidad", max_grupos=7):
    """
    Colores de los encendidos (pleno si es característico, claro si no) y
    entradas de leyenda [(nombre, color)] de los grupos presentes en la vista.
    """
    if color_por == "pais":
        paises = contexto.coordenadas["pais_autor"].reindex(nodos["autor"]).values
        conteo = pd.Series(paises).dropna().value_counts()
        principales = list(conteo.sort_index().sort_values(ascending=False, kind="mergesort").index[:max_grupos])
        mapa = colores_por_grupo(principales)
        colores = [mapa.get(p, GRIS_OTROS) for p in paises]
        entradas = [(contexto.nombres_pais.get(p, p), mapa[p]) for p in principales]
        if any(p not in mapa for p in paises):
            entradas.append(("Otros / sin país", GRIS_OTROS))
    else:
        colores = [contexto.colores_comunidad.get(int(c), GRIS_OTROS) for c in nodos["comunidad"]]
        # Comunidad -1: traductores fuera del mapa (sin comunidad); van en gris y sin entrada de color.
        presentes = nodos.loc[nodos["comunidad"].isin(contexto.colores_comunidad), "comunidad"].unique()
        con_color = sorted(int(c) for c in presentes if contexto.colores_comunidad[int(c)] != GRIS_OTROS)[:max_grupos]
        entradas = [(contexto.nombres_comunidad[c], contexto.colores_comunidad[c]) for c in con_color]
        grises = sorted(int(c) + 1 for c in presentes if contexto.colores_comunidad[int(c)] == GRIS_OTROS)
        if grises:
            rango = f"C{grises[0]}" if len(grises) == 1 else f"C{grises[0]}–C{grises[-1]}"
            entradas.append((f"{rango} · otras comunidades", GRIS_OTROS))
    if "caracteristico" in nodos.columns:
        colores = [c if bool(car) else aclarar(c) for c, car in zip(colores, nodos["caracteristico"])]
    return colores, entradas


def estilo_revistas(contexto, revista_destacada=None, rango=None, n_cercanas=5):
    """
    Cómo se dibuja cada revista (común a impresión y web). Una fila por
    revista: x, y, exclusivos, lado (pt), relleno, borde, alfa, rotulo
    ("" = sin nombre), color_rotulo, negrita, destacada, activa.
    """
    capa = contexto.capa_revistas
    if capa.empty:
        return pd.DataFrame()
    estilo = capa[["x", "y", "exclusivos", "autores_mapa", "anio_min", "anio_max", "dispersion"]].copy()
    estilo["lado"] = tamano_revista(estilo["exclusivos"], estilo["exclusivos"].max())
    activas = contexto.revistas_activas(rango) if rango else set(estilo.index)
    estilo["activa"] = estilo.index.isin(activas)
    estilo["destacada"] = estilo.index.isin([revista_destacada] if revista_destacada is not None else [])
    estilo["relleno"] = np.where(estilo["destacada"], COLOR_REVISTA_SELECCIONADA, GRIS_REVISTA)
    estilo["borde"] = np.where(estilo["destacada"], COLOR_REVISTA_SELECCIONADA, BORDE_REVISTA)
    estilo["alfa"] = np.where(estilo["activa"] | estilo["destacada"], 1.0, ALFA_REVISTA_INACTIVA)
    if revista_destacada in estilo.index:
        con_nombre = set(contexto.revistas_cercanas(revista_destacada, n_cercanas))
    else:
        con_nombre = set(estilo.index)
    # El cuadrado conserva el tamaño global (comparable entre vistas); el rótulo cuenta los exclusivos del rango.
    rotulo_exclusivos = estilo["exclusivos"].copy()
    if rango and revista_destacada in estilo.index:
        rotulo_exclusivos[revista_destacada] = len(contexto.exclusivos_de(revista_destacada, rango))
    estilo["rotulo"] = [
        (f"{r} · {int(n)} exclusivos" if n else r) if d else (r if (r in con_nombre and a) else "")
        for r, n, d, a in zip(estilo.index, rotulo_exclusivos, estilo["destacada"], estilo["activa"])
    ]
    estilo["color_rotulo"] = np.where(estilo["destacada"], COLOR_REVISTA_SELECCIONADA, GRIS_NOMBRE_REVISTA)
    estilo["negrita"] = estilo["destacada"]
    return estilo


def dibujar_revistas(eje, estilo, tamano_letra=6):
    """
    Cuadrados de las revistas (la destacada encima de todo) y sus nombres,
    justo debajo del cuadrado.

    Returns:
        tuple: (cuadrado destacado o None, nombre destacado o None, nombres de las demás)
    """
    if estilo.empty:
        return None, None, []
    normales = estilo[~estilo["destacada"]]
    for alfa, grupo in normales.groupby("alfa"):
        eje.scatter(grupo["x"], grupo["y"], s=grupo["lado"] ** 2, marker="s", facecolors=grupo["relleno"].tolist(),
                    edgecolors=grupo["borde"].tolist(), linewidths=0.4, alpha=alfa, zorder=3).set_gid(f"revistas-{alfa:g}")
    cuadrado = None
    destacada = estilo[estilo["destacada"]]
    if len(destacada):
        cuadrado = eje.scatter(destacada["x"], destacada["y"], s=destacada["lado"] ** 2, marker="s",
                               facecolors=COLOR_REVISTA_SELECCIONADA, edgecolors="white", linewidths=0.6, zorder=7)
        cuadrado.set_gid("revista-seleccionada")
    # Desplazamiento en datos equivalente a medio lado + 1.5 pt (texto normal, no anotación, para poder moverlo).
    puntos_a_datos = eje.figure.dpi / 72 / eje.transData.get_matrix()[1, 1]
    nombre_destacado, nombres = None, []
    for revista, fila in estilo[estilo["rotulo"] != ""].iterrows():
        letra = tamano_letra if fila["destacada"] else max(4.5, tamano_letra - 1.5)
        texto = eje.text(fila["x"], fila["y"] - (fila["lado"] / 2 + 1.5) * puntos_a_datos, fila["rotulo"], ha="center", va="top",
                         fontsize=letra, color=fila["color_rotulo"], fontweight="bold" if fila["negrita"] else "normal",
                         zorder=8 if fila["destacada"] else 7,
                         bbox=dict(boxstyle="round,pad=0.08", facecolor="white", edgecolor="none", alpha=0.9))
        if fila["destacada"]:
            texto.set_gid("nombre-revista-seleccionada")
            nombre_destacado = texto
        else:
            texto.set_gid(f"nombre-revista-{len(nombres)}")
            nombres.append(texto)
    return cuadrado, nombre_destacado, nombres


def dibujar_vista(eje, contexto, seleccion, color_por="comunidad", escala_max=None, tamano_letra=6, etiquetar=True,
                  max_pt2=30.0, mostrar_revistas=True, mostrar_exclusivos=False, n_cercanas=5):
    """
    Dibuja la vista en `eje`.

    Returns:
        dict: lo que la leyenda común necesita (formas y grupos presentes,
        escala, si hay característicos y no característicos, revistas...).
    """
    coords = contexto.mapa.coordenadas
    preparar_eje(eje, coords)
    fondo = PERFIL_IMPRESION["arista_fondo"]
    dibujar_aristas(eje, coords, contexto.aristas, alfa=fondo["alfa"], grosor=fondo["grosor"], color=fondo["color"])
    dibujar_fondo(eje, coords, tamano=0.7)

    revista = getattr(seleccion, "revista", None)
    estilo = estilo_revistas(contexto, revista, getattr(seleccion, "rango", None), n_cercanas) if mostrar_revistas else pd.DataFrame()
    cuadrado, nombre_destacado, nombres_revistas = dibujar_revistas(eje, estilo, tamano_letra) if mostrar_revistas else (None, None, [])

    info = {"formas": [], "entradas": [], "escala_max": escala_max or 1, "revistas": mostrar_revistas and not estilo.empty,
            "caracteristicos": False, "no_caracteristicos": False, "exclusivos": False,
            "criterio_presencia": getattr(seleccion, "criterio_presencia", ())}
    if mostrar_exclusivos and revista:
        disco = contexto.disco_exclusivos(revista, seleccion.rango)
        if len(disco):
            eje.scatter(disco["x"], disco["y"], s=1.6, c=COLOR_EXCLUSIVOS, linewidths=0, zorder=4).set_gid("exclusivos")
            info["exclusivos"] = True

    nodos = seleccion.nodos
    if nodos is None or nodos.empty:
        rotular_nodos(eje, pd.DataFrame(columns=["autor", "x", "y"]), None, tamano_letra, cuadrado, nombre_destacado, nombres_revistas)
        return info

    # Aristas entre autores encendidos: más oscuras, por encima del fondo y por debajo de los nodos.
    encendida = PERFIL_IMPRESION["arista_encendida"]
    dibujar_aristas(eje, coords, contexto.aristas, alfa=encendida["alfa"], grosor=encendida["grosor"], color=encendida["color"],
                    zorder=2, gid="aristas-encendidas", solo_entre=set(nodos["autor"]))
    escala_max = escala_max or float(nodos["tamano"].max())
    colores, entradas = colores_nodos(contexto, nodos, color_por)
    nodos = nodos.assign(_color=colores, _s=tamano_nodo(nodos["tamano"], maximo=escala_max, minimo_pt2=2.0, maximo_pt2=max_pt2))
    nodos = nodos.sort_values(["_s", "autor"], ascending=[False, True], kind="mergesort")

    def capa(forma):
        return nodos[nodos["forma"] == forma]

    for forma, estilo_nodo, gid in ((FORMA_ORIGINAL, "relleno", "encendidos-original"), (FORMA_AMBOS, "relleno", "encendidos-ambos"),
                                    (FORMA_REPRODUCCION, "rombo", "encendidos-reproduccion")):
        sub = capa(forma)
        dibujar_nodos(eje, sub["x"], sub["y"], sub["_color"].tolist(), sub["_s"], forma=estilo_nodo, gid=gid, zorder=4)
    sub = capa(FORMA_AMBOS)  # anillo exterior, separado del círculo
    if len(sub):
        eje.scatter(sub["x"], sub["y"], s=sub["_s"] * 2.6, facecolors="none", edgecolors=COLOR_TEXTO,
                    linewidths=0.5, zorder=4).set_gid("encendidos-ambos-anillo")
    sub = capa(FORMA_DESCONOCIDO)
    if len(sub):
        eje.scatter(sub["x"], sub["y"], s=sub["_s"] * ESCALA_SIN_CLASIFICAR, c=GRIS_SIN_CLASIFICAR, marker="^", edgecolors="white", linewidths=0.2,
                    zorder=4).set_gid("encendidos-sin-clasificar")
    sub = capa(FORMA_TRADUCCION)
    dibujar_nodos(eje, sub["x"], sub["y"], sub["_color"].tolist(), sub["_s"], forma="anillo", gid="encendidos-traduccion", zorder=5)
    sub = capa(FORMA_TRADUCTOR)
    if len(sub):
        eje.scatter(sub["x"], sub["y"], s=sub["_s"], c=sub["_color"].tolist(), marker="p", edgecolors=COLOR_TEXTO,
                    linewidths=0.4, zorder=5).set_gid("encendidos-traductores")

    if etiquetar:
        rotular_nodos(eje, nodos[nodos["etiqueta"]], nodos, tamano_letra, cuadrado, nombre_destacado, nombres_revistas)
    else:
        rotular_nodos(eje, nodos.iloc[:0], nodos, tamano_letra, cuadrado, nombre_destacado, nombres_revistas)

    caracteristico = nodos["caracteristico"].astype(bool) if "caracteristico" in nodos.columns else pd.Series(True, index=nodos.index)
    info.update({
        "formas": [f for f in ORDEN_FORMAS if (nodos["forma"] == f).any()],
        "entradas": entradas, "escala_max": escala_max,
        "caracteristicos": bool(caracteristico.any()), "no_caracteristicos": bool((~caracteristico).any()),
    })
    return info


def caja_cuadrado(eje, cuadrado, margen_px=0.0):
    """Caja (en píxeles) del cuadrado de la revista seleccionada: (x0, y0, x1, y1)."""
    centro = eje.transData.transform(cuadrado.get_offsets()[0])
    mitad = np.sqrt(cuadrado.get_sizes()[0]) * eje.figure.dpi / 72 / 2 + margen_px
    return centro[0] - mitad, centro[1] - mitad, centro[0] + mitad, centro[1] + mitad


def _caja_px(texto, renderer, margen=1.5):
    caja = texto.get_window_extent(renderer)
    return caja.width + 2 * margen, caja.height + 2 * margen


def _linea_guia(eje, ancla_px, centro_px, tamano_px, gid):
    """Línea del punto al borde más cercano del rótulo (solo si el rótulo no está pegado al punto)."""
    mitad = np.asarray(tamano_px) / 2
    borde = np.clip(ancla_px, centro_px - mitad, centro_px + mitad)
    if np.hypot(*(borde - ancla_px)) < 4:
        return
    a, b = eje.transData.inverted().transform(np.vstack([ancla_px, borde]))
    # Debajo de todos los rótulos (autores y revistas): una línea nunca tacha un nombre.
    eje.plot([a[0], b[0]], [a[1], b[1]], color="#555555", lw=0.3, zorder=5.5, solid_capstyle="butt")[0].set_gid(gid)


def rotular_nodos(eje, rotulados, todos, tamano_letra=6, cuadrado=None, nombre_destacado=None, nombres_revistas=()):
    """
    Rótulos de los encendidos con más textos y nombres de revista, colocados
    juntos por repulsión determinista (`colocar_rotulos`): no se solapan entre
    sí, no salen del eje y ningún rótulo tapa el cuadrado de la revista
    seleccionada ni su nombre (que queda fijo debajo del cuadrado). Cada autor queda unido a su rótulo por una línea guía; los
    nombres de revista parten pegados a su cuadrado.
    """
    renderer = eje.figure.canvas.get_renderer()
    pt = eje.figure.dpi / 72
    textos, anclas, distancias, guias = [], [], [], []
    for k, (_, fila) in enumerate(rotulados.iterrows()):
        sufijo = " (trad.)" if fila.get("es_traductor") else ""
        texto = texto_con_halo(eje, fila["x"], fila["y"], etiqueta_corta(fila["autor"]) + sufijo, tamano=tamano_letra)
        texto.set_zorder(9)
        texto.set_gid(f"etiquetas-{k}")
        textos.append(texto)
        anclas.append(eje.transData.transform((fila["x"], fila["y"])))
        distancias.append(tamano_letra * 0.9 * pt)
        guias.append(True)
    autores = list(textos)
    for texto in nombres_revistas:
        x, y = texto.get_position()
        lado = 6 * pt
        texto.set_va("center")
        textos.append(texto)
        # El nombre está debajo de su cuadrado: el ancla es el centro del cuadrado.
        alto = _caja_px(texto, renderer)[1]
        centro = eje.transData.transform((x, y)) + np.array([0.0, alto / 2 + 1.5 * pt + lado / 2])
        anclas.append(centro)
        distancias.append(lado / 2 + 1.5 * pt)
        guias.append(False)
    if not textos:
        return []
    anclas = np.array(anclas)
    tamanos = [_caja_px(t, renderer) for t in textos]
    obstaculos = [caja_cuadrado(eje, cuadrado, 1.5 * pt)] if cuadrado is not None else []
    if nombre_destacado is not None:   # fijo bajo su cuadrado: los demás rótulos lo esquivan
        caja = nombre_destacado.get_window_extent(renderer)
        obstaculos.append((caja.x0 - 1.5, caja.y0 - 1.5, caja.x1 + 1.5, caja.y1 + 1.5))
    # Los puntos rotulados también son obstáculos para los rótulos de los demás.
    radio = 2.5 * pt
    obstaculos += [(a[0] - radio, a[1] - radio, a[0] + radio, a[1] + radio) for a in anclas[:len(autores)]]
    referencia = eje.transData.transform(cuadrado.get_offsets()[0]) if cuadrado is not None else None
    caja_eje = eje.get_window_extent(renderer)
    centros = colocar_rotulos(anclas, tamanos, obstaculos, distancia=np.array(distancias), iteraciones=ITERACIONES_ETIQUETAS,
                              referencia=referencia, limites=(caja_eje.x0, caja_eje.y0, caja_eje.x1, caja_eje.y1))
    inversa = eje.transData.inverted()
    eje._rotulos_espacio = textos   # para comprobar solapes desde fuera (tests)
    for k, (texto, centro) in enumerate(zip(textos, centros)):
        texto.set_ha("center")
        texto.set_va("center")
        texto.set_position(inversa.transform(centro))
        if guias[k]:
            _linea_guia(eje, anclas[k], centro, tamanos[k], f"guia-{k}")
    return autores


def _valores_escala(maximo):
    """Tres valores redondos para la leyenda de tamaño."""
    if maximo <= 1:
        return [1]
    candidatos = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000]
    grandes = [c for c in candidatos if c <= maximo]
    return sorted({1, grandes[len(grandes) // 2], grandes[-1]})


def marcador_leyenda(forma, color="#555555"):
    """Manejador de leyenda (matplotlib) de una forma; tupla para 'original y traducción' (círculo dentro de anillo)."""
    if forma == "no_presente":
        return Line2D([], [], marker="o", linestyle="", markersize=2.2, markerfacecolor=GRIS_FONDO, markeredgewidth=0)
    if forma == FORMA_TRADUCCION:
        return Line2D([], [], marker="o", linestyle="", markersize=5, markerfacecolor="none", markeredgecolor=color, markeredgewidth=0.8)
    if forma == FORMA_AMBOS:
        return (Line2D([], [], marker="o", linestyle="", markersize=7.5, markerfacecolor="none", markeredgecolor=COLOR_TEXTO,
                       markeredgewidth=0.5),
                Line2D([], [], marker="o", linestyle="", markersize=4.2, markerfacecolor=color, markeredgecolor="white",
                       markeredgewidth=0.4))
    if forma == FORMA_DESCONOCIDO:
        return Line2D([], [], marker="^", linestyle="", markersize=3.8, markerfacecolor=GRIS_SIN_CLASIFICAR, markeredgecolor="white",
                      markeredgewidth=0.2)
    if forma == FORMA_REPRODUCCION:
        return Line2D([], [], marker="D", linestyle="", markersize=4, markerfacecolor=color, markeredgecolor="white")
    if forma == FORMA_TRADUCTOR:
        return Line2D([], [], marker="p", linestyle="", markersize=5, markerfacecolor="white", markeredgecolor=COLOR_TEXTO)
    return Line2D([], [], marker="o", linestyle="", markersize=5, markerfacecolor=color, markeredgecolor="white")


def entradas_leyenda(info):
    """
    Entradas de la leyenda, solo con lo presente en la vista:
    {"Tipo de texto": [(clave, texto)], "Comunidad": [(nombre, color)], "Presencia": [(clave, texto)]}.
    Las usan la leyenda impresa y la web, para que digan lo mismo.
    """
    tipos = [("no_presente", "No presente")] + [(f, TEXTO_FORMA[f]) for f in info["formas"]]
    presencia = []
    criterio = info.get("criterio_presencia") or ()
    if criterio and info.get("caracteristicos"):
        presencia.append(("pleno", f"Color pleno: {criterio[1]}"))
    if criterio and info.get("no_caracteristicos"):
        presencia.append(("claro", f"Color claro: {criterio[0]}"))
    if info.get("revistas"):
        presencia.append(("revista", "Revista (centro de sus autores); tamaño = nº de autores exclusivos"))
    if info.get("exclusivos"):
        presencia.append(("exclusivo", "Autores exclusivos de la revista (fuera del mapa)"))
    return {"Tipo de texto": tipos, "Comunidad": list(info["entradas"]), "Presencia": presencia}


# Ancho medio de un carácter de DejaVu Sans, en fracciones del cuerpo de letra (para partir líneas).
ANCHO_CARACTER = 0.6
# Columna donde empieza el bloque «Comunidad», en fracción del ancho de la figura.
X_BLOQUE_COMUNIDAD = 0.5


def _partir(texto, ancho_mm, tamano_pt):
    """Parte `texto` en líneas que caben en `ancho_mm` con letra de `tamano_pt` (estimación determinista)."""
    import textwrap
    caracteres = max(12, int(ancho_mm / (ANCHO_CARACTER * tamano_pt * 25.4 / 72)))
    return textwrap.fill(texto, caracteres, break_on_hyphens=False)


def dibujar_leyenda(eje, info, etiqueta_tamano="nº de textos", max_pt2=30.0, columnas_grupos=1):
    """
    Leyenda común en un eje vacío, en dos bloques: «Tipo de texto» (formas
    presentes y escala de tamaño) y «Comunidad» (colores con su nombre);
    debajo, qué significan el color pleno y el claro, y los cuadrados. Los
    textos largos se parten según el ancho de la figura (a 85 mm no caben en
    una línea).
    """
    eje.set_axis_off()
    ancho_mm = eje.get_position().width * eje.figure.get_figwidth() * 25.4
    letra = float(plt.rcParams["legend.fontsize"]) if not isinstance(plt.rcParams["legend.fontsize"], str) else 6.5
    sangria_mm = 6.0   # marcador y separación antes del texto
    bloques = entradas_leyenda(info)
    manejadores = [marcador_leyenda(clave) for clave, _ in bloques["Tipo de texto"]]
    etiquetas = [texto for _, texto in bloques["Tipo de texto"]]
    for valor in _valores_escala(info["escala_max"]):
        area = float(tamano_nodo(np.array([valor]), maximo=info["escala_max"], minimo_pt2=2.0, maximo_pt2=max_pt2)[0])
        manejadores.append(Line2D([], [], marker="o", linestyle="", markersize=np.sqrt(area), markerfacecolor="#bbbbbb",
                                  markeredgecolor="white", markeredgewidth=0.3))
        etiquetas.append(str(valor))
    izquierda = eje.legend(handles=manejadores, labels=etiquetas, loc="upper left", bbox_to_anchor=(0, 1), frameon=False, ncol=2,
                           title=_partir(f"Tipo de texto · tamaño = {etiqueta_tamano}", X_BLOQUE_COMUNIDAD * ancho_mm - 3, letra * 0.85),
                           title_fontsize="small", alignment="left",
                           handletextpad=0.3, labelspacing=0.25, borderaxespad=0.2)
    izquierda.set_gid("leyenda-tipo-de-texto")
    eje.add_artist(izquierda)

    if bloques["Comunidad"]:
        grupos = [Line2D([], [], marker="o", linestyle="", markersize=4.5, markerfacecolor=color, markeredgecolor="white",
                         markeredgewidth=0.3, label=nombre) for nombre, color in bloques["Comunidad"]]
        derecha = eje.legend(handles=grupos, loc="upper left", bbox_to_anchor=(X_BLOQUE_COMUNIDAD, 1), frameon=False, ncol=columnas_grupos,
                             title="Comunidad", title_fontsize="small", alignment="left", handletextpad=0.3,
                             labelspacing=0.25, columnspacing=1.0, borderaxespad=0.2)
        derecha.set_gid("leyenda-comunidad")
        eje.add_artist(derecha)

    if bloques["Presencia"]:
        manejadores = []
        for clave, _ in bloques["Presencia"]:
            if clave in ("pleno", "claro"):
                relleno = "#555555" if clave == "pleno" else aclarar("#555555")
                manejadores.append(Line2D([], [], marker="o", linestyle="", markersize=5, markerfacecolor=relleno, markeredgecolor="white"))
            elif clave == "revista":
                manejadores.append(Line2D([], [], marker="s", linestyle="", markersize=5, markerfacecolor=GRIS_REVISTA,
                                          markeredgecolor=BORDE_REVISTA))
            else:
                manejadores.append(Line2D([], [], marker="o", linestyle="", markersize=2, markerfacecolor=COLOR_EXCLUSIVOS,
                                          markeredgewidth=0))
        textos = [_partir(texto, ancho_mm - sangria_mm, letra) for _, texto in bloques["Presencia"]]
        abajo = eje.legend(handles=manejadores, labels=textos, loc="lower left",
                           bbox_to_anchor=(0, 0), frameon=False, ncol=1, handletextpad=0.3, labelspacing=0.2, borderaxespad=0.2)
        abajo.set_gid("leyenda-presencia")
    return eje
