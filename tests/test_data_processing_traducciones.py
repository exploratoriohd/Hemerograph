# -*- coding: utf-8 -*-
"""
Tests de la preparación de datos para el diagrama aluvial de traducciones
(components/data_processing_traducciones.py). Funciones puras, sin
Streamlit ni Plotly: se testean sobre DataFrames construidos a mano.
"""
import math
import pandas as pd
import pytest

from components.data_processing_traducciones import (
    separar_traductores_multiples,
    cargar_mediacion_traductores,
    normalizar_idioma_original,
    clasificar_tipo_mediacion,
    agrupar_en_otros,
    preparar_datos_aluvial,
)

ETIQUETAS_ANONIMOS = ["Anónimo", "Anonymous", "n.I.", "Redacción"]


def _df(filas):
    return pd.DataFrame(filas)


# --------------------------------------------------------------------------
# separar_traductores_multiples
# --------------------------------------------------------------------------

class TestSepararTraductoresMultiples:

    def test_un_solo_nombre_no_se_divide(self):
        assert separar_traductores_multiples('Latorre, Gabriel') == ['Latorre, Gabriel']

    def test_no_divide_por_coma_apellido_nombre(self):
        # Clave: la coma es "Apellido, Nombre" en este proyecto, NO un
        # separador de varios traductores -- no debe partirse jamás.
        assert separar_traductores_multiples('Restrepo Restrepo, Carlos Eugenio') == \
            ['Restrepo Restrepo, Carlos Eugenio']

    def test_no_divide_apellido_compuesto_con_y_minuscula(self):
        # "Mejía y Mejía" es un apellido compuesto de una sola persona.
        assert separar_traductores_multiples('Mejía y Mejía, José') == ['Mejía y Mejía, José']

    def test_divide_por_punto_y_coma(self):
        assert separar_traductores_multiples('Pérez, Juan; Gómez, Ana') == ['Pérez, Juan', 'Gómez, Ana']

    def test_divide_por_barra(self):
        assert separar_traductores_multiples('Pérez, Juan/Gómez, Ana') == ['Pérez, Juan', 'Gómez, Ana']

    def test_divide_por_y_mayuscula_aislada(self):
        assert separar_traductores_multiples('Pérez, Juan Y Gómez, Ana') == ['Pérez, Juan', 'Gómez, Ana']

    def test_valor_nulo_se_devuelve_como_lista_de_un_elemento(self):
        assert separar_traductores_multiples(None) == [None]
        assert separar_traductores_multiples(float('nan'))[0] != float('nan') or True  # NaN != NaN; solo no debe romper
        resultado = separar_traductores_multiples(float('nan'))
        assert len(resultado) == 1 and pd.isna(resultado[0])


# --------------------------------------------------------------------------
# cargar_mediacion_traductores
# --------------------------------------------------------------------------

class TestCargarMediacionTraductores:

    def test_archivo_inexistente_devuelve_df_vacio_con_columnas(self):
        resultado = cargar_mediacion_traductores('ruta/que/no/existe.csv')
        assert resultado.empty
        assert list(resultado.columns) == ['traductor', 'tipo_mediacion', 'nota']

    def test_archivo_real_del_proyecto_carga_correctamente(self):
        resultado = cargar_mediacion_traductores('data/mediacion_traductores.csv')
        assert not resultado.empty
        assert 'Hispania' in resultado['traductor'].values


# --------------------------------------------------------------------------
# normalizar_idioma_original
# --------------------------------------------------------------------------

class TestNormalizarIdiomaOriginal:

    def test_vacios_van_a_no_declarada(self):
        serie = pd.Series(['Francés', None, '', 'NA'])
        resultado = normalizar_idioma_original(serie)
        assert resultado.tolist() == ['Francés', 'No declarada', 'No declarada', 'No declarada']

    def test_aplica_normalizacion_manual_opcional(self):
        serie = pd.Series(['Francés (posiblemente)', 'Francés'])
        resultado = normalizar_idioma_original(serie, normalizacion={'Francés (posiblemente)': 'Francés'})
        assert resultado.tolist() == ['Francés', 'Francés']

    def test_sin_normalizacion_no_fusiona_nada(self):
        serie = pd.Series(['Francés (posiblemente)', 'Francés'])
        resultado = normalizar_idioma_original(serie)
        assert resultado.tolist() == ['Francés (posiblemente)', 'Francés']


# --------------------------------------------------------------------------
# clasificar_tipo_mediacion
# --------------------------------------------------------------------------

class TestClasificarTipoMediacion:

    def test_tres_categorias(self):
        serie = pd.Series(['Latorre, Gabriel', 'Anónimo', 'Hispania', None])
        resultado = clasificar_tipo_mediacion(
            serie, mapa_mediacion={'Hispania': 'Revista o redacción'}, etiquetas_anonimos=ETIQUETAS_ANONIMOS
        )
        assert resultado.tolist() == [
            'Traductor identificado', 'Anónimo o sin dato', 'Revista o redacción', 'Anónimo o sin dato'
        ]


# --------------------------------------------------------------------------
# agrupar_en_otros
# --------------------------------------------------------------------------

class TestAgruparEnOtros:

    def test_conserva_top_n_y_agrupa_el_resto(self):
        serie = pd.Series(['A', 'A', 'A', 'B', 'B', 'C', 'D'])
        resultado = agrupar_en_otros(serie, top_n=2, etiqueta_otros='Otros')
        # A (3) y B (2) son las top 2; C y D (1 cada uno) van a "Otros"
        assert resultado.tolist() == ['A', 'A', 'A', 'B', 'B', 'Otros', 'Otros']

    def test_categorias_excluidas_nunca_se_agrupan(self):
        serie = pd.Series(['A', 'A', 'A', 'Anónimo', 'Institucional'])
        resultado = agrupar_en_otros(serie, top_n=1, etiqueta_otros='Otros', categorias_excluidas={'Anónimo', 'Institucional'})
        # top_n=1 solo deja "A"; pero las excluidas se devuelven igual, sin pasar por "Otros"
        assert resultado.tolist() == ['A', 'A', 'A', 'Anónimo', 'Institucional']

    def test_top_n_mayor_que_categorias_no_agrupa_nada(self):
        serie = pd.Series(['A', 'B', 'C'])
        resultado = agrupar_en_otros(serie, top_n=10, etiqueta_otros='Otros')
        assert resultado.tolist() == ['A', 'B', 'C']

    def test_top_n_cero_o_none_no_agrupa(self):
        serie = pd.Series(['A', 'B', 'C'])
        assert agrupar_en_otros(serie, top_n=0, etiqueta_otros='Otros').tolist() == ['A', 'B', 'C']
        assert agrupar_en_otros(serie, top_n=None, etiqueta_otros='Otros').tolist() == ['A', 'B', 'C']


# --------------------------------------------------------------------------
# preparar_datos_aluvial
# --------------------------------------------------------------------------

def _df_traducciones_basico():
    return _df([
        {'Colaborador': 'Schiller, Friedrich', 'Traductor': 'Latorre, Gabriel', 'Idioma Original': 'Alemán',
         'Revista': 'Alpha', 'Traducción': 'Sí', 'Fecha Publicación': '1910-01-01'},
        {'Colaborador': 'Poe, Edgar Allan', 'Traductor': 'Anónimo', 'Idioma Original': 'Inglés',
         'Revista': 'Alpha', 'Traducción': 'Sí', 'Fecha Publicación': '1911-01-01'},
        {'Colaborador': 'Wilde, Oscar', 'Traductor': 'Hispania', 'Idioma Original': None,
         'Revista': 'Hispania', 'Traducción': 'sí', 'Fecha Publicación': '1920-01-01'},
        {'Colaborador': 'Carrasquilla, Tomás', 'Traductor': 'Anónimo', 'Idioma Original': 'Francés',
         'Revista': 'Cyrano', 'Traducción': 'No', 'Fecha Publicación': '1912-01-01'},  # NO es traducción
    ])


class TestPrepararDatosAluvial:

    def test_conserva_el_total_de_traducciones_filtradas(self):
        df = _df_traducciones_basico()
        resultado = preparar_datos_aluvial(df, etiquetas_anonimos=ETIQUETAS_ANONIMOS)
        # 3 registros marcados "Sí"/"sí" (case-insensitive); el "No" se excluye.
        assert resultado['n'].sum() == 3

    def test_idioma_vacio_va_a_no_declarada(self):
        df = _df_traducciones_basico()
        resultado = preparar_datos_aluvial(df, etiquetas_anonimos=ETIQUETAS_ANONIMOS)
        assert 'No declarada' in resultado['Lengua original'].values

    def test_modo_tipo_clasifica_institucional_desde_mapa(self):
        df = _df_traducciones_basico()
        resultado = preparar_datos_aluvial(
            df, etiquetas_anonimos=ETIQUETAS_ANONIMOS,
            mapa_mediacion={'Hispania': 'Revista o redacción'},
        )
        mediaciones = set(resultado['Mediación'])
        assert 'Revista o redacción' in mediaciones
        assert 'Anónimo o sin dato' in mediaciones
        assert 'Traductor identificado' in mediaciones

    def test_modo_traductor_mantiene_institucionales_como_nodo_propio(self):
        df = _df_traducciones_basico()
        resultado = preparar_datos_aluvial(
            df, etiquetas_anonimos=ETIQUETAS_ANONIMOS, modo_mediacion='traductor',
            mapa_mediacion={'Hispania': 'Revista o redacción'}, top_n_traductores=0,
        )
        assert 'Hispania' in resultado['Mediación'].values

    def test_incluir_autor_false_quita_la_columna(self):
        df = _df_traducciones_basico()
        resultado = preparar_datos_aluvial(df, etiquetas_anonimos=ETIQUETAS_ANONIMOS, incluir_autor=False)
        assert 'Autor' not in resultado.columns
        assert resultado['n'].sum() == 3

    def test_sin_registros_de_traduccion_devuelve_vacio(self):
        df = _df([
            {'Colaborador': 'A', 'Traductor': 'B', 'Idioma Original': 'Francés',
             'Revista': 'X', 'Traducción': 'No'},
        ])
        resultado = preparar_datos_aluvial(df)
        assert resultado.empty
        assert 'n' in resultado.columns

    def test_columnas_faltantes_devuelve_vacio_sin_romper(self):
        df = _df([{'Otra': [1, 2]}])
        resultado = preparar_datos_aluvial(df)
        assert resultado.empty

    def test_umbral_minimo_filtra_combinaciones_pequenas(self):
        df = _df_traducciones_basico()
        sin_umbral = preparar_datos_aluvial(df, etiquetas_anonimos=ETIQUETAS_ANONIMOS)
        con_umbral = preparar_datos_aluvial(df, etiquetas_anonimos=ETIQUETAS_ANONIMOS, umbral_minimo=2)
        assert con_umbral['n'].sum() <= sin_umbral['n'].sum()
        assert (con_umbral['n'] >= 2).all()

    def test_separar_multiples_reparte_fraccionalmente_y_conserva_total(self):
        df = _df([
            {'Colaborador': 'Autor A', 'Traductor': 'Pérez, Juan; Gómez, Ana', 'Idioma Original': 'Francés',
             'Revista': 'Alpha', 'Traducción': 'Sí'},
            {'Colaborador': 'Autor B', 'Traductor': 'Latorre, Gabriel', 'Idioma Original': 'Inglés',
             'Revista': 'Alpha', 'Traducción': 'Sí'},
        ])
        resultado = preparar_datos_aluvial(
            df, etiquetas_anonimos=ETIQUETAS_ANONIMOS, modo_mediacion='traductor',
            separar_multiples=True, top_n_traductores=10,
        )
        # El total se conserva (2 traducciones), repartido 1/2 + 1/2 para la fila con dos traductores.
        assert math.isclose(resultado['n'].sum(), 2.0, rel_tol=1e-9)
        assert set(resultado['Mediación']) >= {'Pérez, Juan', 'Gómez, Ana', 'Latorre, Gabriel'}
        peso_perez = resultado.loc[resultado['Mediación'] == 'Pérez, Juan', 'n'].iloc[0]
        assert math.isclose(peso_perez, 0.5, rel_tol=1e-9)

    def test_sin_separar_multiples_el_valor_completo_es_un_solo_nodo(self):
        # Comportamiento por defecto: nunca se parte por defecto.
        df = _df([
            {'Colaborador': 'Autor A', 'Traductor': 'Pérez, Juan; Gómez, Ana', 'Idioma Original': 'Francés',
             'Revista': 'Alpha', 'Traducción': 'Sí'},
        ])
        resultado = preparar_datos_aluvial(df, etiquetas_anonimos=ETIQUETAS_ANONIMOS, modo_mediacion='traductor')
        assert resultado['Mediación'].iloc[0] == 'Pérez, Juan; Gómez, Ana'
        assert resultado['n'].sum() == 1

    def test_periodo_propio_acota_antes_de_agregar(self):
        df = _df_traducciones_basico()
        resultado = preparar_datos_aluvial(
            df, etiquetas_anonimos=ETIQUETAS_ANONIMOS,
            fecha_desde='1915-01-01', fecha_hasta='1947-12-31',
        )
        # Solo la traducción de 1920 cae en el rango.
        assert resultado['n'].sum() == 1

    def test_traductor_vacio_en_modo_traductor_cuenta_como_anonimo(self):
        df = _df([
            {'Colaborador': 'Autor A', 'Traductor': None, 'Idioma Original': 'Francés',
             'Revista': 'Alpha', 'Traducción': 'Sí'},
        ])
        resultado = preparar_datos_aluvial(df, etiquetas_anonimos=ETIQUETAS_ANONIMOS, modo_mediacion='traductor')
        # No debe perderse como NaN: debe aparecer como 'Anónimo', y el total debe conservarse.
        assert resultado['n'].sum() == 1
        assert resultado['Mediación'].iloc[0] == 'Anónimo'
