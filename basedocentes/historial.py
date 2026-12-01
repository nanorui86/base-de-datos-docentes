"""Quién estaba en actividad en cada año, calculado desde los períodos."""
import datetime
import sqlite3

from .db import sin_tildes


def agregar_periodo(con, docente_id: int, desde: str | None,
                    hasta: str | None) -> bool:
    """Suma un período de actividad (por ejemplo, de una lista vieja), evitando duplicados."""
    existe = con.execute(
        "SELECT 1 FROM periodo WHERE docente_id = ? AND estado = 'activo' "
        "AND COALESCE(desde, '') = COALESCE(?, '') "
        "AND COALESCE(hasta, '') = COALESCE(?, '') "
        "AND hasta_desconocida = 0 LIMIT 1",
        (docente_id, desde, hasta)).fetchone()
    if existe:
        return False
    con.execute(
        "INSERT INTO periodo (docente_id, desde, hasta, estado) "
        "VALUES (?, ?, ?, 'activo')", (docente_id, desde, hasta))
    con.commit()
    return True


def activos_en(con, anio: int, excluir_bajas: bool = False,
               incluir_jubilados: bool = True,
               incluir_licencias: bool = True) -> list[sqlite3.Row]:
    """Docentes que trabajaron en el año, ordenados por apellido.

    Cuentan los períodos «activo», «jubilado» y «licencia» (nunca «baja» ni «fallecido»).
    Con `excluir_bajas=True` (listas vigentes) se omiten quienes hoy tienen estado
    «baja» o «fallecido», y quienes en su ficha (jubilado o en licencia) están marcados
    con `en_listas = 0`."""
    filtros = []
    if excluir_bajas:
        filtros.append("d.estado NOT IN ('baja', 'fallecido')")
        filtros.append("NOT (d.estado IN ('jubilado', 'licencia') AND COALESCE(d.en_listas, 1) = 0)")
    if not incluir_jubilados:
        filtros.append("d.estado != 'jubilado'")
    if not incluir_licencias:
        filtros.append("d.estado != 'licencia'")
    extra_sql = (" AND " + " AND ".join(filtros)) if filtros else ""
    filas = con.execute(
        f"""WITH trabajo AS (
             SELECT p.docente_id, p.hasta, p.hasta_desconocida,
                    COALESCE(p.desde, (SELECT q.desde FROM periodo q
                                       WHERE q.docente_id = p.docente_id AND q.id < p.id
                                       ORDER BY q.id DESC LIMIT 1)) AS desde
             FROM periodo p WHERE p.estado IN ('activo', 'jubilado', 'licencia'))
           SELECT DISTINCT d.* FROM docente d JOIN trabajo t ON t.docente_id = d.id
           WHERE (t.desde IS NULL OR t.desde <= :fin)
             AND ((t.hasta_desconocida = 0 AND (t.hasta IS NULL OR t.hasta >= :inicio))
               OR (t.hasta_desconocida = 1 AND :corte >= :inicio)){extra_sql}""",
        {"inicio": f"{anio}-01-01", "fin": f"{anio}-12-31",
         # fin sin fecha cargada: se lo cuenta hasta el año pasado, no en el actual
         "corte": f"{datetime.date.today().year - 1}-12-31"}).fetchall()
    return sorted(filas, key=lambda f: sin_tildes(f["apellido"] + " " + f["nombre"]))
