# -*- coding: utf-8 -*-
"""
Script de verificación manual (no es parte de la suite de pytest) para
comprobar el pipeline completo de cronología con el dataset de ejemplo real.
No se ejecuta en CI; se corre a mano con:
    python tests/_manual_check_cronologia.py
"""
import sys
import pandas as pd

sys.path.insert(0, '.')

from components.data_processing import (
    calcular_vigencia_revistas,
    calcular_numeros_por_revista,
    calcular_huecos_corpus,
    contar_registros_fecha_invalida,
)
from components.visualization import crear_grafico_cronologia_revistas, mostrar_descargas_estaticas, asegurar_kaleido_compatible

df = pd.read_csv('data/models/1881_1947_revistas_colombianas.csv')
df = df.rename(columns={'Fecha.ISO': 'Fecha Publicación', 'Fasciculo': 'Fascículo'})

print(f"Registros totales: {len(df)}")
print(f"Revistas únicas (valor crudo de 'Revista'): {df['Revista'].nunique()}")

n_invalidas = contar_registros_fecha_invalida(df, col_fecha='Fecha Publicación')
print(f"Registros con fecha no interpretable: {n_invalidas}")

vigencia = calcular_vigencia_revistas(df, col_revista='Revista', col_fecha='Fecha Publicación', col_fasciculo='Fascículo')
numeros = calcular_numeros_por_revista(df, col_revista='Revista', col_fecha='Fecha Publicación')
huecos = calcular_huecos_corpus(vigencia, min_anios=3)

print("\n--- Tabla de vigencia (orden cronológico) ---")
with pd.option_context('display.max_rows', None, 'display.width', 160):
    print(vigencia[['Revista', 'Fecha Inicio', 'Fecha Fin', 'Registros', 'Números']].to_string(index=False))

print("\n--- Huecos detectados (>= 3 años sin ninguna revista activa) ---")
for inicio, fin in huecos:
    duracion = (fin - inicio).days / 365.25
    print(f"  {inicio.date()} -> {fin.date()}  ({duracion:.1f} años)")
if not huecos:
    print("  (ninguno)")

print("\n--- Posibles duplicados de título (substring/similares, revisar a mano) ---")
titulos = sorted(vigencia['Revista'].unique())
for i, t1 in enumerate(titulos):
    for t2 in titulos[i + 1:]:
        base1 = t1.split('.')[0].split(':')[0].strip().lower()
        base2 = t2.split('.')[0].split(':')[0].strip().lower()
        if base1 == base2 or base1 in base2 or base2 in base1:
            print(f"  '{t1}'  <->  '{t2}'")

print("\n--- Generando figura ---")
fig = crear_grafico_cronologia_revistas(vigencia, numeros, huecos=huecos)
print("Figura generada:", fig is not None)
if fig is not None:
    print("Altura:", fig.layout.height)
    print("Rango eje X:", fig.layout.xaxis.range)
    print("Trazas:", len(fig.data))

    fig.write_html('tests/_manual_check_cronologia.html')
    print("HTML de verificación escrito en tests/_manual_check_cronologia.html")

    try:
        asegurar_kaleido_compatible()
        svg_bytes = fig.to_image(format='svg')
        print(f"SVG generado: {len(svg_bytes)} bytes")
        png_bytes = fig.to_image(format='png', scale=3)
        print(f"PNG (scale=3) generado: {len(png_bytes)} bytes")
    except Exception as e:
        print("Exportación estática falló:", e)
