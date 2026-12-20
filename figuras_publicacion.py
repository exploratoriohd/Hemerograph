# -*- coding: utf-8 -*-
"""
CLI del espacio de autores: mapa de fondo, validación y figuras de publicación.

Uso:
    python figuras_publicacion.py sintetico --revistas 30 --autores 3000 --salida ejemplos/sintetico_30
    python figuras_publicacion.py validar --config ejemplos/sintetico_30/config.toml
    python figuras_publicacion.py mapa    --config ejemplos/sintetico_30/config.toml [--incremental]
    python figuras_publicacion.py figuras --config ejemplos/sintetico_30/config.toml
    python figuras_publicacion.py resoluciones --config ejemplos/sintetico_30/config.toml   (estabilidad de Leiden)
    python figuras_publicacion.py vista   --config ejemplos/sintetico_30/config.toml [--criterio revista --valor "Alpha"]
                                          [--rango 1906 1910] [--rangos 1900-1909 1910-1919] [--modo-rango periodo]
    python figuras_publicacion.py todo    --config ejemplos/sintetico_30/config.toml   (mapa + validar + figuras)

El corpus de entrada es el CSV normalizado que descarga la página Inicio
("Descargar dataset como CSV"), o el que genera `sintetico`.

Salidas en la carpeta `[datos] salida` de la config: mapa/ (mapa_coordenadas.csv,
mapa_aristas.csv, mapa_informe.json), validacion/ y figuras/ (figuras A–F en
PNG/SVG/PDF, tablas CSV y pies_de_figura.md). `vista` escribe en figuras/ una
vista única (o small multiples si hay varios rangos), su pie y, si la selección
es una revista, la tabla de sus autores exclusivos; lee la sección `[vista]`
de la config (los argumentos de la línea de comandos la sustituyen).
"""
import argparse
import logging
import os
import sys

logging.getLogger("streamlit").setLevel(logging.ERROR)  # los cargadores con @st.cache_data avisan fuera de la app

import pandas as pd  # noqa: E402

from espacio_autores.config import cargar_config  # noqa: E402
from espacio_autores.datos import preparar_corpus  # noqa: E402

CONFIG_SINTETICO = """# Configuración de ejemplo (corpus sintético). Solo hace falta poner lo que cambia
# respecto a espacio_autores/config.py; las rutas son relativas a la carpeta del repo.
[datos]
corpus = "{corpus}"
catalogo_revistas = "{catalogo}"
salida = "{salida}"

[mapa]
textos_proximidad = "no_traducciones"   # o "originales", "todos"
medida = "newman"                       # o "min_condicional", "jaccard", "coseno"
min_textos = 2
excluir_exclusivos = true               # autores de una sola revista fuera del layout
esqueleto = "sdsm"                      # o "disparidad", "umbral" (regla anterior)
alfa = 0.05

[presencia]
modo = "minimo"                         # o "caracteristico", "simple"
min_textos = 2
proporcion = 0.3333333333333333

[vista]
criterio = "revista"                    # revista, rango, pais, ciudad, comunidad, autor, traductor, mediadores
valor = ""                              # vacío = la revista con más textos
rango = []                              # p. ej. [1906, 1910]
rangos = []                             # p. ej. [[1900, 1909], [1910, 1919]]: small multiples
modo_rango = "global"                   # o "periodo" (recalcula el mapa con el rango)
n_etiquetas = 15
mostrar_exclusivos = false
titulo = false

[validacion]
alfas = [0.01, 0.05, 0.1]

[figura]
ancho_mm = 180
fuente = "DejaVu Sans"
tamano_letra = 7
"""


def _leer_tablas(config):
    datos = config["datos"]
    df = pd.read_csv(datos["corpus"], encoding="utf-8", low_memory=False)
    catalogo = pd.read_csv(datos["catalogo_revistas"], encoding="utf-8") if datos.get("catalogo_revistas") and os.path.exists(datos["catalogo_revistas"]) else None
    mundo = pd.read_csv(datos["world"], encoding="utf-8") if os.path.exists(datos["world"]) else None
    alias = pd.read_csv(datos["alias_paises"], encoding="utf-8") if os.path.exists(datos["alias_paises"]) else None
    return df, catalogo, mundo, alias


def _nombres_pais(mundo):
    if mundo is None:
        return None
    tabla = mundo.dropna(subset=["ISO_A3_EH", "NAME_ES"]).drop_duplicates("ISO_A3_EH")
    return dict(zip(tabla["ISO_A3_EH"], tabla["NAME_ES"]))


def comando_sintetico(args):
    from espacio_autores.sintetico import generar_corpus_sintetico
    datos, catalogo = generar_corpus_sintetico(args.revistas, args.autores, args.comunidades, semilla=args.semilla)
    os.makedirs(args.salida, exist_ok=True)
    ruta_corpus = os.path.join(args.salida, "corpus.csv")
    ruta_catalogo = os.path.join(args.salida, "catalogo_revistas.csv")
    datos.to_csv(ruta_corpus, index=False, encoding="utf-8", lineterminator="\n")
    catalogo.to_csv(ruta_catalogo, index=False, encoding="utf-8", lineterminator="\n")
    ruta_config = os.path.join(args.salida, "config.toml")
    with open(ruta_config, "w", encoding="utf-8", newline="\n") as archivo:
        archivo.write(CONFIG_SINTETICO.format(
            corpus=ruta_corpus.replace("\\", "/"), catalogo=ruta_catalogo.replace("\\", "/"), salida=args.salida.replace("\\", "/"),
        ))
    print(f"{len(datos)} textos, {datos['Colaborador'].nunique()} autores, {datos['Revista'].nunique()} revistas -> {args.salida}")


def comando_validar(args):
    from espacio_autores.validacion import ejecutar_validacion
    config = cargar_config(args.config)
    df, catalogo, mundo, alias = _leer_tablas(config)
    corpus = preparar_corpus(df, config, catalogo, mundo, alias)
    verdad = None
    if "circulo_verdadero" in df.columns:  # solo en corpus sintéticos
        verdad = df.groupby(config["columnas"]["autor"])["circulo_verdadero"].first()
    carpeta = os.path.join(config["datos"]["salida"], "validacion")
    resultado = ejecutar_validacion(corpus, config, carpeta, _nombres_pais(mundo), verdad, titulo_corpus=args.titulo or "")
    for (metodo, alfa, correccion), mapa in resultado["mapas"].items():
        inf = mapa.informe
        print(f"{metodo} α={alfa} ({correccion}): {inf['autores_layout']} nodos, {inf['aristas_esqueleto']} aristas "
              f"({inf['esqueleto']['aristas_aportadas_por_arbol']} del árbol), Q={inf['modularidad_Q']}, {inf['n_comunidades']} comunidades")
    print(f"Informe: {os.path.join(carpeta, 'validacion.md')}")


def comando_resoluciones(args):
    from espacio_autores.validacion import informe_resoluciones
    config = cargar_config(args.config)
    df, catalogo, mundo, alias = _leer_tablas(config)
    corpus = preparar_corpus(df, config, catalogo, mundo, alias)
    carpeta = os.path.join(config["datos"]["salida"], "validacion")
    tabla, elegidas = informe_resoluciones(corpus, config, carpeta, n_semillas=args.semillas)
    print(tabla.drop(columns="tamanos").to_string(index=False))
    print(f"Más estables: {elegidas}. Informe: {os.path.join(carpeta, 'resoluciones.md')}")


def contexto_desde_config(config, corpus, mundo, rango_periodo=None, contexto_global=None):
    """
    Carga el mapa guardado (lo construye si aún no existe) y arma el contexto
    de selección. Con `rango_periodo`, el mapa de ese periodo
    (`mapa_<a1>_<a2>.csv`, que se calcula y guarda si falta).
    """
    from espacio_autores.mapa.construir import (
        ARCHIVO_COORDENADAS, cargar_mapa, construir_mapa, construir_mapa_periodo, existe_mapa, guardar_mapa, huella_corpus,
        prefijo_periodo,
    )
    from espacio_autores.seleccion.contexto import ARCHIVO_NOMBRES_COMUNIDADES, Contexto, leer_nombres_comunidades
    carpeta = os.path.join(config["datos"]["salida"], "mapa")
    if not os.path.exists(os.path.join(carpeta, ARCHIVO_COORDENADAS)):
        print("No hay mapa guardado: se construye una vez.")
        guardar_mapa(construir_mapa(corpus, config), carpeta)
    prefijo = None
    if rango_periodo:
        prefijo = prefijo_periodo(rango_periodo)
        if not existe_mapa(carpeta, prefijo):
            print(f"Calculando el mapa del periodo {rango_periodo[0]}–{rango_periodo[1]} ({prefijo}.csv).")
            global_ = contexto_global.mapa if contexto_global else cargar_mapa(carpeta)
            guardar_mapa(construir_mapa_periodo(corpus, config, rango_periodo, global_), carpeta, prefijo)
    mapa = cargar_mapa(carpeta, prefijo)
    huella = mapa.informe.get("huella_corpus_global" if prefijo else "huella_corpus")
    if huella not in (None, huella_corpus(corpus)):
        print("AVISO: el mapa guardado se construyó con otro corpus. Usa `mapa` (o `mapa --incremental`) para actualizarlo.")
    ruta_mediacion = config["datos"].get("mediacion_traductores")
    mediacion = pd.read_csv(ruta_mediacion, encoding="utf-8") if ruta_mediacion and os.path.exists(ruta_mediacion) else None
    return Contexto(mapa, corpus, config, mediacion, _nombres_pais(mundo),
                    leer_nombres_comunidades(os.path.join(carpeta, ARCHIVO_NOMBRES_COMUNIDADES)))


def comando_figuras(args):
    from espacio_autores.publicacion import generar_figuras
    config = cargar_config(args.config)
    df, catalogo, mundo, alias = _leer_tablas(config)
    corpus = preparar_corpus(df, config, catalogo, mundo, alias)
    contexto = contexto_desde_config(config, corpus, mundo)
    carpeta = os.path.join(config["datos"]["salida"], "figuras")
    pies = generar_figuras(contexto, config, carpeta, catalogo)
    from espacio_autores.datos import firmas_no_personales
    firmas = firmas_no_personales(df, config)
    firmas.to_csv(os.path.join(carpeta, "tabla_firmas_no_personales.csv"), index=False, encoding="utf-8", lineterminator="\n")
    print(f"{len(pies)} figuras, tablas y pies_de_figura.md -> {carpeta}")
    print(f"{int((~firmas['ya_excluida']).sum())} firmas candidatas a no personales (sin excluir) -> tabla_firmas_no_personales.csv")


def _rango_texto(texto):
    a, b = str(texto).replace("–", "-").split("-")
    return int(a), int(b)


def _nombre_archivo(*partes):
    import re
    texto = "_".join(str(p) for p in partes if p not in (None, ""))
    return re.sub(r"[^0-9A-Za-zÁÉÍÓÚáéíóúÑñÜü]+", "_", texto).strip("_").lower()


def comando_vista(args):
    import matplotlib.pyplot as plt
    from espacio_autores.dibujo.estilo import configurar_matplotlib
    from espacio_autores.dibujo.figuras import figura_paneles_selecciones, figura_vista, titulo_de_vista
    from espacio_autores.exportar import guardar_figura
    from espacio_autores.seleccion.criterios import seleccionar
    config = cargar_config(args.config)
    vista = dict(config["vista"])
    for clave in ("criterio", "valor", "modo_rango", "n_etiquetas"):
        if getattr(args, clave) is not None:
            vista[clave] = getattr(args, clave)
    if args.rango:
        vista["rango"] = list(args.rango)
    if args.rangos:
        vista["rangos"] = [list(_rango_texto(r)) for r in args.rangos]
    if args.exclusivos:
        vista["mostrar_exclusivos"] = True
    if args.titulo_vista is not None:
        vista["titulo"] = args.titulo_vista or True

    df, catalogo, mundo, alias = _leer_tablas(config)
    corpus = preparar_corpus(df, config, catalogo, mundo, alias)
    contexto_global = contexto_desde_config(config, corpus, mundo)
    criterio, valor = vista["criterio"], vista["valor"]
    if criterio == "revista" and not valor:
        valor = contexto_global.revistas.sort_values("textos", ascending=False)["revista"].iloc[0]
    if criterio == "comunidad":
        valor = int(valor or 0)
    fig_cfg = dict(config["figura"])
    if args.ancho:
        fig_cfg["ancho_mm"] = args.ancho
    configurar_matplotlib(fig_cfg["fuente"], fig_cfg["tamano_letra"])
    rangos = [tuple(map(int, r)) for r in vista["rangos"]] or ([tuple(map(int, vista["rango"]))] if vista["rango"] else [None])
    periodo = vista["modo_rango"] == "periodo"
    if vista["modo_rango"] not in ("global", "periodo"):
        sys.exit(f"modo_rango desconocido: {vista['modo_rango']!r} (global o periodo)")

    if periodo:
        from espacio_autores.mapa.construir import autores_mapa_periodo, mensaje_periodo_insuficiente
        minimo = int(config["mapa"]["min_autores_periodo"])
        for rango in rangos:
            if not rango:
                sys.exit("modo_rango = \"periodo\" necesita un rango de años (--rango o --rangos).")
            n_autores = autores_mapa_periodo(corpus, config, rango)
            if n_autores < minimo:
                sys.exit("ERROR: " + mensaje_periodo_insuficiente(n_autores, minimo, rango))

    selecciones, contextos = [], []
    for rango in rangos:
        contexto = contexto_desde_config(config, corpus, mundo, rango, contexto_global) if periodo and rango else contexto_global
        opciones = {"filtro": vista["filtro"], "n_etiquetas": int(vista["n_etiquetas"])}
        if rango:
            opciones["rango"] = rango
        selecciones.append(seleccionar(contexto, criterio, rango if criterio == "rango" else valor, **opciones))
        contextos.append(contexto)

    carpeta = os.path.join(config["datos"]["salida"], "figuras")
    os.makedirs(carpeta, exist_ok=True)
    sufijo_rangos = "_".join(f"{r[0]}_{r[1]}" for r in rangos if r)
    nombre = _nombre_archivo("vista", criterio, valor if criterio != "rango" else "", sufijo_rangos, "periodo" if periodo else "",
                             "exclusivos" if vista["mostrar_exclusivos"] else "", f"{args.ancho:g}mm" if args.ancho else "")
    if len(selecciones) == 1:
        titulo = titulo_de_vista(vista["titulo"], selecciones[0].pregunta)
        figura = figura_vista(contextos[0], selecciones[0], fig_cfg["ancho_mm"], vista["color_por"], fig_cfg["tamano_letra"],
                              titulo=titulo, mostrar_exclusivos=bool(vista["mostrar_exclusivos"]),
                              n_cercanas=int(vista["revistas_cercanas"]))
        pie = ("" if titulo == selecciones[0].pregunta else selecciones[0].pregunta + " ") + selecciones[0].pie
    else:
        titulos = [f"{r[0]}–{r[1]}" for r in rangos]
        # A una columna (85 mm) los paneles van uno debajo de otro: lado a lado no caben los rótulos.
        columnas = min(len(selecciones), 3 if fig_cfg["ancho_mm"] >= 150 else 2 if fig_cfg["ancho_mm"] >= 120 else 1)
        figura = figura_paneles_selecciones(contexto_global, selecciones, titulos, fig_cfg["ancho_mm"], columnas, vista["color_por"],
                                            fig_cfg["tamano_letra"], min(int(vista["n_etiquetas"]), 6), contextos=contextos,
                                            titulo_figura=titulo_de_vista(vista["titulo"] if vista["titulo"] is not True else None, ""))
        pie = " ".join(f"{t}: {s.pregunta} {s.pie}" for t, s in zip(titulos, selecciones))
    rutas = guardar_figura(figura, os.path.join(carpeta, nombre), fig_cfg["formatos"], fig_cfg["dpi"])
    plt.close(figura)
    with open(os.path.join(carpeta, f"{nombre}_pie.md"), "w", encoding="utf-8", newline="\n") as archivo:
        archivo.write(pie + "\n")
    for seleccion, rango in zip(selecciones, rangos):
        if seleccion.exclusivos is not None:
            ruta = os.path.join(carpeta, _nombre_archivo("exclusivos", valor, f"{rango[0]}_{rango[1]}" if rango else "",
                                                         "periodo" if periodo and rango else "") + ".csv")
            seleccion.exclusivos.to_csv(ruta, index=False, encoding="utf-8", lineterminator="\n")
            print(f"{len(seleccion.exclusivos)} autores exclusivos -> {ruta}")
    print(f"{', '.join(rutas)} y {nombre}_pie.md")


def comando_todo(args):
    comando_mapa(args)
    comando_validar(args)
    comando_figuras(args)


def comando_mapa(args):
    from espacio_autores.mapa.construir import ARCHIVO_COORDENADAS, cargar_mapa, construir_mapa, guardar_mapa
    config = cargar_config(args.config)
    df, catalogo, mundo, alias = _leer_tablas(config)
    corpus = preparar_corpus(df, config, catalogo, mundo, alias)
    carpeta = os.path.join(config["datos"]["salida"], "mapa")
    previo = None
    if args.incremental:
        if not os.path.exists(os.path.join(carpeta, ARCHIVO_COORDENADAS)):
            sys.exit(f"--incremental: no existe {os.path.join(carpeta, ARCHIVO_COORDENADAS)}")
        previo = cargar_mapa(carpeta).coordenadas
    mapa = construir_mapa(corpus, config, mapa_previo=previo)
    guardar_mapa(mapa, carpeta)
    inf = mapa.informe
    print(f"{inf['autores_layout']} nodos, {inf['aristas_esqueleto']} aristas, Q={inf['modularidad_Q']}, "
          f"{inf['n_comunidades']} comunidades -> {os.path.join(carpeta, ARCHIVO_COORDENADAS)}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="comando", required=True)

    p = sub.add_parser("sintetico", help="Genera un corpus sintético con estructura y su config.toml")
    p.add_argument("--revistas", type=int, default=30)
    p.add_argument("--autores", type=int, default=3000)
    p.add_argument("--comunidades", type=int, default=6)
    p.add_argument("--semilla", type=int, default=7)
    p.add_argument("--salida", required=True)
    p.set_defaults(funcion=comando_sintetico)

    p = sub.add_parser("validar", help="Construye el mapa con varios esqueletos (α de SDSM, disparidad) y escribe la validación")
    p.add_argument("--config", required=True)
    p.add_argument("--titulo", default="")
    p.set_defaults(funcion=comando_validar)

    p = sub.add_parser("resoluciones", help="Barrido de resoluciones de Leiden: nº de comunidades, Q y estabilidad entre semillas")
    p.add_argument("--config", required=True)
    p.add_argument("--semillas", type=int, default=None)
    p.set_defaults(funcion=comando_resoluciones)

    p = sub.add_parser("mapa", help="Construye el mapa de fondo y escribe mapa_coordenadas.csv")
    p.add_argument("--config", required=True)
    p.add_argument("--incremental", action="store_true", help="Fija las posiciones del mapa existente y coloca solo los nodos nuevos")
    p.set_defaults(funcion=comando_mapa)

    p = sub.add_parser("figuras", help="Figuras A–F, tablas y pies (lee el mapa guardado; lo construye si falta)")
    p.add_argument("--config", required=True)
    p.set_defaults(funcion=comando_figuras)

    p = sub.add_parser("vista", help="Una vista (o small multiples por rangos de años) con su pie y la tabla de exclusivos")
    p.add_argument("--config", required=True)
    p.add_argument("--criterio", default=None)
    p.add_argument("--valor", default=None)
    p.add_argument("--rango", type=int, nargs=2, metavar=("AÑO1", "AÑO2"), default=None)
    p.add_argument("--rangos", nargs="+", metavar="AÑO1-AÑO2", default=None, help="Varios rangos: un panel por rango")
    p.add_argument("--modo-rango", dest="modo_rango", choices=["global", "periodo"], default=None)
    p.add_argument("--n-etiquetas", dest="n_etiquetas", type=int, default=None)
    p.add_argument("--exclusivos", action="store_true", help="Dibuja los autores exclusivos en un disco alrededor de su revista")
    p.add_argument("--ancho", type=float, default=None, help="Ancho de la figura en mm (por defecto, figura.ancho_mm); se añade al nombre")
    p.add_argument("--titulo-vista", dest="titulo_vista", nargs="?", const="", default=None,
                   help="Título de la figura: sin texto, la pregunta generada; con texto, ese título (también `titulo` en [vista])")
    p.set_defaults(funcion=comando_vista)

    p = sub.add_parser("todo", help="mapa + validar + figuras")
    p.add_argument("--config", required=True)
    p.add_argument("--titulo", default="")
    p.add_argument("--incremental", action="store_true")
    p.set_defaults(funcion=comando_todo)

    args = parser.parse_args(argv)
    args.funcion(args)


if __name__ == "__main__":
    main()
