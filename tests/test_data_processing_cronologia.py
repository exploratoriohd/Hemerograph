# -*- coding: utf-8 -*-
"""
Tests de la lógica de agregación para la cronología de vigencia de revistas
(components/data_processing.py): calcular_vigencia_revistas,
calcular_numeros_por_revista, calcular_huecos_corpus y
contar_registros_fecha_invalida.

Son funciones puras (sin Streamlit), así que se testean directamente sobre
DataFrames construidos a mano, sin necesidad de levantar la app.
"""
import pandas as pd
import pytest

from components.data_processing import (
    calcular_vigencia_revistas,
    calcular_numeros_por_revista,
    calcular_huecos_corpus,
    contar_registros_fecha_invalida,
)


def _df(filas):
    """Pequeño helper: lista de dicts -> DataFrame con columnas estándar."""
    return pd.DataFrame(filas)


# --------------------------------------------------------------------------
# calcular_vigencia_revistas
# --------------------------------------------------------------------------

class TestCalcularVigenciaRevistas:

    def test_orden_cronologico_por_fecha_inicio(self):
        # El orden de entrada no coincide con el orden cronológico esperado.
        df = _df([
            {"Revista": "Tardía", "Fecha Publicación": "1920-01-01"},
            {"Revista": "Tardía", "Fecha Publicación": "1921-01-01"},
            {"Revista": "Antigua", "Fecha Publicación": "1890-01-01"},
            {"Revista": "Antigua", "Fecha Publicación": "1891-01-01"},
            {"Revista": "Media", "Fecha Publicación": "1905-01-01"},
        ])

        vigencia = calcular_vigencia_revistas(df)

        assert vigencia["Revista"].tolist() == ["Antigua", "Media", "Tardía"]
        assert vigencia["Fecha Inicio"].is_monotonic_increasing

    def test_ancho_minimo_para_revistas_de_un_solo_numero(self):
        df = _df([
            {"Revista": "Efímera", "Fecha Publicación": "1910-06-15"},
        ])

        vigencia = calcular_vigencia_revistas(df, ancho_min_dias=120)
        fila = vigencia.iloc[0]

        # La fecha real de inicio y fin coinciden (un solo número)...
        assert fila["Fecha Inicio"] == fila["Fecha Fin"]
        assert fila["Registros"] == 1
        assert fila["Números"] == 1
        # ...pero la barra visual sigue teniendo el ancho mínimo configurado.
        ancho_visual = (fila["Fecha Fin Visual"] - fila["Fecha Inicio Visual"]).days
        assert ancho_visual == 120

    def test_ancho_minimo_no_recorta_revistas_con_rango_amplio(self):
        df = _df([
            {"Revista": "Longeva", "Fecha Publicación": "1900-01-01"},
            {"Revista": "Longeva", "Fecha Publicación": "1920-01-01"},
        ])

        vigencia = calcular_vigencia_revistas(df, ancho_min_dias=120)
        fila = vigencia.iloc[0]

        duracion_real = (fila["Fecha Fin"] - fila["Fecha Inicio"]).days
        ancho_visual = (fila["Fecha Fin Visual"] - fila["Fecha Inicio Visual"]).days
        # Para un rango mucho mayor que el mínimo, el ancho visual debe
        # coincidir con la duración real (no se achica ni se agranda de más).
        assert duracion_real > 120
        assert ancho_visual == duracion_real

    def test_fechas_invalidas_se_excluyen_sin_romper(self):
        df = _df([
            {"Revista": "Alpha", "Fecha Publicación": "1906-03-01"},
            {"Revista": "Alpha", "Fecha Publicación": "no es una fecha"},
            {"Revista": "Alpha", "Fecha Publicación": None},
            {"Revista": "Alpha", "Fecha Publicación": "1910-01-01"},
        ])

        vigencia = calcular_vigencia_revistas(df)

        assert len(vigencia) == 1
        fila = vigencia.iloc[0]
        assert fila["Registros"] == 2  # solo las 2 filas con fecha válida
        assert fila["Fecha Inicio"] == pd.Timestamp("1906-03-01")
        assert fila["Fecha Fin"] == pd.Timestamp("1910-01-01")

    def test_numero_cae_a_fechas_distintas_sin_columna_fasciculo(self):
        # Sin columna de fascículo: 'Números' debe usar fechas distintas.
        df = _df([
            {"Revista": "SinFasciculo", "Fecha Publicación": "1900-01-01"},
            {"Revista": "SinFasciculo", "Fecha Publicación": "1900-01-01"},  # misma fecha
            {"Revista": "SinFasciculo", "Fecha Publicación": "1901-01-01"},
        ])

        vigencia = calcular_vigencia_revistas(df)
        fila = vigencia.iloc[0]

        assert fila["Registros"] == 3
        assert fila["Números"] == 2  # 2 fechas distintas, no 3 registros

    def test_numero_usa_fasciculo_distinto_cuando_existe(self):
        df = _df([
            {"Revista": "ConFasciculo", "Fecha Publicación": "1900-01-01", "Fascículo": "1"},
            {"Revista": "ConFasciculo", "Fecha Publicación": "1900-01-01", "Fascículo": "1"},
            {"Revista": "ConFasciculo", "Fecha Publicación": "1900-02-01", "Fascículo": "2"},
            {"Revista": "ConFasciculo", "Fecha Publicación": "1900-03-01", "Fascículo": "3"},
        ])

        vigencia = calcular_vigencia_revistas(df)
        fila = vigencia.iloc[0]

        assert fila["Registros"] == 4
        assert fila["Números"] == 3  # 3 fascículos distintos

    def test_titulos_cortos_agrupan_por_nombre_corto_y_conservan_completo(self):
        df = _df([
            {"Revista": "Revista Contemporánea. Publicación mensual", "Fecha Publicación": "1904-10-01"},
            {"Revista": "Revista Contemporánea. Publicación mensual", "Fecha Publicación": "1905-01-01"},
        ])

        vigencia = calcular_vigencia_revistas(
            df, titulos_cortos={"Revista Contemporánea. Publicación mensual": "Revista Contemporánea"}
        )

        assert vigencia.loc[0, "Revista"] == "Revista Contemporánea"
        assert vigencia.loc[0, "Revista (completo)"] == "Revista Contemporánea. Publicación mensual"

    def test_columnas_faltantes_devuelve_df_vacio_con_estructura_esperada(self):
        df = _df([{"Otra": [1, 2]}])
        vigencia = calcular_vigencia_revistas(df)
        assert vigencia.empty
        assert "Fecha Inicio" in vigencia.columns

    def test_df_vacio_no_rompe(self):
        vigencia = calcular_vigencia_revistas(_df([]))
        assert vigencia.empty


# --------------------------------------------------------------------------
# calcular_numeros_por_revista
# --------------------------------------------------------------------------

class TestCalcularNumerosPorRevista:

    def test_deduplica_por_revista_y_fecha(self):
        df = _df([
            {"Revista": "Alpha", "Fecha Publicación": "1906-03-01"},
            {"Revista": "Alpha", "Fecha Publicación": "1906-03-01"},  # duplicado (otro colaborador, misma edición)
            {"Revista": "Alpha", "Fecha Publicación": "1906-04-01"},
        ])

        numeros = calcular_numeros_por_revista(df)

        assert len(numeros) == 2

    def test_aplica_mismo_mapeo_de_titulos_cortos(self):
        df = _df([
            {"Revista": "Caminos. Revista Quincenal de Letras", "Fecha Publicación": "1920-01-01"},
        ])

        numeros = calcular_numeros_por_revista(df, titulos_cortos={"Caminos. Revista Quincenal de Letras": "Caminos"})

        assert numeros.loc[0, "Revista"] == "Caminos"


# --------------------------------------------------------------------------
# calcular_huecos_corpus
# --------------------------------------------------------------------------

class TestCalcularHuecosCorpus:

    def test_detecta_hueco_largo_y_no_el_corto(self):
        vigencia = _df([
            {"Revista": "A", "Fecha Inicio": pd.Timestamp("1880-01-01"), "Fecha Fin": pd.Timestamp("1890-01-01")},
            # Hueco de 15 años entre A y B (>= 3): debe detectarse.
            {"Revista": "B", "Fecha Inicio": pd.Timestamp("1905-01-01"), "Fecha Fin": pd.Timestamp("1910-01-01")},
            # Hueco de ~2 años entre B y C (< 3): no debe detectarse.
            {"Revista": "C", "Fecha Inicio": pd.Timestamp("1912-01-01"), "Fecha Fin": pd.Timestamp("1915-01-01")},
        ])

        huecos = calcular_huecos_corpus(vigencia, min_anios=3)

        assert len(huecos) == 1
        inicio_hueco, fin_hueco = huecos[0]
        assert inicio_hueco == pd.Timestamp("1890-01-01")
        assert fin_hueco == pd.Timestamp("1905-01-01")

    def test_revistas_superpuestas_no_generan_hueco_falso(self):
        # B empieza antes de que A termine (vigencias superpuestas).
        vigencia = _df([
            {"Revista": "A", "Fecha Inicio": pd.Timestamp("1900-01-01"), "Fecha Fin": pd.Timestamp("1920-01-01")},
            {"Revista": "B", "Fecha Inicio": pd.Timestamp("1910-01-01"), "Fecha Fin": pd.Timestamp("1930-01-01")},
        ])

        assert calcular_huecos_corpus(vigencia, min_anios=3) == []

    def test_una_sola_revista_no_genera_huecos(self):
        vigencia = _df([
            {"Revista": "Única", "Fecha Inicio": pd.Timestamp("1900-01-01"), "Fecha Fin": pd.Timestamp("1905-01-01")},
        ])
        assert calcular_huecos_corpus(vigencia, min_anios=3) == []

    def test_df_vacio_no_genera_huecos(self):
        assert calcular_huecos_corpus(_df([]), min_anios=3) == []


# --------------------------------------------------------------------------
# contar_registros_fecha_invalida
# --------------------------------------------------------------------------

class TestContarRegistrosFechaInvalida:

    def test_cuenta_fechas_no_interpretables(self):
        df = _df([
            {"Fecha Publicación": "1906-03-01"},
            {"Fecha Publicación": "no es una fecha"},
            {"Fecha Publicación": None},
            {"Fecha Publicación": "1910-01-01"},
        ])
        assert contar_registros_fecha_invalida(df) == 2

    def test_columna_faltante_devuelve_cero(self):
        assert contar_registros_fecha_invalida(_df([{"Otra": [1]}])) == 0

    def test_sin_fechas_invalidas_devuelve_cero(self):
        df = _df([{"Fecha Publicación": "1906-03-01"}, {"Fecha Publicación": "1910-01-01"}])
        assert contar_registros_fecha_invalida(df) == 0
