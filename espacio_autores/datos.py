# -*- coding: utf-8 -*-
"""
Preparación del corpus para el espacio de autores.

Parte de un DataFrame ya normalizado por `components/esquema.py` (el mismo
que produce la página Inicio) y devuelve una tabla "una fila = un texto" con
nombres de columna fijos, que es lo único que leen `mapa/` y `seleccion/`:

    autor, revista, anio, decada, tipo_texto, traductor, lengua_original,
    pais_autor (ISO3), pais_revista (ISO3), ciudad_revista

Funciones puras sobre DataFrames (sin `st.*`).
"""
import numpy as np
import re

import pandas as pd
from unidecode import unidecode

# Tipos de texto admitidos. `reproduccion` se acepta ya aunque hoy no haya
# datos: toda la cadena (proximidad, selección, dibujo) itera sobre esta
# tupla, así que su aparición no exige cambios.
TIPOS_TEXTO = ("original", "traduccion", "reproduccion", "desconocido")

_VALORES_TRADUCCION = {"si", "s", "yes", "y", "true", "1", "traduccion", "traducido", "traducida"}
_VALORES_ORIGINAL = {"no", "n", "false", "0", "original"}
_VALORES_REPRODUCCION = {"reproduccion", "reproducido", "reproducida", "reimpresion"}


def _normalizar(valor):
    if valor is None or (isinstance(valor, float) and np.isnan(valor)) or valor is pd.NA:
        return None
    texto = unidecode(str(valor)).strip().casefold()
    return texto or None


def clasificar_tipo_texto(valor_tipo=None, valor_traduccion=None):
    """
    Clasifica un texto en uno de `TIPOS_TEXTO`.

    `valor_tipo` (columna `tipo_texto`, si existe) tiene prioridad sobre
    `valor_traduccion` (columna Sí/No de traducción). Un valor vacío o no
    reconocido es `desconocido`: nunca se asume `original`.
    """
    tipo = _normalizar(valor_tipo)
    if tipo is not None:
        if tipo in _VALORES_REPRODUCCION:
            return "reproduccion"
        if tipo in _VALORES_TRADUCCION:
            return "traduccion"
        if tipo == "original":
            return "original"
        if tipo == "desconocido":
            return "desconocido"

    traduccion = _normalizar(valor_traduccion)
    if traduccion in _VALORES_TRADUCCION:
        return "traduccion"
    if traduccion in _VALORES_ORIGINAL:
        return "original"
    if traduccion in _VALORES_REPRODUCCION:
        return "reproduccion"
    return "desconocido"


def derivar_tipo_texto(df, col_tipo_texto="tipo_texto", col_traduccion="Traducción"):
    """Serie con el tipo de texto de cada fila de `df` (ver `clasificar_tipo_texto`)."""
    serie_tipo = df[col_tipo_texto] if col_tipo_texto in df.columns else pd.Series([None] * len(df), index=df.index)
    serie_trad = df[col_traduccion] if col_traduccion in df.columns else pd.Series([None] * len(df), index=df.index)
    return pd.Series(
        [clasificar_tipo_texto(t, r) for t, r in zip(serie_tipo, serie_trad)],
        index=df.index, dtype="object",
    )


def tipos_para_proximidad(modo):
    """Tipos de texto que cuentan para la proximidad según `mapa.textos_proximidad`."""
    if modo == "originales":
        return ("original",)
    if modo == "todos":
        return TIPOS_TEXTO
    if modo == "no_traducciones":
        return tuple(t for t in TIPOS_TEXTO if t != "traduccion")
    raise ValueError(f"Valor desconocido para mapa.textos_proximidad: {modo!r}")


def _extraer_anio(serie):
    fechas = pd.to_datetime(serie, errors="coerce", format="mixed")
    anios = fechas.dt.year.astype("float")
    numericos = pd.to_numeric(serie, errors="coerce")
    anios = anios.where(anios.notna(), numericos.where((numericos > 1000) & (numericos < 2100)))
    return anios.round().astype("Int64")


def construir_resolutor_paises(df_world=None, df_alias=None):
    """
    Devuelve una función nombre_de_país -> ISO3 (o None) que acepta nombres en
    español (`NAME_ES`), en inglés (`NAME_EN`) y los alias de `alias_paises.csv`.
    """
    mapa = {}
    if df_world is not None and not df_world.empty:
        for col_nombre in ("NAME_EN", "NAME_ES"):  # NAME_ES gana en caso de conflicto
            if col_nombre in df_world.columns:
                for nombre, iso in zip(df_world[col_nombre], df_world["ISO_A3_EH"]):
                    clave = _normalizar(nombre)
                    if clave and isinstance(iso, str) and iso != "-99":
                        mapa[clave] = iso
    if df_alias is not None and not df_alias.empty:
        for alias, nombre_es in zip(df_alias["alias"], df_alias["NAME_ES"]):
            clave, destino = _normalizar(alias), _normalizar(nombre_es)
            if clave and destino in mapa:
                mapa[clave] = mapa[destino]

    def resolver(nombre):
        clave = _normalizar(nombre)
        if clave is None:
            return None
        if len(clave) == 3 and clave.upper() in set(mapa.values()):
            return clave.upper()
        return mapa.get(clave)

    return resolver


def _primera_no_vacia(df, columnas):
    resultado = pd.Series([None] * len(df), index=df.index, dtype="object")
    for col in columnas:
        if col in df.columns:
            resultado = resultado.where(resultado.notna(), df[col].where(df[col].notna(), None))
    return resultado


def _moda_determinista(serie):
    conteos = serie.dropna().value_counts()
    if conteos.empty:
        return None
    maximo = conteos.max()
    return sorted(conteos[conteos == maximo].index)[0]


FIRMA_INICIALES = re.compile(r"^(?:(?:[A-ZÁÉÍÓÚÑ][a-záéíóúñ]?\.|[A-ZÁÉÍÓÚÑ])\s*){1,3}$")


def es_firma_de_iniciales(nombre):
    """True para firmas hechas solo de iniciales: 'J.', 'Ch.', 'V. E.', 'VE' (no 'Yo' ni 'Ry')."""
    return bool(FIRMA_INICIALES.match(str(nombre).strip())) and len(str(nombre).strip()) <= 8


# Firmas que probablemente no son personas (redacción, dirección, editorial…), en
# varias lenguas; se comparan sin tildes y en minúsculas. Solo sirven para
# proponer candidatos: nada se excluye sin añadirlo a `filtros.anonimos`.
PATRONES_FIRMA_NO_PERSONAL = {
    "redacción": r"redac|redakt|redaz|redaccio|schriftleitung",
    "dirección": r"direcc|direction|direzione|\bdireccio|\bdirector|\bdirectora|\bla direccion",
    "editorial / editores": r"editor|editrice|herausgeber|verlag|\beditions?\b|\bediciones\b",
    "nota de la redacción": r"^n\.?\s*(de\s*)?(l[ao]s?\s*)?[rde]\.?\s*$|^n\.?\s*de\s*l[ao]\s*[rd]\.?|^n\.?\s*del\s*e\.?|nota de la",
    "administración / departamento": r"administra|departament|department|seccion|section|consejo|comite|committee|staff",
    "anónimo / ilegible": r"anonim|anonym|sin firma|unsigned|unknown|desconocid|ilegible|illegible|unreadable|varios autores",
}


def firmas_no_personales(df, config):
    """
    Candidatas a firmas que no son personas, para revisarlas a mano antes de
    excluirlas (`filtros.anonimos`): firma, nº de textos, revistas, años,
    patrón que la propone y si ya está excluida. Se calcula sobre el
    DataFrame normalizado, antes de cualquier filtro.
    """
    cols = config["columnas"]
    autor = df[cols["autor"]].astype("string").str.strip()
    datos = pd.DataFrame({"firma": autor, "revista": df[cols["revista"]].astype("string").str.strip()})
    datos["anio"] = _extraer_anio(df[cols["fecha"]]) if cols["fecha"] in df.columns else pd.NA
    datos = datos[datos["firma"].notna() & (datos["firma"] != "")]
    excluidas = {_normalizar(a) for a in config["filtros"]["anonimos"]}
    filas = []
    for firma, grupo in datos.groupby("firma", sort=True):
        normal = _normalizar(firma) or ""
        motivos = [nombre for nombre, patron in PATRONES_FIRMA_NO_PERSONAL.items() if re.search(patron, normal)]
        if not motivos:
            continue
        revistas = grupo["revista"].value_counts()
        revistas = revistas.sort_index().sort_values(ascending=False, kind="mergesort")
        filas.append({
            "firma": firma, "textos": len(grupo), "revistas": "; ".join(f"{r} ({n})" for r, n in revistas.items()),
            "anio_min": grupo["anio"].min(), "anio_max": grupo["anio"].max(),
            "motivo": "; ".join(motivos), "ya_excluida": normal in excluidas,
        })
    columnas = ["firma", "textos", "revistas", "anio_min", "anio_max", "motivo", "ya_excluida"]
    tabla = pd.DataFrame(filas, columns=columnas)
    return tabla.sort_values(["ya_excluida", "textos", "firma"], ascending=[True, False, True], kind="mergesort").reset_index(drop=True)


def preparar_corpus(df, config, catalogo=None, df_world=None, df_alias=None):
    """
    Convierte el DataFrame normalizado en la tabla de textos del espacio de autores.

    Args:
        df (pd.DataFrame): Datos ya alineados con `components.esquema`.
        config (dict): Configuración (ver `espacio_autores.config`).
        catalogo (pd.DataFrame): Catálogo de revistas (país/ciudad/años), opcional.
        df_world, df_alias (pd.DataFrame): Tablas de referencia de países, opcionales.

    Returns:
        pd.DataFrame: Una fila por texto, con las columnas descritas en el módulo.
    """
    cols = config["columnas"]
    anonimos = {_normalizar(a) for a in config["filtros"]["anonimos"]}

    autor = df[cols["autor"]].astype("string").str.strip()
    revista = df[cols["revista"]].astype("string").str.strip()
    corpus = pd.DataFrame({"autor": autor, "revista": revista}, index=df.index)
    corpus["anio"] = _extraer_anio(df[cols["fecha"]]) if cols["fecha"] in df.columns else pd.array([pd.NA] * len(df), dtype="Int64")
    corpus["decada"] = (corpus["anio"] // 10 * 10).astype("Int64")
    corpus["tipo_texto"] = derivar_tipo_texto(df, cols["tipo_texto"], cols["traduccion"])
    corpus["traductor"] = df[cols["traductor"]].astype("string").str.strip() if cols["traductor"] in df.columns else pd.NA
    corpus["lengua_original"] = df[cols["lengua_original"]] if cols["lengua_original"] in df.columns else pd.NA
    corpus["fasciculo"] = df[cols["fasciculo"]].astype("string") if cols["fasciculo"] in df.columns else pd.NA

    columnas_pais = cols["pais_autor"] if isinstance(cols["pais_autor"], list) else [cols["pais_autor"]]
    resolver = construir_resolutor_paises(df_world, df_alias)
    pais_fila = _primera_no_vacia(df, columnas_pais).map(resolver)

    validas = corpus["autor"].notna() & (corpus["autor"] != "") & corpus["revista"].notna() & (corpus["revista"] != "")
    validas &= ~corpus["autor"].map(_normalizar).isin(anonimos)
    if config["filtros"].get("excluir_iniciales", True):
        validas &= ~corpus["autor"].fillna("").map(es_firma_de_iniciales)
    corpus = corpus[validas].copy()
    pais_fila = pais_fila[validas]

    # País del autor: el más frecuente entre sus filas (empates: orden alfabético).
    pais_por_autor = pais_fila.groupby(corpus["autor"]).agg(_moda_determinista)
    corpus["pais_autor"] = corpus["autor"].map(pais_por_autor)

    corpus["pais_revista"] = None
    corpus["ciudad_revista"] = None
    if catalogo is not None and not catalogo.empty:
        from components.revistas_pais import normalizar_serie_revista, resolver_pais_revista
        resuelto, _ = resolver_pais_revista(
            corpus.rename(columns={"revista": "Revista"}), catalogo=catalogo, col_revista="Revista",
            col_ano="anio", df_world=df_world, df_alias=df_alias,
        )
        corpus["pais_revista"] = resuelto["PaisRevista"].values
        if "Ciudad" in catalogo.columns:
            cat = catalogo.copy()
            cat["_norm"] = normalizar_serie_revista(cat["Revista"])
            mapa_ciudad = cat.dropna(subset=["_norm"]).drop_duplicates("_norm").set_index("_norm")["Ciudad"]
            corpus["ciudad_revista"] = normalizar_serie_revista(corpus["revista"]).map(mapa_ciudad).values

    orden = ["autor", "revista", "anio", "decada", "tipo_texto", "traductor", "lengua_original",
             "pais_autor", "pais_revista", "ciudad_revista", "fasciculo"]
    return corpus[orden].reset_index(drop=True)


def resumen_tipos(corpus):
    """Nº de textos por tipo (siempre con las cuatro categorías, aunque valgan 0)."""
    conteos = corpus["tipo_texto"].value_counts()
    return {tipo: int(conteos.get(tipo, 0)) for tipo in TIPOS_TEXTO}
