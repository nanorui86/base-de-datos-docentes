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


def test_lock_vacio_o_danado_tras_corte_se_recupera(tmp_path):
    ruta = tmp_path / ".lock"
    ruta.write_bytes(b"")  # típico tras corte de luz / reinicio forzado
    hace_10s = time.time() - 10
    os.utime(ruta, (hace_10s, hace_10s))
    assert lanzador.tomar_lock(str(tmp_path)) is None


def test_lock_de_esta_pc_con_puerto_muerto_se_recupera(tmp_path):
    # Simula un reinicio donde Windows reutilizó el PID pero el puerto local ya no escucha
    puerto_cerrado = lanzador._puerto_libre()
    (tmp_path / ".lock").write_text(json.dumps(
        {"host": socket.gethostname(), "pid": os.getppid(), "port": puerto_cerrado}),
        encoding="utf-8")
    assert lanzador.tomar_lock(str(tmp_path), puerto=lanzador._puerto_libre()) is None


def test_monitor_cierra_al_cerrar_ultima_pestana():
    m = lanzador.MonitorActividad(ahora=0.0)
    m.pulso("tab1", ahora=1.0)
    m.pulso("tab2", ahora=2.0)
    # Al cerrar una de las dos pestañas, sigue viva
    m.cerrar_pestana("tab2", ahora=5.0)
    assert not m.debe_cerrar(ahora=25.0)
    # Al cerrar la última pestaña, espera unos segundos (por si fue navegación) y luego cierra
    m.cerrar_pestana("tab1", ahora=30.0)
    assert not m.debe_cerrar(ahora=35.0)
    assert m.debe_cerrar(ahora=41.0)


def test_monitor_no_cierra_durante_navegacion_ni_trabajo_en_curso():
    m = lanzador.MonitorActividad(ahora=0.0)
    m.pulso("tab1", ahora=1.0)
    m.cerrar_pestana("tab1", ahora=10.0)
    # Si hay un trabajo en segundo plano (ej. generando PDFs), nunca cierra
    assert not m.debe_cerrar(ahora=30.0, hay_trabajo=True)
    # Si la misma pestaña recargó otra pantalla antes de 10s, se cancela el cierre
    m.pulso("tab1", ahora=11.0)
    assert not m.debe_cerrar(ahora=30.0)


def test_monitor_cierra_si_navegador_muere_sin_avisar():
    m = lanzador.MonitorActividad(ahora=0.0)
    m.pulso("tab1", ahora=1.0)
    assert not m.debe_cerrar(ahora=100.0)
    assert m.debe_cerrar(ahora=200.0)


def test_resolver_carpeta_base_portatil_y_ubicacion_txt(tmp_path):
    dir_exe = tmp_path / "app"
    dir_exe.mkdir()
    # Sin ubicacion.txt: modo portátil (usa la carpeta del .exe)
    assert lanzador.resolver_carpeta_base(str(dir_exe)) == str(dir_exe)

    # Con ubicacion.txt (instalador Inno Setup): apunta a la carpeta compartida de datos
    compartida = tmp_path / "datos_compartidos"
    (dir_exe / "ubicacion.txt").write_text(f"\ufeff{compartida}\n", encoding="utf-8")
    assert lanzador.resolver_carpeta_base(str(dir_exe)) == str(compartida)
    assert compartida.is_dir()
