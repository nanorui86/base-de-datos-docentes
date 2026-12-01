"""Alta, edición, estados, búsqueda, unificación y eliminación segura de fichas duplicadas."""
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


def resumen_vinculos(con, docente_id: int) -> dict:
    """Cuenta los registros vinculados a una ficha (períodos, jornadas, horas planta y campos extra)."""
    obtener(con, docente_id)
    periodos = con.execute(
        "SELECT COUNT(*) FROM periodo WHERE docente_id = ?", (docente_id,)
    ).fetchone()[0]
    asistencias = con.execute(
        "SELECT COUNT(*) FROM asistencia WHERE docente_id = ?", (docente_id,)
    ).fetchone()[0]
    asistencias_emitidas = con.execute(
        "SELECT COUNT(*) FROM asistencia WHERE docente_id = ? AND emitida IS NOT NULL",
        (docente_id,),
    ).fetchone()[0]
    horas = con.execute(
        "SELECT COUNT(*) FROM hs_fila WHERE docente_id = ?", (docente_id,)
    ).fetchone()[0]
    extras = con.execute(
        "SELECT COUNT(*) FROM valor_extra WHERE docente_id = ? AND TRIM(COALESCE(valor, '')) != ''",
        (docente_id,),
    ).fetchone()[0]
    return {
        "periodos": periodos,
        "asistencias": asistencias,
        "asistencias_emitidas": asistencias_emitidas,
        "horas": horas,
        "extras": extras,
    }


def candidatos_unificacion(con, docente_id: int) -> dict:
    """Detecta posibles fichas duplicadas y arma listas ordenadas para el selector de unificación."""
    actual = obtener(con, docente_id)
    ap_act = sin_tildes(actual["apellido"]).strip()
    no_act = sin_tildes(actual["nombre"]).strip()
    no_act_1 = no_act.split()[0] if no_act else ""
    dni_act = normalizar_dni(actual["dni"] or "")

    otros = con.execute("SELECT * FROM docente WHERE id != ?", (docente_id,)).fetchall()
    otros = sorted(otros, key=lambda f: (sin_tildes(f["apellido"]), sin_tildes(f["nombre"]), f["id"]))

    coincidencias_fuertes = []
    mismo_apellido_lista = []
    resto = []
    for d in otros:
        ap = sin_tildes(d["apellido"]).strip()
        no = sin_tildes(d["nombre"]).strip()
        no_1 = no.split()[0] if no else ""
        dni = normalizar_dni(d["dni"] or "")

        mismo_dni = bool(dni_act and dni and dni_act == dni)
        mismo_nombre_exacto = (ap == ap_act and no == no_act)
        mismo_ap_y_primer_nombre = (ap == ap_act and bool(no_act_1) and no_1 == no_act_1)
        mismo_apellido = (ap == ap_act)

        if mismo_dni or mismo_nombre_exacto or mismo_ap_y_primer_nombre:
            coincidencias_fuertes.append(d)
        elif mismo_apellido:
            mismo_apellido_lista.append(d)
        else:
            resto.append(d)

    return {
        "coincidencias_fuertes": coincidencias_fuertes,
        "sugeridos": coincidencias_fuertes + mismo_apellido_lista,
        "resto": resto,
    }


def _plural(n: int, singular: str, plural: str) -> str:
    return f"{n} {singular if n == 1 else plural}"


def unificar(con, id_principal: int, id_duplicado: int) -> dict:
    """Fusiona la ficha `id_duplicado` dentro de `id_principal` en una transacción atómica.

    Conserva todos los datos cargados en `id_principal`, completa los campos vacíos con los del
    duplicado, transfiere períodos (sin duplicados exactos), asistencias a jornadas (conservando
    constancias ya emitidas), filas de Horas planta (respetando UNIQUE por año sin borrar ninguna
    fila) y campos extra, y finalmente elimina la ficha duplicada.
    """
    id_principal = int(id_principal)
    id_duplicado = int(id_duplicado)
    if id_principal == id_duplicado:
        raise ValueError("No se puede unificar una ficha consigo misma.")
    prin = obtener(con, id_principal)
    dup = obtener(con, id_duplicado)
    nombre_dup = f"{dup['apellido']}, {dup['nombre']}"

    campos_completados = 0
    periodos_movidos = 0
    periodos_omitidos = 0
    asistencias_movidas = 0
    asistencias_combinadas = 0
    horas_movidas = 0
    horas_desvinculadas = 0
    extras_movidos = 0

    with con:
        # 1) Datos personales y laborales del docente principal (solo completa vacíos)
        cambios: dict = {}
        dni_prin = normalizar_dni(prin["dni"] or "") or None
        dni_dup = normalizar_dni(dup["dni"] or "") or None
        if not dni_prin and dni_dup:
            # Limpiar primero el DNI del duplicado para no chocar con UNIQUE(dni)
            con.execute("UPDATE docente SET dni = NULL WHERE id = ?", (id_duplicado,))
            cambios["dni"] = dni_dup
            campos_completados += 1

        for campo in ("tratamiento", "cohorte", "email", "telefono", "telefono2",
                      "fecha_nacimiento", "cargo", "turno", "fecha_ingreso"):
            val_p = (prin[campo] or "").strip()
            val_d = (dup[campo] or "").strip()
            if not val_p and val_d:
                cambios[campo] = val_d
                campos_completados += 1

        if (prin["estado"] in ("baja", "fallecido")
                and not (prin["fecha_baja"] or "").strip()
                and (dup["fecha_baja"] or "").strip()):
            cambios["fecha_baja"] = dup["fecha_baja"].strip()
            campos_completados += 1

        if prin["institucion_id"] is None and dup["institucion_id"] is not None:
            cambios["institucion_id"] = dup["institucion_id"]
            campos_completados += 1

        obs_p = (prin["observaciones"] or "").strip()
        obs_d = (dup["observaciones"] or "").strip()
        if obs_d:
            if not obs_p:
                cambios["observaciones"] = obs_d
                campos_completados += 1
            elif sin_tildes(obs_d) not in sin_tildes(obs_p):
                cambios["observaciones"] = f"{obs_p}\n{obs_d}"
                campos_completados += 1

        if cambios:
            dni_final = cambios.get("dni", prin["dni"])
            sets = [f"{c} = ?" for c in cambios] + ["busqueda = ?"]
            vals = [*cambios.values(),
                    _busqueda(prin["apellido"], prin["nombre"], dni_final),
                    id_principal]
            con.execute(f"UPDATE docente SET {', '.join(sets)} WHERE id = ?", vals)

        if "fecha_ingreso" in cambios:
            con.execute(
                "UPDATE periodo SET desde = ? "
                "WHERE id = (SELECT MIN(id) FROM periodo WHERE docente_id = ? AND estado = 'activo') "
                "AND desde IS NULL",
                (cambios["fecha_ingreso"], id_principal),
            )

        # 2) Períodos (evitando duplicados exactos y períodos iniciales vacíos redundantes)
        def _clave_periodo(r) -> tuple:
            return (r["estado"], r["desde"] or "", r["hasta"] or "", int(r["hasta_desconocida"] or 0))

        periodos_p = con.execute(
            "SELECT * FROM periodo WHERE docente_id = ? ORDER BY id ASC", (id_principal,)
        ).fetchall()
        periodos_d = con.execute(
            "SELECT * FROM periodo WHERE docente_id = ? ORDER BY id ASC", (id_duplicado,)
        ).fetchall()

        existentes_p = {_clave_periodo(r): r for r in periodos_p}
        tiene_activo_abierto = any(
            r["estado"] == "activo" and r["hasta"] is None and not r["hasta_desconocida"]
            for r in periodos_p
        )
        for pd in periodos_d:
            cl = _clave_periodo(pd)
            es_inicial_vacio = (
                pd["estado"] == "activo"
                and not pd["desde"]
                and not pd["hasta"]
                and not pd["hasta_desconocida"]
                and not (pd["motivo"] or "").strip()
            )
            if cl in existentes_p:
                prev = existentes_p[cl]
                if not (prev["motivo"] or "").strip() and (pd["motivo"] or "").strip():
                    con.execute(
                        "UPDATE periodo SET motivo = ? WHERE id = ?",
                        (pd["motivo"].strip(), prev["id"]),
                    )
                con.execute("DELETE FROM periodo WHERE id = ?", (pd["id"],))
                periodos_omitidos += 1
            elif es_inicial_vacio and tiene_activo_abierto:
                con.execute("DELETE FROM periodo WHERE id = ?", (pd["id"],))
                periodos_omitidos += 1
            else:
                con.execute(
                    "UPDATE periodo SET docente_id = ? WHERE id = ?",
                    (id_principal, pd["id"]),
                )
                existentes_p[cl] = pd
                if pd["estado"] == "activo" and pd["hasta"] is None and not pd["hasta_desconocida"]:
                    tiene_activo_abierto = True
                periodos_movidos += 1

        # 3) Asistencias a jornadas (conserva constancia emitida si alguno la tenía)
        asist_p = {
            r["evento_id"]: r["emitida"]
            for r in con.execute(
                "SELECT evento_id, emitida FROM asistencia WHERE docente_id = ?", (id_principal,)
            )
        }
        for row in con.execute(
            "SELECT evento_id, emitida FROM asistencia WHERE docente_id = ?", (id_duplicado,)
        ).fetchall():
            ev_id, emit_d = row["evento_id"], row["emitida"]
            if ev_id not in asist_p:
                con.execute(
                    "UPDATE asistencia SET docente_id = ? WHERE evento_id = ? AND docente_id = ?",
                    (id_principal, ev_id, id_duplicado),
                )
                asist_p[ev_id] = emit_d
                asistencias_movidas += 1
            else:
                if not asist_p[ev_id] and emit_d:
                    con.execute(
                        "UPDATE asistencia SET emitida = ? WHERE evento_id = ? AND docente_id = ?",
                        (emit_d, ev_id, id_principal),
                    )
                    asist_p[ev_id] = emit_d
                    asistencias_combinadas += 1
                con.execute(
                    "DELETE FROM asistencia WHERE evento_id = ? AND docente_id = ?",
                    (ev_id, id_duplicado),
                )

        # 4) Horas planta (reasigna por año; si ambos ya estaban en el mismo año, desvincula sin borrar)
        anios_p = {
            r[0] for r in con.execute(
                "SELECT anio FROM hs_fila WHERE docente_id = ?", (id_principal,)
            )
        }
        for f in con.execute(
            "SELECT id, anio FROM hs_fila WHERE docente_id = ? ORDER BY anio, id", (id_duplicado,)
        ).fetchall():
            if f["anio"] not in anios_p:
                con.execute(
                    "UPDATE hs_fila SET docente_id = ? WHERE id = ?",
                    (id_principal, f["id"]),
                )
                anios_p.add(f["anio"])
                horas_movidas += 1
            else:
                con.execute(
                    "UPDATE hs_fila SET docente_id = NULL WHERE id = ?",
                    (f["id"],),
                )
                horas_desvinculadas += 1

        # 5) Campos extra (completa los que faltan en el principal y limpia sobrantes)
        extras_p = {
            r["campo_id"]: (r["valor"] or "")
            for r in con.execute(
                "SELECT campo_id, valor FROM valor_extra WHERE docente_id = ?", (id_principal,)
            )
        }
        for row in con.execute(
            "SELECT campo_id, valor FROM valor_extra WHERE docente_id = ?", (id_duplicado,)
        ).fetchall():
            cid = row["campo_id"]
            val_d = (row["valor"] or "").strip()
            if cid not in extras_p:
                if val_d:
                    con.execute(
                        "UPDATE valor_extra SET docente_id = ? WHERE docente_id = ? AND campo_id = ?",
                        (id_principal, id_duplicado, cid),
                    )
                    extras_p[cid] = val_d
                    extras_movidos += 1
                else:
                    con.execute(
                        "DELETE FROM valor_extra WHERE docente_id = ? AND campo_id = ?",
                        (id_duplicado, cid),
                    )
            else:
                if not extras_p[cid].strip() and val_d:
                    con.execute(
                        "UPDATE valor_extra SET valor = ? WHERE docente_id = ? AND campo_id = ?",
                        (val_d, id_principal, cid),
                    )
                    extras_p[cid] = val_d
                    extras_movidos += 1
                con.execute(
                    "DELETE FROM valor_extra WHERE docente_id = ? AND campo_id = ?",
                    (id_duplicado, cid),
                )

        # 6) Eliminar la ficha duplicada
        con.execute("DELETE FROM docente WHERE id = ?", (id_duplicado,))

    detalles = []
    if campos_completados:
        detalles.append(_plural(campos_completados, "dato faltante", "datos faltantes"))
    if periodos_movidos:
        detalles.append(_plural(periodos_movidos, "período", "períodos"))
    total_jornadas = asistencias_movidas + asistencias_combinadas
    if total_jornadas:
        detalles.append(_plural(total_jornadas, "jornada", "jornadas"))
    if horas_movidas:
        detalles.append(_plural(horas_movidas, "año de Horas planta", "años de Horas planta"))
    if extras_movidos:
        detalles.append(_plural(extras_movidos, "campo extra", "campos extra"))

    if detalles:
        lista_txt = (
            ", ".join(detalles[:-1]) + " y " + detalles[-1]
            if len(detalles) > 1 else detalles[0]
        )
        resumen = (
            f"Se unificó «{nombre_dup}» en esta ficha: se incorporaron {lista_txt}. "
            "La ficha duplicada fue eliminada."
        )
    else:
        resumen = (
            f"Se unificó «{nombre_dup}» en esta ficha (no tenía datos adicionales por transferir). "
            "La ficha duplicada fue eliminada."
        )
    if horas_desvinculadas:
        resumen += (
            f" Nota: {_plural(horas_desvinculadas, 'fila de Horas planta quedó', 'filas de Horas planta quedaron')} "
            "sin vincular porque ambas fichas ya figuraban en ese mismo año (no se perdió ningún dato)."
        )

    return {
        "principal_id": id_principal,
        "duplicado_id": id_duplicado,
        "duplicado_nombre": nombre_dup,
        "campos_completados": campos_completados,
        "periodos_movidos": periodos_movidos,
        "periodos_omitidos": periodos_omitidos,
        "asistencias_movidas": asistencias_movidas,
        "asistencias_combinadas": asistencias_combinadas,
        "horas_movidas": horas_movidas,
        "horas_desvinculadas": horas_desvinculadas,
        "extras_movidos": extras_movidos,
        "resumen": resumen,
    }


def eliminar(con, docente_id: int) -> dict:
    """Elimina una ficha duplicada o errónea de forma segura en una sola transacción.

    Nunca borra filas de la planilla de Horas planta (`hs_fila`): si tenía filas vinculadas,
    las desvincula (`docente_id = NULL`) para que no se pierdan datos de liquidación.
    """
    docente_id = int(docente_id)
    d = obtener(con, docente_id)
    nombre = f"{d['apellido']}, {d['nombre']}"
    vinculos = resumen_vinculos(con, docente_id)

    with con:
        con.execute("UPDATE hs_fila SET docente_id = NULL WHERE docente_id = ?", (docente_id,))
        con.execute("DELETE FROM periodo WHERE docente_id = ?", (docente_id,))
        con.execute("DELETE FROM asistencia WHERE docente_id = ?", (docente_id,))
        con.execute("DELETE FROM valor_extra WHERE docente_id = ?", (docente_id,))
        con.execute("DELETE FROM docente WHERE id = ?", (docente_id,))

    resumen = f"Se eliminó la ficha de «{nombre}»."
    if vinculos["horas"]:
        resumen += (
            f" Sus {_plural(vinculos['horas'], 'fila', 'filas')} en Horas planta se conservaron "
            "en la planilla (sin vincular a una ficha)."
        )
    return {
        "id": docente_id,
        "nombre": nombre,
        "vinculos": vinculos,
        "horas_desvinculadas": vinculos["horas"],
        "resumen": resumen,
    }
