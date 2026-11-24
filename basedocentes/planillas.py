"""Libros de asistencia individuales: un Word por docente y por año."""
import datetime
from pathlib import Path

from . import documentos, historial, instituciones

PLANTILLA_LIBRO = str(
    Path(__file__).resolve().parent.parent / "plantillas" / "libro_asistencia.docx")


def generar_libros(con, anio: int, carpeta: str, plantilla: str = PLANTILLA_LIBRO,
                   institucion_id: int | None = None, ids: list[int] | None = None,
                   progreso=None, cancelado=None) -> documentos.ResultadoLote:
    """Un libro por docente en `carpeta`: los de `ids` (los que se eligieron a mano) o,
    si no se indican, todos los que estuvieron en actividad ese año."""
    fecha = datetime.date(anio, 1, 1)
    if ids is None:
        filas = historial.activos_en(con, anio)
    else:
        filas = sorted(con.execute(
            f"SELECT * FROM docente WHERE id IN ({', '.join('?' * len(ids))})", list(ids)
        ).fetchall(), key=lambda f: f["busqueda"])
    return documentos.lote(filas, plantilla, carpeta,
                           lambda d: documentos.contexto(
                               d, instituciones.para_docente(con, d, institucion_id), None, fecha),
                           progreso=progreso, cancelado=cancelado)
