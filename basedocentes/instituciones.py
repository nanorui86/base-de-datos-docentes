"""Escuelas (instituciones): cada docente pertenece a una y las constancias salen con sus datos."""
import sqlite3

CAMPOS = ("escuela", "cue", "diegep", "distrito", "region", "nivel", "representante_legal", "sello")


def listar(con) -> list[sqlite3.Row]:
    return con.execute("SELECT * FROM institucion ORDER BY id").fetchall()


def obtener(con, id: int) -> sqlite3.Row:
    fila = con.execute("SELECT * FROM institucion WHERE id = ?", (id,)).fetchone()
    if fila is None:
        raise KeyError(f"No existe la escuela {id}.")
    return fila


def _vacia(fila) -> bool:
    return not any((fila[c] or "").strip() for c in CAMPOS)


def crear(con, **campos) -> int:
    """Agrega una escuela. Si la base trae la fila vacía inicial, se completa esa."""
    datos = {c: (campos.get(c) or "").strip() for c in CAMPOS}
    for fila in listar(con):
        if _vacia(fila):
            actualizar(con, fila["id"], **datos)
            return fila["id"]
    cur = con.execute(
        f"INSERT INTO institucion ({', '.join(CAMPOS)}) VALUES ({', '.join('?' * len(CAMPOS))})",
        [datos[c] for c in CAMPOS])
    con.commit()
    return cur.lastrowid


def actualizar(con, id: int, **campos) -> None:
    desconocidos = set(campos) - set(CAMPOS)
    if desconocidos:
        raise ValueError(f"Campo desconocido: {', '.join(sorted(desconocidos))}")
    obtener(con, id)
    if not campos:
        return
    sets = ", ".join(f"{c} = ?" for c in campos)
    con.execute(f"UPDATE institucion SET {sets} WHERE id = ?",
                [*(v.strip() if isinstance(v, str) else v for v in campos.values()), id])
    con.commit()


def para_docente(con, docente, forzada_id: int | None = None) -> sqlite3.Row:
    """La escuela con la que sale un documento: la elegida, la del docente o la primera."""
    if forzada_id:
        return obtener(con, forzada_id)
    if docente["institucion_id"]:
        return obtener(con, docente["institucion_id"])
    return listar(con)[0]


def buscar_o_crear(con, datos: dict) -> int | None:
    """Para la migración: busca por CUE (o por nombre), completa lo que falte y devuelve el id."""
    datos = {c: (datos.get(c) or "").strip() for c in CAMPOS}
    if not any(datos.values()):
        return None
    fila = None
    if datos["cue"]:
        fila = con.execute("SELECT * FROM institucion WHERE cue = ?", (datos["cue"],)).fetchone()
    if fila is None and datos["escuela"]:
        fila = con.execute("SELECT * FROM institucion WHERE lower(escuela) = lower(?)",
                           (datos["escuela"],)).fetchone()
    if fila is None:
        return crear(con, **datos)
    faltantes = {c: v for c, v in datos.items() if v and not (fila[c] or "").strip()}
    if faltantes:
        actualizar(con, fila["id"], **faltantes)
    return fila["id"]
