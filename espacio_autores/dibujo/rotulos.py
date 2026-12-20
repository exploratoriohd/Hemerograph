# -*- coding: utf-8 -*-
"""
Colocación determinista de rótulos con línea guía (web e impresión): cada
rótulo parte a cierta distancia de su punto y se separa de los demás rótulos
y de obstáculos fijos (el cuadrado de la revista seleccionada) por repulsión
en píxeles. A diferencia de adjustText, no hay límite de tiempo: el resultado
no depende de la velocidad de la máquina.
"""
import numpy as np

DISTANCIA_ROTULO_PX = 34


def colocar_rotulos(anclas, cajas, obstaculos, distancia=DISTANCIA_ROTULO_PX, iteraciones=300, referencia=None, limites=None):
    """
    Posiciones (px) de los centros de los rótulos, por
    repulsión determinista: cada rótulo parte a `distancia` de su autor, en la
    dirección que lo aleja de `referencia` (por defecto, el centro del grupo), y se
    separa de los demás rótulos y de los obstáculos (cajas que no puede tocar,
    como el cuadrado de la revista seleccionada y su nombre).

    Args:
        anclas (np.ndarray): (n, 2) posiciones de los autores en px.
        cajas (list[tuple]): (ancho, alto) de cada rótulo.
        obstaculos (list[tuple]): (x0, y0, x1, y1) en px.
        distancia (float | np.ndarray): separación inicial entre autor y rótulo (una por rótulo, o común).
        limites (tuple): (x0, y0, x1, y1) en px; los rótulos no salen de esa caja.
    """
    n = len(anclas)
    if n == 0:
        return np.zeros((0, 2))
    anclas = np.asarray(anclas, dtype=float)
    tamanos = np.array(cajas, dtype=float).reshape(n, 2)
    referencia = anclas.mean(axis=0) if referencia is None else np.asarray(referencia, dtype=float)
    direccion = anclas - referencia
    norma = np.hypot(direccion[:, 0], direccion[:, 1])[:, None]
    direccion = np.where(norma > 1e-9, direccion / np.where(norma > 1e-9, norma, 1), np.array([1.0, 0.0]))
    distancia = np.broadcast_to(np.asarray(distancia, dtype=float), (n,))[:, None]
    centros = anclas + direccion * (distancia + tamanos / 2)
    obstaculos = np.array(obstaculos, dtype=float).reshape(-1, 4)
    indices = np.arange(n)
    # Rótulos pegados a un borde de `limites` en x (o en y): contra ese borde
    # no se pueden separar por ese eje, así que se separan por el otro.
    pegado = np.zeros((n, 2), dtype=bool)
    for _ in range(iteraciones):
        movido = False
        for i in range(n):
            # Rótulos que chocan con i (separación mínima de 2 px).
            solape = (tamanos[i] + tamanos) / 2 + 2 - np.abs(centros[i] - centros)
            choque = (solape > 0).all(axis=1)
            choque[i] = False
            if choque.any():
                js = indices[choque]
                relativo = solape[js] / (tamanos[i] + tamanos[js])
                eje = np.argmin(relativo, axis=1)   # separar por el eje más barato…
                bloqueado = pegado[i][eje] | pegado[js, eje]   # …salvo si uno de los dos está contra el borde en ese eje
                eje = np.where(bloqueado & ~(pegado[i][1 - eje] | pegado[js, 1 - eje]), 1 - eje, eje)
                diferencia = centros[i, eje] - centros[js, eje]
                # Coincidencia exacta: un empate geométrico, no de datos; se resuelve por índice.
                signo = np.where(diferencia > 0, 1.0, np.where(diferencia < 0, -1.0, np.where(js > i, 1.0, -1.0)))
                empuje = signo * solape[js, eje] / 2
                for k in (0, 1):
                    en_eje = eje == k
                    centros[i, k] += empuje[en_eje].sum()
                    centros[js[en_eje], k] -= empuje[en_eje]
                movido = True
            if len(obstaculos):
                mitad = tamanos[i] / 2 + 2
                dentro = ((centros[i, 0] + mitad[0] > obstaculos[:, 0]) & (centros[i, 0] - mitad[0] < obstaculos[:, 2]) &
                          (centros[i, 1] + mitad[1] > obstaculos[:, 1]) & (centros[i, 1] - mitad[1] < obstaculos[:, 3]))
                for x0, y0, x1, y1 in obstaculos[dentro]:
                    salidas = np.array([x0 - mitad[0] - centros[i, 0], x1 + mitad[0] - centros[i, 0],
                                        y0 - mitad[1] - centros[i, 1], y1 + mitad[1] - centros[i, 1]])
                    k = int(np.argmin(np.abs(salidas)))
                    centros[i, k // 2] += salidas[k]
                    movido = True
            if limites is not None:
                mitad = tamanos[i] / 2
                recortado = np.clip(centros[i], np.array(limites[:2]) + mitad, np.array(limites[2:]) - mitad)
                pegado[i] = ~np.isclose(recortado, centros[i])
                if pegado[i].any():
                    centros[i] = recortado
                    movido = True
        if not movido:
            break
    if limites is not None:   # garantía final: ningún rótulo sale de la caja
        centros = np.clip(centros, np.array(limites[:2]) + tamanos / 2, np.array(limites[2:]) - tamanos / 2)
    return centros


def pares_solapados(centros, cajas, margen=0.0):
    """Pares (i, j) de rótulos cuyas cajas se tocan (para comprobar la colocación)."""
    tamanos = np.array(cajas, dtype=float).reshape(-1, 2)
    pares = []
    for i in range(len(centros)):
        for j in range(i + 1, len(centros)):
            if ((tamanos[i] + tamanos[j]) / 2 + margen - np.abs(np.asarray(centros[i]) - np.asarray(centros[j])) > 0).all():
                pares.append((i, j))
    return pares
