# Pendientes del espacio de autores

Lo que no entró en la versión cerrada el 2026-12-20. Cada punto dice qué falta y dónde tocar.

## Para revisar a mano (usuario)

1. **Nombres de comunidad.** `ejemplos/corpus_real/mapa/comunidades.yaml` tiene nombres provisionales para la
   resolución 0,75: C1 Vanguardia, C2 Modernismo colombiano, C3 Modernismo hispánico. Revisarlos contra
   `ejemplos/corpus_real/validacion/resoluciones.md` (10 revistas y 10 autores por comunidad). Si se recalcula el
   mapa, comprobar que los id siguen correspondiendo.
2. **Firmas que no son personas.** `ejemplos/corpus_real/figuras/tabla_firmas_no_personales.csv` lista 15 candidatas:
   La Redacción, N.R., Sur (Redacción), El administrador, comités, secciones… Solo «Editorial department» está
   excluida. Las que se confirmen van a `filtros.anonimos`; después hay que recalcular el mapa.
3. **Textos sin clasificar.** `tabla_sin_clasificar_por_revista.csv` y `tabla_autores_sin_clasificar.csv`: clasificar a
   mano (original o traducción) los autores y revistas con más textos sin clasificar.
4. **Mapas de la app.** La web ya guarda un mapa por corpus en `salida_espacio/corpus_<huella>/`. La antigua carpeta
   común `salida_espacio/mapa/` (406 autores, parámetros anteriores) solo se copia a la del corpus si coincide la
   huella. Pendiente:
   - recalcular esos mapas con los valores por defecto actuales (SDSM sin corrección, resolución 0,75);
   - decidir qué mapas se versionan para que el despliegue abra sin cálculo con los corpus de ejemplo;
   - añadir a `.gitignore` los demás `salida_espacio/corpus_*/` y `salida_espacio/mapa/`.
   Para usar en la web los nombres de `comunidades.yaml`, hay que copiarlo a la carpeta del corpus (aparece en la barra
   lateral).

## Desarrollo

5. **Layout propio del periodo.** Hoy el modo periodo usa las posiciones del mapa global sin relajar. Solo se
   recalculan proximidad, esqueleto, comunidades, exclusivos y selecciones. La versión anterior relajaba el layout
   global con pocas iteraciones y lo alineaba por Procrustes. Se retiró porque, con un esqueleto que es casi todo
   árbol, estiraba las cadenas y el mapa salía alargado (Lectura Amena 1900–1909: desplazamiento mediano 0,145).
   Opciones para retomarlo:
   - relajar con el esqueleto sin corrección, que es más denso;
   - fijar los autores con más textos (anclas) y mover solo los demás (`layout_incremental`);
   - medir la distorsión (Procrustes, vecinos conservados) y avisar si supera un umbral.

   Código retirado de `espacio_autores/mapa/layout.py`, que nunca se versionó (en `construir_mapa` se llamaba con
   `posiciones_iniciales` y `mapa.iteraciones_periodo = 300`):

```python
def alinear_procrustes(posiciones, referencia, mascara=None):
    """
    Traslada, rota y escala `posiciones` (sin reflejar) para acercarlas lo más
    posible a `referencia`. Con `mascara`, la transformación se calcula solo
    con esos nodos y se aplica a todos.
    """
    pos, ref = np.asarray(posiciones, float), np.asarray(referencia, float)
    mascara = np.ones(len(pos), dtype=bool) if mascara is None else np.asarray(mascara)
    media_pos, media_ref = pos[mascara].mean(axis=0), ref[mascara].mean(axis=0)
    a, b = pos[mascara] - media_pos, ref[mascara] - media_ref
    u, s, vt = np.linalg.svd(a.T @ b)
    correccion = np.diag([1.0, np.sign(np.linalg.det(u @ vt)) or 1.0])
    rotacion = u @ correccion @ vt
    escala = (s * np.diag(correccion)).sum() / max((a ** 2).sum(), 1e-12)
    return escala * (pos - media_pos) @ rotacion + media_ref


def layout_relajado(n_nodos, esqueleto, iniciales, iteraciones=300, semilla=42):
    """
    Layout de un mapa derivado (p. ej., el de un periodo) que parte de las
    posiciones de otro mapa y solo se relaja un poco: Fruchterman–Reingold
    con temperatura inicial baja y pocas iteraciones, con semilla fija, y
    alineado después (Procrustes) con las posiciones de partida, para que el
    mapa del periodo se pueda comparar con el global.

    Args:
        iniciales (dict[int, tuple]): índice -> (x, y) de partida; los nodos sin
            posición empiezan en la media de sus vecinos con posición.
    """
    if n_nodos == 0:
        return np.zeros((0, 2))
    generador = np.random.default_rng(semilla)
    inicial = np.zeros((n_nodos, 2))
    con_posicion = np.zeros(n_nodos, dtype=bool)
    for indice, (x, y) in iniciales.items():
        inicial[indice] = (x, y)
        con_posicion[indice] = True
    for indice in np.flatnonzero(~con_posicion):
        aristas = esqueleto[(esqueleto["i"] == indice) | (esqueleto["j"] == indice)]
        vecinos = np.where(aristas["i"] == indice, aristas["j"], aristas["i"])
        vecinos = vecinos[con_posicion[vecinos]]
        if len(vecinos):
            inicial[indice] = inicial[vecinos].mean(axis=0)
        inicial[indice] += generador.normal(0, 0.02, size=2)
    escala = np.sqrt(n_nodos)
    grafo = _grafo_igraph(n_nodos, esqueleto)
    random.seed(semilla)
    layout = grafo.layout_fruchterman_reingold(
        weights="weight", niter=iteraciones, seed=(inicial * escala).tolist(), grid="nogrid", start_temp=escala / 30,
    )
    posiciones = np.array(layout.coords) / escala
    if con_posicion.sum() >= 3:
        posiciones = alinear_procrustes(posiciones, inicial, con_posicion)
    return posiciones
```

6. **Leyenda con muchas comunidades o países.** A 85 mm, el bloque «Comunidad» con más de 8 entradas (por ejemplo,
   `color_por = "pais"`) puede salirse del alto fijo de la leyenda (`ALTO_LEYENDA_ESTRECHA_MM = 44`). Habría que
   calcular el alto a partir del número de entradas. A 85 mm también queda un hueco entre los bloques de arriba y el
   de presencia cuando los textos son cortos.
7. **Nombres de revista en la web.** Pueden rozarse con los rótulos de autores (se aceptó para esta versión; en
   impresión la colocación determinista los separa).
8. **Tiempo de las figuras impresas.** La colocación determinista de rótulos tarda 10–25 s por vista; las figuras
   A–F, unos 6 minutos. Se podría vectorizar más `colocar_rotulos` o limitar las iteraciones según el número de rótulos.
9. **PNG del botón de Plotly.** Sale a 1417 px × 3 = 4252 px de ancho (180 mm a 600 dpi), con el alto de la figura en
   pantalla. No hay opción de 85 mm en la web, que sí tiene la exportación por matplotlib.
10. **Esqueleto FDR/Holm.** Siguen como opciones. Con FDR el esqueleto es sobre todo árbol: 2.167 aristas
    significativas y 3.523 del árbol. Con Holm no queda ninguna arista significativa. Si se quiere un esqueleto
    corregido y legible, probar α = 0,1 con FDR o el filtro de disparidad.
11. **Código sin usar.** `components/data_processing_networks.py` y `components/visualization_networks.py` (grafo
    bimodal de la antigua página Redes): decidir si se borran.
12. **Versionado.** `espacio_autores/dibujo/vista.py`, `dibujo/rotulos.py`, los tests del espacio y `ejemplos/` no
    están en git, así que el HEAD actual no puede importar `dibujo/figuras.py`. Cuando se decida versionar, entran
    juntos.
13. **Fig. C (cuatro columnas a 180 mm).** Los paneles quedan muy pequeños. El rótulo de la revista seleccionada no se
    desplaza dentro del panel, así que en el borde derecho se corta («La Gaceta Literaria · 288 ex…» en su panel de
    traducciones). Opciones: dos columnas (revista y traducciones en filas) o recortar el rótulo al ancho del panel.
14. **Reproducibilidad de las sesiones de la web.** Hoy solo es reproducible el espacio de autores, y por la vía del
    CLI (config + corpus + mapa dan figuras idénticas). El estado de Inicio, Dashboard, Mapas y el espacio en la web se
    pierde al cerrar. Opciones, por orden:
    - **A. Exportar la vista del espacio como `config.toml`.** Un botón junto a «Descargar» que traduce los widgets
      (criterio, valor, rango, modo, presencia N/P, título, ancho…) a la config que reproduce la figura con
      `figuras_publicacion.py vista`. Test: la figura del CLI es idéntica a la exportada en la web.
    - **C. Paquete de análisis ZIP**, para restaurar la web entera. Contenido:
      - `manifiesto.json`: versión del esquema, commit, versiones de los paquetes, huella del corpus;
      - `sesion.json`: widgets de las tres páginas por clave versionada, más las ediciones manuales de Mapas
        (`asignaciones_pais_revista`, `regiones_corpus_personalizado`);
      - los CSV cargados, o una referencia con hash a `data/models/`;
      - la carpeta del mapa (posiciones exactas sin recalcular);
      - las configs de la opción A.

      Se sube en Inicio; los valores se vuelcan en `st.session_state` antes de dibujar los widgets. Riesgos:
      - el `file_uploader` no se puede rellenar, así que los datos tienen que ir dentro del ZIP;
      - si las claves de los widgets cambian de nombre, hace falta una tabla de equivalencias por versión del esquema;
      - las opciones que dependen de los datos pueden no existir al restaurar.

      Hacerlo por fases (espacio de autores, después Mapas, después Dashboard), con un test de exportar, importar y
      comparar.
    - **Enlaces con parámetros** (`st.query_params`, p. ej. `?criterio=revista&valor=Alpha&rango=1906-1910`): para
      compartir una vista en el despliegue, solo con datos de ejemplo.
15. **CI.** No hay integración continua; la suite (`pytest`, unos 75 s) solo se corre a mano.
