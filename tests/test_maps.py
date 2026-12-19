# -*- coding: utf-8 -*-
"""Pruebas para components/maps.py y components/revistas_pais.py."""
import numpy as np
import pandas as pd
import pytest

from components.maps import (
    enriquecer_con_geo_info, paises_no_mapeados, clasificar_relacion,
    calcular_numero_efectivo_paises, calcular_colaboradores_transnacionales,
    construir_matriz_origen_destino,
)
from components.revistas_pais import (
    resolver_pais_revista, normalizar_nombre_revista, calcular_pista_pais_frecuente,
)


@pytest.fixture
def df_world():
    return pd.DataFrame({
        'NAME_ES': ['Colombia', 'Argentina', 'España', 'Perú', 'Francia'],
        'ISO_A3_EH': ['COL', 'ARG', 'ESP', 'PER', 'FRA'],
        'REGION_WB': ['Latin America & Caribbean', 'Latin America & Caribbean', 'Europe & Central Asia', 'Latin America & Caribbean', 'Europe & Central Asia'],
    })


@pytest.fixture
def df_alias():
    return pd.DataFrame({'alias': ['Espana', 'EE. UU.'], 'NAME_ES': ['España', 'Estados Unidos']})


@pytest.fixture
def df_catalogo():
    return pd.DataFrame({
        'Revista': ['Alpha', 'Sur', 'Hispania', 'Hispania', 'Germinal'],
        'Ciudad': ['Bogotá', 'Buenos Aires', 'Sede 1', 'Sede 2', ''],
        'PaisRevista_ISO3': ['COL', 'ARG', 'COL', 'ESP', None],
        'anio_inicio': [1906, 1931, 1910, 1920, 1900],
        'anio_fin': [1908, 1992, 1919, 1930, 1930],
        'fuente': ['x'] * 5,
        'notas': [''] * 5,
    })


@pytest.fixture
def df_regiones():
    return pd.DataFrame({
        'ISO3': ['COL', 'ARG', 'ESP', 'PER', 'FRA', 'USA'],
        'region_corpus': ['Hispanoamérica', 'Hispanoamérica', 'España', 'Hispanoamérica', 'Francia', 'EE. UU. y Canadá'],
    })


# --- enriquecer_con_geo_info: normalización, alias, filas sin mapear se conservan ---
def test_enriquecer_normaliza_tildes_y_mayusculas(df_world):
    df = pd.DataFrame({'PaisOrigen': ['colombia', 'ARGENTINA', 'Perú', 'PERU']})
    resultado = enriquecer_con_geo_info(df, df_world)
    assert resultado['geocode'].tolist() == ['COL', 'ARG', 'PER', 'PER']


def test_enriquecer_usa_alias(df_world, df_alias):
    df = pd.DataFrame({'PaisOrigen': ['Espana', 'Colombia']})
    resultado = enriquecer_con_geo_info(df, df_world, df_alias=df_alias)
    assert resultado['geocode'].tolist() == ['ESP', 'COL']


def test_enriquecer_conserva_filas_sin_mapear(df_world):
    df = pd.DataFrame({'PaisOrigen': ['Colombia', 'País Inexistente', None]})
    resultado = enriquecer_con_geo_info(df, df_world)
    assert len(resultado) == 3  # no se descartan filas
    assert resultado['geocode'].isna().sum() == 2

    resumen = paises_no_mapeados(resultado, col_pais_datos='PaisOrigen')
    # agrupa tanto el país no reconocido como el valor ausente (None), cada uno con su propio conteo
    assert set(resumen['PaisOrigen'].dropna().tolist()) == {'País Inexistente'}
    assert resumen['n_colaboraciones'].sum() == 2


# --- normalización de nombres de revista ---
@pytest.mark.parametrize("nombre,esperado", [
    ("La Revista Nueva", "nueva"),
    ("El Repertorio Americano", "repertorio americano"),
    ("Los Andes", "andes"),
    ("Revista Azul", "azul"),
    ("CÁNTICO", "cantico"),
    ("Sur.", "sur"),
])
def test_normalizar_nombre_revista(nombre, esperado):
    assert normalizar_nombre_revista(nombre) == esperado


def test_comparacion_nombres_normalizados_coincide_con_variantes():
    assert normalizar_nombre_revista("la Revista Alpha") == normalizar_nombre_revista("Alpha")
    assert normalizar_nombre_revista("Revista Alpha") == normalizar_nombre_revista("ALPHA")


# --- resolver_pais_revista: prioridad datos > usuario > catálogo > nulo ---
def test_resolver_prioridad_datos_sobre_todo(df_world, df_catalogo):
    df = pd.DataFrame({
        'Revista': ['Alpha', 'Alpha'],
        'PaisOrigenRevista': ['Argentina', 'Argentina'],  # distinto del catálogo (COL) a propósito
    })
    asignaciones = pd.DataFrame({'Revista': ['Alpha'], 'PaisRevista_ISO3': ['PER'], 'Ciudad': ['']})
    resultado, sin_resolver = resolver_pais_revista(
        df, catalogo=df_catalogo, asignaciones_usuario=asignaciones,
        col_pais_revista='PaisOrigenRevista', df_world=df_world,
    )
    assert (resultado['PaisRevista'] == 'ARG').all()
    assert (resultado['fuente_pais_revista'] == 'datos').all()
    assert sin_resolver == []


def test_resolver_prioridad_usuario_sobre_catalogo(df_world, df_catalogo):
    df = pd.DataFrame({'Revista': ['Alpha']})  # el catálogo diría COL
    asignaciones = pd.DataFrame({'Revista': ['Alpha'], 'PaisRevista_ISO3': ['PER'], 'Ciudad': ['']})
    resultado, _ = resolver_pais_revista(df, catalogo=df_catalogo, asignaciones_usuario=asignaciones, df_world=df_world)
    assert resultado['PaisRevista'].iloc[0] == 'PER'
    assert resultado['fuente_pais_revista'].iloc[0] == 'usuario'


def test_resolver_cae_a_catalogo_si_no_hay_datos_ni_usuario(df_world, df_catalogo):
    df = pd.DataFrame({'Revista': ['Sur']})
    resultado, sin_resolver = resolver_pais_revista(df, catalogo=df_catalogo, asignaciones_usuario=None, df_world=df_world)
    assert resultado['PaisRevista'].iloc[0] == 'ARG'
    assert resultado['fuente_pais_revista'].iloc[0] == 'catalogo'
    assert sin_resolver == []


def test_resolver_sin_ninguna_fuente_queda_nulo(df_world, df_catalogo):
    df = pd.DataFrame({'Revista': ['Una Revista Que No Existe']})
    resultado, sin_resolver = resolver_pais_revista(df, catalogo=df_catalogo, asignaciones_usuario=None, df_world=df_world)
    assert pd.isna(resultado['PaisRevista'].iloc[0])
    assert resultado['fuente_pais_revista'].iloc[0] is None
    assert sin_resolver == ['Una Revista Que No Existe']


def test_resolver_catalogo_con_pais_nulo_no_resuelve(df_world, df_catalogo):
    # 'Germinal' está en el catálogo pero sin PaisRevista_ISO3 (confianza insuficiente)
    df = pd.DataFrame({'Revista': ['Germinal']})
    resultado, sin_resolver = resolver_pais_revista(df, catalogo=df_catalogo, asignaciones_usuario=None, df_world=df_world)
    assert pd.isna(resultado['PaisRevista'].iloc[0])
    assert sin_resolver == ['Germinal']


# --- sedes por rango de años (una revista con dos sedes en el catálogo) ---
def test_resolver_sedes_por_rango_de_anios(df_world, df_catalogo):
    df = pd.DataFrame({'Revista': ['Hispania', 'Hispania', 'Hispania'], 'anio': [1912, 1925, 1990]})
    resultado, sin_resolver = resolver_pais_revista(df, catalogo=df_catalogo, asignaciones_usuario=None, col_ano='anio', df_world=df_world)
    # 1912 cae en la sede de Colombia (1910-1919); 1925 en la de España (1920-1930);
    # 1990 no cae en ninguna sede -> se usa la primera sede como repliegue (COL).
    assert resultado['PaisRevista'].tolist() == ['COL', 'ESP', 'COL']
    assert sin_resolver == []


def test_resolver_sedes_toma_primera_fila_si_no_hay_columna_de_anio(df_world, df_catalogo):
    df = pd.DataFrame({'Revista': ['Hispania']})
    resultado, _ = resolver_pais_revista(df, catalogo=df_catalogo, asignaciones_usuario=None, df_world=df_world)
    assert resultado['PaisRevista'].iloc[0] == 'COL'  # primera fila de Hispania en el catálogo


# --- pista informativa no rellena el valor ---
def test_pista_no_rellena_valor(df_world, df_catalogo):
    df = pd.DataFrame({
        'Revista': ['Una Revista Que No Existe'] * 3,
        'PaisOrigen': ['Francia', 'Francia', 'Colombia'],
    })
    pistas = calcular_pista_pais_frecuente(df, ['Una Revista Que No Existe'], col_pais_colab='PaisOrigen')
    assert pistas.iloc[0]['pais_mas_frecuente'] == 'Francia'
    assert pistas.iloc[0]['pct_pais_mas_frecuente'] == pytest.approx(66.7, abs=0.1)
    # la pista es solo informativa: resolver_pais_revista no la usa para rellenar PaisRevista
    resultado, sin_resolver = resolver_pais_revista(df, catalogo=df_catalogo, asignaciones_usuario=None, df_world=df_world)
    assert resultado['PaisRevista'].isna().all()


# --- clasificar_relacion: España -> Nacional cuando el país de publicación es ESP ---
def test_clasificar_relacion_nacional_sin_excepcion_por_pais(df_regiones):
    df = pd.DataFrame({
        'geocode': ['ESP', 'ARG', 'FRA', None],
        'PaisRevista': ['ESP', 'ESP', 'ESP', 'ESP'],
    })
    resultado = clasificar_relacion(df, df_regiones=df_regiones)
    assert resultado['Relacion'].tolist() == ['Nacional', 'Hispanoamérica', 'Francia', 'Sin país identificado']


def test_clasificar_relacion_misma_logica_para_cualquier_pais_central(df_regiones):
    # No debe haber casos especiales hardcodeados: Colombia como país de publicación
    # también da 'Nacional' a los colombianos, igual que España con los españoles.
    df = pd.DataFrame({'geocode': ['COL', 'ARG'], 'PaisRevista': ['COL', 'COL']})
    resultado = clasificar_relacion(df, df_regiones=df_regiones)
    assert resultado['Relacion'].tolist() == ['Nacional', 'Hispanoamérica']


# --- número efectivo de países ---
def test_numero_efectivo_paises_un_solo_pais_es_1():
    serie = pd.Series(['COL'] * 10)
    assert calcular_numero_efectivo_paises(serie) == pytest.approx(1.0)


def test_numero_efectivo_paises_distribucion_uniforme():
    serie = pd.Series(['COL', 'ARG', 'ESP', 'PER'])  # 1 de cada, máxima diversidad relativa
    assert calcular_numero_efectivo_paises(serie) == pytest.approx(4.0)


def test_numero_efectivo_paises_vacio_es_cero():
    assert calcular_numero_efectivo_paises(pd.Series([], dtype='object')) == 0.0


# --- colaboradores transnacionales ---
def test_colaboradores_transnacionales():
    df = pd.DataFrame({
        'Colaborador': ['A', 'A', 'B', 'B', 'C'],
        'PaisRevista': ['COL', 'ARG', 'COL', 'COL', 'ESP'],
    })
    n, lista = calcular_colaboradores_transnacionales(df)
    assert n == 1
    assert lista == ['A']  # B publica solo en COL (dos veces, un solo país); C aparece una vez


def test_colaboradores_transnacionales_ignora_paisrevista_nulo():
    df = pd.DataFrame({'Colaborador': ['A', 'A'], 'PaisRevista': ['COL', None]})
    n, lista = calcular_colaboradores_transnacionales(df)
    assert n == 0
    assert lista == []


# --- matriz origen-destino: normalizada suma 1 por fila ---
def test_matriz_origen_destino_suma_1_por_fila():
    df = pd.DataFrame({
        'PaisRevista': ['COL', 'COL', 'COL', 'ARG', 'ARG'],
        'geocode': ['COL', 'ARG', 'ESP', 'ARG', 'FRA'],
    })
    resultado = construir_matriz_origen_destino(df, top_n=15)
    sumas = resultado['normalizada'].sum(axis=1)
    assert np.allclose(sumas.values, 1.0)
    assert resultado['n_total_por_fila']['COL'] == 3
    assert resultado['n_total_por_fila']['ARG'] == 2


def test_matriz_origen_destino_vacia_sin_pais_revista():
    df = pd.DataFrame({'PaisRevista': [None, None], 'geocode': ['COL', 'ARG']})
    resultado = construir_matriz_origen_destino(df)
    assert resultado['normalizada'].empty
    assert resultado['n_total_por_fila'].empty


def test_matriz_origen_destino_excluye_sin_pais_del_denominador():
    df = pd.DataFrame({
        'PaisRevista': ['COL', 'COL', 'COL'],
        'geocode': ['COL', 'ARG', None],
    })
    resultado = construir_matriz_origen_destino(df, top_n=15, excluir_sin_pais=True)
    assert 'Sin país identificado' not in resultado['orden_columnas']
    # el denominador excluye la fila sin país -> 2 colaboraciones conocidas, cada una 50%
    assert np.allclose(resultado['normalizada'].loc['COL'].sum(), 1.0)
    assert resultado['n_total_por_fila']['COL'] == 3  # el N total sí incluye la fila sin país
    assert resultado['pct_sin_pais_por_fila']['COL'] == pytest.approx(100 / 3)


def test_matriz_origen_destino_incluye_sin_pais_como_columna():
    df = pd.DataFrame({
        'PaisRevista': ['COL', 'COL', 'COL'],
        'geocode': ['COL', 'ARG', None],
    })
    resultado = construir_matriz_origen_destino(df, top_n=15, excluir_sin_pais=False)
    assert resultado['orden_columnas'][-1] == 'Sin país identificado'
    assert np.allclose(resultado['normalizada'].loc['COL'].sum(), 1.0)
    assert resultado['normalizada'].loc['COL', 'Sin país identificado'] == pytest.approx(1 / 3)
