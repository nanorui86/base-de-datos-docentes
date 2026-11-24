"""Quién estaba en actividad en cada año, calculado desde los períodos."""
import datetime
import sqlite3

from .db import sin_tildes


def agregar_periodo(con, docente_id: int, desde: str | None,
                    hasta: str | None) -> None:
    """Suma un período de actividad (por ejemplo, de una lista vieja)."""
    con.execute(
        "INSERT INTO periodo (docente_id, desde, hasta, estado) "
        "VALUES (?, ?, ?, 'activo')", (docente_id, desde, hasta))
    con.commit()


def activos_en(con, anio: int) -> list[sqlite3.Row]:
    """Docentes que trabajaron en el año, ordenados por apellido.

    Cuentan los períodos «activo» y «jubilado»: jubilarse no es dejar de trabajar (muchos
    siguen dando clases). Solo una «baja» saca a alguien de las listas. Un jubilado sin
    fecha de inicio empieza cuando terminó el período anterior."""
    filas = con.execute(
        """WITH trabajo AS (
             SELECT p.docente_id, p.hasta, p.hasta_desconocida,
                    COALESCE(p.desde, (SELECT q.desde FROM periodo q
                                       WHERE q.docente_id = p.docente_id AND q.id < p.id
                                       ORDER BY q.id DESC LIMIT 1)) AS desde
             FROM periodo p WHERE p.estado IN ('activo', 'jubilado'))
           SELECT DISTINCT d.* FROM docente d JOIN trabajo t ON t.docente_id = d.id
           WHERE (t.desde IS NULL OR t.desde <= :fin)
             AND ((t.hasta_desconocida = 0 AND (t.hasta IS NULL OR t.hasta >= :inicio))
               OR (t.hasta_desconocida = 1 AND :corte >= :inicio))""",
        {"inicio": f"{anio}-01-01", "fin": f"{anio}-12-31",
         # fin sin fecha cargada: se lo cuenta hasta el año pasado, no en el actual
         "corte": f"{datetime.date.today().year - 1}-12-31"}).fetchall()
    return sorted(filas, key=lambda f: sin_tildes(f["apellido"] + " " + f["nombre"]))
