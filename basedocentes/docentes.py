"""Alta, edición, estados y búsqueda de docentes. Nunca se borra a nadie."""
import re
import sqlite3

from .db import sin_tildes

ESTADOS = ("activo", "baja", "jubilado", "licencia", "fallecido")
CAMPOS = {
    "apellido", "nombre", "tratamiento", "cohorte", "email", "telefono",
    "telefono2", "fecha_nacimiento", "cargo", "turno", "fecha_ingreso", "fecha_baja", "institucion_id",
    "observaciones", "en_listas",
}


def normalizar_dni(texto: str) -> str:
    """Deja solo los dígitos: '12.345.678' -> '12345678'."""
    return re.sub(r"\D", "", texto or "")


def _busqueda(apellido: str, nombre: str, dni: str | None) -> str:
    return sin_tildes(f"{apellido} {nombre} {dni or ''}")


def _validar_campos(campos: dict) -> None:
    desconocidos = set(campos) - CAMPOS
    if desconocidos:
        raise ValueError(f"Campo desconocido: {', '.join(sorted(desconocidos))}")


def crear(con, apellido: str, nombre: str, dni: str | None, **campos) -> int:
    """El DNI puede faltar (datos viejos): queda vacío y se completa después."""
    _validar_campos(campos)
    dni = normalizar_dni(dni) or None
    if not apellido.strip() or not nombre.strip():
        raise ValueError("Faltan apellido y nombre.")
    columnas = ["apellido", "nombre", "dni", "busqueda", *campos]
    valores = [apellido.strip(), nombre.strip(), dni,
               _busqueda(apellido, nombre, dni), *campos.values()]
    try:
        cur = con.execute(
            f"INSERT INTO docente ({', '.join(columnas)}) "
            f"VALUES ({', '.join('?' * len(columnas))})", valores)
    except sqlite3.IntegrityError:
        raise ValueError(f"Ya existe un docente con el DNI {dni}.") from None
    con.execute(
        "INSERT INTO periodo (docente_id, desde, estado) VALUES (?, ?, 'activo')",
        (cur.lastrowid, campos.get("fecha_ingreso")))
    con.commit()
    return cur.lastrowid


def obtener(con, id: int) -> sqlite3.Row:
    fila = con.execute("SELECT * FROM docente WHERE id = ?", (id,)).fetchone()
    if fila is None:
        raise KeyError(f"No existe el docente {id}.")
    return fila


def actualizar(con, id: int, **campos) -> None:
    """Edita campos del docente. También acepta `dni` (para completar los que faltan)."""
    dni_nuevo = campos.pop("dni", None) if "dni" in campos else ...
    _validar_campos(campos)
    actual = obtener(con, id)
    if dni_nuevo is not ...:
        campos["dni"] = normalizar_dni(dni_nuevo) or None
    if not campos:
        return
    nuevos = {**dict(actual), **campos}
    sets = [f"{c} = ?" for c in campos] + ["busqueda = ?"]
    valores = [*campos.values(),
               _busqueda(nuevos["apellido"], nuevos["nombre"], nuevos["dni"]), id]
    try:
        con.execute(f"UPDATE docente SET {', '.join(sets)} WHERE id = ?", valores)
    except sqlite3.IntegrityError:
        raise ValueError(f"Ya existe un docente con el DNI {campos['dni']}.") from None
    if "fecha_ingreso" in campos:  # el primer período de actividad empieza ese día
        con.execute(
            "UPDATE periodo SET desde = ? WHERE id = (SELECT MIN(id) FROM periodo "
            "WHERE docente_id = ? AND estado = 'activo')", (campos["fecha_ingreso"], id))
    con.commit()


def cambiar_estado(con, id: int, estado: str, fecha: str | None,
                   motivo: str = "", en_listas: bool | None = None) -> None:
    if estado not in ESTADOS:
        raise ValueError(f"El estado «{estado}» no es válido. Usá: {', '.join(ESTADOS)}.")
    obtener(con, id)
    abierto = con.execute(
        "SELECT desde FROM periodo WHERE docente_id = ? AND hasta IS NULL "
        "AND hasta_desconocida = 0 ORDER BY id DESC LIMIT 1", (id,)).fetchone()
    if fecha and abierto and abierto["desde"] and fecha < abierto["desde"]:
        raise ValueError(
            f"La fecha es anterior al inicio del período actual ({abierto['desde']}).")
    # Sin fecha (todavía no se consiguió): el período anterior queda cerrado con fecha
    # pendiente y se completa después con completar_fecha().
    con.execute(
        "UPDATE periodo SET hasta = ?, hasta_desconocida = ? "
        "WHERE docente_id = ? AND hasta IS NULL AND hasta_desconocida = 0",
        (fecha, 0 if fecha else 1, id))
    con.execute(
        "INSERT INTO periodo (docente_id, desde, estado, motivo) VALUES (?, ?, ?, ?)",
        (id, fecha, estado, motivo))
    if estado in ("baja", "fallecido"):
        incluir = 0
        f_baja = fecha
    elif estado == "activo":
        incluir = 1
        f_baja = None
    else:  # jubilado o licencia
        incluir = 1 if en_listas is None else (1 if en_listas else 0)
        f_baja = None
    con.execute("UPDATE docente SET estado = ?, fecha_baja = ?, en_listas = ? WHERE id = ?",
                (estado, f_baja, incluir, id))
    con.commit()


def con_fecha_pendiente(con) -> set[int]:
    """Docentes a los que se les cambió el estado sin poner la fecha."""
    return {r[0] for r in con.execute(
        "SELECT DISTINCT docente_id FROM periodo WHERE hasta_desconocida = 1")}


def completar_fecha(con, id: int, fecha: str) -> None:
    """Carga la fecha que faltaba en el último cambio de estado."""
    obtener(con, id)
    pend = con.execute(
        "SELECT id, desde FROM periodo WHERE docente_id = ? AND hasta_desconocida = 1 "
        "ORDER BY id DESC LIMIT 1", (id,)).fetchone()
    if pend is None:
        raise ValueError("Este docente no tiene ninguna fecha pendiente.")
    if not fecha:
        raise ValueError("Escribí la fecha.")
    if pend["desde"] and fecha < pend["desde"]:
        raise ValueError(f"La fecha es anterior al inicio del período ({pend['desde']}).")
    siguiente = con.execute(
        "SELECT id FROM periodo WHERE docente_id = ? AND id > ? ORDER BY id LIMIT 1",
        (id, pend["id"])).fetchone()
    con.execute("UPDATE periodo SET hasta = ?, hasta_desconocida = 0 WHERE id = ?",
                (fecha, pend["id"]))
    if siguiente:
        con.execute("UPDATE periodo SET desde = ? WHERE id = ? AND desde IS NULL",
                    (fecha, siguiente["id"]))
        ultimo = con.execute("SELECT MAX(id) FROM periodo WHERE docente_id = ?",
                             (id,)).fetchone()[0]
        if siguiente["id"] == ultimo:
            con.execute(
                "UPDATE docente SET fecha_baja = ? WHERE id = ? AND estado IN ('baja', 'fallecido')",
                (fecha, id))
    con.commit()


def buscar(con, texto: str = "", estado: str | None = None,
           excluir_bajas: bool = False) -> list[sqlite3.Row]:
    sql, args = "SELECT * FROM docente WHERE 1=1", []
    for palabra in sin_tildes(texto).split():
        sql += " AND busqueda LIKE ?"
        args.append(f"%{palabra}%")
    if estado:
        sql += " AND estado = ?"
        args.append(estado)
    elif excluir_bajas:
        sql += " AND estado NOT IN ('baja', 'fallecido')"
    # Orden sin tildes ni mayúsculas
    filas = con.execute(sql, args).fetchall()
    return sorted(filas, key=lambda f: sin_tildes(f["apellido"] + " " + f["nombre"]))
