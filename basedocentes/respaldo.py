"""Respaldos fechados de la base y restauración segura."""
import os
import shutil
import sqlite3
from datetime import datetime

CONSERVAR = 30


def _sello() -> str:
    return datetime.now().strftime("%Y-%m-%d-%H%M%S")


def es_valido(ruta: str) -> bool:
    try:
        con = sqlite3.connect(f"file:{ruta}?mode=ro", uri=True)
        try:
            return con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        finally:
            con.close()
    except sqlite3.DatabaseError:
        return False


def _copiar(origen: str, destino: str) -> None:
    """Copia consistente con la API de backup de SQLite (sirve con la base abierta)."""
    src = sqlite3.connect(origen)
    dst = sqlite3.connect(destino)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


def hacer(ruta_db: str, carpeta: str) -> str:
    os.makedirs(carpeta, exist_ok=True)
    destino = os.path.join(carpeta, f"docentes-{_sello()}.db")
    _copiar(ruta_db, destino)
    viejos = sorted(f for f in os.listdir(carpeta)
                    if f.startswith("docentes-") and f.endswith(".db"))
    for f in viejos[:-CONSERVAR]:
        os.remove(os.path.join(carpeta, f))
    return destino


def restaurar(ruta_respaldo: str, ruta_db: str) -> None:
    if not es_valido(ruta_respaldo):
        raise ValueError("El respaldo está dañado o no es una base de docentes.")
    previa = os.path.join(os.path.dirname(ruta_db),
                          f"antes-de-restaurar-{_sello()}.db")
    if os.path.exists(ruta_db):
        _copiar(ruta_db, previa)
    shutil.copyfile(ruta_respaldo, ruta_db)
