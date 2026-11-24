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
        con = sqlite3.connect(f"file:{ruta}?mode=ro", uri=True, timeout=0.3)
        try:
            return "ok" if con.execute("PRAGMA integrity_check").fetchone()[0] == "ok" \
                else "danada"
        finally:
            con.close()
    except sqlite3.OperationalError as e:
        return "bloqueada" if "locked" in str(e).lower() or "busy" in str(e).lower() \
            else "danada"
    except sqlite3.DatabaseError:
        return "danada"


def es_valido(ruta: str) -> bool:
    return diagnostico(ruta) == "ok"


def _copiar(origen: str, destino: str) -> None:
    """Copia consistente con la API de backup de SQLite (sirve con la base abierta)."""
    src = sqlite3.connect(origen)
    dst = sqlite3.connect(destino)
    try:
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
