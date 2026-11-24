"""Eventos (jornadas), asistencia y emisión de constancias en lote."""
import datetime
from pathlib import Path

from . import documentos, instituciones

PLANTILLA_CONSTANCIA = str(
    Path(__file__).resolve().parent.parent / "plantillas" / "constancia_jornada.docx")


ResultadoLote = documentos.ResultadoLote


def crear(con, titulo: str, fecha: str, horas: int = 4) -> int:
    cur = con.execute("INSERT INTO evento (titulo, fecha, horas) VALUES (?, ?, ?)",
                      (titulo.strip(), fecha, horas))
    con.commit()
    return cur.lastrowid


def marcar_presentes(con, evento_id: int, docente_ids: list[int]) -> None:
    """Reemplaza la lista de presentes del evento."""
    con.execute("DELETE FROM asistencia WHERE evento_id = ?", (evento_id,))
    con.executemany("INSERT INTO asistencia (evento_id, docente_id) VALUES (?, ?)",
                    [(evento_id, i) for i in dict.fromkeys(docente_ids)])
    con.commit()


def presentes(con, evento_id: int) -> list[int]:
    return [r[0] for r in con.execute(
        "SELECT docente_id FROM asistencia WHERE evento_id = ?", (evento_id,))]


def _nombre_archivo(apellido: str, nombre: str) -> str:
    return documentos.nombre_archivo(apellido, nombre)


def emitir_constancias(con, evento_id: int, carpeta: str, firma: str | None,
                       plantilla: str = PLANTILLA_CONSTANCIA,
                       institucion_id: int | None = None,
                       turno: str | None = None, formato: str = "docx",
                       progreso=None, cancelado=None) -> ResultadoLote:
    """Una constancia por presente. Si un archivo falla, se informa y el lote sigue."""
    evento = con.execute("SELECT * FROM evento WHERE id = ?", (evento_id,)).fetchone()
    fecha = datetime.date.fromisoformat(evento["fecha"])
    filas = con.execute(
        "SELECT d.* FROM docente d JOIN asistencia a ON a.docente_id = d.id "
        "WHERE a.evento_id = ? ORDER BY d.busqueda", (evento_id,)).fetchall()
    return documentos.lote(
        filas, plantilla, carpeta,
        lambda d: documentos.contexto(
            d, instituciones.para_docente(con, d, institucion_id), evento, fecha, turno),
        firma, formato=formato, progreso=progreso, cancelado=cancelado)
