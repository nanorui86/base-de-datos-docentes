import json
import os
import socket
import time

import pytest

from basedocentes import db, docentes, lanzador


def test_primer_arranque_toma_el_lock_y_segundo_lo_detecta(tmp_path):
    assert lanzador.tomar_lock(str(tmp_path)) is None
    quien = lanzador.tomar_lock(str(tmp_path))
    assert quien and socket.gethostname() in quien


def test_liberar_lock_permite_volver_a_abrir(tmp_path):
    lanzador.tomar_lock(str(tmp_path))
    lanzador.liberar_lock(str(tmp_path))
    assert lanzador.tomar_lock(str(tmp_path)) is None


def test_lock_viejo_se_considera_caido(tmp_path):
    lanzador.tomar_lock(str(tmp_path))
    ruta = tmp_path / ".lock"
    hace_13_horas = time.time() - 13 * 3600
    os.utime(ruta, (hace_13_horas, hace_13_horas))
    assert lanzador.tomar_lock(str(tmp_path)) is None


def test_lock_de_otra_pc_vigente_bloquea(tmp_path):
    (tmp_path / ".lock").write_text(json.dumps(
        {"host": "OTRA-PC", "pid": 1, "port": 5000}), encoding="utf-8")
    quien = lanzador.tomar_lock(str(tmp_path))
    assert quien and "OTRA-PC" in quien


def test_preparar_crea_config_y_base_nueva(tmp_path):
    cfg = lanzador.preparar(str(tmp_path))
    assert os.path.exists(tmp_path / "config.json")
    assert os.path.exists(cfg["ruta_db"])
    assert os.path.isdir(cfg["respaldos"])


def test_preparar_respeta_config_existente(tmp_path):
    (tmp_path / "config.json").write_text(
        json.dumps({"salida": str(tmp_path / "mis_docs")}), encoding="utf-8")
    assert lanzador.preparar(str(tmp_path))["salida"] == str(tmp_path / "mis_docs")


def test_hace_respaldo_al_abrir(tmp_path):
    con = db.conectar(str(tmp_path / "docentes.db"))
    docentes.crear(con, "Pérez", "Ana", "1")
    con.close()
    cfg = lanzador.preparar(str(tmp_path))
    copias = os.listdir(cfg["respaldos"])
    assert len(copias) == 1 and copias[0].startswith("docentes-")


def test_base_danada_no_se_pisa(tmp_path):
    (tmp_path / "docentes.db").write_bytes(b"esto no es sqlite")
    with pytest.raises(RuntimeError, match="dañada"):
        lanzador.preparar(str(tmp_path))
    assert (tmp_path / "docentes.db").read_bytes() == b"esto no es sqlite"
