"""Libros de asistencia individuales: un Word por docente y por año."""
import datetime
from pathlib import Path

from . import documentos, historial

PLANTILLA_LIBRO = str(
    Path(__file__).resolve().parent.parent / "plantillas" / "libro_asistencia.docx")


def generar_libros(con, anio: int, carpeta: str,
                   plantilla: str = PLANTILLA_LIBRO) -> documentos.ResultadoLote:
    """Un libro por cada docente en actividad ese año, en `carpeta`."""
    inst = con.execute("SELECT * FROM institucion").fetchone()
    fecha = datetime.date(anio, 1, 1)
    return documentos.lote(historial.activos_en(con, anio), plantilla, carpeta,
                           lambda d: documentos.contexto(d, inst, None, fecha))
