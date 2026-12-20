# -*- coding: utf-8 -*-
"""Tests de la capa de selección: criterios de presencia, rango de años, formas, leyenda, relatedness, mediadores y capa de revistas."""
import numpy as np
import pandas as pd
import pytest

from espacio_autores.config import cargar_config
from espacio_autores.mapa.construir import construir_mapa
from espacio_autores.seleccion.contexto import Contexto
from espacio_autores.seleccion.criterios import por_decada, por_rango, por_revista, seleccionar
from espacio_autores.seleccion.mediadores import puntuar_mediadores, seleccionar_mediadores, tabla_candidatos
from espacio_autores.seleccion.presencia import forma_por_tipos, presencia_en_grupo
from espacio_autores.seleccion.relatedness import relatedness_con, tabla_relatedness_revista


def _corpus(filas):
    """filas: (autor, revista, anio, tipo_texto[, traductor])"""
    filas = [f if len(f) == 5 else (*f, None) for f in filas]
    df = pd.DataFrame(filas, columns=["autor", "revista", "anio", "tipo_texto", "traductor"])
    df["anio"] = df["anio"].astype("Int64")
    df["decada"] = (df["anio"] // 10 * 10).astype("Int64")
    for col in ("lengua_original", "pais_autor", "ciudad_revista", "fasciculo"):
        df[col] = None
    df["pais_revista"] = df["revista"].map({"R1": "COL", "R2": "COL", "R3": "ESP", "R4": "ARG"})
    return df


# --- Criterios de presencia ---

def test_minimo_caracteristico_y_simple():
    # Corpus: 10 textos. A: 4 (3 en R1); B: 6 (1 en R1); C: 6 (2 en R1).
    corpus = _corpus([("A", "R1", 1900, "original")] * 3 + [("A", "R2", 1900, "original")]
                     + [("B", "R1", 1900, "original")] + [("B", "R2", 1900, "original")] * 5
                     + [("C", "R1", 1900, "original")] * 2 + [("C", "R2", 1900, "original")] * 4)
    grupo = corpus["revista"] == "R1"
    minimo = presencia_en_grupo(corpus, grupo, ("original",), "minimo", min_textos=2, proporcion=1 / 3).set_index("autor")
    assert minimo["encendido"].to_dict() == {"A": True, "C": True, "B": False}
    # Característico: >= 2 textos y >= 1/3 de los suyos en R1. A: 3/4; C: 2/6 = 1/3 exacto (cuenta).
    assert minimo["caracteristico"].to_dict() == {"A": True, "C": True, "B": False}
    assert minimo.loc["C", "proporcion"] == pytest.approx(1 / 3, abs=1e-6)
    estricto = presencia_en_grupo(corpus, grupo, ("original",), "caracteristico", min_textos=2, proporcion=0.5).set_index("autor")
    assert estricto["encendido"].to_dict() == {"A": True, "C": False, "B": False}
    simple = presencia_en_grupo(corpus, grupo, ("original",), "simple")
    assert simple["encendido"].all()
    # El RCA se conserva como dato: (3/6) / (4/16) = 2 para A.
    assert minimo.loc["A", "rca"] == pytest.approx(2.0)
    with pytest.raises(ValueError):
        presencia_en_grupo(corpus, grupo, ("original",), "rca")


def test_presencia_por_tipo_restringe_los_conteos():
    corpus = _corpus([("A", "R1", 1900, "traduccion"), ("A", "R1", 1901, "traduccion"), ("A", "R2", 1900, "original"),
                      ("B", "R2", 1900, "traduccion")])
    tabla = presencia_en_grupo(corpus, corpus["revista"] == "R1", ("traduccion",), "minimo").set_index("autor")
    assert list(tabla.index) == ["A"]
    assert tabla.loc["A", "textos_referencia"] == 2 and tabla.loc["A", "proporcion"] == pytest.approx(1.0)


def test_proporcion_con_referencia_del_rango_o_del_corpus():
    # A: 2 textos en R1 en 1905 y 6 en R2 en 1930. En 1900–1910, todo lo suyo está en R1.
    corpus = _corpus([("A", "R1", 1905, "original")] * 2 + [("A", "R2", 1930, "original")] * 6)
    en_rango = corpus["anio"].between(1900, 1910).fillna(False)
    grupo = (corpus["revista"] == "R1") & en_rango
    con_rango = presencia_en_grupo(corpus, grupo, ("original",), "minimo", mascara_referencia=en_rango).set_index("autor")
    con_corpus = presencia_en_grupo(corpus, grupo, ("original",), "minimo").set_index("autor")
    assert con_rango.loc["A", "proporcion"] == pytest.approx(1.0) and bool(con_rango.loc["A", "caracteristico"])
    assert con_corpus.loc["A", "proporcion"] == pytest.approx(0.25) and not bool(con_corpus.loc["A", "caracteristico"])


def test_formas_y_desconocido_nunca_original():
    assert forma_por_tipos({"desconocido"}) == "desconocido"
    assert forma_por_tipos({"original", "desconocido"}) == "original"
    assert forma_por_tipos({"original", "traduccion"}) == "ambos"
    assert forma_por_tipos({"traduccion", "desconocido"}) == "traduccion"
    assert forma_por_tipos({"reproduccion"}) == "reproduccion"
    assert forma_por_tipos({"reproduccion", "desconocido"}) == "reproduccion"


# --- Selecciones sobre un mapa pequeño ---

@pytest.fixture(scope="module")
def contexto():
    filas = []
    # Dos grupos: G1 publica en R1/R2, G2 en R3/R4; "Puente" en ambas.
    for k in range(8):
        filas += [(f"G1_{k}", "R1", 1905, "original"), (f"G1_{k}", "R2", 1906, "original")]
        filas += [(f"G2_{k}", "R3", 1925, "original"), (f"G2_{k}", "R4", 1926, "desconocido")]
    filas += [("Puente", r, 1910 + i * 5, "original") for i, r in enumerate(["R1", "R2", "R3", "R4"])]
    filas += [("Extranjero", "R1", 1907, "traduccion", "G1_0"), ("Extranjero", "R3", 1927, "traduccion", "Trad X"),
              ("Extranjero", "R4", 1928, "traduccion", "Trad X")] * 2
    filas += [("Repro", "R2", 1909, "reproduccion"), ("Repro", "R1", 1908, "reproduccion")]
    corpus = _corpus(filas)
    config = cargar_config(cambios={"mapa": {"iteraciones": 100, "min_textos": 2}})
    return Contexto(construir_mapa(corpus, config), corpus, config, nombres_pais={"COL": "Colombia"})


def test_posiciones_de_la_seleccion_son_las_del_mapa(contexto):
    sel = por_revista(contexto, "R1")
    coords = contexto.coordenadas.loc[sel.nodos["autor"], ["x", "y"]].to_numpy()
    np.testing.assert_array_equal(sel.nodos[["x", "y"]].to_numpy(), coords)


def test_seleccion_revista_y_traducciones(contexto):
    sel = por_revista(contexto, "R1", modo="simple")
    assert "G1_0" in set(sel.nodos["autor"]) and "G2_0" not in set(sel.nodos["autor"])
    assert sel.pregunta == "¿Qué autores sostienen R1 (1905–1910)?"
    assert "al menos un texto en la revista" in sel.pie and "sin clasificar" in sel.pie
    # Por defecto, mínimo de 2 textos: los G1 tienen uno solo en R1.
    assert "G1_0" not in set(por_revista(contexto, "R1").nodos["autor"])
    assert "al menos 2 textos en la revista" in por_revista(contexto, "R1").pie
    trad = por_revista(contexto, "R1", filtro="traduccion")
    assert set(trad.nodos["autor"]) == {"Extranjero"}
    assert (trad.nodos["forma"] == "traduccion").all()


def test_seleccion_decada_cuenta_desconocido_aparte(contexto):
    sel = por_decada(contexto, 1920)
    formas = sel.nodos.set_index("autor")["forma"]
    assert formas["G2_0"] == "original"  # original + desconocido
    assert sel.resumen_tipos["desconocido"] == 8
    assert sel.resumen_tipos["original"] == 8 + 2  # G2 en R3 + Puente en 1920 y 1925


def test_reproduccion_se_procesa(contexto):
    sel = por_decada(contexto, 1900)
    assert sel.nodos.set_index("autor")["forma"]["Repro"] == "reproduccion"
    assert sel.resumen_tipos["reproduccion"] == 2


def test_todos_los_criterios(contexto):
    for criterio, valor in [("pais", "COL"), ("comunidad", 0), ("autor", "Puente"), ("traductor", "Trad X"), ("mediadores", None)]:
        sel = seleccionar(contexto, criterio, valor)
        assert sel.pregunta.startswith("¿") and sel.pie
    assert "Colombia" in seleccionar(contexto, "pais", "COL").pregunta
    assert set(seleccionar(contexto, "traductor", "Trad X").nodos["autor"]) == {"Extranjero"}


# --- Relatedness ---

def test_relatedness_media_de_proximidades(contexto):
    encendidos = [f"G1_{k}" for k in range(8)]
    rel = relatedness_con(contexto, encendidos)
    assert not set(encendidos) & set(rel.index)
    proximidad, destino = contexto.proximidad_a_conjunto(encendidos)
    fila = contexto.autores_layout.index("Puente")
    assert rel["Puente"] == pytest.approx(proximidad[fila].mean(), abs=1e-6)
    # Proyección de Newman: R1 y R2 tienen 10 autores del mapa (8 G1, Puente, Repro): cada una pesa 1/9.
    assert rel["Puente"] == pytest.approx(2 / 9)
    assert rel["G2_0"] == pytest.approx(0.0)  # nunca coincide con G1


def test_tabla_relatedness_excluye_publicados(contexto):
    encendidos = por_revista(contexto, "R3").nodos["autor"]
    tabla = tabla_relatedness_revista(contexto, "R3", encendidos)
    publicados = set(contexto.corpus.loc[contexto.corpus["revista"] == "R3", "autor"])
    assert not publicados & set(tabla["autor"])
    assert tabla["relatedness"].is_monotonic_decreasing


# --- Mediadores ---

def test_puntuacion_mediadores_percentiles_y_neutro():
    tabla = pd.DataFrame({"autor": ["a", "b", "c"], "participacion": [0.1, 0.5, np.nan], "paises": [1, 2, 3],
                          "decadas": [1, 1, 2], "intermediacion": [0.0, 0.2, np.nan]})
    puntuada = puntuar_mediadores(tabla, ("participacion", "paises")).set_index("autor")
    assert puntuada.loc["b", "pct_participacion"] == pytest.approx(1.0)
    assert puntuada.loc["c", "pct_participacion"] == pytest.approx(0.5)  # dato ausente = neutro
    assert puntuada.loc["c", "puntuacion"] == pytest.approx((0.5 + 1.0) / 2)
    with pytest.raises(ValueError):
        puntuar_mediadores(tabla, ("inventado",))


def test_seleccion_de_mediadores_prefiere_al_puente(contexto):
    tabla = seleccionar_mediadores(contexto, ("paises", "decadas", "participacion"), min_textos=2, n=3, incluir_traductores=False)
    assert tabla.iloc[0]["autor"] == "Puente"
    assert len(tabla) == 3
    sel = seleccionar(contexto, "mediadores", None, min_textos=2, n=5)
    assert sel.nodos["etiqueta"].all()  # en la figura de mediadores, todos con nombre
    candidatos = tabla_candidatos(contexto, min_textos=2, incluir_traductores=True).set_index("autor")
    assert candidatos.loc["Trad X", "es_traductor"] and not candidatos.loc["Trad X", "en_mapa"]
    assert candidatos.loc["G1_0", "es_traductor"]  # traductor que también es autor del mapa: se marca en su fila
    # Sin candidatos suficientes, la selección queda vacía sin error.
    assert seleccionar(contexto, "mediadores", None, min_textos=500).nodos.empty


# --- Capa de revistas ---

def test_capa_revistas_centro_ponderado_y_dispersion(contexto):
    capa = contexto.capa_revistas
    assert list(capa.index) == ["R1", "R2", "R3", "R4"]
    coords = contexto.coordenadas
    presentes = contexto.corpus[contexto.corpus["autor"].isin(contexto.autores_layout) & (contexto.corpus["revista"] == "R1")]
    pesos = presentes["autor"].value_counts()
    x = (coords.loc[pesos.index, "x"] * pesos).sum() / pesos.sum()
    y = (coords.loc[pesos.index, "y"] * pesos).sum() / pesos.sum()
    assert capa.at["R1", "x"] == pytest.approx(x) and capa.at["R1", "y"] == pytest.approx(y)
    assert capa.at["R1", "autores_mapa"] == len(pesos) and capa.at["R1", "textos_mapa"] == pesos.sum()
    distancia = np.hypot(coords.loc[pesos.index, "x"] - x, coords.loc[pesos.index, "y"] - y)
    assert capa.at["R1", "dispersion"] == pytest.approx((distancia * pesos).sum() / pesos.sum())
    # Los dos grupos quedan separados: las revistas de G1 cerca entre sí y lejos de las de G2.
    d = lambda a, b: np.hypot(*(capa.loc[a, ["x", "y"]].to_numpy() - capa.loc[b, ["x", "y"]].to_numpy()))
    assert d("R1", "R2") < d("R1", "R3") and d("R3", "R4") < d("R2", "R4")
    pd.testing.assert_frame_equal(contexto.centros_revistas, capa[["x", "y"]])


def test_figura_web_jerarquia_de_revistas(contexto):
    from espacio_autores.dibujo.estilo import COLOR_REVISTA_SELECCIONADA
    from espacio_autores.dibujo.web import FONDO_WEB, RELLENO_REVISTA_WEB, figura_web
    sel = por_revista(contexto, "R1", modo="simple")
    sin_capa = figura_web(contexto, sel, mostrar_revistas=False)
    con_capa = figura_web(contexto, sel, n_cercanas=1)
    assert "Revistas" not in [t.name for t in sin_capa.data]
    assert not [a for a in sin_capa.layout.annotations if (a.name or "").startswith("revista:")]
    otras = [t for t in con_capa.data if t.name == "Revistas"][0]
    destacada = [t for t in con_capa.data if t.name == "Revista seleccionada"][0]
    assert list(otras.marker.color) == [RELLENO_REVISTA_WEB] * 3 and list(destacada.marker.color) == [COLOR_REVISTA_SELECCIONADA]
    # Sin fondo propio (sigue al tema claro u oscuro de Streamlit) y rótulos sin color fijo, con halo automático.
    assert con_capa.layout.paper_bgcolor == FONDO_WEB and con_capa.layout.plot_bgcolor == FONDO_WEB
    nombre_r1 = [a for a in con_capa.layout.annotations if a.name == "revista:R1"][0]
    assert nombre_r1.font.color is None and nombre_r1.font.shadow == "auto" and nombre_r1.bgcolor is None
    # La seleccionada va encima de los autores (traza posterior) y con nombre en negrita; solo la más cercana
    # (R2, que comparte los 8 G1 y Puente) lleva además nombre, en gris.
    nombres = [t.name for t in con_capa.data]
    assert nombres.index("Revista seleccionada") > nombres.index("Original")   # la primera "Original" son los autores
    rotulos = {a.name: a.text for a in con_capa.layout.annotations if (a.name or "").startswith("revista:")}
    assert rotulos == {"revista:R1": "<b>R1</b>", "revista:R2": "R2"}
    # Sin revista seleccionada, todas con nombre.
    todas = figura_web(contexto, por_rango(contexto, (1900, 1930)))
    assert len([a for a in todas.layout.annotations if (a.name or "").startswith("revista:")]) == 4


def test_revistas_cercanas_y_exclusivos(contexto):
    assert contexto.revistas_cercanas("R1", 1) == ["R2"]
    assert contexto.revistas_cercanas("R3", 1) == ["R4"]
    assert contexto.exclusivos.empty   # en este corpus todos publican en dos revistas o más
    assert por_revista(contexto, "R1").exclusivos.empty


def test_rango_de_anios_en_revista_y_sin_anio(contexto):
    sel = por_revista(contexto, "R1", modo="simple", rango=(1905, 1906))
    assert "G1_0" in set(sel.nodos["autor"]) and "Puente" not in set(sel.nodos["autor"])   # Puente publica en R1 en 1910
    assert sel.pregunta == "¿Qué autores sostienen R1 (1905–1910) entre 1905 y 1906?"
    assert sel.rango == (1905, 1906)
    sin_anio = por_rango(contexto, (1900, 1950))
    assert sin_anio.pregunta == "¿Quiénes publican entre 1900 y 1950?"
    assert "textos sin año quedan fuera" in sin_anio.pie


def test_nombres_de_comunidad_por_revistas_y_yaml(tmp_path, contexto):
    from espacio_autores.seleccion.contexto import leer_nombres_comunidades
    for comunidad, nombre in contexto.nombres_comunidad.items():
        assert nombre.startswith(f"C{comunidad + 1} (")
    ruta = tmp_path / "comunidades.yaml"
    ruta.write_text("C1: Vanguardia\n2: Modernismo\n", encoding="utf-8")
    nombres = leer_nombres_comunidades(str(ruta))
    assert nombres == {0: "Vanguardia", 1: "Modernismo"}
    otro = Contexto(contexto.mapa, contexto.corpus, contexto.config, nombres_comunidades=nombres)
    assert otro.nombres_comunidad[0] == "Vanguardia"
    ruta.write_text("X: nada\n", encoding="utf-8")
    with pytest.raises(ValueError):
        leer_nombres_comunidades(str(ruta))


def test_leyenda_distingue_original_de_original_y_traduccion():
    from matplotlib.lines import Line2D
    from espacio_autores.dibujo.vista import entradas_leyenda, marcador_leyenda
    from espacio_autores.dibujo.web import SIMBOLO_LEYENDA
    info = {"formas": ["original", "ambos"], "entradas": [], "criterio_presencia": ("al menos 2 textos en la revista",
            "autor característico: al menos 2 textos y al menos 1/3 de sus textos en esa revista"),
            "caracteristicos": True, "no_caracteristicos": True, "revistas": True}
    bloques = entradas_leyenda(info)
    assert [t for _, t in bloques["Tipo de texto"]] == ["No presente", "Original", "Original y traducción"]
    assert isinstance(marcador_leyenda("original"), Line2D)
    ambos = marcador_leyenda("ambos")
    assert isinstance(ambos, tuple) and ambos[0].get_markerfacecolor() == "none"   # anillo exterior + círculo
    assert SIMBOLO_LEYENDA["original"] != SIMBOLO_LEYENDA["ambos"]
    textos = [t for _, t in bloques["Presencia"]]
    assert textos[0] == "Color pleno: autor característico: al menos 2 textos y al menos 1/3 de sus textos en esa revista"
    assert textos[1] == "Color claro: al menos 2 textos en la revista"
    # Solo lo presente: sin no característicos, no hay entrada de color claro.
    assert len(entradas_leyenda({**info, "no_caracteristicos": False})["Presencia"]) == 2


def test_rotulos_impresos_no_tapan_la_revista_ni_se_solapan(contexto):
    import matplotlib.pyplot as plt
    from espacio_autores.dibujo.estilo import configurar_matplotlib
    from espacio_autores.dibujo.figuras import figura_vista
    configurar_matplotlib()
    sel = por_revista(contexto, "R1", modo="simple", n_etiquetas=12)
    figura = figura_vista(contexto, sel, 120)
    eje = figura.axes[0]
    renderer = figura.canvas.get_renderer()
    cuadrado = [c for c in eje.collections if c.get_gid() == "revista-seleccionada"][0]
    from espacio_autores.dibujo.vista import caja_cuadrado
    x0, y0, x1, y1 = caja_cuadrado(eje, cuadrado)
    rotulos = [t for t in eje.texts if (t.get_gid() or "").startswith("etiquetas-")]
    assert len(rotulos) == len(sel.nodos) == 11   # todos los encendidos (menos de 12)
    cajas = [t.get_window_extent(renderer) for t in rotulos]
    for caja in cajas:
        assert caja.x1 < x0 or caja.x0 > x1 or caja.y1 < y0 or caja.y0 > y1
    solapes = sum(cajas[a].overlaps(cajas[b]) for a in range(len(cajas)) for b in range(a + 1, len(cajas)))
    assert solapes == 0
    # Nombres de revista incluidos: nada se solapa (sin revista seleccionada, todas llevan nombre).
    for sel in (sel, por_rango(contexto, (1900, 1930), n_etiquetas=12)):
        figura = figura_vista(contexto, sel, 85)
        eje = figura.axes[0]
        todos = [t.get_window_extent(figura.canvas.get_renderer()) for t in eje._rotulos_espacio]
        assert any((t.get_gid() or "").startswith("nombre-revista") for t in eje._rotulos_espacio)
        assert not [(a, b) for a in range(len(todos)) for b in range(a + 1, len(todos)) if todos[a].overlaps(todos[b])]
        plt.close(figura)


def test_con_rango_n_en_el_rango_y_p_sobre_todo_el_corpus(contexto):
    # Puente: un texto en cada revista R1–R4 (1910, 1915, 1920, 1925). En R1 entre 1905 y 1910:
    # G1_k tiene 1 texto en R1 de sus 2 del corpus (1/2 >= 1/3: característico con N = 1).
    sel = por_revista(contexto, "R1", modo="minimo", min_textos=1, rango=(1905, 1910))
    tabla = sel.tabla.set_index("autor")
    assert tabla.loc["Puente", "textos_grupo"] == 1 and tabla.loc["Puente", "textos_referencia"] == 4
    assert not bool(tabla.loc["Puente", "caracteristico"])   # 1/4 < 1/3: P sobre sus 4 textos del corpus, no sobre el rango
    assert bool(tabla.loc["G1_0", "caracteristico"])
    encendido, caracteristico = sel.criterio_presencia
    assert encendido == "al menos un texto en la revista entre 1905 y 1910"
    assert caracteristico == ("autor característico: al menos un texto en esa revista entre 1905 y 1910, que suman al menos "
                              "1/3 de todos sus textos del corpus")
    assert caracteristico in sel.pie


def test_tablas_de_sin_clasificar():
    from espacio_autores.publicacion import tabla_autores_sin_clasificar, tabla_sin_clasificar_por_revista
    corpus = _corpus([("A", "R1", 1900, "desconocido")] * 3 + [("A", "R2", 1900, "original"), ("A", "R3", 1900, "traduccion"),
                      ("B", "R1", 1900, "desconocido"), ("B", "R1", 1900, "original"), ("C", "R2", 1900, "original")])
    por_revista_ = tabla_sin_clasificar_por_revista(corpus).set_index("revista")
    assert por_revista_.loc["R1", "sin_clasificar"] == 4 and por_revista_.loc["R1", "pct_sin_clasificar"] == 80.0
    assert por_revista_.loc["R1", "autores_solo_sin_clasificar"] == 1   # A (B tiene también un original en R1)
    autores = tabla_autores_sin_clasificar(corpus).set_index("autor")
    assert list(autores.index) == ["A", "B"]
    assert autores.loc["A", "originales_en_otras_revistas"] == 1 and autores.loc["A", "traducciones_en_otras_revistas"] == 1
    assert autores.loc["B", "originales"] == 1 and autores.loc["B", "originales_en_otras_revistas"] == 0
    assert autores.loc["A", "revistas_sin_clasificar"] == "R1 (3)"


def test_titulo_editable_en_la_figura_impresa(contexto):
    import matplotlib.pyplot as plt
    from espacio_autores.dibujo.estilo import configurar_matplotlib
    from espacio_autores.dibujo.figuras import figura_vista, titulo_de_vista
    from espacio_autores.exportar import figura_a_bytes
    sel = por_revista(contexto, "R1")
    assert titulo_de_vista(True, sel.pregunta) == sel.pregunta
    assert titulo_de_vista(False, sel.pregunta) is None and titulo_de_vista("  ", sel.pregunta) is None
    assert titulo_de_vista("Mi título", sel.pregunta) == "Mi título"
    configurar_matplotlib()
    figura = figura_vista(contexto, sel, 85, titulo="Un título editado")
    titulos = [t for t in figura.texts if t.get_gid() == "titulo-figura"]
    assert [t.get_text() for t in titulos] == ["Un título editado"]
    assert "Un título editado" in figura_a_bytes(figura, "svg").decode("utf-8")   # texto editable en el SVG
    plt.close(figura)
    sin_titulo = figura_vista(contexto, sel, 85)
    assert not [t for t in sin_titulo.texts if t.get_gid() == "titulo-figura"]
    plt.close(sin_titulo)


def test_perfil_de_impresion_aristas_de_fondo_y_encendidas(contexto):
    import matplotlib.pyplot as plt
    from espacio_autores.dibujo.estilo import PERFIL_IMPRESION, configurar_matplotlib
    from espacio_autores.dibujo.figuras import figura_vista
    configurar_matplotlib()
    sel = por_revista(contexto, "R1", modo="simple")
    figura = figura_vista(contexto, sel, 180)
    colecciones = {c.get_gid(): c for c in figura.axes[0].collections}
    fondo, encendidas = colecciones["aristas"], colecciones["aristas-encendidas"]
    assert fondo.get_linewidths()[0] == PERFIL_IMPRESION["arista_fondo"]["grosor"] == 0.35
    assert encendidas.get_linewidths()[0] == PERFIL_IMPRESION["arista_encendida"]["grosor"] == 0.5
    assert encendidas.get_zorder() > fondo.get_zorder()
    # Solo aristas entre dos autores encendidos.
    encendidos = set(sel.nodos["autor"])
    entre = contexto.aristas[contexto.aristas["autor_i"].isin(encendidos) & contexto.aristas["autor_j"].isin(encendidos)]
    assert len(encendidas.get_segments()) == len(entre) > 0
    plt.close(figura)


def test_png_a_600_dpi_por_defecto():
    import inspect
    from espacio_autores.config import cargar_config
    from espacio_autores.exportar import figura_a_bytes, guardar_figura
    assert cargar_config()["figura"]["dpi"] == 600
    assert inspect.signature(figura_a_bytes).parameters["dpi"].default == 600
    assert inspect.signature(guardar_figura).parameters["dpi"].default == 600


def test_colores_de_comunidad_por_id(contexto):
    from espacio_autores.dibujo.estilo import OKABE_ITO
    colores = contexto.colores_comunidad
    assert all(colores[c] == OKABE_ITO[c] for c in contexto.comunidades if c < len(OKABE_ITO))


def test_firmas_no_personales():
    from espacio_autores.datos import firmas_no_personales
    config = cargar_config()
    datos = pd.DataFrame({
        "Colaborador": ["La Redacción", "Editorial department", "N. de la R.", "Rubén Darío", "Die Schriftleitung", "Redacción"],
        "Revista": ["R1", "R1", "R2", "R1", "R3", "R2"],
        "Fecha": ["1900", "1901", "1902", "1903", "1904", "1905"],
    })
    columnas = config["columnas"]
    datos = datos.rename(columns={"Colaborador": columnas["autor"], "Revista": columnas["revista"], "Fecha": columnas["fecha"]})
    tabla = firmas_no_personales(datos, config).set_index("firma")
    assert "Rubén Darío" not in tabla.index
    assert {"La Redacción", "N. de la R.", "Die Schriftleitung", "Editorial department", "Redacción"} <= set(tabla.index)
    assert bool(tabla.loc["Editorial department", "ya_excluida"]) and bool(tabla.loc["Redacción", "ya_excluida"])
    assert not bool(tabla.loc["La Redacción", "ya_excluida"])   # candidata: no se excluye sin confirmación
    assert list(tabla["ya_excluida"]) == sorted(tabla["ya_excluida"])   # primero las candidatas
