# -*- coding: utf-8 -*-
"""
Capa de selección, común a las figuras impresas y a la web.

Cada criterio recibe un `Contexto` (mapa guardado + corpus) y devuelve una
`Seleccion`: qué autores del mapa se encienden, con qué tamaño, forma y
etiqueta, más la pregunta-título y un pie de figura que explica el criterio.
Ningún criterio mueve posiciones: x/y salen siempre de mapa_coordenadas.csv
(los traductores que no son autores del mapa se colocan en el centro de
gravedad de las revistas donde traducen, calculado sobre esas mismas posiciones).

Funciones puras, sin `st.*`.
"""
from dataclasses import dataclass, field

import pandas as pd

from espacio_autores.mapa.construir import POSICION_TRADUCCION, textos_en_rango
from espacio_autores.seleccion.contexto import tipos_de_filtro
from espacio_autores.seleccion.mediadores import CRITERIOS_MEDIADORES, seleccionar_mediadores
from espacio_autores.seleccion.presencia import (
    FORMA_TRADUCTOR, forma_por_tipos, presencia_en_grupo, resumen_tipos_grupo,
)

CRITERIOS = ("revista", "rango", "decada", "pais", "ciudad", "comunidad", "autor", "traductor", "mediadores")

NOMBRE_TIPO = {"original": "originales", "traduccion": "traducciones", "reproduccion": "reproducciones", "desconocido": "sin clasificar"}
TEXTO_FILTRO = {"todos": "", "original": " (solo textos originales)", "traduccion": " (solo traducciones)"}


def texto_proporcion(proporcion):
    """1/3 -> '1/3'; 0.25 -> '1/4'; 0.4 -> '40 %'."""
    from fractions import Fraction
    fraccion = Fraction(proporcion).limit_denominator(10)
    if abs(float(fraccion) - proporcion) < 1e-6 and fraccion.numerator == 1:
        return f"1/{fraccion.denominator}"
    return f"{proporcion * 100:.0f} %"


DEMOSTRATIVO = {"la revista": "esa revista", "la década": "esa década", "esas revistas": "esas revistas", "el rango": "ese rango", "el grupo": "ese grupo"}


def textos_criterio(opciones_presencia, lugar="la revista", rango=None):
    """
    Las dos frases que explican los criterios en la leyenda y el pie (con
    estas palabras): (encendidos, característicos).

    Con `rango`, N se cuenta dentro del rango y la proporción P siempre sobre
    todos los textos del autor en el corpus; `lugar = None` = solo el rango.
    """
    n, p, modo = opciones_presencia["min_textos"], opciones_presencia["proporcion"], opciones_presencia["modo"]
    textos_n = "un texto" if n == 1 else f"{n} textos"
    if rango:
        donde = (f"en {lugar} " if lugar else "") + f"entre {int(rango[0])} y {int(rango[1])}"
        donde_dem = (f"en {DEMOSTRATIVO.get(lugar, lugar)} " if lugar else "") + f"entre {int(rango[0])} y {int(rango[1])}"
        caracteristico = (f"autor característico: al menos {textos_n} {donde_dem}, que suman al menos {texto_proporcion(p)} "
                          f"de todos sus textos del corpus")
    else:
        donde = f"en {lugar}"
        caracteristico = (f"autor característico: al menos {textos_n} y al menos {texto_proporcion(p)} de sus textos en "
                          f"{DEMOSTRATIVO.get(lugar, lugar)}")
    if modo == "minimo":
        encendido = f"al menos {textos_n} {donde}"
    elif modo == "simple":
        encendido = f"al menos un texto {donde}"
    else:
        encendido = caracteristico
    return encendido, caracteristico


@dataclass
class Seleccion:
    criterio: str
    valor: object
    nodos: pd.DataFrame            # autor, x, y, comunidad, tamano, forma, rca, proporcion, caracteristico, etiqueta, es_traductor
    pregunta: str
    pie: str
    etiqueta_tamano: str = "nº de textos"
    filtro_tipo: str = "todos"
    tabla: pd.DataFrame = None     # tabla asociada (mediadores, revistas del autor...)
    fuera_del_mapa: int = 0        # autores que cumplen el criterio pero no están en el mapa
    resumen_tipos: dict = field(default_factory=dict)
    rango: tuple = None            # (año inicial, año final) del filtro de años, si lo hay
    textos_sin_anio: int = 0       # textos que el filtro de años deja fuera por no tener año
    revista: str = None            # revista seleccionada (se dibuja destacada)
    exclusivos: pd.DataFrame = None  # autores exclusivos de la revista seleccionada
    criterio_presencia: tuple = ()   # (texto de encendidos, texto de característicos), para la leyenda


def _texto_tipos(resumen):
    total = sum(resumen.values())
    partes = [f"{v} {NOMBRE_TIPO[k]}" for k, v in resumen.items() if v or k in ("original", "traduccion", "desconocido")]
    return f"{total} textos ({', '.join(partes)})"


def _rango(anios):
    anios = pd.Series(anios).dropna()
    if anios.empty:
        return ""
    inicio, fin = int(anios.min()), int(anios.max())
    return f" ({inicio})" if inicio == fin else f" ({inicio}–{fin})"


def texto_rango(rango):
    return f"{int(rango[0])}" if int(rango[0]) == int(rango[1]) else f"{int(rango[0])} y {int(rango[1])}"


def _sufijo_rango(rango):
    """' entre 1906 y 1915' (o ' en 1910')."""
    if not rango:
        return ""
    return f" en {int(rango[0])}" if int(rango[0]) == int(rango[1]) else f" entre {int(rango[0])} y {int(rango[1])}"


def _marcar_etiquetas(nodos, n_etiquetas):
    nodos = nodos.sort_values(["tamano", "autor"], ascending=[False, True], kind="mergesort").reset_index(drop=True)
    nodos["etiqueta"] = nodos.index < n_etiquetas if n_etiquetas is not None else True
    return nodos


def _nodos_desde_tabla(contexto, tabla, n_etiquetas):
    """Cruza la tabla de presencia (encendidos) con las posiciones del mapa."""
    encendidos = tabla[tabla["encendido"].astype(bool)] if not tabla.empty else tabla
    en_mapa = encendidos[encendidos["autor"].isin(contexto.coordenadas.index)]
    coords = contexto.coordenadas.loc[en_mapa["autor"]]
    nodos = pd.DataFrame({
        "autor": en_mapa["autor"].values,
        "x": coords["x"].values, "y": coords["y"].values,
        "comunidad": coords["comunidad"].astype(int).values,
        "tamano": en_mapa["textos_grupo"].values,
        "forma": en_mapa["forma"].values,
        "rca": en_mapa["rca"].values,
        "proporcion": en_mapa["proporcion"].values,
        "caracteristico": en_mapa["caracteristico"].astype(bool).values,
        "es_traductor": False,
        "colocado_por_traduccion": (coords["posicion"] == POSICION_TRADUCCION).values,
    })
    fuera = encendidos[~encendidos["autor"].isin(contexto.coordenadas.index)]
    exclusivos = int(fuera["autor"].isin(contexto.exclusivos["autor"]).sum()) if len(contexto.exclusivos) else 0
    return _marcar_etiquetas(nodos, n_etiquetas), int(len(fuera)), exclusivos


def _aviso_rango(contexto, rango, textos_sin_anio):
    """Frases del pie sobre el filtro de años y el mapa de periodo."""
    partes = []
    if rango:
        partes.append(f"Solo textos de {int(rango[0])}–{int(rango[1])}; {textos_sin_anio} textos sin año quedan fuera del filtro.")
    if contexto.rango_mapa:
        a, b = contexto.rango_mapa
        partes.append(f"Mapa del periodo: proximidad, esqueleto, comunidades y autores exclusivos recalculados solo con los textos "
                      f"de {a}–{b}; las posiciones son las del mapa global.")
        esqueleto = contexto.mapa.informe.get("esqueleto", {})
        if esqueleto.get("aristas_metodo") == 0:
            partes.append(f"Con tan pocos autores ({contexto.mapa.informe.get('autores_layout')}) ninguna co-presencia es "
                          "significativa en el periodo: el esqueleto es solo el árbol de expansión máxima de la proyección.")
    return " ".join(partes)


def _pie_comun(contexto, seleccion_texto, resumen, n_encendidos, fuera, filtro, extra="", rango=None, textos_sin_anio=0,
               fuera_exclusivos=0):
    min_textos = contexto.config["mapa"]["min_textos"]
    pie = (f"{seleccion_texto}{TEXTO_FILTRO[filtro]}. {_texto_tipos(resumen)}. "
           f"Encendidos: {n_encendidos} autores del mapa")
    if fuera_exclusivos:
        otros = "otro 1 cumple" if fuera_exclusivos == 1 else f"otros {fuera_exclusivos} cumplen"
        pie += (f"; {otros} el criterio pero {'es autor exclusivo' if fuera_exclusivos == 1 else 'son autores exclusivos'} "
                f"(todos sus textos en una sola revista): no está{'n' if fuera_exclusivos != 1 else ''} en el mapa y se "
                f"cuenta{'n' if fuera_exclusivos != 1 else ''} en el cuadrado de su revista")
    if fuera - fuera_exclusivos:
        resto = fuera - fuera_exclusivos
        otros = "otro 1 cumple" if resto == 1 else f"otros {resto} cumplen"
        pie += f"; {otros} el criterio pero no está{'n' if resto != 1 else ''} en el mapa (menos de {min_textos} textos)"
    pie += ". En gris, el resto del espacio de autores."
    aviso = _aviso_rango(contexto, rango, textos_sin_anio)
    return pie + (f" {extra}" if extra else "") + (f" {aviso}" if aviso else "")


def opciones_presencia(contexto, modo=None, min_textos=None, proporcion=None):
    cfg = dict(contexto.config.get("presencia", {}))
    cfg.setdefault("modo", "minimo")
    cfg.setdefault("min_textos", 2)
    cfg.setdefault("proporcion", 1 / 3)
    for clave, valor in (("modo", modo), ("min_textos", min_textos), ("proporcion", proporcion)):
        if valor is not None:
            cfg[clave] = valor
    return cfg


def _mascara_rango(contexto, rango):
    """(máscara de textos del rango o None, nº de textos sin año)."""
    if not rango:
        return None, 0
    return textos_en_rango(contexto.corpus, rango), int(contexto.corpus["anio"].isna().sum())


# --- Criterios ---

def por_grupo_de_textos(contexto, mascara, descripcion, pregunta, filtro="todos", modo=None, n_etiquetas=15, criterio="grupo",
                        valor=None, rango=None, min_textos=None, proporcion=None, lugar="el grupo", distinguir_caracteristicos=True):
    """
    Enciende a los autores con presencia en el grupo de textos `mascara`.

    Con `rango`, el grupo se restringe a los textos de esos años: el mínimo N
    se cuenta dentro del rango, y la proporción P del autor característico,
    siempre sobre todos sus textos del corpus (en todos los modos, también en
    los mapas de periodo). `lugar = None`: el grupo es el propio rango.
    """
    cfg = opciones_presencia(contexto, modo, min_textos, proporcion)
    tipos = tipos_de_filtro(filtro)
    en_rango, sin_anio = _mascara_rango(contexto, rango)
    if en_rango is not None:
        mascara = mascara & en_rango
    tabla = presencia_en_grupo(contexto.corpus, mascara, tipos, cfg["modo"], cfg["min_textos"], cfg["proporcion"])
    nodos, fuera, fuera_exclusivos = _nodos_desde_tabla(contexto, tabla, n_etiquetas)
    resumen = resumen_tipos_grupo(contexto.corpus, mascara)
    encendido, caracteristico = textos_criterio(cfg, lugar, rango)
    texto_criterio = (f"autores con {encendido}" if cfg["modo"] != "caracteristico" else f"solo el {caracteristico}")
    etiqueta_tamano = f"nº de textos en {lugar}" + (f" entre {int(rango[0])} y {int(rango[1])}" if rango and lugar else "") \
        if lugar else f"nº de textos entre {int(rango[0])} y {int(rango[1])}"
    extra = f"Tamaño: {etiqueta_tamano}."
    if distinguir_caracteristicos:
        extra = f"Color pleno: {caracteristico}; color claro: el resto de encendidos. " + extra
    else:
        nodos["caracteristico"] = True
    pie = _pie_comun(contexto, f"{descripcion}: {texto_criterio}", resumen, len(nodos), fuera, filtro, extra, rango, sin_anio,
                     fuera_exclusivos)
    return Seleccion(criterio, valor, nodos, pregunta, pie, etiqueta_tamano, filtro, tabla, fuera, resumen,
                     rango=tuple(rango) if rango else None, textos_sin_anio=sin_anio,
                     criterio_presencia=(encendido, caracteristico) if distinguir_caracteristicos else ())


def por_revista(contexto, revista, filtro="todos", modo=None, n_etiquetas=15, rango=None, min_textos=None, proporcion=None):
    corpus = contexto.corpus
    mascara = corpus["revista"] == revista
    anios = _rango(corpus.loc[mascara, "anio"])
    sufijo = _sufijo_rango(rango)
    if filtro == "traduccion":
        pregunta = f"¿Qué autores hace circular {revista}{anios} en traducción{sufijo}?"
    elif filtro == "original":
        pregunta = f"¿Qué autores publican originales en {revista}{anios}{sufijo}?"
    else:
        pregunta = f"¿Qué autores sostienen {revista}{anios}{sufijo}?"
    sel = por_grupo_de_textos(contexto, mascara, f"{revista}{anios}", pregunta, filtro, modo, n_etiquetas, "revista", revista,
                              rango, min_textos, proporcion, lugar="la revista")
    sel.revista = revista
    sel.exclusivos = contexto.exclusivos_de(revista, rango)
    if len(sel.exclusivos):
        sel.pie += (f" {revista} tiene {len(sel.exclusivos)} autores exclusivos{' con textos en el rango' if rango else ''} "
                    f"(todos sus textos en ella), fuera del mapa; el tamaño de su cuadrado indica su número y la tabla de "
                    f"exclusivos los lista.")
    return sel


def por_rango(contexto, rango, filtro="todos", modo=None, n_etiquetas=15, min_textos=None, proporcion=None):
    """Autores con textos en un rango de años, sin otra selección."""
    rango = (int(rango[0]), int(rango[1]))
    corpus = contexto.corpus
    texto = texto_rango(rango)
    if filtro == "traduccion":
        pregunta = f"¿Qué autores circulan traducidos entre {texto}?" if rango[0] != rango[1] else f"¿Qué autores circulan traducidos en {texto}?"
    else:
        pregunta = f"¿Quiénes publican entre {texto}?" if rango[0] != rango[1] else f"¿Quiénes publican en {texto}?"
    sel = por_grupo_de_textos(contexto, pd.Series(True, index=corpus.index), f"{rango[0]}–{rango[1]}", pregunta, filtro, modo,
                              n_etiquetas, "rango", rango, rango, min_textos, proporcion, lugar=None)
    return sel


def por_decada(contexto, decada, filtro="todos", n_etiquetas=15, **opciones):
    """Atajo: el rango de una década."""
    decada = int(decada)
    sel = por_rango(contexto, (decada, decada + 9), filtro, n_etiquetas=n_etiquetas, **opciones)
    sel.criterio, sel.valor = "decada", decada
    return sel


def por_lugar(contexto, pais=None, ciudad=None, filtro="todos", modo=None, n_etiquetas=15, nombre=None, rango=None,
              min_textos=None, proporcion=None):
    corpus = contexto.corpus
    if ciudad is not None:
        mascara = corpus["ciudad_revista"] == ciudad
        lugar, criterio, valor = ciudad, "ciudad", ciudad
    else:
        mascara = corpus["pais_revista"] == pais
        lugar, criterio, valor = (nombre or contexto.nombres_pais.get(pais, pais)), "pais", pais
    revistas = corpus.loc[mascara, "revista"].nunique()
    sufijo = _sufijo_rango(rango)
    pregunta = (f"¿Qué autores sostienen las revistas de {lugar}{sufijo}?" if filtro != "traduccion"
                else f"¿Qué autores circulan traducidos en las revistas de {lugar}{sufijo}?")
    return por_grupo_de_textos(contexto, mascara, f"Revistas publicadas en {lugar} ({revistas})", pregunta, filtro, modo, n_etiquetas,
                               criterio, valor, rango, min_textos, proporcion, lugar="esas revistas")


def por_comunidad(contexto, comunidad, n_etiquetas=15):
    coords = contexto.coordenadas[contexto.coordenadas["comunidad"] == int(comunidad)]
    nombre = contexto.nombres_comunidad.get(int(comunidad), f"C{int(comunidad) + 1}")
    textos = contexto.corpus[contexto.corpus["autor"].isin(coords.index)]
    formas = textos.groupby("autor")["tipo_texto"].agg(forma_por_tipos)
    nodos = pd.DataFrame({
        "autor": coords.index, "x": coords["x"].values, "y": coords["y"].values,
        "comunidad": coords["comunidad"].astype(int).values, "tamano": coords["textos"].astype(int).values,
        "forma": formas.reindex(coords.index).values, "rca": float("nan"), "es_traductor": False,
        "colocado_por_traduccion": (coords["posicion"] == POSICION_TRADUCCION).values,
    })
    nodos = _marcar_etiquetas(nodos, n_etiquetas)
    resumen = resumen_tipos_grupo(contexto.corpus, contexto.corpus["autor"].isin(coords.index))
    pie = (f"Comunidad {nombre}: {len(nodos)} autores, detectados por modularidad (Leiden) sobre la red de proximidad. "
           f"{_texto_tipos(resumen)}. Tamaño: nº total de textos del autor. En gris, el resto del espacio de autores.")
    return Seleccion("comunidad", int(comunidad), nodos, f"¿Quiénes forman {nombre}?", pie, "nº total de textos", "todos", None, 0, resumen)


def por_autor(contexto, autor, n_etiquetas=15):
    if autor not in contexto.coordenadas.index:
        raise ValueError(f"{autor!r} no está en el mapa")
    aristas = contexto.aristas
    vecinos = set(aristas.loc[aristas["autor_i"] == autor, "autor_j"]) | set(aristas.loc[aristas["autor_j"] == autor, "autor_i"])
    autores = [autor] + sorted(vecinos)
    coords = contexto.coordenadas.loc[autores]
    textos = contexto.corpus[contexto.corpus["autor"].isin(autores)]
    formas = textos.groupby("autor")["tipo_texto"].agg(forma_por_tipos)
    nodos = pd.DataFrame({
        "autor": autores, "x": coords["x"].values, "y": coords["y"].values,
        "comunidad": coords["comunidad"].astype(int).values, "tamano": coords["textos"].astype(int).values,
        "forma": formas.reindex(autores).values, "rca": float("nan"), "es_traductor": False,
        "colocado_por_traduccion": (coords["posicion"] == POSICION_TRADUCCION).values,
    })
    nodos = _marcar_etiquetas(nodos, n_etiquetas)
    nodos.loc[nodos["autor"] == autor, "etiqueta"] = True
    propias = contexto.corpus[contexto.corpus["autor"] == autor]
    revistas = (propias.groupby("revista").agg(textos=("autor", "size"), desde=("anio", "min"), hasta=("anio", "max"))
                .sort_values(["textos"], ascending=False, kind="mergesort").reset_index())
    pie = (f"{autor} y sus {len(vecinos)} vecinos en el esqueleto del mapa (los autores con los que tiene mayor proximidad por "
           f"co-presencia en revistas). Publica {len(propias)} textos en {len(revistas)} revistas. Tamaño: nº total de textos.")
    return Seleccion("autor", autor, nodos, f"¿Con quiénes comparte espacio {autor}?", pie, "nº total de textos", "todos", revistas, 0,
                     resumen_tipos_grupo(contexto.corpus, contexto.corpus["autor"] == autor))


def por_traductor(contexto, traductor, n_etiquetas=15):
    corpus = contexto.corpus
    mascara = (corpus["traductor"] == traductor) & (corpus["tipo_texto"] == "traduccion")
    pregunta = f"¿A quiénes traduce {traductor}?"
    sel = por_grupo_de_textos(contexto, mascara, f"Autores traducidos por {traductor}", pregunta, "traduccion", "simple",
                              n_etiquetas, "traductor", traductor, distinguir_caracteristicos=False)
    sel.etiqueta_tamano = "nº de textos que traduce"
    sel.pie = sel.pie.replace("Tamaño: nº de textos en el grupo.", "Tamaño: nº de textos de ese autor que traduce.")
    return sel


def mediadores(contexto, criterios=CRITERIOS_MEDIADORES, min_textos=5, n=50, incluir_traductores=True):
    tabla = seleccionar_mediadores(contexto, criterios, min_textos, n, incluir_traductores)
    coords = contexto.coordenadas
    centros = contexto.centros_revistas
    filas = []
    for _, fila in tabla.iterrows():
        autor = fila["autor"]
        if autor in coords.index:
            x, y, forma = coords.at[autor, "x"], coords.at[autor, "y"], None
        else:
            # Traductor que no es autor del mapa: centro de gravedad de las revistas donde traduce.
            revistas = contexto.corpus.loc[(contexto.corpus["traductor"] == autor) & (contexto.corpus["tipo_texto"] == "traduccion"), "revista"]
            pesos = revistas.value_counts()
            pesos = pesos[pesos.index.isin(centros.index)]
            if pesos.empty:
                continue
            x = float((centros.loc[pesos.index, "x"] * pesos).sum() / pesos.sum())
            y = float((centros.loc[pesos.index, "y"] * pesos).sum() / pesos.sum())
            forma = FORMA_TRADUCTOR
        filas.append({"autor": autor, "x": x, "y": y, "comunidad": int(fila["comunidad"]), "tamano": int(fila["textos"]),
                      "forma": forma, "rca": float("nan"), "es_traductor": bool(fila["es_traductor"]),
                      "colocado_por_traduccion": bool(autor in coords.index and coords.at[autor, "posicion"] == POSICION_TRADUCCION)})
    columnas = ["autor", "x", "y", "comunidad", "tamano", "forma", "rca", "es_traductor", "colocado_por_traduccion"]
    nodos = pd.DataFrame(filas, columns=columnas)
    textos = contexto.corpus[contexto.corpus["autor"].isin(nodos["autor"])]
    formas = textos.groupby("autor")["tipo_texto"].agg(forma_por_tipos)
    nodos["forma"] = [f if f else formas.get(a, "desconocido") for a, f in zip(nodos["autor"], nodos["forma"])]
    nodos = _marcar_etiquetas(nodos, None)  # en la figura de mediadores, todos con nombre
    n_trad = int(nodos["es_traductor"].sum())
    nombres = {"participacion": "coeficiente de participación (Guimerà–Amaral)", "paises": "nº de países de sus revistas",
               "decadas": "nº de décadas con textos", "intermediacion": "intermediación en la proyección"}
    pie = (f"Mediadores: los {len(nodos)} autores con mayor puntuación combinada (media de percentiles) en "
           f"{', '.join(nombres[c] for c in criterios)}, entre los que tienen al menos {min_textos} textos"
           + (f"; {n_trad} son traductores (cuadrado si no son autores del mapa: se colocan en el centro de las revistas donde traducen)" if n_trad else "")
           + ". Tamaño: nº de textos. En gris, el resto del espacio de autores.")
    return Seleccion("mediadores", tuple(criterios), nodos, "¿Quiénes conectan regiones distintas del espacio?", pie,
                     "nº de textos", "todos", tabla, 0, {})


def seleccionar(contexto, criterio, valor=None, **opciones):
    """
    Punto de entrada único (lo usan el CLI y la web).

    `rango` (año inicial, año final) se acepta en revista, país y ciudad
    (filtro de años sobre la selección); el criterio "rango" lo usa como
    valor. Los demás criterios lo ignoran.
    """
    if criterio in ("comunidad", "autor", "mediadores", "traductor"):
        opciones = {k: v for k, v in opciones.items() if k not in ("rango", "modo", "min_textos", "proporcion", "filtro")}
    if criterio == "mediadores":
        opciones.pop("n_etiquetas", None)  # en la figura de mediadores, todos llevan nombre
    if criterio in ("rango", "decada"):
        opciones.pop("rango", None)
    if criterio == "revista":
        return por_revista(contexto, valor, **opciones)
    if criterio == "rango":
        return por_rango(contexto, valor, **opciones)
    if criterio == "decada":
        return por_decada(contexto, valor, **opciones)
    if criterio == "pais":
        return por_lugar(contexto, pais=valor, **opciones)
    if criterio == "ciudad":
        return por_lugar(contexto, ciudad=valor, **opciones)
    if criterio == "comunidad":
        return por_comunidad(contexto, valor, **opciones)
    if criterio == "autor":
        return por_autor(contexto, valor, **opciones)
    if criterio == "traductor":
        return por_traductor(contexto, valor, **opciones)
    if criterio == "mediadores":
        return mediadores(contexto, **opciones)
    raise ValueError(f"Criterio desconocido: {criterio!r}. Opciones: {CRITERIOS}")
