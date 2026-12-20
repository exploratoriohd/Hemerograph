# -*- coding: utf-8 -*-
"""La página Espacio de autores se ejecuta sin excepciones con todos los criterios (Streamlit headless)."""
import logging
import os

import numpy as np
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from espacio_autores.config import cargar_config
from espacio_autores.datos import preparar_corpus
from espacio_autores.mapa.construir import construir_mapa, guardar_mapa
from espacio_autores.sintetico import generar_corpus_sintetico

logging.getLogger("streamlit").setLevel(logging.ERROR)


@pytest.fixture(scope="module")
def mapa_sintetico(tmp_path_factory):
    datos, _ = generar_corpus_sintetico(n_revistas=12, n_autores=600, n_comunidades=4, semilla=3)
    config = cargar_config(cambios={"mapa": {"iteraciones": 150}})
    corpus = preparar_corpus(datos, config, None, pd.read_csv("data/world.csv"), pd.read_csv("data/alias_paises.csv"))
    carpeta = tmp_path_factory.mktemp("mapa")
    guardar_mapa(construir_mapa(corpus, config), str(carpeta))
    return datos, str(carpeta)


@pytest.fixture(autouse=True)
def sin_enlaces_de_navegacion(monkeypatch):
    """
    Fuera del router (app.py), st.page_link falla porque las páginas no están
    registradas, y AppTest no ejecuta apps con st.navigation en esta versión
    de Streamlit. Se prueba la página sola, con los enlaces del pie anulados.
    """
    import streamlit as st
    monkeypatch.setattr(st, "page_link", lambda *args, **kwargs: None)


def _app(datos, carpeta):
    app = AppTest.from_file("views/redes.py", default_timeout=120)
    app.session_state["final_df_to_analyze"] = datos
    app.session_state["espacio_carpeta_mapa"] = carpeta
    return app


def test_pagina_sin_datos_se_detiene():
    app = AppTest.from_file("views/redes.py", default_timeout=60).run()
    assert not app.exception
    assert any("Inicio" in w.value for w in app.warning)


@pytest.mark.parametrize("criterio", ["revista", "rango", "comunidad", "autor", "traductor", "mediadores", "pais", "ciudad"])
def test_pagina_todos_los_criterios(mapa_sintetico, criterio):
    datos, carpeta = mapa_sintetico
    app = _app(datos, carpeta).run()
    assert not app.exception, app.exception
    app.selectbox(key="espacio_criterio_v2").set_value(criterio).run()
    assert not app.exception, app.exception
    if criterio in ("revista", "rango"):
        app.radio(key="espacio_filtro_v1").set_value("traduccion").run()
        assert not app.exception, app.exception
        for modo in ("caracteristico", "simple"):
            app.radio(key="espacio_presencia_v1").set_value(modo).run()
            assert not app.exception, app.exception


def test_exportar_vista(mapa_sintetico):
    datos, carpeta = mapa_sintetico
    app = _app(datos, carpeta).run()
    app.selectbox(key="espacio_export_formato_v1").set_value("svg").run()
    app.button(key="espacio_export_boton_v1").click().run()
    assert not app.exception, app.exception
    contenido, formato = app.session_state["espacio_export_bytes"]
    assert formato == "svg" and b"<text" in contenido  # texto editable en el SVG


def _trazas(app):
    import json
    return json.loads(app.get("plotly_chart")[0].proto.spec)["data"]


def test_zoom_con_rueda_y_capa_de_revistas(mapa_sintetico):
    import json
    datos, carpeta = mapa_sintetico
    app = _app(datos, carpeta).run()
    assert not app.exception, app.exception
    assert json.loads(app.get("plotly_chart")[0].proto.config)["scrollZoom"] is True
    nombres = [t.get("name") for t in _trazas(app)]
    assert "Revistas" in nombres and "Revista seleccionada" in nombres
    app.checkbox(key="espacio_capa_revistas_v1").uncheck().run()
    assert "Revistas" not in [t.get("name") for t in _trazas(app)]


def test_filtro_de_anios_global_y_periodo(mapa_sintetico):
    datos, carpeta = mapa_sintetico
    app = _app(datos, carpeta).run()
    app.checkbox(key="espacio_usar_rango_v1").check().run()
    assert not app.exception, app.exception
    decadas = [int(d.rstrip("s")) for d in app.selectbox(key="espacio_atajo_decada_v1").options if d != "—"]
    app.selectbox(key="espacio_atajo_decada_v1").set_value(decadas[len(decadas) // 2]).run()
    assert not app.exception, app.exception
    rango = app.slider(key="espacio_rango_v1").value
    assert rango[1] - rango[0] <= 9
    # Una década tiene menos de 150 autores (mínimo por defecto): el modo periodo se desactiva con un aviso.
    app.radio(key="espacio_modo_rango_v1").set_value("periodo").run()
    assert not app.exception, app.exception
    assert any("Modo periodo desactivado" in w.value for w in app.warning)
    assert not os.path.exists(os.path.join(carpeta, f"mapa_{rango[0]}_{rango[1]}.csv"))
    # Con todo el periodo del corpus sí hay autores suficientes.
    slider = app.slider(key="espacio_rango_v1")
    rango = (int(slider.min), int(slider.max))
    slider.set_value(rango).run()
    assert not app.exception, app.exception
    assert os.path.exists(os.path.join(carpeta, f"mapa_{rango[0]}_{rango[1]}.csv"))
    assert any("las posiciones son las del mapa global" in w.value for w in app.warning)
    # Mismas posiciones que el mapa global para los autores que están en los dos.
    globales = pd.read_csv(os.path.join(carpeta, "mapa_coordenadas.csv")).set_index("autor")
    periodo = pd.read_csv(os.path.join(carpeta, f"mapa_{rango[0]}_{rango[1]}.csv")).set_index("autor")
    comunes = periodo.index.intersection(globales.index)
    assert len(comunes) and np.allclose(periodo.loc[comunes, ["x", "y"]], globales.loc[comunes, ["x", "y"]])


def test_panel_de_exclusivos(mapa_sintetico):
    datos, carpeta = mapa_sintetico
    app = _app(datos, carpeta).run()
    assert not app.exception, app.exception
    assert any("Autores exclusivos de" in m.value for m in app.markdown)
    app.checkbox(key="espacio_exclusivos_v1").check().run()
    assert not app.exception, app.exception


def test_titulo_editable_en_la_vista_y_la_exportacion(mapa_sintetico):
    import json
    datos, carpeta = mapa_sintetico
    app = _app(datos, carpeta).run()
    assert not app.exception, app.exception
    campo = [t for t in app.text_input if t.key.startswith("espacio_titulo_v1_")][0]
    pregunta = campo.value
    assert pregunta.startswith("¿")
    assert json.loads(app.get("plotly_chart")[0].proto.spec)["layout"]["title"]["text"] == pregunta
    configuracion = json.loads(app.get("plotly_chart")[0].proto.config)
    assert configuracion["toImageButtonOptions"]["scale"] == 3   # PNG de 180 mm a 600 dpi
    campo.set_value("Título propio").run()
    assert json.loads(app.get("plotly_chart")[0].proto.spec)["layout"]["title"]["text"] == "Título propio"
    app.selectbox(key="espacio_export_formato_v1").set_value("svg").run()
    app.button(key="espacio_export_boton_v1").click().run()
    assert not app.exception, app.exception
    contenido, _ = app.session_state["espacio_export_bytes"]
    assert "Título propio" in contenido.decode("utf-8")


def test_cada_corpus_tiene_su_carpeta_de_mapa(mapa_sintetico, tmp_path):
    """Sin carpeta indicada, el mapa se guarda en `<base>/corpus_<huella>`; otro corpus usa otra carpeta y no lo pisa."""
    datos, _ = mapa_sintetico
    otros, _ = generar_corpus_sintetico(n_revistas=10, n_autores=400, n_comunidades=3, semilla=9)
    carpetas = []
    for df in (datos, otros):
        app = AppTest.from_file("views/redes.py", default_timeout=300)
        app.session_state["final_df_to_analyze"] = df
        app.session_state["espacio_base_mapas"] = str(tmp_path)
        app.run()
        assert not app.exception, app.exception
        app.button(key="boton_construir_mapa_v1").click().run()
        assert not app.exception, app.exception
        carpeta = [t for t in app.text_input if t.key.startswith("espacio_carpeta_mapa_v2_")][0].value
        assert os.path.basename(carpeta).startswith("corpus_") and os.path.exists(os.path.join(carpeta, "mapa_coordenadas.csv"))
        carpetas.append(carpeta)
    assert carpetas[0] != carpetas[1]
    assert sorted(os.listdir(tmp_path)) == sorted(os.path.basename(c) for c in carpetas)
