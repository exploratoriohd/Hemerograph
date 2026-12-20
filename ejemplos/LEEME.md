# Espacio de autores: ejemplos y uso del CLI

Mapa de autores al estilo del *Product Space*. Se calcula **una sola vez** y se guarda en
`mapa/mapa_coordenadas.csv`. Todas las figuras y la página web *Espacio de autores* leen
ese archivo: solo cambia qué autores se encienden, nunca su posición.

## Carpetas

| Carpeta | Contenido |
|---|---|
| `sintetico_30/`, `sintetico_70/` | Corpus sintético con grupos conocidos (`circulo_verdadero`), su mapa, validación y figuras A–F |
| `corpus_real/` | Los dos corpus de `data/models/` (70 revistas), normalizados con `components/esquema.py` |
| `config_ejemplo.toml` | Todas las opciones comentadas |

## Uso

```bash
source venv/Scripts/activate            # Git Bash; en PowerShell: .\venv\Scripts\Activate.ps1

# 1. Mapa de fondo (proximidad → esqueleto → layout → comunidades)
python figuras_publicacion.py mapa    --config ejemplos/config_ejemplo.toml

# 2. Validación: esqueleto SDSM con α 0.01/0.05/0.1, correcciones FDR/Holm/ninguna y filtro de disparidad, color por
#    comunidad, país y década, y comparación "originales" vs "todos los textos"
python figuras_publicacion.py validar --config ejemplos/config_ejemplo.toml

# 2b. Resolución de Leiden: nº de comunidades, Q y estabilidad entre 20 semillas por resolución
python figuras_publicacion.py resoluciones --config ejemplos/config_ejemplo.toml

# 3. Figuras A–F, tablas y pies de figura (usa el mapa guardado)
python figuras_publicacion.py figuras --config ejemplos/config_ejemplo.toml

# Una vista: revista (o rango, país…), con filtro de años y modo global/periodo
python figuras_publicacion.py vista   --config ejemplos/corpus_real/config.toml --criterio revista --valor "Alpha" --rango 1906 1910
python figuras_publicacion.py vista   --config ejemplos/corpus_real/config.toml --valor "Alpha" --rangos 1906-1908 1909-1915
# Modo periodo: comunidades y aristas del periodo, con las posiciones del mapa global (mínimo 150 autores:
# Alpha 1906–1910 solo tiene 62 y da error)
python figuras_publicacion.py vista   --config ejemplos/corpus_real/config.toml --rango 1900 1909 --modo-rango periodo
# A una columna (85 mm) y con título propio (sin texto, --titulo-vista pone la pregunta generada)
python figuras_publicacion.py vista   --config ejemplos/corpus_real/config.toml --ancho 85 --titulo-vista "¿Quiénes escriben en Lectura Amena?"

# Los tres pasos seguidos
python figuras_publicacion.py todo    --config ejemplos/config_ejemplo.toml

# Corpus ampliado: conserva las posiciones de los autores que ya estaban
python figuras_publicacion.py mapa    --config ejemplos/config_ejemplo.toml --incremental

# Corpus sintético para pruebas
python figuras_publicacion.py sintetico --revistas 30 --autores 3000 --salida ejemplos/sintetico_30
```

En Windows, si la consola da errores de codificación, ejecuta antes `export PYTHONIOENCODING=utf8`
(Git Bash) o `$env:PYTHONIOENCODING="utf8"` (PowerShell).

## Entrada

El corpus es un CSV **ya normalizado**: el que da el botón *Descargar dataset como CSV* de la página
Inicio, después de cargar y fusionar los datos. Así el CLI y la web usan el mismo corpus. Si la huella
del corpus no coincide con la del mapa guardado, el CLI avisa y la web ofrece reconstruirlo.

## Salidas (`<salida>/figuras/`)

- `fig_A_mapa_general`: todos los autores por comunidad, con los nombres de las comunidades sobre el mapa.
- `fig_B_decadas`: un panel por década y, al lado, el panel de sus traducciones.
- `fig_C_revistas`: un panel por revista (al menos 2 textos; en color pleno, los autores característicos) y, al lado, el de sus traducciones.
- `fig_D_mediadores`: 50 mediadores, todos con nombre.
- `fig_E_arcos`: revistas en orden cronológico, unidas por autores compartidos.
- `fig_F_tipos_de_texto`: original, traducción, reproducción y sin clasificar, por revista y por década.
- Tablas CSV: mediadores, tipos por revista y por década, autores traducidos, presencia por revista y relatedness.
- Para revisar a mano: `tabla_sin_clasificar_por_revista.csv` y `tabla_autores_sin_clasificar.csv` (los 50 autores con más
  textos sin clasificar, con sus originales y traducciones en otras revistas), y `tabla_firmas_no_personales.csv`
  (firmas candidatas a no ser personas: redacción, dirección, editorial…; solo se excluyen las de `filtros.anonimos`).
- `pies_de_figura.md`: un pie generado para cada figura.
- `vista_*.png/svg/pdf`, `vista_*_pie.md` y `exclusivos_*.csv`: salidas del subcomando `vista`.
- `corpus_real/comparacion/`: capturas antes/después (Lectura Amena, mapa con y sin autores exclusivos, Alpha en dos rangos y en mapa de periodo).

Opcional: un `comunidades.yaml` en la carpeta del mapa (`1: Modernismo` o `C1: Modernismo`) sustituye los nombres
automáticos de las comunidades ("C1 (revista, revista, …)"). `corpus_real/mapa/comunidades.yaml` tiene nombres
provisionales (vanguardia, modernismo colombiano, modernismo hispánico) pendientes de revisión.

Cada figura se guarda en PNG (600 dpi), SVG (texto editable y capas con id) y PDF (fuentes TrueType
incrustadas). Con los mismos datos y la misma configuración, los archivos salen idénticos byte a byte.
