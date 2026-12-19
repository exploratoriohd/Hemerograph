# -*- coding: utf-8 -*-
"""
Versión web de una vista: misma selección y mismas posiciones que las
figuras impresas, dibujada con Plotly en WebGL (`Scattergl`), que aguanta
miles de nodos dentro de `st.plotly_chart` sin componentes externos.

Misma codificación visual: original = círculo; traducción = anillo; ambos =
círculo con anillo; sin clasificar = punto gris; reproducción = rombo;
traductor fuera del mapa = cuadrado.

Capa opcional de revistas: un cuadrado en el centro de gravedad de los
autores de cada revista (`Contexto.capa_revistas`). Las revistas no son nodos
del mapa (son las unidades que definen la proximidad entre autores); la capa
solo las sitúa encima, sin mover a nadie.

Solo construye la figura (sin lógica de selección).
"""
import numpy as np
import pandas as pd
import plotly.graph_objects as go

from espacio_autores.dibujo.estilo import GRIS_FONDO
from espacio_autores.dibujo.vista import COLOR_DESCONOCIDO, TEXTO_FORMA, colores_nodos
from espacio_autores.mapa.construir import POSICION_TRADUCCION
from espacio_autores.seleccion.presencia import (
    FORMA_AMBOS, FORMA_DESCONOCIDO, FORMA_ORIGINAL, FORMA_REPRODUCCION, FORMA_TRADUCCION, FORMA_TRADUCTOR,
)

SIMBOLO = {
    FORMA_ORIGINAL: "circle", FORMA_AMBOS: "circle", FORMA_TRADUCCION: "circle-open",
    FORMA_REPRODUCCION: "diamond", FORMA_DESCONOCIDO: "circle", FORMA_TRADUCTOR: "square",
}

PLANTILLA_TOOLTIP = (
    "<b>%{customdata[0]}</b><br>"
    "Textos: %{customdata[1]} · en la selección: %{customdata[2]}<br>"
    "Revistas: %{customdata[3]}<br>"
    "Comunidad: %{customdata[4]}<br>"
    "Intermediación: %{customdata[5]}<br>"
    "Años: %{customdata[6]}<br>"
    "Presencia significativa (RCA): %{customdata[7]}<br>"
    "Relatedness con la selección: %{customdata[8]}"
    "<extra>%{customdata[9]}</extra>"
)


def _datos_tooltip(contexto, autores, en_seleccion=None, rca=None, relatedness=None, estado=None):
    coords = contexto.coordenadas.reindex(autores)
    n = len(autores)
    en_seleccion = en_seleccion if en_seleccion is not None else ["—"] * n
    rca = rca if rca is not None else ["—"] * n
    relatedness = relatedness if relatedness is not None else ["—"] * n
    estado = estado if estado is not None else ["no presente"] * n
    anios = [f"{int(a)}–{int(b)}" if pd.notna(a) else "—" for a, b in zip(coords["anio_min"], coords["anio_max"])]
    comunidades = [contexto.nombres_comunidad.get(int(c), "—") if pd.notna(c) else "—" for c in coords["comunidad"]]
    textos = [int(t) if pd.notna(t) else "—" for t in coords["textos"]]
    intermediacion = [f"{v:.4f}" if pd.notna(v) else "—" for v in coords["intermediacion"]]
    revistas = [contexto.revistas_por_autor.get(a, "—") for a in autores]
    return np.array(list(zip(autores, textos, en_seleccion, revistas, comunidades, intermediacion, anios, rca, relatedness, estado)),
                    dtype=object)


PLANTILLA_TOOLTIP_REVISTA = (
    "<b>%{customdata[0]}</b><br>"
    "Años: %{customdata[1]}<br>"
    "Autores en el mapa: %{customdata[2]} · sus textos: %{customdata[3]}<br>"
    "Dispersión de sus autores: %{customdata[4]}"
    "<extra>revista (centro de sus autores)</extra>"
)
COLOR_REVISTA = "#222222"
MAX_CARACTERES_REVISTA = 24
MAX_ROTULOS_REVISTAS = 20  # con nombre; el resto se identifica al pasar el ratón


def _recortar(texto, maximo=MAX_CARACTERES_REVISTA):
    texto = str(texto)
    return texto if len(texto) <= maximo else texto[: maximo - 1].rstrip() + "…"


def _anadir_capa_revistas(figura, contexto, revista_destacada=None, max_rotulos=MAX_ROTULOS_REVISTAS):
    """
    Cuadrado blanco por revista (área ∝ autores en el mapa); la destacada, rellena.
    Con nombre: las `max_rotulos` revistas con más autores en el mapa y la
    destacada; el resto, al pasar el ratón.

    Los cuadrados son WebGL (`Scattergl`), como los autores: Plotly dibuja la
    capa WebGL encima de la SVG, así que con `Scatter` quedarían debajo. Los
    nombres son anotaciones (capa superior, con fondo), no texto WebGL: el texto
    en `Scattergl` rompe la exportación con Kaleido 0.2.
    """
    capa = contexto.capa_revistas
    if capa.empty:
        return
    maximo = max(float(capa["autores_mapa"].max()), 1.0)
    tamanos = 9 + 13 * np.sqrt(capa["autores_mapa"].astype(float) / maximo)
    anios = [f"{int(a)}–{int(b)}" if pd.notna(a) else "—" for a, b in zip(capa["anio_min"], capa["anio_max"])]
    datos = np.array(list(zip(capa.index, anios, capa["autores_mapa"].astype(int), capa["textos_mapa"].astype(int),
                              [f"{d:.2f}" for d in capa["dispersion"]])), dtype=object)
    relleno = [COLOR_REVISTA if r == revista_destacada else "white" for r in capa.index]
    figura.add_trace(go.Scattergl(
        x=capa["x"], y=capa["y"], mode="markers", name="Revista (centro de sus autores)",
        marker=dict(symbol="square", size=tamanos, color=relleno, line=dict(color=COLOR_REVISTA, width=1.5)),
        customdata=datos, hovertemplate=PLANTILLA_TOOLTIP_REVISTA,
    ))
    principales = capa.sort_values(["autores_mapa", "textos_mapa"], ascending=False, kind="mergesort").index[:max_rotulos]
    con_nombre = sorted(set(principales) | ({revista_destacada} if revista_destacada in capa.index else set()))
    for revista in con_nombre:
        destacada = revista == revista_destacada
        figura.add_annotation(
            x=capa.at[revista, "x"], y=capa.at[revista, "y"], text=f"<b>{_recortar(revista)}</b>" if destacada else _recortar(revista),
            showarrow=False, yshift=-(tamanos[revista] / 2 + 8), font=dict(size=11, color=COLOR_REVISTA),
            bgcolor="rgba(255,255,255,0.75)", borderpad=1, name=f"revista:{revista}",
        )


def figura_web(contexto, seleccion, relatedness=None, color_por="comunidad", alto=720, mostrar_revistas=False,
               revista_destacada=None):
    """
    Args:
        relatedness (pd.Series): autor -> relatedness con la selección (para el tooltip de los no encendidos).
        mostrar_revistas (bool): añadir la capa de revistas (centro de gravedad de sus autores).
        revista_destacada (str): revista que se dibuja rellena (la seleccionada, si la hay).
    """
    coords = contexto.mapa.coordenadas
    figura = go.Figure()

    # Aristas del esqueleto (una sola traza con cortes None).
    posicion = coords.set_index("autor")[["x", "y"]]
    aristas = contexto.aristas
    validas = aristas["autor_i"].isin(posicion.index) & aristas["autor_j"].isin(posicion.index)
    origen = posicion.loc[aristas.loc[validas, "autor_i"]].to_numpy()
    destino = posicion.loc[aristas.loc[validas, "autor_j"]].to_numpy()
    xs = np.column_stack([origen[:, 0], destino[:, 0], np.full(len(origen), np.nan)]).ravel()
    ys = np.column_stack([origen[:, 1], destino[:, 1], np.full(len(origen), np.nan)]).ravel()
    figura.add_trace(go.Scattergl(x=xs, y=ys, mode="lines", line=dict(color="rgba(150,150,150,0.10)", width=0.6),
                                  hoverinfo="skip", showlegend=False, name="esqueleto"))

    nodos = seleccion.nodos if seleccion.nodos is not None else pd.DataFrame(columns=["autor"])
    encendidos = set(nodos["autor"])
    fondo = coords[~coords["autor"].isin(encendidos)]
    rel = [f"{relatedness.get(a):.3f}" if relatedness is not None and a in relatedness.index else "—" for a in fondo["autor"]]
    figura.add_trace(go.Scattergl(
        x=fondo["x"], y=fondo["y"], mode="markers", name="No presente",
        marker=dict(color=GRIS_FONDO, size=4, line=dict(width=0)),
        customdata=_datos_tooltip(contexto, fondo["autor"].tolist(), relatedness=rel,
                                  estado=["solo traducido · no presente" if p == POSICION_TRADUCCION else "no presente" for p in fondo["posicion"]]),
        hovertemplate=PLANTILLA_TOOLTIP,
    ))
    if nodos.empty:
        if mostrar_revistas:
            _anadir_capa_revistas(figura, contexto, revista_destacada)
        return _maquetar(figura, alto)

    colores, entradas = colores_nodos(contexto, nodos, color_por)
    maximo = max(float(nodos["tamano"].max()), 1.0)
    nodos = nodos.assign(_color=colores, _px=6 + 16 * np.sqrt(nodos["tamano"].astype(float) / maximo))
    nodos = nodos.sort_values(["_px", "autor"], ascending=[False, True], kind="mergesort")
    for forma in (FORMA_DESCONOCIDO, FORMA_ORIGINAL, FORMA_AMBOS, FORMA_REPRODUCCION, FORMA_TRADUCTOR, FORMA_TRADUCCION):
        sub = nodos[nodos["forma"] == forma]
        if sub.empty:
            continue
        datos = _datos_tooltip(
            contexto, sub["autor"].tolist(), en_seleccion=[int(t) for t in sub["tamano"]],
            rca=[f"{v:.2f}" if pd.notna(v) else "—" for v in sub["rca"]],
            estado=[TEXTO_FORMA[forma].lower()] * len(sub),
        )
        if forma == FORMA_DESCONOCIDO:
            marcador = dict(color=COLOR_DESCONOCIDO, size=5, symbol="circle", line=dict(width=0))
        elif forma == FORMA_TRADUCCION:
            marcador = dict(color=sub["_color"].tolist(), size=sub["_px"], symbol="circle-open", line=dict(width=2))
        else:
            marcador = dict(color=sub["_color"].tolist(), size=sub["_px"], symbol=SIMBOLO[forma], line=dict(color="white", width=0.8))
        figura.add_trace(go.Scattergl(x=sub["x"], y=sub["y"], mode="markers", name=TEXTO_FORMA[forma], marker=marcador,
                                      customdata=datos, hovertemplate=PLANTILLA_TOOLTIP))
        if forma == FORMA_AMBOS:
            figura.add_trace(go.Scattergl(x=sub["x"], y=sub["y"], mode="markers", showlegend=False, hoverinfo="skip",
                                          marker=dict(color=sub["_color"].tolist(), size=sub["_px"] * 1.6, symbol="circle-open", line=dict(width=1.5))))

    rotulos = nodos[nodos["etiqueta"]]
    figura.add_trace(go.Scatter(x=rotulos["x"], y=rotulos["y"], mode="text", text=rotulos["autor"], textposition="top center",
                                textfont=dict(size=11, color="#222222"), hoverinfo="skip", showlegend=False))
    for nombre, color in entradas:  # leyenda de grupos de color
        figura.add_trace(go.Scattergl(x=[None], y=[None], mode="markers", name=nombre, marker=dict(color=color, size=9)))
    if mostrar_revistas:
        _anadir_capa_revistas(figura, contexto, revista_destacada)
    return _maquetar(figura, alto)


def _maquetar(figura, alto):
    figura.update_layout(
        height=alto, margin=dict(l=0, r=0, t=10, b=0), plot_bgcolor="white", paper_bgcolor="white",
        legend=dict(orientation="h", yanchor="top", y=-0.02, xanchor="left", x=0),
        xaxis=dict(visible=False), yaxis=dict(visible=False, scaleanchor="x", scaleratio=1),
        hoverlabel=dict(align="left"), dragmode="pan",
    )
    return figura
