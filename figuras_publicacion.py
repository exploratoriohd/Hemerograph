# -*- coding: utf-8 -*-
"""
CLI del espacio de autores: mapa de fondo, validación y figuras de publicación.

Uso:
    python figuras_publicacion.py sintetico --revistas 30 --autores 3000 --salida ejemplos/sintetico_30
    python figuras_publicacion.py validar --config ejemplos/sintetico_30/config.toml
    python figuras_publicacion.py mapa    --config ejemplos/sintetico_30/config.toml [--incremental]
    python figuras_publicacion.py figuras --config ejemplos/sintetico_30/config.toml
    python figuras_publicacion.py todo    --config ejemplos/sintetico_30/config.toml   (mapa + validar + figuras)

El corpus de entrada es el CSV normalizado que descarga la página Inicio
("Descargar dataset como CSV"), o el que genera `sintetico`.

Salidas en la carpeta `[datos] salida` de la config: mapa/ (mapa_coordenadas.csv,
mapa_aristas.csv, mapa_informe.json), validacion/ y figuras/ (figuras A–F en
PNG/SVG/PDF, tablas CSV y pies_de_figura.md).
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
medida = "min_condicional"              # o "jaccard", "coseno"
min_textos = 2
umbral = 0.5
max_vecinos = 4

[validacion]
umbrales = [0.3, 0.5, 0.7]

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
    for umbral, mapa in resultado["mapas"].items():
        inf = mapa.informe
        print(f"umbral {umbral}: {inf['autores_layout']} nodos, {inf['aristas_esqueleto']} aristas, Q={inf['modularidad_Q']}, {inf['n_comunidades']} comunidades")
    print(f"Informe: {os.path.join(carpeta, 'validacion.md')}")


def contexto_desde_config(config, corpus, mundo):
    """Carga el mapa guardado (lo construye si aún no existe) y arma el contexto de selección."""
    from espacio_autores.mapa.construir import ARCHIVO_COORDENADAS, cargar_mapa, construir_mapa, guardar_mapa, huella_corpus
    from espacio_autores.seleccion.contexto import Contexto
    carpeta = os.path.join(config["datos"]["salida"], "mapa")
    if not os.path.exists(os.path.join(carpeta, ARCHIVO_COORDENADAS)):
        print("No hay mapa guardado: se construye una vez.")
        guardar_mapa(construir_mapa(corpus, config), carpeta)
    mapa = cargar_mapa(carpeta)
    if mapa.informe.get("huella_corpus") not in (None, huella_corpus(corpus)):
        print("AVISO: el mapa guardado se construyó con otro corpus. Usa `mapa` (o `mapa --incremental`) para actualizarlo.")
    ruta_mediacion = config["datos"].get("mediacion_traductores")
    mediacion = pd.read_csv(ruta_mediacion, encoding="utf-8") if ruta_mediacion and os.path.exists(ruta_mediacion) else None
    return Contexto(mapa, corpus, config, mediacion, _nombres_pais(mundo))


def comando_figuras(args):
    from espacio_autores.publicacion import generar_figuras
    config = cargar_config(args.config)
    df, catalogo, mundo, alias = _leer_tablas(config)
    corpus = preparar_corpus(df, config, catalogo, mundo, alias)
    contexto = contexto_desde_config(config, corpus, mundo)
    carpeta = os.path.join(config["datos"]["salida"], "figuras")
    pies = generar_figuras(contexto, config, carpeta, catalogo)
    print(f"{len(pies)} figuras, tablas y pies_de_figura.md -> {carpeta}")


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

    p = sub.add_parser("validar", help="Construye el mapa con varios umbrales y escribe la validación")
    p.add_argument("--config", required=True)
    p.add_argument("--titulo", default="")
    p.set_defaults(funcion=comando_validar)

    p = sub.add_parser("mapa", help="Construye el mapa de fondo y escribe mapa_coordenadas.csv")
    p.add_argument("--config", required=True)
    p.add_argument("--incremental", action="store_true", help="Fija las posiciones del mapa existente y coloca solo los nodos nuevos")
    p.set_defaults(funcion=comando_mapa)

    p = sub.add_parser("figuras", help="Figuras A–F, tablas y pies (lee el mapa guardado; lo construye si falta)")
    p.add_argument("--config", required=True)
    p.set_defaults(funcion=comando_figuras)

    p = sub.add_parser("todo", help="mapa + validar + figuras")
    p.add_argument("--config", required=True)
    p.add_argument("--titulo", default="")
    p.add_argument("--incremental", action="store_true")
    p.set_defaults(funcion=comando_todo)

    args = parser.parse_args(argv)
    args.funcion(args)


if __name__ == "__main__":
    main()
