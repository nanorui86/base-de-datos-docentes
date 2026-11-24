import os
import sqlite3

import pytest

from basedocentes import db, docentes, respaldo


@pytest.fixture
def ruta_db(tmp_path):
    ruta = str(tmp_path / "docentes.db")
    con = db.conectar(ruta)
    docentes.crear(con, "Pérez", "Ana", "30111222")
    con.close()
    return ruta


def test_hacer_crea_copia_valida(ruta_db, tmp_path):
    copia = respaldo.hacer(ruta_db, str(tmp_path / "backups"))
    assert os.path.basename(copia).startswith("docentes-")
    assert respaldo.es_valido(copia)
    n = sqlite3.connect(copia).execute("SELECT COUNT(*) FROM docente").fetchone()[0]
    assert n == 1


def test_conserva_solo_30(ruta_db, tmp_path):
    carpeta = tmp_path / "backups"
    carpeta.mkdir()
    for i in range(35):
        (carpeta / f"docentes-2020-01-{i + 1:02d}-000000.db").write_bytes(b"x")
    respaldo.hacer(ruta_db, str(carpeta))
    assert len(list(carpeta.glob("docentes-*.db"))) == 30


def test_restaurar_guarda_copia_previa(ruta_db, tmp_path):
    carpeta = str(tmp_path / "backups")
    copia = respaldo.hacer(ruta_db, carpeta)
    con = db.conectar(ruta_db)
    docentes.crear(con, "Gómez", "Luis", "20000001")
    con.close()
    respaldo.restaurar(copia, ruta_db)
    n = sqlite3.connect(ruta_db).execute("SELECT COUNT(*) FROM docente").fetchone()[0]
    assert n == 1
    previas = [f for f in os.listdir(tmp_path) if f.startswith("antes-de-restaurar")]
    assert len(previas) == 1


def test_archivo_corrupto_no_es_valido(tmp_path):
    malo = tmp_path / "malo.db"
    malo.write_bytes(b"esto no es sqlite")
    assert respaldo.es_valido(str(malo)) is False


def test_restaurar_rechaza_corrupto(ruta_db, tmp_path):
    malo = tmp_path / "malo.db"
    malo.write_bytes(b"esto no es sqlite")
    with pytest.raises(ValueError, match="respaldo"):
        respaldo.restaurar(str(malo), ruta_db)
