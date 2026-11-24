"""Libros de asistencia individuales: un Word por docente y por año."""
import datetime
from pathlib import Path

from . import documentos, historial, instituciones

PLANTILLA_LIBRO = str(
    Path(__file__).resolve().parent.parent / "plantillas" / "libro_asistencia.docx")


def generar_libros(con, anio: int, carpeta: str, plantilla: str = PLANTILLA_LIBRO,
                   institucion_id: int | None = None) -> documentos.ResultadoLote:
    """Un libro por cada docente en actividad ese año, en `carpeta`."""
    fecha = datetime.date(anio, 1, 1)
    return documentos.lote(historial.activos_en(con, anio), plantilla, carpeta,
                           lambda d: documentos.contexto(
                               d, instituciones.para_docente(con, d, institucion_id), None, fecha))
