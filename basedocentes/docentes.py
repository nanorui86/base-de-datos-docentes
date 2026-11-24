"""Alta, edición, estados y búsqueda de docentes. Nunca se borra a nadie."""
import re
import sqlite3

from .db import sin_tildes

ESTADOS = ("activo", "baja", "jubilado")
CAMPOS = {
    "apellido", "nombre", "tratamiento", "cohorte", "email", "telefono",
    "telefono2", "fecha_nacimiento", "cargo", "turno", "fecha_ingreso", "fecha_baja", "institucion_id",
    "observaciones",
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
                   motivo: str = "") -> None:
    if estado not in ESTADOS:
        raise ValueError(f"El estado «{estado}» no es válido. Usá: {', '.join(ESTADOS)}.")
    obtener(con, id)
    if not fecha:
        raise ValueError("Falta la fecha del cambio de estado.")
    abierto = con.execute(
        "SELECT desde FROM periodo WHERE docente_id = ? AND hasta IS NULL "
        "ORDER BY id DESC LIMIT 1", (id,)).fetchone()
    if abierto and abierto["desde"] and fecha < abierto["desde"]:
        raise ValueError(
            f"La fecha es anterior al inicio del período actual ({abierto['desde']}).")
    con.execute("UPDATE periodo SET hasta = ? WHERE docente_id = ? AND hasta IS NULL",
                (fecha, id))
    con.execute(
        "INSERT INTO periodo (docente_id, desde, estado, motivo) VALUES (?, ?, ?, ?)",
        (id, fecha, estado, motivo))
    con.execute("UPDATE docente SET estado = ?, fecha_baja = ? WHERE id = ?",
                (estado, None if estado == "activo" else fecha, id))
    con.commit()


def buscar(con, texto: str = "", estado: str | None = None) -> list[sqlite3.Row]:
    sql, args = "SELECT * FROM docente WHERE 1=1", []
    for palabra in sin_tildes(texto).split():
        sql += " AND busqueda LIKE ?"
        args.append(f"%{palabra}%")
    if estado:
        sql += " AND estado = ?"
        args.append(estado)
    # Orden sin tildes ni mayúsculas
    filas = con.execute(sql, args).fetchall()
    return sorted(filas, key=lambda f: sin_tildes(f["apellido"] + " " + f["nombre"]))
