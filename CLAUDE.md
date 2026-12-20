# CLAUDE.md

Guía para trabajar en este repositorio con Claude Code (u otro asistente). Ver también `ROADMAP.md` para el estado del proyecto y las prioridades de desarrollo.

## Qué es este proyecto

Hemerograph es una aplicación **Streamlit multipágina** para análisis y visualización de datos de revistas culturales y literarias: carga y normalización de datasets heterogéneos, cruce con datos biográficos de colaboradores, dashboards de frecuencia/evolución/traducción, mapas coropléticos y análisis de redes de colaboración.

## Comandos principales

```bash
# Activar entorno virtual (ya existe en ./venv)
# Windows (PowerShell):
.\venv\Scripts\Activate.ps1
# Windows (Git Bash / bash):
source venv/Scripts/activate

# Instalar dependencias
pip install -r requirements.txt

# Ejecutar la aplicación (localhost:8501 por defecto)
streamlit run app.py

# Ejecutar los tests (pytest, agregado para la lógica de agregación de components/data_processing*.py)
pytest
```

No hay lint ni build configurados (ver `ROADMAP.md`, deuda técnica — no hay CI). `pytest` cubre las funciones puras de agregación en `components/data_processing*.py` y el paquete `espacio_autores/` (incluida una prueba headless de `views/redes.py` con `streamlit.testing`); no hay tests de las demás vistas ni de las figuras de Plotly.

## Arquitectura

### Punto de entrada y navegación
`app.py` es solo un router: usa `st.navigation` para registrar las páginas de `views/` (`inicio`, `dashboard`, `mapas`, `redes`). Toda la lógica vive en `views/` y `components/`.

- **Decisión**: la navegación multipágina se hace con `st.Page` / `st.navigation` (API moderna de Streamlit ≥1.36), no con la convención antigua de carpeta `pages/`. Los archivos conservan referencias a `pages/` solo en comentarios de cabecera obsoletos (deuda pendiente, ver roadmap).

### Flujo de datos entre páginas
No hay base de datos ni backend: **`st.session_state` es el único mecanismo de paso de datos entre páginas**. El flujo es secuencial y obligatorio:

1. `views/inicio.py` — cargar CSVs (subidos o de ejemplo en `data/models/`), alinear esquemas heterogéneos contra `CORE_COLUMNS` usando el diccionario `RENAMING_MAP`, opcionalmente fusionar con datos biográficos, y dejar seleccionadas las columnas finales.
2. `views/dashboard.py`, `views/mapas.py`, `views/redes.py` leen de `st.session_state` (claves como `df_listo_para_seleccion_cols`, `selected_columns_for_analysis`, `final_df_to_analyze`, `bio_data_successfully_integrated`) y **se detienen con `st.stop()`** si esas claves no están listas, redirigiendo al usuario a "Inicio".

- **Decisión**: normalizar esquemas de entrada en un único punto (`inicio.py` + `CORE_COLUMNS`/`RENAMING_MAP`) en vez de que cada página interprete columnas crudas. Cualquier nueva fuente de datos con nombres de columna distintos se resuelve ampliando `RENAMING_MAP`, no tocando las páginas de análisis.
- **Implicación para cambios futuros**: si se agrega una página nueva, debe seguir el mismo patrón (leer de `session_state`, hacer `st.stop()` si falta el dataset base) para no duplicar lógica de carga.

### Separación vista / procesamiento / visualización
Cada dominio (dashboard, mapas, redes, datos biográficos) sigue el mismo patrón de tres capas:

- `components/data_processing*.py` — funciones puras sobre DataFrames (agregaciones, cálculo de métricas). Sin llamadas a `st.*`.
- `components/visualization*.py`, `components/maps_viz.py` — construcción de figuras (Plotly/Matplotlib/pyvis) a partir de DataFrames ya procesados. Sin lógica de negocio.
- `views/*.py` — orquestación: widgets de Streamlit, llamadas a `data_processing` y `visualization`, manejo de `session_state`.

- **Decisión**: mantener esta separación al añadir funcionalidad nueva — no meter cálculos de pandas directamente en los archivos de `views/`, ni construir figuras dentro de `data_processing*.py`.

### Espacio de autores (pestaña «Redes», `views/redes.py`, paquete `espacio_autores/`, CLI `figuras_publicacion.py`)
- **Decisión**: un único **mapa de fondo** de autores (al estilo del *Product Space*) se calcula una vez y se guarda en `mapa_coordenadas.csv` (+ `mapa_aristas.csv`, `mapa_informe.json` con la huella del corpus). Todas las vistas (web y figuras impresas) leen ese archivo y solo "encienden" autores: **nunca se recalculan posiciones** en la página. Para un corpus ampliado está el modo `--incremental`, que fija los nodos existentes. En la web, cada corpus guarda su mapa en su propia carpeta, `salida_espacio/corpus_<huella>/` (`carpeta_por_huella`), para que varias sesiones simultáneas con corpus distintos no se pisen. La carpeta común antigua `salida_espacio/mapa/` se copia a la del corpus si es del mismo corpus. Los archivos del mapa se escriben de forma atómica.
- Proximidad = proyección ponderada de Newman (cada revista aporta 1/(n−1) a cada par de sus autores), por defecto con originales + sin clasificar (las traducciones no cuentan). `desconocido` es siempre una categoría aparte: **nunca se cuenta como original**. Los **autores exclusivos** (todos sus textos de proximidad en una sola revista) quedan fuera del layout y se cuentan en el tamaño del cuadrado de su revista (`mapa_exclusivos.csv`).
- Esqueleto = SDSM (Neal, modelo nulo BiCM, α = 0.05 sin corrección por defecto; FDR de Benjamini–Hochberg y Holm como opciones, sobre los pares con co-presencia, como `mtc` de `backbone`; reimplementado en Python y validado contra el paquete `backbone` de R, ver `tests/test_espacio_mapa.py`); alternativa: filtro de disparidad. Si queda desconectado se añade la unión de los árboles de expansión máxima que unen sus componentes. **Nunca se desempata por orden de aparición**: entre aristas empatadas entran todas. La regla anterior (árbol + umbral + `max_vecinos`) sigue como `esqueleto = "umbral"` solo para comparar. **El esqueleto es solo un recurso de visualización**: comunidades (Leiden, resolución 0.75, semilla fija), roles de Guimerà–Amaral (z, P) y métricas (grado, fuerza, intermediación) se calculan sobre la proyección ponderada completa. Nombres de comunidad provisionales en `comunidades.yaml` (carpeta del mapa); colores por id de comunidad. Firmas que no son personas: `filtros.anonimos`; las candidatas se listan en `tabla_firmas_no_personales.csv` y no se excluyen sin confirmación del usuario.
- Presencia en una selección: por defecto «al menos N textos» (N = 2) y, dentro de ella, «autor característico» (además, al menos P = 1/3 de sus textos ahí; color pleno). Con rango de años, N se cuenta dentro del rango y P siempre sobre todos los textos del autor en el corpus, en todos los modos. «Sin clasificar» se dibuja como triángulo gris pequeño. La presencia simple es opción; el RCA ya no es criterio, solo dato en el tooltip.
- Filtro de años (`rango`): los textos sin año siempre quedan fuera. Modo «global» = mismo mapa y posiciones; modo «periodo» = proximidad, esqueleto, comunidades y exclusivos recalculados con el rango (`mapa_<a1>_<a2>.csv`) **con las posiciones del mapa global, sin relajar** (un layout propio del periodo está en `PENDIENTES.md`). Exige `mapa.min_autores_periodo` (150) autores: si no, la web lo desactiva y el CLI da error.
- Capas: `espacio_autores/mapa/` (cálculo, sin `st.*`), `seleccion/` (criterios, RCA, relatedness, mediadores; cada selección devuelve pregunta y pie), `dibujo/` (matplotlib para impresión; `dibujo/web.py` con Plotly `Scattergl`; `dibujo/rotulos.py`, colocación determinista de rótulos común a ambos), `exportar/` (guardado determinista). La página web y el CLI usan las mismas funciones de selección y de exportación.
- Impresión con perfil propio (`PERFIL_IMPRESION` en `dibujo/estilo.py`, separado de la web): aristas de fondo gris claro 0,35 pt y aristas entre encendidos más oscuras 0,5 pt por encima; a menos de 120 mm la leyenda parte sus textos y los small multiples van en una columna. PNG a 600 dpi en todas las exportaciones (el botón de Plotly: 180 mm a 600 dpi). Título editable: en la web, campo de texto con la pregunta como valor inicial (vista y exportaciones); en el CLI, `vista.titulo` (`false`, `true` = la pregunta, o un texto) o `--titulo-vista`.
- Salidas deterministas: semillas fijas, metadatos sin fecha, `svg.hashsalt`; texto SVG editable (`svg.fonttype='none'`, sin path effects en rótulos) y fuentes TrueType en PDF.
- `components/data_processing_networks.py` y `components/visualization_networks.py` (grafo bimodal con igraph/NetworkX de la antigua página Redes) ya no los usa ninguna página.

### Datos geográficos (`views/mapas.py`)
- **Decisión**: la resolución país → código ISO/región se hace vía un archivo de referencia versionado (`data/world.csv`, con columnas `ISO_A3_EH`, `REGION_WB`, `NAME_ES`), no vía una API externa ni geocodificación en tiempo real. Cualquier país nuevo en los datos de origen que no aparezca en `world.csv` no se podrá mapear.

### Datos de ejemplo
`data/models/*.csv` contiene datasets de revistas ya normalizados que se ofrecen como "ejemplos" seleccionables en `inicio.py` (vía `components/data_loader.py`). Estos archivos están versionados directamente en Git (algunos de tamaño considerable) — ver `ROADMAP.md` sobre mover esto a Git LFS si el corpus sigue creciendo.

## Convenciones a seguir

- **Idioma**: nombres de variables, funciones y mensajes de UI están en **español** en toda la base de código (`calcular_frecuencia_colaboradores`, `df_filtrado`, etc.). Mantener esa convención al agregar código nuevo.
- **Claves de `session_state` y de widgets (`key=...`)**: usar nombres descriptivos y sufijos de versión cuando se reemplaza un widget existente (patrón ya usado: `slider_top_conectados_v2`) para evitar colisiones de estado entre reruns.
- **No dejar código muerto comentado**: el repo tiene varios bloques de código antiguo comentado en lugar de eliminado (ver `ROADMAP.md`, Fase 1). Si se toca un archivo con ese patrón, aprovechar para eliminar el código comentado en vez de sumarle más.
- **`requirements.txt` debe guardarse en UTF-8**, no en UTF-16. En PowerShell, `pip freeze > requirements.txt` genera UTF-16 por defecto; usar `pip freeze | Out-File -Encoding utf8 requirements.txt` o `pip list --format=freeze > requirements.txt` desde Git Bash.
- **Manejo de errores en `views/`**: el patrón actual envuelve cada bloque de visualización en `try/except Exception` + `st.exception(e)` para que un error en una sección no tumbe toda la página. Al agregar secciones nuevas, seguir el mismo patrón, pero evitar que oculte errores de programación (ej. variables no inicializadas) — inicializar explícitamente las variables usadas fuera de condicionales antes del `try`.
