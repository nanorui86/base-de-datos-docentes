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
    """Deja como presentes a `docente_ids`. A quienes ya estaban se les conserva la marca de
    constancia emitida; solo se borra a quien ya no figura."""
    ids = list(dict.fromkeys(docente_ids))
    existentes = {r[0] for r in con.execute(
        "SELECT docente_id FROM asistencia WHERE evento_id = ?", (evento_id,))}
    con.executemany("DELETE FROM asistencia WHERE evento_id = ? AND docente_id = ?",
                    [(evento_id, i) for i in existentes - set(ids)])
    con.executemany("INSERT INTO asistencia (evento_id, docente_id) VALUES (?, ?)",
                    [(evento_id, i) for i in ids if i not in existentes])
    con.commit()


def presentes(con, evento_id: int) -> list[int]:
    return [r[0] for r in con.execute(
        "SELECT docente_id FROM asistencia WHERE evento_id = ?", (evento_id,))]


def emitidas(con, evento_id: int) -> dict[int, str]:
    """Docente -> cuándo se le emitió la constancia de esta jornada."""
    return {r[0]: r[1] for r in con.execute(
        "SELECT docente_id, emitida FROM asistencia WHERE evento_id = ? AND emitida IS NOT NULL",
        (evento_id,))}


def pendientes(con, evento_id: int) -> list[int]:
    """Presentes a quienes todavía no se les emitió la constancia."""
    return [r[0] for r in con.execute(
        "SELECT docente_id FROM asistencia WHERE evento_id = ? AND emitida IS NULL "
        "ORDER BY docente_id", (evento_id,))]


def _nombre_archivo(apellido: str, nombre: str) -> str:
    return documentos.nombre_archivo(apellido, nombre)


def emitir_constancias(con, evento_id: int, carpeta: str, firma: str | None,
                       plantilla: str = PLANTILLA_CONSTANCIA,
                       institucion_id: int | None = None,
                       turno: str | None = None, formato: str = "docx",
                       progreso=None, cancelado=None, reemitir: bool = False) -> ResultadoLote:
    """Una constancia por cada presente al que todavía no se le emitió (con `reemitir`, por
    todos). Cada una que queda guardada se marca como emitida; si un archivo falla se informa,
    el lote sigue y esa persona queda pendiente."""
    evento = con.execute("SELECT * FROM evento WHERE id = ?", (evento_id,)).fetchone()
    fecha = datetime.date.fromisoformat(evento["fecha"])
    filas = con.execute(
        "SELECT d.* FROM docente d JOIN asistencia a ON a.docente_id = d.id "
        "WHERE a.evento_id = ? " + ("" if reemitir else "AND a.emitida IS NULL ") +
        "ORDER BY d.busqueda", (evento_id,)).fetchall()

    def marcar(d):
        con.execute("UPDATE asistencia SET emitida = ? WHERE evento_id = ? AND docente_id = ?",
                    (datetime.datetime.now().isoformat(sep=" ", timespec="minutes"),
                     evento_id, d["id"]))
        con.commit()

    return documentos.lote(
        filas, plantilla, carpeta,
        lambda d: documentos.contexto(
            d, instituciones.para_docente(con, d, institucion_id), evento, fecha, turno),
        firma, formato=formato, progreso=progreso, cancelado=cancelado, al_generar=marcar)
