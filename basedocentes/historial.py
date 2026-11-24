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
    """Docentes con algún período activo que toque el año, ordenados por apellido."""
    filas = con.execute(
        """SELECT DISTINCT d.* FROM docente d JOIN periodo p ON p.docente_id = d.id
           WHERE p.estado = 'activo'
             AND (p.desde IS NULL OR p.desde <= :fin)
             AND ((p.hasta_desconocida = 0 AND (p.hasta IS NULL OR p.hasta >= :inicio))
               OR (p.hasta_desconocida = 1 AND :corte >= :inicio))""",
        {"inicio": f"{anio}-01-01", "fin": f"{anio}-12-31",
         # fin sin fecha cargada: se lo cuenta hasta el año pasado, no en el actual
         "corte": f"{datetime.date.today().year - 1}-12-31"}).fetchall()
    return sorted(filas, key=lambda f: sin_tildes(f["apellido"] + " " + f["nombre"]))
