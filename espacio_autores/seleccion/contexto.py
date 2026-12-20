# -*- coding: utf-8 -*-
"""
Contexto común de todas las selecciones: el mapa guardado (posiciones
fijas) más el corpus de textos. Lo construyen igual el CLI y la página web,
así que una misma selección da el mismo resultado en ambos.

Funciones puras, sin `st.*`.
"""
import os
from functools import cached_property

import numpy as np
import pandas as pd

from espacio_autores.datos import TIPOS_TEXTO, tipos_para_proximidad
from espacio_autores.dibujo.estilo import GRIS_OTROS, OKABE_ITO
from espacio_autores.mapa.construir import POSICION_LAYOUT, textos_en_rango
from espacio_autores.mapa.proximidad import matriz_presencia, pesos_newman

# Nombres de comunidad opcionales, en la carpeta del mapa: {1: "Vanguardia", "C2": "Modernismo"}.
ARCHIVO_NOMBRES_COMUNIDADES = "comunidades.yaml"
# Disco de autores exclusivos alrededor de su revista (espiral de Vogel, sin rejilla).
ANGULO_AUREO = np.pi * (3 - np.sqrt(5))
PASO_DISCO = 0.011


def leer_nombres_comunidades(ruta):
    """
    Lee `comunidades.yaml` (id -> nombre). Los id son los que muestra el mapa
    (1, 2, ... o "C1", "C2", ...). Devuelve {comunidad interna (0, 1, ...): nombre}.
    """
    if not ruta or not os.path.exists(ruta):
        return {}
    import yaml
    with open(ruta, encoding="utf-8") as archivo:
        datos = yaml.safe_load(archivo) or {}
    if not isinstance(datos, dict):
        raise ValueError(f"{ruta}: se esperaba un diccionario id -> nombre")
    nombres = {}
    for clave, nombre in datos.items():
        texto = str(clave).strip().upper().removeprefix("C")
        if not texto.isdigit() or int(texto) < 1:
            raise ValueError(f"{ruta}: id de comunidad no válido: {clave!r} (usa 1, 2, ... o C1, C2, ...)")
        nombres[int(texto) - 1] = str(nombre).strip()
    return nombres

# Filtro por tipo de texto que aceptan todos los criterios.
FILTROS_TIPO = {
    "todos": TIPOS_TEXTO,
    "original": ("original",),
    "traduccion": ("traduccion",),
}


def tipos_de_filtro(filtro):
    if filtro not in FILTROS_TIPO:
        raise ValueError(f"Filtro de tipo desconocido: {filtro!r}. Opciones: {tuple(FILTROS_TIPO)}")
    return FILTROS_TIPO[filtro]


class Contexto:
    """
    Args:
        mapa (ResultadoMapa): mapa cargado con `cargar_mapa` (nunca se recalcula).
        corpus (pd.DataFrame): salida de `preparar_corpus`.
        config (dict): configuración completa.
        mediacion_traductores (pd.DataFrame): opcional; traductores marcados
            como "Revista o redacción" se excluyen de los candidatos a mediador.
        nombres_pais (dict): opcional; ISO3 -> nombre, para títulos y leyendas.
    """

    def __init__(self, mapa, corpus, config, mediacion_traductores=None, nombres_pais=None, nombres_comunidades=None):
        self.nombres_pais = nombres_pais or {}
        self.mapa = mapa
        self.corpus = corpus
        self.config = config
        self.mediacion_traductores = mediacion_traductores
        self.coordenadas = mapa.coordenadas.set_index("autor", drop=False)
        self.aristas = mapa.aristas
        self.exclusivos = mapa.exclusivos
        self.nombres_comunidades_usuario = nombres_comunidades or {}
        # Mapa de un periodo (modo de rango "periodo"): (año inicial, año final); None = mapa global.
        rango = mapa.informe.get("rango")
        self.rango_mapa = (int(rango[0]), int(rango[1])) if rango else None

    @cached_property
    def comunidades(self):
        return sorted(int(c) for c in self.coordenadas["comunidad"].unique())

    @cached_property
    def colores_comunidad(self):
        """
        Color por id de comunidad (C1 = primer color, …), no por orden entre las
        presentes: en un mapa de periodo, alineado con el global, una comunidad
        conserva el color que tiene en el mapa global aunque falten otras.
        """
        return {c: OKABE_ITO[c] if 0 <= c < len(OKABE_ITO) else GRIS_OTROS for c in self.comunidades}

    @cached_property
    def revistas_por_comunidad(self):
        """comunidad -> revistas ordenadas por nº de autores (del layout) de esa comunidad que publican en ellas."""
        layout = self.coordenadas[self.coordenadas["posicion"] == POSICION_LAYOUT]
        pares = self.corpus[self.corpus["autor"].isin(layout.index)].drop_duplicates(["autor", "revista"])
        pares = pares.assign(comunidad=pares["autor"].map(layout["comunidad"]).astype(int))
        conteo = pares.groupby(["comunidad", "revista"]).size().rename("autores").reset_index()
        conteo = conteo.sort_values(["comunidad", "autores", "revista"], ascending=[True, False, True], kind="mergesort")
        return {int(c): list(g["revista"]) for c, g in conteo.groupby("comunidad")}

    @cached_property
    def nombres_comunidad(self):
        """
        'C1 (Alpha, Trofeos, …)': las 2–3 revistas con más autores de la
        comunidad (la tercera solo si el nombre no queda largo), con '…' si la
        comunidad tiene más revistas. `comunidades.yaml` los sustituye.
        """
        nombres = {}
        for comunidad in self.comunidades:
            if comunidad in self.nombres_comunidades_usuario:
                nombres[comunidad] = self.nombres_comunidades_usuario[comunidad]
                continue
            revistas = self.revistas_por_comunidad.get(comunidad, [])
            elegidas = revistas[:2]
            if len(revistas) > 2 and len(", ".join(revistas[:3])) <= 45:
                elegidas = revistas[:3]
            resto = ", …" if len(revistas) > len(elegidas) else ""
            nombres[comunidad] = f"C{comunidad + 1} ({', '.join(elegidas)}{resto})" if elegidas else f"C{comunidad + 1}"
        return nombres

    @cached_property
    def revistas(self):
        """Una fila por revista: años, país, ciudad, textos por tipo. Ordenada por año de inicio."""
        agrupado = self.corpus.groupby("revista")
        tabla = pd.DataFrame({
            "anio_min": agrupado["anio"].min(),
            "anio_max": agrupado["anio"].max(),
            "pais_revista": agrupado["pais_revista"].agg(lambda s: s.dropna().mode().iloc[0] if s.notna().any() else None),
            "ciudad_revista": agrupado["ciudad_revista"].agg(lambda s: s.dropna().mode().iloc[0] if s.notna().any() else None),
            "textos": agrupado.size(),
        })
        tipos = self.corpus.pivot_table(index="revista", columns="tipo_texto", values="autor", aggfunc="size", fill_value=0)
        for tipo in TIPOS_TEXTO:
            tabla[f"textos_{tipo}"] = tipos[tipo] if tipo in tipos.columns else 0
        tabla.index.name = "revista"
        return tabla.reset_index().sort_values(["anio_min", "revista"], kind="mergesort").reset_index(drop=True)

    @cached_property
    def autores_layout(self):
        return self.coordenadas.loc[self.coordenadas["posicion"] == POSICION_LAYOUT, "autor"].tolist()

    @cached_property
    def presencia_layout(self):
        """Matriz autores del layout × unidades, con los mismos tipos y unidad que el mapa."""
        cfg = self.config["mapa"]
        tipos = tipos_para_proximidad(cfg["textos_proximidad"])
        presencia, _ = matriz_presencia(self.corpus[self.corpus["tipo_texto"].isin(tipos)], self.autores_layout, cfg["unidad"])
        return presencia.tocsr()

    def proximidad_a_conjunto(self, autores_destino):
        """
        Proximidad (misma medida que el mapa) de cada autor del layout a cada
        autor de `autores_destino`. Devuelve una matriz densa
        (len(autores_layout) × len(destino presentes en el layout)) y la lista de destinos usados.
        """
        indice = {a: k for k, a in enumerate(self.autores_layout)}
        destino = [a for a in autores_destino if a in indice]
        if not destino:
            return np.zeros((len(self.autores_layout), 0)), destino
        presencia = self.presencia_layout
        filas_destino = presencia[[indice[a] for a in destino]]
        comunes = (presencia @ filas_destino.T).toarray()
        n_unidades = np.asarray(presencia.sum(axis=1)).ravel()
        n_i, n_j = n_unidades[:, None], n_unidades[[indice[a] for a in destino]][None, :]
        medida = self.config["mapa"]["medida"]
        with np.errstate(divide="ignore", invalid="ignore"):
            if medida == "newman":
                ponderada = presencia @ (presencia[[indice[a] for a in destino]].multiply(pesos_newman(presencia)[None, :])).T
                proximidad = np.asarray(ponderada.toarray())
            elif medida == "min_condicional":
                proximidad = comunes / np.maximum(n_i, n_j)
            elif medida == "jaccard":
                proximidad = comunes / (n_i + n_j - comunes)
            else:
                proximidad = comunes / np.sqrt(n_i * n_j)
        return np.nan_to_num(proximidad), destino

    @cached_property
    def revistas_por_autor(self):
        """autor -> 'Revista A (12); Revista B (3); …' (las 3 con más textos), para tooltips y tablas."""
        conteo = (self.corpus.groupby(["autor", "revista"]).size().rename("n").reset_index()
                  .sort_values(["autor", "n", "revista"], ascending=[True, False, True], kind="mergesort"))
        primeras = conteo.groupby("autor").head(3)
        texto = primeras.groupby("autor").apply(lambda g: "; ".join(f"{r} ({k})" for r, k in zip(g["revista"], g["n"])), include_groups=False)
        resto = conteo.groupby("autor").size() - primeras.groupby("autor").size()
        return texto + resto.map(lambda k: f"; … y {k} más" if k > 0 else "")

    @cached_property
    def capa_revistas(self):
        """
        Las revistas sobre el mapa de autores (las revistas no son nodos: son
        las unidades que definen la proximidad). Una fila por revista con:

        - x, y: centro de gravedad de sus autores del layout, ponderado por sus textos en ella;
        - autores_mapa, textos_mapa: autores del layout con textos en ella y esos textos;
        - dispersion: distancia media (ponderada) de esos autores al centro. Si es
          grande, el centro cae entre grupos alejados y no representa a la revista;
        - anio_min, anio_max.

        Índice = revista; orden alfabético.
        """
        posicion = self.coordenadas.loc[self.coordenadas["posicion"] == POSICION_LAYOUT, ["x", "y"]]
        presentes = self.corpus[self.corpus["autor"].isin(posicion.index)]
        pesos = presentes.groupby(["revista", "autor"]).size().rename("w").reset_index().join(posicion, on="autor")
        pesos["wx"], pesos["wy"] = pesos["w"] * pesos["x"], pesos["w"] * pesos["y"]
        suma = pesos.groupby("revista")[["w", "wx", "wy"]].sum()
        capa = pd.DataFrame({"x": suma["wx"] / suma["w"], "y": suma["wy"] / suma["w"]})
        pesos = pesos.join(capa, on="revista", rsuffix="_centro")
        pesos["wd"] = pesos["w"] * np.hypot(pesos["x"] - pesos["x_centro"], pesos["y"] - pesos["y_centro"])
        agrupado = pesos.groupby("revista")
        capa["autores_mapa"] = agrupado["autor"].nunique()
        capa["textos_mapa"] = suma["w"].astype(int)
        capa["dispersion"] = agrupado["wd"].sum() / suma["w"]
        anios = self.corpus.groupby("revista")["anio"]
        capa["anio_min"], capa["anio_max"] = anios.min(), anios.max()
        capa["exclusivos"] = self.exclusivos.groupby("revista").size().reindex(capa.index).fillna(0).astype(int) \
            if len(self.exclusivos) else 0
        capa.index.name = "revista"
        return capa.sort_index()

    def exclusivos_de(self, revista, rango=None):
        """
        Autores exclusivos de `revista` (todos sus textos de proximidad en ella),
        ordenados por nº de textos; con `rango`, solo los que tienen textos en
        esos años, con sus textos del rango.
        """
        tabla = self.exclusivos[self.exclusivos["revista"] == revista].copy()
        if rango and not tabla.empty:
            textos = self.corpus[(self.corpus["revista"] == revista) & textos_en_rango(self.corpus, rango)]
            en_rango = textos[textos["autor"].isin(tabla["autor"])].groupby("autor").size()
            tabla = tabla[tabla["autor"].isin(en_rango.index)].assign(textos=lambda d: d["autor"].map(en_rango).astype(int))
        tabla = tabla.sort_values(["textos", "autor"], ascending=[False, True], kind="mergesort")
        return tabla.reset_index(drop=True)

    def disco_exclusivos(self, revista, rango=None):
        """
        Posiciones de los exclusivos de `revista` en un disco compacto alrededor
        de su cuadrado (espiral de Vogel: los de más textos en el centro). Solo
        para dibujar; no forman parte del mapa.
        """
        tabla = self.exclusivos_de(revista, rango)
        if tabla.empty or revista not in self.capa_revistas.index:
            return tabla.assign(x=pd.Series(dtype=float), y=pd.Series(dtype=float))
        k = np.arange(len(tabla))
        radio = PASO_DISCO * np.sqrt(k + 0.5)
        angulo = k * ANGULO_AUREO
        centro = self.capa_revistas.loc[revista]
        return tabla.assign(x=centro["x"] + radio * np.cos(angulo), y=centro["y"] + radio * np.sin(angulo))

    @cached_property
    def autores_compartidos(self):
        """Matriz revista × revista con el nº de autores que publican en ambas (cualquier tipo de texto)."""
        pares = self.corpus[["autor", "revista"]].drop_duplicates()
        incidencia = pd.crosstab(pares["autor"], pares["revista"])
        compartidos = incidencia.T @ incidencia
        np.fill_diagonal(compartidos.values, 0)
        return compartidos

    def revistas_cercanas(self, revista, n=5):
        """
        Las `n` revistas con más autores en común con `revista`. Empates: por
        proporción de autores compartidos (Jaccard); si persisten, entran todas
        las empatadas en el último puesto (puede haber más de `n`).
        """
        if revista not in self.autores_compartidos.index or n <= 0:
            return []
        compartidos = self.autores_compartidos[revista].drop(revista)
        compartidos = compartidos[compartidos > 0]
        autores = self.corpus.groupby("revista")["autor"].nunique()
        jaccard = compartidos / (autores[compartidos.index] + autores[revista] - compartidos)
        tabla = pd.DataFrame({"c": compartidos, "j": jaccard.round(9)})
        tabla = tabla.sort_values(["c", "j"], ascending=False, kind="mergesort")
        if len(tabla) <= n:
            return list(tabla.index)
        ultimo = tuple(tabla.iloc[n - 1])
        return list(tabla.index[:n]) + [r for r, fila in tabla.iloc[n:].iterrows() if tuple(fila) == ultimo]

    def revistas_activas(self, rango):
        """Revistas con algún texto en el rango de años."""
        return set(self.corpus.loc[textos_en_rango(self.corpus, rango), "revista"])

    @cached_property
    def centros_revistas(self):
        """Centro de gravedad de cada revista: media de sus autores del layout, ponderada por textos."""
        return self.capa_revistas[["x", "y"]]
