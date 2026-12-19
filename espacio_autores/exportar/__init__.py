# -*- coding: utf-8 -*-
"""
Guardado determinista de figuras: mismos datos y config -> archivos idénticos.

Se eliminan las marcas de tiempo y las versiones de software de los
metadatos de PDF, SVG y PNG. El CLI guarda en disco (`guardar_figura`) y la
web descarga en memoria (`figura_a_bytes`) con exactamente los mismos ajustes.
"""
import io
import os

FORMATOS = ("png", "svg", "pdf")


def _metadatos(formato):
    if formato not in FORMATOS:
        raise ValueError(f"Formato no admitido: {formato!r}. Opciones: {FORMATOS}")
    if formato == "pdf":
        return {"Creator": "hemerograph", "Producer": None, "CreationDate": None, "ModDate": None}
    if formato == "svg":
        return {"Creator": "hemerograph", "Date": None, "Format": None, "Type": None}
    return {"Software": "hemerograph"}


def figura_a_bytes(figura, formato="png", dpi=300):
    memoria = io.BytesIO()
    figura.savefig(memoria, format=formato, dpi=dpi, metadata=_metadatos(formato))
    return memoria.getvalue()


def guardar_figura(figura, ruta_sin_extension, formatos=FORMATOS, dpi=300):
    """
    Guarda `figura` en cada formato de `formatos`.

    Returns:
        list[str]: rutas escritas.
    """
    carpeta = os.path.dirname(ruta_sin_extension)
    if carpeta:
        os.makedirs(carpeta, exist_ok=True)
    rutas = []
    for formato in formatos:
        ruta = f"{ruta_sin_extension}.{formato}"
        with open(ruta, "wb") as archivo:
            archivo.write(figura_a_bytes(figura, formato, dpi))
        rutas.append(ruta)
    return rutas
