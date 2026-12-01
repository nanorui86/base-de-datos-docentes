"""Alta, edición, estados y búsqueda de docentes. Nunca se borra a nadie."""
import datetime
import re
import sqlite3

from .db import sin_tildes

ESTADOS = ("activo", "baja", "jubilado", "licencia", "fallecido")
ETIQUETAS_ESTADO = {
    "activo": "Activo",
    "baja": "Baja",
    "jubilado": "Jubilado",
    "licencia": "En licencia",
    "fallecido": "Fallecido",
}
CAMPOS = {
    "apellido", "nombre", "tratamiento", "cohorte", "email", "telefono",
    "telefono2", "fecha_nacimiento", "cargo", "turno", "fecha_ingreso", "fecha_baja", "institucion_id",
    "observaciones", "en_listas",
}


def _fmt_fecha_es(valor: str | None) -> str:
    if not valor:
        return ""
    try:
        return datetime.date.fromisoformat(valor).strftime("%d/%m/%Y")
    except ValueError:
        return valor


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
    fecha = (fecha or "").strip() or None
    motivo = (motivo or "").strip()
    etiqueta = ETIQUETAS_ESTADO.get(estado, estado)
    abierto = con.execute(
        "SELECT id, desde, hasta, estado, motivo, hasta_desconocida FROM periodo "
        "WHERE docente_id = ? AND hasta IS NULL AND hasta_desconocida = 0 "
        "ORDER BY id DESC LIMIT 1", (id,)).fetchone()
    # Evitar duplicados: mismo estado/fecha ya cargado o repetir un estado sin transición real
    if abierto and abierto["estado"] == estado:
        if abierto["desde"] == fecha:
            if fecha:
                raise ValueError(
                    f"Este docente ya figura con estado «{etiqueta}» desde el "
                    f"{_fmt_fecha_es(fecha)}. No se registró un período duplicado.")
            raise ValueError(
                f"Este docente ya figura con estado «{etiqueta}» sin fecha cargada. "
                "No se registró un período duplicado.")
        if fecha is None:
            desde_txt = f" desde el {_fmt_fecha_es(abierto['desde'])}" if abierto["desde"] else ""
            raise ValueError(
                f"Este docente ya figura con estado «{etiqueta}»{desde_txt}. "
                "No se registró un período duplicado.")
        if abierto["desde"] is None:
            pend = con.execute(
                "SELECT 1 FROM periodo WHERE docente_id = ? AND hasta_desconocida = 1 LIMIT 1",
                (id,)).fetchone()
            if pend:
                raise ValueError(
                    f"Este docente ya está en estado «{etiqueta}» con fecha pendiente. "
                    "Cargá la fecha en el aviso amarillo de arriba para no duplicar el período.")
            raise ValueError(
                f"Este docente ya figura con estado «{etiqueta}». Para cargar o corregir "
                "fechas sin duplicar períodos, usá los datos de la ficha o el Historial de períodos.")
        if estado != "licencia":
            raise ValueError(
                f"Este docente ya figura con estado «{etiqueta}» desde el "
                f"{_fmt_fecha_es(abierto['desde'])}. Si querés corregir la fecha, quitá ese "
                "período en «Historial de períodos» y cargalo de nuevo.")
    if fecha:
        existente = con.execute(
            "SELECT id FROM periodo WHERE docente_id = ? AND estado = ? AND desde = ? LIMIT 1",
            (id, estado, fecha)).fetchone()
        if existente:
            raise ValueError(
                f"Ya existe un período con estado «{etiqueta}» desde el "
                f"{_fmt_fecha_es(fecha)}. No se registró un período duplicado.")
    if fecha and abierto and abierto["desde"] and fecha < abierto["desde"]:
        raise ValueError(
            f"La fecha es anterior al inicio del período actual ({_fmt_fecha_es(abierto['desde'])}).")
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


def detectar_duplicados_periodos(periodos) -> set[int]:
    """Devuelve los IDs de períodos redundantes o duplicados para marcarlos en la ficha.

    Detecta:
    - Filas idénticas en (estado, desde, hasta, hasta_desconocida).
    - Períodos con el mismo (estado, desde) (caso típico al volver a cargar una baja:
      la fila previa queda cerrada el mismo día y se abre otra igual).
    - Períodos consecutivos de baja/fallecido o sin fecha del mismo estado.
    Siempre conserva el período vigente/abierto (o el primero) y marca el redundante.
    """
    filas = list(periodos)
    if len(filas) < 2:
        return set()
    duplicados: set[int] = set()

    # 1) Mismo (estado, desde) con fecha de inicio cargada
    por_clave: dict[tuple[str, str], list] = {}
    for p in filas:
        if p["desde"]:
            por_clave.setdefault((p["estado"], p["desde"]), []).append(p)
    for grupo in por_clave.values():
        if len(grupo) < 2:
            continue
        abiertos = [p for p in grupo if p["hasta"] is None and not p["hasta_desconocida"]]
        conservar = abiertos[-1]["id"] if abiertos else min(p["id"] for p in grupo)
        for p in grupo:
            if p["id"] != conservar:
                duplicados.add(p["id"])

    # 2) Filas exactamente iguales (incluyendo sin fecha de inicio)
    vistos_exactos: dict[tuple, int] = {}
    for p in sorted(filas, key=lambda r: r["id"]):
        clave = (p["estado"], p["desde"] or "", p["hasta"] or "", int(p["hasta_desconocida"] or 0))
        if clave in vistos_exactos:
            duplicados.add(p["id"])
        else:
            vistos_exactos[clave] = p["id"]

    # 3) Períodos consecutivos (por id) redundantes del mismo estado (baja/fallecido o sin fecha)
    por_id = sorted(filas, key=lambda r: r["id"])
    for anterior, siguiente in zip(por_id, por_id[1:]):
        if anterior["estado"] != siguiente["estado"]:
            continue
        mismo_sin_fecha = not anterior["desde"] and not siguiente["desde"]
        doble_cierre = anterior["estado"] in ("baja", "fallecido")
        if mismo_sin_fecha or doble_cierre:
            if siguiente["hasta"] is None and not siguiente["hasta_desconocida"]:
                duplicados.add(anterior["id"])
            else:
                duplicados.add(siguiente["id"])

    return duplicados


def eliminar_periodo(con, docente_id: int, periodo_id: int) -> None:
    """Quita un período del historial sin perder datos del docente ni romper su estado actual."""
    actual = obtener(con, docente_id)
    todos = con.execute(
        "SELECT * FROM periodo WHERE docente_id = ? ORDER BY id ASC",
        (docente_id,)).fetchall()
    objetivo = next((p for p in todos if p["id"] == periodo_id), None)
    if objetivo is None:
        raise KeyError("Ese período no existe.")
    if len(todos) <= 1:
        raise ValueError("No se puede quitar el único período del docente.")

    era_abierto = objetivo["hasta"] is None and not objetivo["hasta_desconocida"]
    con.execute("DELETE FROM periodo WHERE id = ? AND docente_id = ?", (periodo_id, docente_id))

    restantes = [p for p in todos if p["id"] != periodo_id]
    abiertos = [p for p in restantes if p["hasta"] is None and not p["hasta_desconocida"]]
    # Si se quitó el período vigente/abierto y no queda otro abierto, se reabre el último restante
    if era_abierto and not abiertos and restantes:
        con.execute(
            "UPDATE periodo SET hasta = NULL, hasta_desconocida = 0 WHERE id = ?",
            (restantes[-1]["id"],))

    vigente = con.execute(
        "SELECT * FROM periodo WHERE docente_id = ? "
        "ORDER BY (hasta IS NULL AND hasta_desconocida = 0) DESC, id DESC LIMIT 1",
        (docente_id,)).fetchone()
    if vigente:
        est = vigente["estado"]
        if est in ("baja", "fallecido"):
            f_baja = vigente["desde"]
            incluir = 0
        elif est == "activo":
            f_baja = None
            incluir = 1
        else:  # jubilado o licencia
            f_baja = None
            incluir = actual["en_listas"] if actual["estado"] == est else 1
        con.execute(
            "UPDATE docente SET estado = ?, fecha_baja = ?, en_listas = ? WHERE id = ?",
            (est, f_baja, incluir, docente_id))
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
