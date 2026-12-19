# views/redes.py — Espacio de autores
"""
Espacio de autores al estilo del Product Space: un único mapa de fondo, con
posiciones fijas, sobre el que cada selección (revista, década, país,
comunidad, autor, traductor, mediadores) enciende autores.

El mapa se construye una sola vez con los datos de Inicio y se guarda en
`mapa_coordenadas.csv`; esta página lo lee y nunca recalcula posiciones.
El botón de exportación usa la misma función que el CLI `figuras_publicacion.py`.
"""
import logging
import os

import pandas as pd
import streamlit as st

from espacio_autores.config import cargar_config
from espacio_autores.datos import preparar_corpus
from espacio_autores.dibujo.estilo import configurar_matplotlib
from espacio_autores.dibujo.figuras import figura_vista
from espacio_autores.dibujo.web import figura_web
from espacio_autores.exportar import figura_a_bytes
from espacio_autores.mapa.construir import (
    ARCHIVO_COORDENADAS, cargar_mapa, construir_mapa, guardar_mapa, huella_corpus,
)
from espacio_autores.seleccion.contexto import Contexto
from espacio_autores.seleccion.criterios import seleccionar
from espacio_autores.seleccion.mediadores import CRITERIOS_MEDIADORES
from espacio_autores.seleccion.relatedness import relatedness_con, tabla_relatedness_revista

logging.getLogger("adjustText").setLevel(logging.ERROR)

st.set_page_config(page_title="Hemerograph - Espacio de autores", layout="wide")
st.title("🕸️ Espacio de autores")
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
    "revista": "Revista", "decada": "Década", "pais": "País de publicación", "ciudad": "Ciudad de publicación",
    "comunidad": "Comunidad", "autor": "Autor", "traductor": "Traductor", "mediadores": "Mediadores",
}
NOMBRES_FILTRO = {"todos": "Todos los textos", "original": "Solo originales", "traduccion": "Solo traducciones"}


@st.cache_data(show_spinner=False)
def _leer_csv_opcional(ruta):
    return pd.read_csv(ruta, encoding="utf-8") if ruta and os.path.exists(ruta) else None


@st.cache_data(show_spinner="Preparando el corpus…")
def _preparar_corpus(_df, cache_key):
    datos = CONFIG["datos"]
    return preparar_corpus(_df, CONFIG, _leer_csv_opcional(datos["catalogo_revistas"]),
                           _leer_csv_opcional(datos["world"]), _leer_csv_opcional(datos["alias_paises"]))


@st.cache_resource(show_spinner=False)
def _contexto(carpeta, marca_archivo, cache_key, _corpus):
    mundo = _leer_csv_opcional(CONFIG["datos"]["world"])
    nombres = None
    if mundo is not None:
        tabla = mundo.dropna(subset=["ISO_A3_EH", "NAME_ES"]).drop_duplicates("ISO_A3_EH")
        nombres = dict(zip(tabla["ISO_A3_EH"], tabla["NAME_ES"]))
    return Contexto(cargar_mapa(carpeta), _corpus, CONFIG, _leer_csv_opcional(CONFIG["datos"]["mediacion_traductores"]), nombres)


corpus = _preparar_corpus(df_listo, CLAVE_DATOS)

# --- Mapa guardado ---
st.sidebar.header("Mapa de fondo")
carpeta_mapa = st.sidebar.text_input(
    "Carpeta del mapa:", value=st.session_state.get('espacio_carpeta_mapa', os.path.join("salida_espacio", "mapa")),
    key="espacio_carpeta_mapa_v1",
    help="Donde se guarda (o ya está) mapa_coordenadas.csv. El CLI usa `<salida>/mapa` de su config.",
)
ruta_coordenadas = os.path.join(carpeta_mapa, ARCHIVO_COORDENADAS)
huella_actual = huella_corpus(corpus)
existe = os.path.exists(ruta_coordenadas)
huella_guardada = cargar_mapa(carpeta_mapa).informe.get("huella_corpus") if existe else None

if not existe or huella_guardada != huella_actual:
    if existe:
        st.warning("El mapa guardado en esa carpeta se construyó con otro corpus. Puedes reconstruirlo con los datos actuales "
                   "(cambiará las posiciones) o elegir otra carpeta.")
    else:
        st.info(f"No hay mapa en `{carpeta_mapa}`. Se construye una sola vez con los datos cargados en Inicio "
                f"({corpus['autor'].nunique():,} autores, {len(corpus):,} textos); puede tardar unos minutos.".replace(",", "."))
    if st.button("Construir el mapa de fondo", type="primary", key="boton_construir_mapa_v1"):
        with st.spinner("Calculando proximidad, esqueleto, layout y comunidades…"):
            guardar_mapa(construir_mapa(corpus, CONFIG), carpeta_mapa)
        st.rerun()
    st.stop()

contexto = _contexto(carpeta_mapa, os.path.getmtime(ruta_coordenadas), CLAVE_DATOS, corpus)
informe = contexto.mapa.informe
st.sidebar.caption(
    f"{informe.get('autores_layout', 0):,} autores en el mapa · {informe.get('aristas_esqueleto', 0):,} aristas · "
    f"{informe.get('n_comunidades', 0)} comunidades (Q = {informe.get('modularidad_Q', 0)})".replace(",", ".")
)

# --- Selector ---
st.sidebar.header("Selección")
criterio = st.sidebar.selectbox("Encender autores por:", list(NOMBRES_CRITERIO), format_func=NOMBRES_CRITERIO.get, key="espacio_criterio_v1")
opciones, valor = {}, None

if criterio == "revista":
    revistas = contexto.revistas
    etiquetas = {r: f"{r} ({int(a)}–{int(b)})" if pd.notna(a) else r for r, a, b in zip(revistas["revista"], revistas["anio_min"], revistas["anio_max"])}
    valor = st.sidebar.selectbox("Revista:", list(etiquetas), format_func=etiquetas.get, key="espacio_revista_v1")
elif criterio == "decada":
    decadas = sorted(int(d) for d in corpus["decada"].dropna().unique())
    valor = st.sidebar.selectbox("Década:", decadas, format_func=lambda d: f"{d}s", key="espacio_decada_v1")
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

if criterio in ("revista", "decada", "pais", "ciudad"):
    opciones["filtro"] = st.sidebar.radio("Tipo de texto:", list(NOMBRES_FILTRO), format_func=NOMBRES_FILTRO.get, key="espacio_filtro_v1")
if criterio in ("revista", "pais", "ciudad"):
    opciones["modo"] = "rca" if st.sidebar.radio(
        "Presencia:", ["Significativa (RCA ≥ 1)", "Simple (al menos un texto)"], key="espacio_modo_v1",
    ).startswith("Significativa") else "simple"
if criterio != "mediadores":
    opciones["n_etiquetas"] = st.sidebar.slider("Autores con nombre:", 0, 40, 15, key="espacio_etiquetas_v1")
color_por = "pais" if st.sidebar.radio("Color:", ["Comunidad", "País del autor"], key="espacio_color_v1") == "País del autor" else "comunidad"
mostrar_revistas = st.sidebar.checkbox(
    "Mostrar revistas", value=True, key="espacio_capa_revistas_v1",
    help="Cuadrado en el centro de gravedad de los autores de cada revista (área ∝ autores en el mapa). "
         "Las revistas no son nodos del mapa: no mueven a nadie.")

# --- Vista ---
try:
    seleccion = seleccionar(contexto, criterio, valor, **opciones)
except ValueError as error:
    st.error(str(error))
    st.stop()

autores_encendidos = seleccion.nodos["autor"].tolist() if seleccion.nodos is not None else []
relatedness = relatedness_con(contexto, autores_encendidos) if autores_encendidos else None

st.subheader(seleccion.pregunta)
try:
    figura_interactiva = figura_web(contexto, seleccion, relatedness, color_por, mostrar_revistas=mostrar_revistas,
                        revista_destacada=valor if criterio == "revista" else None)
    # scrollZoom: zoom con la rueda del ratón (Plotly lo trae apagado); arrastrar desplaza el mapa.
    st.plotly_chart(figura_interactiva, use_container_width=True, key="espacio_grafico_v1",
                    config={"scrollZoom": True, "displaylogo": False})
except Exception as e:
    st.exception(e)
st.caption(seleccion.pie)
if mostrar_revistas:
    st.caption("■ Revistas: centro de gravedad de sus autores en el mapa (ponderado por textos); área ∝ autores en el mapa. "
               "Con nombre, las 20 revistas con más autores en el mapa (y la seleccionada); las demás, al pasar el ratón. "
               "Una revista con autores muy dispersos (ver «dispersión» al pasar el ratón) queda entre sus grupos. "
               "Rueda del ratón: zoom · arrastrar: desplazar · doble clic: volver a la vista completa.")

# --- Tablas ---
if criterio == "revista" and autores_encendidos:
    with st.expander("Ausencias: autores cercanos que nunca publican en esta revista (relatedness)"):
        st.dataframe(tabla_relatedness_revista(contexto, valor, autores_encendidos, n=50), hide_index=True, use_container_width=True)
if criterio == "mediadores" and seleccion.tabla is not None:
    with st.expander("Tabla de mediadores", expanded=True):
        st.dataframe(seleccion.tabla, hide_index=True, use_container_width=True)
if criterio == "autor" and seleccion.tabla is not None:
    with st.expander(f"Revistas de {valor}", expanded=True):
        st.dataframe(seleccion.tabla, hide_index=True, use_container_width=True)
if seleccion.nodos is not None and not seleccion.nodos.empty:
    with st.expander(f"Autores encendidos ({len(seleccion.nodos)})"):
        tabla = seleccion.nodos[["autor", "tamano", "forma", "rca", "comunidad"]].copy()
        tabla["comunidad"] = tabla["comunidad"].map(contexto.nombres_comunidad)
        st.dataframe(tabla.rename(columns={"tamano": seleccion.etiqueta_tamano}), hide_index=True, use_container_width=True)

# --- Exportación (misma función que el CLI) ---
st.markdown("---")
st.subheader("Exportar esta vista para impresión")
col_formato, col_ancho, col_titulo = st.columns(3)
formato = col_formato.selectbox("Formato:", ["pdf", "svg", "png"], key="espacio_export_formato_v1")
ancho = col_ancho.selectbox("Ancho (mm):", [180, 170, 85], key="espacio_export_ancho_v1")
con_titulo = col_titulo.checkbox("Título en forma de pregunta", value=False, key="espacio_export_titulo_v1")
if st.button("Generar archivo", key="espacio_export_boton_v1"):
    with st.spinner("Dibujando la figura…"):
        configurar_matplotlib(CONFIG["figura"]["fuente"], CONFIG["figura"]["tamano_letra"])
        figura = figura_vista(contexto, seleccion, ancho, color_por, CONFIG["figura"]["tamano_letra"], titulo=con_titulo)
        st.session_state["espacio_export_bytes"] = (figura_a_bytes(figura, formato, CONFIG["figura"]["dpi"]), formato)
        import matplotlib.pyplot as plt
        plt.close(figura)
if st.session_state.get("espacio_export_bytes"):
    datos, formato_guardado = st.session_state["espacio_export_bytes"]
    st.download_button("Descargar", data=datos, file_name=f"espacio_{criterio}.{formato_guardado}",
                       mime={"pdf": "application/pdf", "svg": "image/svg+xml", "png": "image/png"}[formato_guardado],
                       key="espacio_export_descarga_v1")
    st.caption("Pie de figura: " + seleccion.pie)

st.markdown("---")
col_nav1, col_nav2 = st.columns(2)
with col_nav1:
    st.page_link("views/dashboard.py", label="**Dashboard Integrado**", icon="📊", use_container_width=True)
with col_nav2:
    st.page_link("views/mapas.py", label="**Análisis Geográfico y Mapas**", icon="🗺️", use_container_width=True)
