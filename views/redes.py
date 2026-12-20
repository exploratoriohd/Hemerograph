# views/redes.py — Espacio de autores
"""
Espacio de autores al estilo del Product Space: un único mapa de fondo, con
posiciones fijas, sobre el que cada selección (revista, rango de años, país,
comunidad, autor, traductor, mediadores) enciende autores.

El mapa se construye una sola vez con los datos de Inicio y se guarda en
`mapa_coordenadas.csv`; esta página lo lee y nunca recalcula posiciones. La
modo de rango "periodo" calcula (y guarda como `mapa_<año1>_<año2>.csv`)
proximidad, esqueleto, comunidades y exclusivos del periodo, con las
posiciones del mapa global.
El botón de exportación usa la misma función que el CLI `figuras_publicacion.py`.
"""
import hashlib
import logging
import os

import pandas as pd

import streamlit as st

from espacio_autores.config import cargar_config
from espacio_autores.datos import preparar_corpus
from espacio_autores.dibujo.estilo import configurar_matplotlib
from espacio_autores.dibujo.figuras import figura_vista
from espacio_autores.dibujo.web import OPCIONES_DESCARGA_PNG, figura_web
from espacio_autores.exportar import figura_a_bytes
from espacio_autores.mapa.construir import (
    ARCHIVO_COORDENADAS, adoptar_mapa_existente, autores_mapa_periodo, cargar_mapa, carpeta_por_huella, construir_mapa,
    construir_mapa_periodo, existe_mapa, guardar_mapa, huella_corpus, mensaje_periodo_insuficiente, prefijo_periodo,
)
from espacio_autores.seleccion.contexto import ARCHIVO_NOMBRES_COMUNIDADES, Contexto, leer_nombres_comunidades
from espacio_autores.seleccion.criterios import seleccionar
from espacio_autores.seleccion.mediadores import CRITERIOS_MEDIADORES
from espacio_autores.seleccion.relatedness import relatedness_con, tabla_relatedness_revista

logging.getLogger("adjustText").setLevel(logging.ERROR)

st.set_page_config(page_title="Hemerograph - Redes", layout="wide")
st.title("🕸️ Redes")
st.caption("Espacio de autores: mapa de autores por co-presencia en las mismas revistas.")
st.caption(
    "Cada punto es un autor; la cercanía refleja la co-presencia en las mismas revistas. El mapa se calcula una vez "
    "con todo el corpus y todas las vistas encienden autores sobre las mismas posiciones."
)

df_listo = st.session_state.get('final_df_to_analyze')
if df_listo is None:
    st.warning("Primero debe cargar y configurar los datos en la página de '🏠 Inicio'.")
    st.stop()

CONFIG = cargar_config()
CLAVE_DATOS = st.session_state.get('data_cache_key', '') + f"_{len(df_listo)}_{'|'.join(map(str, df_listo.columns))}"
NOMBRES_CRITERIO = {
    "revista": "Revista", "rango": "Solo rango de años", "pais": "País de publicación", "ciudad": "Ciudad de publicación",
    "comunidad": "Comunidad", "autor": "Autor", "traductor": "Traductor", "mediadores": "Mediadores",
}
NOMBRES_FILTRO = {"todos": "Todos los textos", "original": "Solo originales", "traduccion": "Solo traducciones"}
NOMBRES_PRESENCIA = {
    "minimo": "Mínimo de textos",
    "caracteristico": "Solo autores característicos",
    "simple": "Simple (al menos un texto)",
}
NOMBRES_MODO_RANGO = {"global": "Global: mismo mapa", "periodo": "Periodo: mapa recalculado con el rango"}


@st.cache_data(show_spinner=False)
def _leer_csv_opcional(ruta):
    return pd.read_csv(ruta, encoding="utf-8") if ruta and os.path.exists(ruta) else None


@st.cache_data(show_spinner="Preparando el corpus…")
def _preparar_corpus(_df, cache_key):
    datos = CONFIG["datos"]
    return preparar_corpus(_df, CONFIG, _leer_csv_opcional(datos["catalogo_revistas"]),
                           _leer_csv_opcional(datos["world"]), _leer_csv_opcional(datos["alias_paises"]))


def _nombres_pais():
    mundo = _leer_csv_opcional(CONFIG["datos"]["world"])
    if mundo is None:
        return None
    tabla = mundo.dropna(subset=["ISO_A3_EH", "NAME_ES"]).drop_duplicates("ISO_A3_EH")
    return dict(zip(tabla["ISO_A3_EH"], tabla["NAME_ES"]))


@st.cache_resource(show_spinner=False)
def _contexto(carpeta, prefijo, marca_archivo, marca_nombres, cache_key, _corpus):
    return Contexto(cargar_mapa(carpeta, prefijo), _corpus, CONFIG, _leer_csv_opcional(CONFIG["datos"]["mediacion_traductores"]),
                    _nombres_pais(), leer_nombres_comunidades(os.path.join(carpeta, ARCHIVO_NOMBRES_COMUNIDADES)))


@st.cache_data(show_spinner=False)
def _autores_periodo(_corpus, cache_key, rango):
    return autores_mapa_periodo(_corpus, CONFIG, rango)


def _marca(ruta):
    return os.path.getmtime(ruta) if os.path.exists(ruta) else None


corpus = _preparar_corpus(df_listo, CLAVE_DATOS)

# --- Mapa guardado ---
# Una carpeta por corpus (`<salida>/corpus_<huella>`): en un despliegue con varias sesiones a la vez, quien carga
# otro corpus no pisa el mapa de los demás. La carpeta común de versiones anteriores (`<salida>/mapa`) se adopta
# (se copia) si su mapa es de este mismo corpus.
st.sidebar.header("Mapa de fondo")
huella_actual = huella_corpus(corpus)
base_mapas = st.session_state.get("espacio_base_mapas", CONFIG["datos"]["salida"])
carpeta_corpus = carpeta_por_huella(base_mapas, huella_actual)
adoptar_mapa_existente(os.path.join(base_mapas, "mapa"), carpeta_corpus, huella_actual)
# La clave depende de la huella: al cambiar de corpus, el campo vuelve a la carpeta de ese corpus.
carpeta_mapa = st.sidebar.text_input(
    "Carpeta del mapa:", value=st.session_state.get("espacio_carpeta_mapa", carpeta_corpus),
    key=f"espacio_carpeta_mapa_v2_{huella_actual}",
    help="Por defecto, una carpeta propia de este corpus (identificada por su huella), donde se guardan el mapa global, "
         f"los mapas de periodo y, si lo añades, `{ARCHIVO_NOMBRES_COMUNIDADES}` (id: nombre) con los nombres de las "
         "comunidades. Puedes indicar otra carpeta, p. ej. la de un mapa calculado con el CLI (`<salida>/mapa`).",
)
ruta_coordenadas = os.path.join(carpeta_mapa, ARCHIVO_COORDENADAS)
ruta_nombres = os.path.join(carpeta_mapa, ARCHIVO_NOMBRES_COMUNIDADES)
existe = os.path.exists(ruta_coordenadas)
mapa_guardado = cargar_mapa(carpeta_mapa) if existe else None
huella_guardada = mapa_guardado.informe.get("huella_corpus") if existe else None
version_antigua = existe and "esqueleto" not in mapa_guardado.informe

if not existe or huella_guardada != huella_actual or version_antigua:
    if version_antigua and huella_guardada == huella_actual:
        st.warning("El mapa guardado se calculó con la regla anterior (proximidad mínima condicional, árbol + umbral y autores "
                   "exclusivos dentro del layout). Reconstrúyelo para usar la proyección de Newman, el esqueleto SDSM y los "
                   "autores exclusivos fuera del mapa.")
    elif existe:
        st.warning("El mapa guardado en esa carpeta se construyó con otro corpus. Puedes reconstruirlo con los datos actuales "
                   f"(cambiará las posiciones y sustituirá ese mapa) o volver a la carpeta de este corpus (`{carpeta_corpus}`).")
    else:
        st.info(f"No hay mapa en `{carpeta_mapa}`. Se construye una sola vez con los datos cargados en Inicio "
                f"({corpus['autor'].nunique():,} autores, {len(corpus):,} textos); puede tardar unos minutos.".replace(",", "."))
    if st.button("Construir el mapa de fondo", type="primary", key="boton_construir_mapa_v1"):
        with st.spinner("Calculando proyección, esqueleto (SDSM), layout y comunidades…"):
            guardar_mapa(construir_mapa(corpus, CONFIG), carpeta_mapa)
        st.rerun()
    st.stop()

contexto_global = _contexto(carpeta_mapa, None, _marca(ruta_coordenadas), _marca(ruta_nombres), CLAVE_DATOS, corpus)
informe = contexto_global.mapa.informe
st.sidebar.caption(
    f"{informe.get('autores_layout', 0):,} autores en el mapa · {informe.get('autores_exclusivos', 0):,} exclusivos fuera · "
    f"{informe.get('aristas_esqueleto', 0):,} aristas · {informe.get('n_comunidades', 0)} comunidades "
    f"(Q = {informe.get('modularidad_Q', 0)})".replace(",", ".") + f" · carpeta `{carpeta_mapa}`"
)

# --- Filtro de años ---
st.sidebar.header("Años")
anios = corpus["anio"].dropna().astype(int)
anio_min, anio_max = int(anios.min()), int(anios.max())
sin_anio = int(corpus["anio"].isna().sum())
criterio = st.sidebar.selectbox("Encender autores por:", list(NOMBRES_CRITERIO), format_func=NOMBRES_CRITERIO.get,
                                key="espacio_criterio_v2")
usar_rango = criterio == "rango" or st.sidebar.checkbox("Filtrar por rango de años", value=False, key="espacio_usar_rango_v1")
rango, modo_rango = None, "global"
if usar_rango:
    if "espacio_rango_v1" not in st.session_state:
        st.session_state["espacio_rango_v1"] = (anio_min, anio_max)

    def _aplicar_decada():
        decada = st.session_state.get("espacio_atajo_decada_v1")
        if decada not in (None, "—"):
            st.session_state["espacio_rango_v1"] = (max(int(decada), anio_min), min(int(decada) + 9, anio_max))

    decadas = sorted({int(a) // 10 * 10 for a in anios})
    st.sidebar.selectbox("Atajo: década", ["—"] + decadas, format_func=lambda d: d if d == "—" else f"{d}s",
                         key="espacio_atajo_decada_v1", on_change=_aplicar_decada)
    rango = st.sidebar.slider("Rango de años:", anio_min, anio_max, key="espacio_rango_v1")
    rango = (int(rango[0]), int(rango[1]))
    modo_rango = st.sidebar.radio("Modo:", list(NOMBRES_MODO_RANGO), format_func=NOMBRES_MODO_RANGO.get, key="espacio_modo_rango_v1",
                                  help="Global: el mapa no cambia; se encienden los autores con textos en el rango. "
                                       "Periodo: proximidad, esqueleto, comunidades y exclusivos se recalculan solo con el rango; "
                                       "las posiciones son las del mapa global.")
    if sin_anio:
        st.sidebar.caption(f"{sin_anio} textos sin año quedan fuera del filtro.")

contexto = contexto_global
if rango and modo_rango == "periodo":
    minimo_periodo = int(CONFIG["mapa"]["min_autores_periodo"])
    n_periodo = _autores_periodo(corpus, CLAVE_DATOS, rango)
    if n_periodo < minimo_periodo:
        st.warning("Modo periodo desactivado para este rango. " + mensaje_periodo_insuficiente(n_periodo, minimo_periodo, rango)
                   + " Se muestra el modo global.")
        modo_rango = "global"
if rango and modo_rango == "periodo":
    prefijo = prefijo_periodo(rango)
    if not existe_mapa(carpeta_mapa, prefijo) or cargar_mapa(carpeta_mapa, prefijo).informe.get("huella_corpus_global") != huella_actual:
        with st.spinner(f"Calculando el mapa del periodo {rango[0]}–{rango[1]}…"):
            try:
                guardar_mapa(construir_mapa_periodo(corpus, CONFIG, rango, contexto_global.mapa), carpeta_mapa, prefijo)
            except Exception as e:
                st.error(f"No se pudo calcular el mapa del periodo (¿muy pocos textos en el rango?): {e}")
                st.stop()
    contexto = _contexto(carpeta_mapa, prefijo, _marca(os.path.join(carpeta_mapa, f"{prefijo}.csv")), _marca(ruta_nombres),
                         CLAVE_DATOS, corpus)
    st.warning(f"Mapa del periodo {rango[0]}–{rango[1]} (`{prefijo}.csv`): proximidad, esqueleto, comunidades y autores "
               "exclusivos calculados solo con los textos del rango; las posiciones son las del mapa global "
               "(cambian las comunidades, las aristas y los autores que entran).")

# --- Selector ---
st.sidebar.header("Selección")
opciones, valor = {}, None
if criterio == "revista":
    revistas = contexto.revistas
    etiquetas = {r: f"{r} ({int(a)}–{int(b)})" if pd.notna(a) else r for r, a, b in zip(revistas["revista"], revistas["anio_min"], revistas["anio_max"])}
    valor = st.sidebar.selectbox("Revista:", list(etiquetas), format_func=etiquetas.get, key="espacio_revista_v1")
elif criterio == "rango":
    valor = rango
elif criterio == "pais":
    paises = sorted(corpus["pais_revista"].dropna().unique(), key=lambda p: contexto.nombres_pais.get(p, p))
    if not paises:
        st.info("Ninguna revista tiene país de publicación (ver `data/catalogo_revistas.csv` o la página Mapas).")
        st.stop()
    valor = st.sidebar.selectbox("País:", paises, format_func=lambda p: contexto.nombres_pais.get(p, p), key="espacio_pais_v1")
elif criterio == "ciudad":
    ciudades = sorted(corpus["ciudad_revista"].dropna().unique())
    if not ciudades:
        st.info("Ninguna revista tiene ciudad de publicación en el catálogo de revistas.")
        st.stop()
    valor = st.sidebar.selectbox("Ciudad:", ciudades, key="espacio_ciudad_v1")
elif criterio == "comunidad":
    valor = st.sidebar.selectbox("Comunidad:", contexto.comunidades, format_func=contexto.nombres_comunidad.get, key="espacio_comunidad_v1")
elif criterio == "autor":
    autores = contexto.coordenadas.sort_values("textos", ascending=False)["autor"].tolist()
    valor = st.sidebar.selectbox("Autor:", autores, key="espacio_autor_v1")
elif criterio == "traductor":
    traductores = corpus.loc[corpus["tipo_texto"] == "traduccion", "traductor"].dropna().value_counts()
    if traductores.empty:
        st.info("El corpus no tiene datos de traductor.")
        st.stop()
    valor = st.sidebar.selectbox("Traductor:", traductores.index.tolist(),
                                 format_func=lambda t: f"{t} ({traductores[t]})", key="espacio_traductor_v1")
else:
    nombres_criterios = {"participacion": "Participación (Guimerà–Amaral)", "paises": "Nº de países de sus revistas",
                         "decadas": "Nº de décadas", "intermediacion": "Intermediación"}
    opciones["criterios"] = st.sidebar.multiselect("Criterios combinados:", list(CRITERIOS_MEDIADORES), default=list(CRITERIOS_MEDIADORES),
                                                   format_func=nombres_criterios.get, key="espacio_med_criterios_v1") or list(CRITERIOS_MEDIADORES)
    opciones["min_textos"] = st.sidebar.number_input("Mínimo de textos:", 1, 500, 5, key="espacio_med_min_v1")
    opciones["n"] = st.sidebar.slider("Nº de mediadores:", 10, 100, 50, key="espacio_med_n_v1")
    opciones["incluir_traductores"] = st.sidebar.checkbox("Incluir traductores", value=True, key="espacio_med_trad_v1")

if criterio in ("revista", "rango", "pais", "ciudad"):
    opciones["filtro"] = st.sidebar.radio("Tipo de texto:", list(NOMBRES_FILTRO), format_func=NOMBRES_FILTRO.get, key="espacio_filtro_v1")
    cfg_presencia = CONFIG["presencia"]
    opciones["modo"] = st.sidebar.radio(
        "Presencia:", list(NOMBRES_PRESENCIA), format_func=NOMBRES_PRESENCIA.get, key="espacio_presencia_v1",
        help="Mínimo: al menos N textos. Autor característico: al menos N textos y al menos una proporción P de sus textos en "
             "ese grupo. En «mínimo» y «simple» los característicos van con el color pleno y el resto, más claro.")
    opciones["min_textos"] = int(st.sidebar.number_input("N (mínimo de textos):", 1, 50, int(cfg_presencia["min_textos"]),
                                                         key="espacio_presencia_n_v1"))
    opciones["proporcion"] = st.sidebar.select_slider(
        "P (proporción de sus textos):", options=[0.1, 0.2, 0.25, 1 / 3, 0.4, 0.5, 0.6, 0.75],
        value=cfg_presencia["proporcion"], format_func=lambda p: "1/3" if abs(p - 1 / 3) < 1e-9 else f"{p:.0%}",
        key="espacio_presencia_p_v1")
if rango and criterio in ("revista", "pais", "ciudad"):
    opciones["rango"] = rango

st.sidebar.header("Dibujo")
n_etiquetas_web = st.sidebar.slider("Autores con nombre:", 0, 20, int(CONFIG["vista"]["n_etiquetas_web"]), key="espacio_etiquetas_web_v1")
color_por = "pais" if st.sidebar.radio("Color:", ["Comunidad", "País del autor"], key="espacio_color_v1") == "País del autor" else "comunidad"
mostrar_revistas = st.sidebar.checkbox(
    "Mostrar revistas", value=True, key="espacio_capa_revistas_v1",
    help="Cuadrado en el centro de gravedad de los autores de cada revista; área ∝ nº de autores exclusivos. "
         "Las revistas no son nodos del mapa: no mueven a nadie.")
mostrar_exclusivos = st.sidebar.checkbox(
    "Mostrar autores exclusivos", value=bool(CONFIG["vista"]["mostrar_exclusivos"]), key="espacio_exclusivos_v1",
    help="Solo para comparar: los autores con todos sus textos en la revista seleccionada, en un disco alrededor de su "
         "cuadrado. No forman parte del mapa (no influyen en posiciones ni comunidades).")

# --- Vista ---
try:
    seleccion = seleccionar(contexto, criterio, valor, n_etiquetas=int(CONFIG["vista"]["n_etiquetas"]), **opciones)
except ValueError as error:
    st.error(str(error))
    st.stop()

autores_encendidos = seleccion.nodos["autor"].tolist() if seleccion.nodos is not None else []
relatedness = relatedness_con(contexto, autores_encendidos) if autores_encendidos else None

# Título editable: la pregunta generada como valor inicial. La clave depende de la pregunta, así que al
# cambiar la selección el campo vuelve a la pregunta nueva. El título se usa en la vista y en las exportaciones.
clave_titulo = "espacio_titulo_v1_" + hashlib.sha1(seleccion.pregunta.encode("utf-8")).hexdigest()[:12]
titulo_vista = st.text_input("Título (déjalo vacío para quitarlo)", value=seleccion.pregunta, key=clave_titulo).strip()
exclusivos = seleccion.exclusivos if criterio == "revista" else None
columna_mapa, columna_panel = st.columns([4, 1]) if exclusivos is not None else (st.container(), None)
with columna_mapa:
    try:
        figura_interactiva = figura_web(contexto, seleccion, relatedness, color_por, mostrar_revistas=mostrar_revistas,
                                        mostrar_exclusivos=mostrar_exclusivos, n_etiquetas=n_etiquetas_web,
                                        n_cercanas=int(CONFIG["vista"]["revistas_cercanas"]), titulo=titulo_vista or None)
        # scrollZoom: zoom con la rueda del ratón (Plotly lo trae apagado); arrastrar desplaza el mapa.
        # El botón de la cámara descarga un PNG de 180 mm a 600 dpi, con el título.
        descarga = {**OPCIONES_DESCARGA_PNG, "height": int(figura_interactiva.layout.height)}
        st.plotly_chart(figura_interactiva, use_container_width=True, key="espacio_grafico_v1",
                        config={"scrollZoom": True, "displaylogo": False, "toImageButtonOptions": descarga})
    except Exception as e:
        st.exception(e)
if columna_panel is not None:
    with columna_panel:
        st.markdown(f"**Autores exclusivos de {valor}** ({len(exclusivos)})")
        st.caption("Todos sus textos están en esta revista: no están en el mapa. Ordenados por nº de textos"
                   + (" en el rango." if rango else "."))
        if len(exclusivos):
            st.dataframe(exclusivos[["autor", "textos", "anio_min", "anio_max"]].rename(columns={"anio_min": "desde", "anio_max": "hasta"}),
                         hide_index=True, use_container_width=True, height=560)
st.caption(seleccion.pie)
st.caption("Rueda del ratón: zoom · arrastrar: desplazar · doble clic: volver a la vista completa. "
           "Al pasar el ratón: datos del autor (incluido su rol de Guimerà–Amaral) o de la revista.")

# --- Tablas ---
if criterio == "revista" and autores_encendidos:
    with st.expander("Ausencias: autores cercanos que nunca publican en esta revista (relatedness)"):
        st.dataframe(tabla_relatedness_revista(contexto, valor, autores_encendidos, n=50), hide_index=True, use_container_width=True)
if criterio == "mediadores" and seleccion.tabla is not None:
    with st.expander("Tabla de mediadores", expanded=True):
        st.caption("z: grado dentro de su comunidad; participación (P): reparto de sus conexiones entre comunidades; rol según "
                   "Guimerà y Amaral (2005): R1–R4 no centrales (ultraperiférico, periférico, conector, sin comunidad), "
                   "R5–R7 centrales (provincial, conector, sin comunidad).")
        st.dataframe(seleccion.tabla, hide_index=True, use_container_width=True)
if criterio == "autor" and seleccion.tabla is not None:
    with st.expander(f"Revistas de {valor}", expanded=True):
        st.dataframe(seleccion.tabla, hide_index=True, use_container_width=True)
if seleccion.nodos is not None and not seleccion.nodos.empty:
    with st.expander(f"Autores encendidos ({len(seleccion.nodos)})"):
        columnas = [c for c in ("autor", "tamano", "proporcion", "caracteristico", "forma", "rca", "comunidad") if c in seleccion.nodos.columns]
        tabla = seleccion.nodos[columnas].copy()
        tabla["comunidad"] = tabla["comunidad"].map(contexto.nombres_comunidad)
        roles = contexto.coordenadas.reindex(tabla["autor"])
        if "rol" in roles.columns:
            tabla["rol"] = roles["rol"].values
        st.dataframe(tabla.rename(columns={"tamano": seleccion.etiqueta_tamano, "rca": "RCA (dato)"}), hide_index=True,
                     use_container_width=True)

# --- Exportación (misma función que el CLI) ---
st.markdown("---")
st.subheader("Exportar esta vista para impresión")
col_formato, col_ancho, col_etiquetas = st.columns(3)
formato = col_formato.selectbox("Formato:", ["pdf", "svg", "png"], key="espacio_export_formato_v1")
ancho = col_ancho.selectbox("Ancho (mm):", [180, 170, 85], key="espacio_export_ancho_v1")
n_etiquetas_impresion = col_etiquetas.slider("Rótulos:", 10, 20, int(CONFIG["vista"]["n_etiquetas"]), key="espacio_export_etiquetas_v1")
st.caption("La figura lleva el título de arriba; con el campo vacío va sin título y la pregunta pasa al pie.")
titulo_impreso = titulo_vista or None
if st.button("Generar archivo", key="espacio_export_boton_v1"):
    with st.spinner("Dibujando la figura…"):
        configurar_matplotlib(CONFIG["figura"]["fuente"], CONFIG["figura"]["tamano_letra"])
        seleccion_impresa = seleccionar(contexto, criterio, valor, n_etiquetas=n_etiquetas_impresion, **opciones)
        figura = figura_vista(contexto, seleccion_impresa, ancho, color_por, CONFIG["figura"]["tamano_letra"], titulo=titulo_impreso,
                              mostrar_exclusivos=mostrar_exclusivos, n_cercanas=int(CONFIG["vista"]["revistas_cercanas"]),
                              mostrar_revistas=mostrar_revistas)
        st.session_state["espacio_export_bytes"] = (figura_a_bytes(figura, formato, CONFIG["figura"]["dpi"]), formato)
        import matplotlib.pyplot as plt
        plt.close(figura)
if st.session_state.get("espacio_export_bytes"):
    datos, formato_guardado = st.session_state["espacio_export_bytes"]
    st.download_button("Descargar", data=datos, file_name=f"espacio_{criterio}.{formato_guardado}",
                       mime={"pdf": "application/pdf", "svg": "image/svg+xml", "png": "image/png"}[formato_guardado],
                       key="espacio_export_descarga_v1")
    st.caption("Pie de figura: " + (f"{seleccion.pregunta} " if titulo_impreso != seleccion.pregunta else "") + seleccion.pie)
if exclusivos is not None and len(exclusivos):
    st.download_button("Tabla de autores exclusivos (CSV)", data=exclusivos.to_csv(index=False).encode("utf-8"),
                       file_name="autores_exclusivos.csv", mime="text/csv", key="espacio_export_exclusivos_v1")

st.markdown("---")
col_nav1, col_nav2 = st.columns(2)
with col_nav1:
    st.page_link("views/dashboard.py", label="**Dashboard Integrado**", icon="📊", use_container_width=True)
with col_nav2:
    st.page_link("views/mapas.py", label="**Análisis Geográfico y Mapas**", icon="🗺️", use_container_width=True)
