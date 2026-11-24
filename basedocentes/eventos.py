"""Eventos (jornadas), asistencia y emisión de constancias en lote."""
import datetime
import os
import re
from pathlib import Path
from typing import NamedTuple

from . import documentos

PLANTILLA_CONSTANCIA = str(
    Path(__file__).resolve().parent.parent / "plantillas" / "constancia_jornada.docx")


class ResultadoLote(NamedTuple):
    generados: list[str]
    fallidos: list[str]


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
    limpio = re.sub(r'[\/:*?"<>|]', "", f"{apellido.upper()}, {nombre}").strip()
    return limpio or "SIN NOMBRE"


def emitir_constancias(con, evento_id: int, carpeta: str, firma: str | None,
                       plantilla: str = PLANTILLA_CONSTANCIA) -> ResultadoLote:
    """Una constancia por presente. Si un archivo falla (por ejemplo, abierto en
    Word), se informa y el lote sigue."""
    evento = con.execute("SELECT * FROM evento WHERE id = ?", (evento_id,)).fetchone()
    inst = con.execute("SELECT * FROM institucion").fetchone()
    fecha = datetime.date.fromisoformat(evento["fecha"])
    filas = con.execute(
        "SELECT d.* FROM docente d JOIN asistencia a ON a.docente_id = d.id "
        "WHERE a.evento_id = ? ORDER BY d.busqueda", (evento_id,)).fetchall()
    generados, fallidos, usados = [], [], set()
    for d in filas:
        base = _nombre_archivo(d["apellido"], d["nombre"])
        nombre = base
        if nombre.lower() in usados:  # homónimos: se distinguen por el id
            nombre = f"{base} ({d['id']})"
        usados.add(nombre.lower())
        salida = os.path.join(carpeta, nombre + ".docx")
        try:
            documentos.generar(plantilla, documentos.contexto(d, inst, evento, fecha),
                               salida, firma)
            generados.append(salida)
        except OSError as e:
            fallidos.append(f"{base}: {e}")
    return ResultadoLote(generados, fallidos)
