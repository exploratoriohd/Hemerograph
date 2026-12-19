# -*- coding: utf-8 -*-
"""
Corpus sintético CON estructura, para probar el mapa y las figuras.

Modelo: `n_comunidades` "círculos" literarios, cada uno con un país y una
época. Cada revista pertenece a un círculo (país y años de fundación cerca
de los suyos); cada autor tiene un círculo y publica sobre todo en sus
revistas, con un pequeño grupo de mediadores que reparte sus textos entre
varios. Las traducciones son de autores extranjeros que solo aparecen
traducidos, con traductor y lengua original. Algunas revistas no registran
si un texto es traducción (-> `desconocido`).

El resultado tiene el mismo esquema que el CSV normalizado de la página
Inicio (columnas de `components/esquema.CORE_COLUMNS` + `PaisOrigen`).
"""
import numpy as np
import pandas as pd

PAISES_CIRCULOS = [
    ("Colombia", "COL", "Bogotá"), ("España", "ESP", "Madrid"), ("Argentina", "ARG", "Buenos Aires"),
    ("México", "MEX", "Ciudad de México"), ("Cuba", "CUB", "La Habana"), ("Perú", "PER", "Lima"),
    ("Chile", "CHL", "Santiago"), ("Uruguay", "URY", "Montevideo"),
]
PAISES_EXTRANJEROS = [
    ("Francia", "Francés"), ("Alemania", "Alemán"), ("Reino Unido", "Inglés"),
    ("Italia", "Italiano"), ("Rusia", "Ruso"), ("Estados Unidos", "Inglés"), ("Portugal", "Portugués"),
]
_SILABAS = ["ra", "mi", "lo", "sa", "te", "ve", "con", "dor", "mar", "lu", "ben", "gar", "cia", "nez", "rre", "ta",
            "ño", "val", "des", "ri", "ca", "mon", "tal", "ber", "go", "fer", "na", "ro", "si", "qui"]


def _nombre(generador, usados):
    while True:
        apellido = "".join(generador.choice(_SILABAS, size=generador.integers(2, 4))).capitalize()
        nombre = "".join(generador.choice(_SILABAS, size=2)).capitalize()
        completo = f"{apellido}, {nombre}"
        if completo not in usados:
            usados.add(completo)
            return completo


def _nombre_revista(generador, usados):
    while True:
        nombre = "Revista " + "".join(generador.choice(_SILABAS, size=generador.integers(2, 4))).capitalize()
        if nombre not in usados:
            usados.add(nombre)
            return nombre


def _elegir(generador, revistas):
    """Una revista al azar, con probabilidad proporcional a su peso (tamaño)."""
    pesos = revistas["peso"].to_numpy()
    return revistas.iloc[generador.choice(len(revistas), p=pesos / pesos.sum())]


def generar_corpus_sintetico(n_revistas=30, n_autores=3000, n_comunidades=6, semilla=7,
                             prop_mediadores=0.04, prop_traducidos=0.12, prop_desconocido_revistas=0.2):
    """
    Returns:
        tuple: (corpus normalizado, catálogo de revistas con país/ciudad/años)
    """
    generador = np.random.default_rng(semilla)
    usados = set()
    anio_base, anio_fin = 1880, 1945
    epocas = np.linspace(anio_base + 8, anio_fin - 10, n_comunidades).round().astype(int)
    circulos = [PAISES_CIRCULOS[k % len(PAISES_CIRCULOS)] for k in range(n_comunidades)]

    # --- Revistas ---
    revistas = []
    for r in range(n_revistas):
        c = r % n_comunidades
        pais, iso, ciudad = circulos[c]
        if generador.random() < 0.15:  # algunas revistas fuera del país de su círculo
            pais, iso, ciudad = PAISES_CIRCULOS[generador.integers(len(PAISES_CIRCULOS))]
        inicio = int(np.clip(epocas[c] + generador.normal(0, 6), anio_base, anio_fin - 2))
        fin = int(min(anio_fin, inicio + generador.integers(2, 16)))
        revistas.append({
            "Revista": _nombre_revista(generador, usados), "circulo": c, "Ciudad": ciudad,
            "PaisRevista_ISO3": iso, "anio_inicio": inicio, "anio_fin": fin,
            "registra_traduccion": generador.random() > prop_desconocido_revistas,
            "peso": generador.pareto(1.5) + 1,
        })
    tabla_revistas = pd.DataFrame(revistas)

    # --- Autores locales ---
    n_traducidos = int(n_autores * prop_traducidos)
    n_locales = n_autores - n_traducidos
    filas = []
    traductores = []
    for a in range(n_locales):
        c = int(generador.integers(n_comunidades))
        nombre = _nombre(generador, usados)
        pais = circulos[c][0] if generador.random() < 0.8 else PAISES_CIRCULOS[generador.integers(len(PAISES_CIRCULOS))][0]
        mediador = generador.random() < prop_mediadores
        n_textos = int(min(1 + generador.pareto(1.3) * 2, 250))
        inicio = int(np.clip(epocas[c] + generador.normal(0, 8), anio_base, anio_fin - 1))
        duracion = int(generador.integers(3, 30))
        propias = tabla_revistas[tabla_revistas["circulo"] == c]
        vecinas = tabla_revistas[tabla_revistas["circulo"].isin([(c - 1) % n_comunidades, (c + 1) % n_comunidades])]
        if generador.random() < 0.1:
            traductores.append(nombre)
        # Revistas candidatas por origen, preferentemente activas durante la carrera del autor.
        fuentes = {}
        for clave, fuente in (("todas", tabla_revistas), ("propias", propias), ("vecinas", vecinas)):
            fuente = fuente if not fuente.empty else tabla_revistas
            activas = fuente[(fuente["anio_fin"] >= inicio) & (fuente["anio_inicio"] <= inicio + duracion)]
            fuentes[clave] = activas if not activas.empty else fuente
        for _ in range(n_textos):
            u = generador.random()
            if mediador and u < 0.6:
                clave = "todas"
            elif u < 0.88:
                clave = "propias"
            elif u < 0.97:
                clave = "vecinas"
            else:
                clave = "todas"
            rev = _elegir(generador, fuentes[clave])
            lo, hi = max(rev["anio_inicio"], inicio), min(rev["anio_fin"], inicio + duracion)
            anio = int(generador.integers(lo, hi + 1)) if hi >= lo else int(generador.integers(rev["anio_inicio"], rev["anio_fin"] + 1))
            filas.append({"Colaborador": nombre, "Revista": rev["Revista"], "anio": anio, "PaisOrigen": pais,
                          "tipo": "original" if rev["registra_traduccion"] else "desconocido",
                          "Traductor": None, "Idioma Original": None, "circulo_verdadero": c})

    # --- Autores extranjeros (solo traducidos) ---
    traductores = traductores or ["Traductor, Anónimo"]
    for a in range(n_traducidos):
        nombre = _nombre(generador, usados)
        pais, lengua = PAISES_EXTRANJEROS[generador.integers(len(PAISES_EXTRANJEROS))]
        c = int(generador.integers(n_comunidades))  # el círculo que más lo traduce
        propias = tabla_revistas[tabla_revistas["circulo"] == c]
        for _ in range(int(min(1 + generador.pareto(1.6) * 2, 60))):
            fuente = propias if generador.random() < 0.75 else tabla_revistas
            rev = _elegir(generador, fuente)
            anio = int(generador.integers(rev["anio_inicio"], rev["anio_fin"] + 1))
            filas.append({"Colaborador": nombre, "Revista": rev["Revista"], "anio": anio, "PaisOrigen": pais,
                          "tipo": "traduccion" if rev["registra_traduccion"] else "desconocido",
                          "Traductor": generador.choice(traductores) if rev["registra_traduccion"] else None,
                          "Idioma Original": lengua, "circulo_verdadero": c})

    datos = pd.DataFrame(filas)
    mes = generador.integers(1, 13, size=len(datos))
    datos["Fecha Publicación"] = [f"{a:04d}-{m:02d}-01" for a, m in zip(datos["anio"], mes)]
    datos["Traducción"] = datos["tipo"].map({"original": "No", "traduccion": "Sí", "desconocido": None})
    datos["Título"] = [f"Texto {k}" for k in range(len(datos))]
    datos["Fascículo"] = (mes // 3 + 1).astype(str)
    datos["Tipología"] = generador.choice(["Poesía", "Prosa", "Ensayo", "Crítica"], size=len(datos))
    datos["Idioma"] = "Español"
    columnas = ["Colaborador", "Título", "Revista", "Fecha Publicación", "Fascículo", "Tipología",
                "Idioma", "Idioma Original", "Traducción", "Traductor", "PaisOrigen", "circulo_verdadero"]
    catalogo = tabla_revistas[["Revista", "Ciudad", "PaisRevista_ISO3", "anio_inicio", "anio_fin"]].copy()
    catalogo["fuente"] = "sintético"
    catalogo["circulo_verdadero"] = tabla_revistas["circulo"]
    return datos[columnas].reset_index(drop=True), catalogo
