# Validación del mapa de fondo

- Textos: 33487 (original: 8926, traduccion: 1937, reproduccion: 0, desconocido: 22624).
- Proximidad: `newman` sobre `revista`, con textos `no_traducciones`; mínimo 2 textos; autores exclusivos (una sola revista) fuera del layout; layout `fruchterman_reingold` (3000 iteraciones, semilla 42).
- Textos de la proyección: originales y textos sin clasificar (y reproducciones); quedan fuera solo las traducciones identificadas.
- Esqueleto: `sdsm`, α = 0.05, corrección `ninguna`. El esqueleto es un recurso de visualización; comunidades y métricas se calculan sobre la proyección ponderada completa.
- Comunidades: `leiden` sobre la red `proximidad`, resolución 0.75.
- Autores: 7425 en el corpus; 1250 en el layout; 1918 exclusivos de una revista; 198 colocados por traducción; 5977 fuera del mapa (solo en tablas).

## Esqueleto

| Método | α | Corrección | Aristas del método | Componentes | Del árbol (por empates) | Aristas | Grado medio | Q | Comunidades | Tamaños |
|---|---|---|---|---|---|---|---|---|---|---|
| sdsm | 0.01 | ninguna | 5813 | 241 | 447 (207) | 6260 | 10.016 | 0.4578 | 3 | 523, 371, 356 |
| sdsm (principal) | 0.05 | ninguna | 12556 | 64 | 179 (116) | 12735 | 20.376 | 0.4578 | 3 | 523, 371, 356 |
| sdsm | 0.1 | ninguna | 21609 | 27 | 133 (107) | 21742 | 34.787 | 0.4578 | 3 | 523, 371, 356 |
| sdsm | 0.05 | fdr | 2167 | 649 | 3523 (2875) | 5690 | 9.104 | 0.4578 | 3 | 523, 371, 356 |
| sdsm | 0.05 | holm | 0 | 1250 | 5728 (4479) | 5728 | 9.165 | 0.4578 | 3 | 523, 371, 356 |
| disparidad | 0.05 | ninguna | 6047 | 519 | 4155 (3637) | 10202 | 16.323 | 0.4578 | 3 | 523, 371, 356 |

Si el esqueleto del método queda desconectado, se le añade la unión de todos los árboles de expansión máxima de la proyección ponderada que unen sus componentes (entre parejas empatadas no se elige: entran todas; la columna «por empates» cuenta las que sobran respecto de un único árbol). Nunca se desempata por orden de aparición.

El esqueleto solo cambia el layout; las comunidades se calculan sobre la red `proximidad`, que no depende del esqueleto.

## Resolución de Leiden

| Resolución | Comunidades | Q | Tamaños |
|---|---|---|---|
| 0.5 | 2 | 0.383 | 712, 538 |
| 0.75 | 3 | 0.458 | 523, 371, 356 |
| 1.0 | 4 | 0.458 | 500, 359, 356, 35 |
| 1.25 | 6 | 0.443 | 308, 302, 261, 205, 121, 53 |
| 1.5 | 6 | 0.441 | 296, 288, 254, 209, 141, 62 |
| 1.75 | 12 | 0.386 | 217, 166, 161, 146, 144, 112, 102, 86, 55, 35 |
| 2.0 | 14 | 0.376 | 195, 162, 154, 138, 114, 114, 100, 90, 67, 55 |

## Comunidades (sdsm, α = 0.05, ninguna)

| Comunidad | Autores | País principal | Década mediana | Revistas principales (textos) |
|---|---|---|---|---|
| C1 | 523 | ESP | 1920 | La Gaceta Literaria (1944); Martín Fierro (772); Revista de Avance (729) |
| C2 | 371 | COL | 1900 | Sábado Revista Semanal (670); Alpha (466); Hispania (359) |
| C3 | 356 | ESP | 1890 | Revista Azul (720); Gente Vieja (573); Germinal (342) |

## Solo no-traducciones frente a todos los textos

- Autores comunes en el layout: 1250 (solo en el mapa por defecto: 0; solo con todos los textos: 156).
- NMI entre comunidades: 0.894 (1 = idénticas).
- Disparidad de Procrustes entre posiciones: 0.16 (0 = misma forma tras rotar/escalar; 1 = sin relación).
- Figura: `validacion_comparacion_textos.png`.
