"""Respaldos fechados de la base y restauración segura."""
import os
import sqlite3
from datetime import datetime

DIAS_A_CONSERVAR = 30
POR_DIA = 3  # varias aperturas el mismo día no deben borrar copias de días anteriores


def _sello() -> str:
    return datetime.now().strftime("%Y-%m-%d-%H%M%S")


def diagnostico(ruta: str) -> str:
    """'ok', 'bloqueada' (otra persona la está usando) o 'danada'."""
    try:
        con = sqlite3.connect(f"file:{ruta}?mode=ro", uri=True, timeout=1.5)
        try:
            con.execute("PRAGMA busy_timeout = 1500")
            if con.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                return "danada"
        finally:
            con.close()
        # En modo WAL un lector (mode=ro) no ve locks exclusivos de escritura:
        # comprobar con BEGIN IMMEDIATE + ROLLBACK sin modificar datos.
        if os.access(ruta, os.W_OK):
            con_w = sqlite3.connect(ruta, timeout=1.5, isolation_level=None)
            try:
                con_w.execute("PRAGMA busy_timeout = 1500")
                con_w.execute("BEGIN IMMEDIATE")
                con_w.execute("ROLLBACK")
            finally:
                con_w.close()
        return "ok"
    except sqlite3.OperationalError as e:
        msg = str(e).lower()
        if "locked" in msg or "busy" in msg:
            return "bloqueada"
        if "readonly" in msg:
            return "ok"
        return "danada"
    except sqlite3.DatabaseError:
        return "danada"


def es_valido(ruta: str) -> bool:
    return diagnostico(ruta) == "ok"


def _copiar(origen: str, destino: str) -> None:
    """Copia consistente con la API de backup de SQLite (sirve con la base abierta)."""
    src = sqlite3.connect(origen, timeout=15.0)
    dst = sqlite3.connect(destino, timeout=15.0)
    try:
        src.execute("PRAGMA busy_timeout = 15000")
        dst.execute("PRAGMA busy_timeout = 15000")
        src.backup(dst)
    finally:
        dst.close()
        src.close()


def _podar(carpeta: str) -> None:
    """Conserva las últimas 3 copias de cada día, de los últimos 30 días con copias."""
    nombres = sorted(f for f in os.listdir(carpeta)
                     if f.startswith("docentes-") and f.endswith(".db"))
    por_dia: dict[str, list[str]] = {}
    for n in nombres:
        por_dia.setdefault(n[len("docentes-"):len("docentes-") + 10], []).append(n)
    dias = sorted(por_dia)
    for dia in dias[:-DIAS_A_CONSERVAR]:
        for n in por_dia[dia]:
            os.remove(os.path.join(carpeta, n))
    for dia in dias[-DIAS_A_CONSERVAR:]:
        for n in por_dia[dia][:-POR_DIA]:
            os.remove(os.path.join(carpeta, n))


def hacer(ruta_db: str, carpeta: str) -> str:
    os.makedirs(carpeta, exist_ok=True)
    destino = os.path.join(carpeta, f"docentes-{_sello()}.db")
    _copiar(ruta_db, destino)
    _podar(carpeta)
    return destino


def restaurar(ruta_respaldo: str, ruta_db: str) -> None:
    """Reemplaza la base por el respaldo usando SQLite (respeta sus bloqueos), después
    de guardar una copia de la base actual."""
    if not es_valido(ruta_respaldo):
        raise ValueError("El respaldo está dañado o no es una base de docentes.")
    previa = os.path.join(os.path.dirname(ruta_db), f"antes-de-restaurar-{_sello()}.db")
    if os.path.exists(ruta_db):
        _copiar(ruta_db, previa)
    _copiar(ruta_respaldo, ruta_db)
