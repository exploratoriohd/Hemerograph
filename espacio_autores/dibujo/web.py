# -*- coding: utf-8 -*-
"""
Versión web de una vista: misma selección, mismas posiciones y misma
codificación que las figuras impresas (`dibujo/vista.py`), dibujada con
Plotly en WebGL (`Scattergl`), que aguanta miles de nodos dentro de
`st.plotly_chart` sin componentes externos.

- Revistas: cuadrado en el centro de gravedad de sus autores, área según su
  nº de autores exclusivos; la seleccionada, oscura y con nombre en negrita;
  con nombre (gris medio) solo las más cercanas, o todas si no hay revista
  seleccionada; casi invisibles las que no tienen textos en el rango.
- Rótulos: solo los 8–10 encendidos con más textos, con línea guía,
  separados por repulsión (`colocar_rotulos`) y sin tapar nunca el cuadrado
  de la revista seleccionada ni su nombre.
- Leyendas separadas: «Tipo de texto», «Comunidad» y «Presencia», solo con
  lo presente en la vista (`vista.entradas_leyenda`).

Solo construye la figura (sin lógica de selección). Los nombres van en
anotaciones, no en texto WebGL: el texto en `Scattergl` rompe la exportación
con Kaleido 0.2, y las anotaciones quedan siempre encima.
"""
import numpy as np
import pandas as pd
import plotly.graph_objects as go

from espacio_autores.dibujo.rotulos import DISTANCIA_ROTULO_PX, colocar_rotulos
from espacio_autores.dibujo.estilo import (
    BORDE_REVISTA, ESCALA_SIN_CLASIFICAR, GRIS_REVISTA, GRIS_SIN_CLASIFICAR, aclarar,
)
from espacio_autores.dibujo.vista import (
    ORDEN_FORMAS, TEXTO_FORMA, colores_nodos, entradas_leyenda, estilo_revistas,
)
from espacio_autores.mapa.comunidades import ROLES_GA
from espacio_autores.mapa.construir import POSICION_LAYOUT, POSICION_TRADUCCION
from espacio_autores.seleccion.presencia import (
    FORMA_AMBOS, FORMA_DESCONOCIDO, FORMA_ORIGINAL, FORMA_REPRODUCCION, FORMA_TRADUCCION, FORMA_TRADUCTOR,
)

SIMBOLO = {
    FORMA_ORIGINAL: "circle", FORMA_AMBOS: "circle", FORMA_TRADUCCION: "circle-open",
    FORMA_REPRODUCCION: "diamond", FORMA_DESCONOCIDO: "triangle-up", FORMA_TRADUCTOR: "pentagon",
}
# En la leyenda, "original y traducción" se ve como un punto dentro de un anillo.
SIMBOLO_LEYENDA = {**SIMBOLO, FORMA_AMBOS: "circle-open-dot"}

PLANTILLA_TOOLTIP = (
    "<b>%{customdata[0]}</b><br>"
    "Textos: %{customdata[1]} · en la selección: %{customdata[2]} (%{customdata[3]} de los suyos)<br>"
    "%{customdata[4]}<br>"
    "Revistas: %{customdata[5]}<br>"
    "Comunidad: %{customdata[6]}<br>"
    "Rol (Guimerà–Amaral): %{customdata[7]}<br>"
    "Años: %{customdata[8]}<br>"
    "RCA (dato, no criterio): %{customdata[9]} · relatedness con la selección: %{customdata[10]}"
    "<extra>%{customdata[11]}</extra>"
)
PLANTILLA_TOOLTIP_REVISTA = (
    "<b>%{customdata[0]}</b><br>"
    "Años: %{customdata[1]}%{customdata[2]}<br>"
    "Autores en el mapa: %{customdata[3]} · autores exclusivos: %{customdata[4]}<br>"
    "Dispersión de sus autores en el mapa: %{customdata[5]}"
    "<extra>revista (centro de sus autores)</extra>"
)
MAX_CARACTERES_REVISTA = 28
LETRA_AUTOR = 11
LETRA_REVISTA = 9            # menor que los rótulos de autores
LETRA_REVISTA_DESTACADA = 12


def _recortar(texto, maximo=MAX_CARACTERES_REVISTA):
    texto = str(texto)
    return texto if len(texto) <= maximo else texto[: maximo - 1].rstrip() + "…"


def _texto_rol(fila):
    rol = fila.get("rol")
    if fila.get("posicion") != POSICION_LAYOUT or rol not in ROLES_GA:
        return "—"
    return f"{rol} · {ROLES_GA[rol]} (z = {fila['z_comunidad']:.2f}, P = {fila['participacion']:.2f})"


def _datos_tooltip(contexto, autores, en_seleccion=None, proporcion=None, caracteristico=None, rca=None, relatedness=None,
                   estado=None):
    coords = contexto.coordenadas.reindex(autores)
    n = len(autores)
    guion = ["—"] * n
    en_seleccion = en_seleccion if en_seleccion is not None else guion
    proporcion = proporcion if proporcion is not None else guion
    caracteristico = caracteristico if caracteristico is not None else [""] * n
    rca = rca if rca is not None else guion
    relatedness = relatedness if relatedness is not None else guion
    estado = estado if estado is not None else ["no presente"] * n
    anios = [f"{int(a)}–{int(b)}" if pd.notna(a) else "—" for a, b in zip(coords["anio_min"], coords["anio_max"])]
    comunidades = [contexto.nombres_comunidad.get(int(c), "—") if pd.notna(c) else "—" for c in coords["comunidad"]]
    textos = [int(t) if pd.notna(t) else "—" for t in coords["textos"]]
    roles = [_texto_rol(fila) for _, fila in coords.iterrows()] if "rol" in coords.columns else guion
    revistas = [contexto.revistas_por_autor.get(a, "—") for a in autores]
    return np.array(list(zip(autores, textos, en_seleccion, proporcion, caracteristico, revistas, comunidades, roles, anios, rca,
                             relatedness, estado)), dtype=object)


def _anadir_aristas(figura, contexto):
    coords = contexto.mapa.coordenadas
    posicion = coords.set_index("autor")[["x", "y"]]
    aristas = contexto.aristas
    validas = aristas["autor_i"].isin(posicion.index) & aristas["autor_j"].isin(posicion.index)
    origen = posicion.loc[aristas.loc[validas, "autor_i"]].to_numpy()
    destino = posicion.loc[aristas.loc[validas, "autor_j"]].to_numpy()
    xs = np.column_stack([origen[:, 0], destino[:, 0], np.full(len(origen), np.nan)]).ravel()
    ys = np.column_stack([origen[:, 1], destino[:, 1], np.full(len(origen), np.nan)]).ravel()
    figura.add_trace(go.Scattergl(x=xs, y=ys, mode="lines", line=dict(color="rgba(150,150,150,0.08)", width=0.6),
                                  hoverinfo="skip", showlegend=False, name="esqueleto"))


def _lado_px(lado_pt):
    return 8 + (np.asarray(lado_pt, dtype=float) - 4) * 2


def _anadir_revistas(figura, estilo, solo_destacada=False):
    """Cuadrados de las revistas: primero las demás (debajo de los autores), luego la destacada (encima de todo)."""
    if estilo.empty:
        return
    capa = estilo[estilo["destacada"]] if solo_destacada else estilo[~estilo["destacada"]]
    if capa.empty:
        return
    anios = [f"{int(a)}–{int(b)}" if pd.notna(a) else "—" for a, b in zip(capa["anio_min"], capa["anio_max"])]
    actividad = ["" if activa else " · sin textos en el rango" for activa in capa["activa"]]
    datos = np.array(list(zip(capa.index, anios, actividad, capa["autores_mapa"].astype(int), capa["exclusivos"].astype(int),
                              [f"{d:.2f}" for d in capa["dispersion"]])), dtype=object)
    figura.add_trace(go.Scattergl(
        x=capa["x"], y=capa["y"], mode="markers", showlegend=False,
        name="Revista seleccionada" if solo_destacada else "Revistas",
        marker=dict(symbol="square", size=_lado_px(capa["lado"]), opacity=capa["alfa"].tolist(),
                    color=[RELLENO_REVISTA_WEB if c == GRIS_REVISTA else c for c in capa["relleno"]],
                    line=dict(color="white" if solo_destacada else BORDE_REVISTA, width=1.5 if solo_destacada else 1)),
        customdata=datos, hovertemplate=PLANTILLA_TOOLTIP_REVISTA,
    ))


# Colores de la web que funcionan sobre fondo claro y oscuro. Streamlit 1.42 no dice qué tema está activo, así
# que la figura no fija fondo (sigue al tema) y los textos sin color propio toman el del tema; `shadow="auto"`
# les pone un halo del color contrario para leerlos sobre aristas y nodos.
FONDO_WEB = "rgba(0,0,0,0)"
GRIS_NEUTRO = "#8c8c8c"     # nombres de revistas no seleccionadas, líneas guía, anillos, exclusivos
# Autores no presentes: sobre blanco equivale a GRIS_FONDO (#d4d4d4); sobre el fondo oscuro, un gris tenue
# (con #d4d4d4 opaco, el fondo se veía casi blanco y tapaba a los encendidos).
FONDO_NODOS_WEB = "rgba(150,150,150,0.41)"
RELLENO_REVISTA_WEB = "rgba(150,150,150,0.2)"   # cuadrado de las demás revistas: casi #efefef en claro, gris tenue en oscuro


def _nombres_revistas(figura, estilo):
    for revista, fila in estilo[estilo["rotulo"] != ""].iterrows():
        destacada = bool(fila["destacada"])
        texto = fila["rotulo"] if destacada else _recortar(fila["rotulo"])
        figura.add_annotation(
            x=fila["x"], y=fila["y"], text=f"<b>{texto}</b>" if destacada else texto, showarrow=False,
            yshift=-(float(_lado_px(fila["lado"])) / 2 + (9 if destacada else 7)),
            font=dict(size=LETRA_REVISTA_DESTACADA if destacada else LETRA_REVISTA, color=None if destacada else GRIS_NEUTRO,
                      shadow="auto"),
            borderpad=1, name=f"revista:{revista}",
        )


def _caja_rotulo(texto, letra=LETRA_AUTOR):
    """Ancho y alto aproximados (px) de un rótulo: basta para separarlos."""
    return 0.58 * letra * len(str(texto)) + 6, letra * 1.35 + 4


def _a_pixeles(x, y, limites, ancho_px, alto_px):
    """Datos -> px con la misma escala en ambos ejes (scaleanchor), eje y hacia abajo."""
    (xmin, xmax), (ymin, ymax) = limites
    escala = min(ancho_px / max(xmax - xmin, 1e-9), alto_px / max(ymax - ymin, 1e-9))
    cx, cy = (xmin + xmax) / 2, (ymin + ymax) / 2
    return np.column_stack([ancho_px / 2 + (np.asarray(x) - cx) * escala, alto_px / 2 - (np.asarray(y) - cy) * escala])


def _rotulos_autores(figura, rotulados, coords, estilo, revista, alto, ancho_px=1200):
    """
    Rótulos de los autores con línea guía, colocados por repulsión en píxeles
    (para la vista completa; al hacer zoom los autores se separan y los
    rótulos mantienen su desplazamiento). El cuadrado de la revista
    seleccionada y su nombre son obstáculos: ningún rótulo los tapa.
    """
    alto_px = alto - 180
    limites = ((coords["x"].min(), coords["x"].max()), (coords["y"].min(), coords["y"].max()))
    anclas = _a_pixeles(rotulados["x"], rotulados["y"], limites, ancho_px, alto_px)
    cajas = [_caja_rotulo(a) for a in rotulados["autor"]]
    obstaculos, referencia = [], None
    if revista is not None and not estilo.empty and revista in estilo.index:
        fila = estilo.loc[revista]
        centro = _a_pixeles([fila["x"]], [fila["y"]], limites, ancho_px, alto_px)[0]
        referencia = centro
        mitad = float(_lado_px(fila["lado"])) / 2 + 3
        obstaculos.append((centro[0] - mitad, centro[1] - mitad, centro[0] + mitad, centro[1] + mitad))
        ancho_nombre, alto_nombre = _caja_rotulo(fila["rotulo"], LETRA_REVISTA_DESTACADA)
        arriba = centro[1] + mitad + 4
        obstaculos.append((centro[0] - ancho_nombre / 2, arriba, centro[0] + ancho_nombre / 2, arriba + alto_nombre))
    if not estilo.empty:  # nombres de las demás revistas con nombre (gris)
        for _, otra in estilo[(estilo["rotulo"] != "") & ~estilo["destacada"]].iterrows():
            centro = _a_pixeles([otra["x"]], [otra["y"]], limites, ancho_px, alto_px)[0]
            ancho_nombre, alto_nombre = _caja_rotulo(_recortar(otra["rotulo"]), LETRA_REVISTA)
            arriba = centro[1] + float(_lado_px(otra["lado"])) / 2 + 2
            obstaculos.append((centro[0] - ancho_nombre / 2, arriba, centro[0] + ancho_nombre / 2, arriba + alto_nombre))
    centros = colocar_rotulos(anclas, cajas, obstaculos, distancia=DISTANCIA_ROTULO_PX, referencia=referencia)
    for (_, fila), ancla, centro in zip(rotulados.iterrows(), anclas, centros):
        figura.add_annotation(
            x=fila["x"], y=fila["y"], text=fila["autor"], showarrow=True, arrowhead=0, arrowwidth=0.8, arrowcolor=GRIS_NEUTRO,
            ax=float(centro[0] - ancla[0]), ay=float(centro[1] - ancla[1]), xanchor="center", yanchor="middle",
            font=dict(size=LETRA_AUTOR, shadow="auto"), borderpad=1,
            name=f"autor:{fila['autor']}",
        )


def _leyendas(figura, bloques):
    """Tres leyendas de Plotly: tipo de texto (legend), comunidad (legend2) y presencia (legend3)."""
    for clave, texto in bloques["Tipo de texto"]:
        if clave == "no_presente":
            marcador = dict(color=FONDO_NODOS_WEB, size=5, symbol="circle")
        elif clave == FORMA_DESCONOCIDO:
            marcador = dict(color=GRIS_SIN_CLASIFICAR, size=7, symbol=SIMBOLO_LEYENDA[clave], line=dict(color="white", width=0.6))
        else:
            abierto = clave in (FORMA_TRADUCCION, FORMA_AMBOS)
            marcador = dict(color=GRIS_NEUTRO, size=10, symbol=SIMBOLO_LEYENDA[clave],
                            line=dict(color=GRIS_NEUTRO if abierto else "white", width=1.5 if abierto else 0.8))
        figura.add_trace(go.Scattergl(x=[None], y=[None], mode="markers", name=texto, marker=marcador, legend="legend",
                                      legendgroup="tipo", legendgrouptitle_text="Tipo de texto", hoverinfo="skip"))
    for nombre, color in bloques["Comunidad"]:
        figura.add_trace(go.Scattergl(x=[None], y=[None], mode="markers", name=nombre, marker=dict(color=color, size=10),
                                      legend="legend2", legendgroup="comunidad", legendgrouptitle_text="Comunidad",
                                      hoverinfo="skip"))
    for clave, texto in bloques["Presencia"]:
        if clave in ("pleno", "claro"):
            marcador = dict(color=GRIS_NEUTRO if clave == "pleno" else aclarar(GRIS_NEUTRO), size=10)
        elif clave == "revista":
            marcador = dict(color=GRIS_REVISTA, size=10, symbol="square", line=dict(color=BORDE_REVISTA, width=1))
        else:
            marcador = dict(color=GRIS_NEUTRO, size=4)
        figura.add_trace(go.Scattergl(x=[None], y=[None], mode="markers", name=texto, marker=marcador, legend="legend3",
                                      legendgroup="presencia", legendgrouptitle_text="Presencia y revistas", hoverinfo="skip"))


def figura_web(contexto, seleccion, relatedness=None, color_por="comunidad", alto=760, mostrar_revistas=True,
               mostrar_exclusivos=False, n_etiquetas=10, n_cercanas=5, titulo=None):
    """
    Args:
        titulo (str): título de la figura (la pregunta o el título editado); va también en el PNG que descarga Plotly.
        relatedness (pd.Series): autor -> relatedness con la selección (para el tooltip).
        mostrar_revistas (bool): capa de revistas.
        mostrar_exclusivos (bool): autores exclusivos de la revista seleccionada, en un disco alrededor de su cuadrado.
        n_etiquetas (int): encendidos con nombre (los de más textos).
        n_cercanas (int): revistas con nombre junto a la seleccionada.
    """
    coords = contexto.mapa.coordenadas
    figura = go.Figure()
    _anadir_aristas(figura, contexto)

    nodos = seleccion.nodos if seleccion.nodos is not None else pd.DataFrame(columns=["autor"])
    encendidos = set(nodos["autor"])
    fondo = coords[~coords["autor"].isin(encendidos)]
    rel = [f"{relatedness.get(a):.3f}" if relatedness is not None and a in relatedness.index else "—" for a in fondo["autor"]]
    figura.add_trace(go.Scattergl(
        x=fondo["x"], y=fondo["y"], mode="markers", name="No presente", showlegend=False,
        marker=dict(color=FONDO_NODOS_WEB, size=4, line=dict(width=0)),
        customdata=_datos_tooltip(contexto, fondo["autor"].tolist(), relatedness=rel,
                                  estado=["solo traducido · no presente" if p == POSICION_TRADUCCION else "no presente" for p in fondo["posicion"]]),
        hovertemplate=PLANTILLA_TOOLTIP,
    ))

    revista = getattr(seleccion, "revista", None)
    estilo = estilo_revistas(contexto, revista, seleccion.rango, n_cercanas) if mostrar_revistas else pd.DataFrame()
    _anadir_revistas(figura, estilo)

    info = {"formas": [], "entradas": [], "revistas": not estilo.empty, "exclusivos": False,
            "caracteristicos": False, "no_caracteristicos": False, "criterio_presencia": seleccion.criterio_presencia}
    if mostrar_exclusivos and revista:
        disco = contexto.disco_exclusivos(revista, seleccion.rango)
        if len(disco):
            figura.add_trace(go.Scattergl(
                x=disco["x"], y=disco["y"], mode="markers", showlegend=False, name="Autores exclusivos",
                marker=dict(color=GRIS_NEUTRO, size=4), customdata=np.array(list(zip(disco["autor"], disco["textos"])), dtype=object),
                hovertemplate="<b>%{customdata[0]}</b><br>Textos: %{customdata[1]}<extra>exclusivo de " + str(revista) + "</extra>",
            ))
            info["exclusivos"] = True

    if not nodos.empty:
        colores, entradas = colores_nodos(contexto, nodos, color_por)
        maximo = max(float(nodos["tamano"].max()), 1.0)
        nodos = nodos.assign(_color=colores, _px=6 + 16 * np.sqrt(nodos["tamano"].astype(float) / maximo))
        nodos = nodos.sort_values(["_px", "autor"], ascending=[False, True], kind="mergesort")
        caracteristico = nodos["caracteristico"].astype(bool) if "caracteristico" in nodos.columns else pd.Series(True, index=nodos.index)
        proporcion = nodos["proporcion"] if "proporcion" in nodos.columns else pd.Series(np.nan, index=nodos.index)
        for forma in (FORMA_DESCONOCIDO, FORMA_ORIGINAL, FORMA_AMBOS, FORMA_REPRODUCCION, FORMA_TRADUCTOR, FORMA_TRADUCCION):
            sub = nodos[nodos["forma"] == forma]
            if sub.empty:
                continue
            datos = _datos_tooltip(
                contexto, sub["autor"].tolist(), en_seleccion=[int(t) for t in sub["tamano"]],
                proporcion=[f"{v:.0%}" if pd.notna(v) else "—" for v in proporcion[sub.index]],
                caracteristico=["<b>autor característico</b>" if c else "encendido (no característico)" for c in caracteristico[sub.index]],
                rca=[f"{v:.2f}" if pd.notna(v) else "—" for v in sub["rca"]],
                estado=[TEXTO_FORMA[forma].lower()] * len(sub),
            )
            if forma == FORMA_TRADUCCION:
                marcador = dict(color=sub["_color"].tolist(), size=sub["_px"], symbol="circle-open", line=dict(width=2))
            elif forma == FORMA_DESCONOCIDO:   # sin clasificar: triángulo gris y pequeño, sin color de comunidad
                marcador = dict(color=GRIS_SIN_CLASIFICAR, size=sub["_px"] * np.sqrt(ESCALA_SIN_CLASIFICAR), symbol=SIMBOLO[forma],
                                line=dict(color="white", width=0.6))
            else:
                marcador = dict(color=sub["_color"].tolist(), size=sub["_px"], symbol=SIMBOLO[forma], line=dict(color="white", width=0.8))
            figura.add_trace(go.Scattergl(x=sub["x"], y=sub["y"], mode="markers", name=TEXTO_FORMA[forma], showlegend=False,
                                          marker=marcador, customdata=datos, hovertemplate=PLANTILLA_TOOLTIP))
            if forma == FORMA_AMBOS:  # anillo exterior oscuro, separado del círculo
                figura.add_trace(go.Scattergl(x=sub["x"], y=sub["y"], mode="markers", showlegend=False, hoverinfo="skip",
                                              marker=dict(color=GRIS_NEUTRO, size=sub["_px"] * 1.6 + 2, symbol="circle-open",
                                                          line=dict(width=1.2))))
        info.update({"formas": [f for f in ORDEN_FORMAS if (nodos["forma"] == f).any()], "entradas": entradas,
                     "caracteristicos": bool(caracteristico.any()), "no_caracteristicos": bool((~caracteristico).any())})

    _anadir_revistas(figura, estilo, solo_destacada=True)
    if not estilo.empty:
        _nombres_revistas(figura, estilo)
    if not nodos.empty and n_etiquetas:
        rotulados = nodos.sort_values(["tamano", "autor"], ascending=[False, True], kind="mergesort").head(n_etiquetas)
        _rotulos_autores(figura, rotulados, coords, estilo, revista, alto)
    _leyendas(figura, entradas_leyenda(info))
    return _maquetar(figura, alto, titulo)


ALTO_TITULO_PX = 44


# Botón de descarga de Plotly: PNG de 180 mm a 600 dpi (1417 px × 3 = 4252 px de ancho).
OPCIONES_DESCARGA_PNG = {"format": "png", "filename": "espacio_autores", "width": 1417, "scale": 3}


def _maquetar(figura, alto, titulo=None):
    """`alto` es el de la figura sin título: con título se añade arriba, sin achicar el mapa (los rótulos se colocan con `alto`)."""
    leyenda = dict(orientation="v", yanchor="top", y=-0.01, xanchor="left", font=dict(size=11), groupclick="toggleitem",
                   bgcolor="rgba(255,255,255,0)")
    figura.update_layout(
        height=alto + (ALTO_TITULO_PX if titulo else 0), margin=dict(l=0, r=0, t=10 + (ALTO_TITULO_PX if titulo else 0), b=170),
        title=dict(text=titulo or "", x=0, xanchor="left", y=1, yanchor="top", pad=dict(t=8), font=dict(size=18)),
        plot_bgcolor=FONDO_WEB, paper_bgcolor=FONDO_WEB,
        legend={**leyenda, "x": 0.0}, legend2={**leyenda, "x": 0.22}, legend3={**leyenda, "x": 0.58},
        xaxis=dict(visible=False), yaxis=dict(visible=False, scaleanchor="x", scaleratio=1),
        hoverlabel=dict(align="left"), dragmode="pan",
    )
    return figura
