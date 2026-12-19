# -*- coding: utf-8 -*-
"""
Contexto común de todas las selecciones: el mapa guardado (posiciones
fijas) más el corpus de textos. Lo construyen igual el CLI y la página web,
así que una misma selección da el mismo resultado en ambos.

Funciones puras, sin `st.*`.
"""
from functools import cached_property

import numpy as np
import pandas as pd

from espacio_autores.datos import TIPOS_TEXTO, tipos_para_proximidad
from espacio_autores.dibujo.estilo import colores_por_grupo
from espacio_autores.mapa.construir import POSICION_LAYOUT
from espacio_autores.mapa.proximidad import matriz_presencia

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

    def __init__(self, mapa, corpus, config, mediacion_traductores=None, nombres_pais=None):
        self.nombres_pais = nombres_pais or {}
        self.mapa = mapa
        self.corpus = corpus
        self.config = config
        self.mediacion_traductores = mediacion_traductores
        self.coordenadas = mapa.coordenadas.set_index("autor", drop=False)
        self.aristas = mapa.aristas

    @cached_property
    def comunidades(self):
        return sorted(int(c) for c in self.coordenadas["comunidad"].unique())

    @cached_property
    def colores_comunidad(self):
        return colores_por_grupo(self.comunidades)

    @cached_property
    def nombres_comunidad(self):
        """'C1 · Revista principal' para cada comunidad (de `describir_comunidades`)."""
        nombres = {c: f"C{c + 1}" for c in self.comunidades}
        for fila in self.mapa.informe.get("comunidades", []):
            principales = fila.get("revistas_principales") or []
            if principales:
                revista = principales[0].rsplit(" (", 1)[0]
                nombres[int(fila["comunidad"])] = f"C{int(fila['comunidad']) + 1} · {revista}"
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
            if medida == "min_condicional":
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
        capa.index.name = "revista"
        return capa.sort_index()

    @cached_property
    def centros_revistas(self):
        """Centro de gravedad de cada revista: media de sus autores del layout, ponderada por textos."""
        return self.capa_revistas[["x", "y"]]
