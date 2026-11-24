"""Generación de documentos elegida y en segundo plano, con avance y cancelación."""
import datetime
import os
import re
import threading
import time

import pytest

from basedocentes import db, docentes, documentos, planillas, trabajos
from basedocentes.web.app import crear_app


# ---------- registro de trabajos ----------
def esperar(t, segundos=5):
    limite = time.time() + segundos
    while t.estado == "corriendo" and time.time() < limite:
        time.sleep(0.02)


def test_trabajo_termina_y_cuenta_el_avance():
    reg = trabajos.Registro()

    def tarea(t):
        for i in range(3):
            t.avanzar(i + 1, f"doc {i}")
        t.generados.append("a")

    t = reg.iniciar("x", 3, "c", tarea)
    esperar(t)
    assert t.estado == "terminado" and t.hechos == 3 and t.generados == ["a"]


def test_trabajo_se_puede_cancelar():
    reg = trabajos.Registro()
    arranco = threading.Event()

    def tarea(t):
        for i in range(1000):
            if t.cancelado:
                return
            t.avanzar(i, "")
            arranco.set()
            time.sleep(0.01)

    t = reg.iniciar("x", 1000, "c", tarea)
    arranco.wait(2)
    t.cancelar()
    esperar(t)
    assert t.estado == "cancelado" and t.hechos < 1000


def test_no_se_inician_dos_trabajos_a_la_vez():
    reg = trabajos.Registro()
    libre = threading.Event()
    t = reg.iniciar("x", 1, "c", lambda t: libre.wait(3))
    with pytest.raises(RuntimeError, match="en curso"):
        reg.iniciar("y", 1, "c", lambda t: None)
    libre.set()
    esperar(t)
    assert reg.iniciar("z", 1, "c", lambda t: None, sincrono=True).estado == "terminado"


def test_error_inesperado_queda_registrado():
    reg = trabajos.Registro()

    def tarea(t):
        raise OSError("sin acceso a la carpeta")

    t = reg.iniciar("x", 1, "c", tarea, sincrono=True)
    assert t.estado == "error" and "sin acceso" in t.error


def test_datos_para_la_pantalla():
    reg = trabajos.Registro()
    t = reg.iniciar("Libros", 4, "C:/x", lambda t: t.avanzar(2, "PÉREZ"), sincrono=True)
    d = t.datos()
    assert d["total"] == 4 and d["hechos"] == 2 and d["estado"] == "terminado"
    assert d["titulo"] == "Libros" and d["carpeta"] == "C:/x"


# ---------- lote con avance y cancelación ----------
@pytest.fixture
def con(tmp_path):
    c = db.conectar(str(tmp_path / "t.db"))
    for i, (ap, no) in enumerate([("Pérez", "Ana"), ("Sosa", "Eva"), ("Gómez", "Luis")], 1):
        docentes.crear(c, ap, no, str(i), fecha_ingreso="2015-03-01")
    return c


def test_lote_informa_el_avance_y_se_detiene_al_cancelar(con, tmp_path):
    vistos = []
    cancelar = {"si": False}

    def progreso(hechos, total, nombre):
        vistos.append((hechos, total))
        if hechos == 2:
            cancelar["si"] = True

    r = planillas.generar_libros(con, 2026, str(tmp_path / "L"), progreso=progreso,
                                 cancelado=lambda: cancelar["si"])
    assert vistos == [(1, 3), (2, 3)] and len(r.generados) == 2


def test_libros_solo_de_los_elegidos(con, tmp_path):
    r = planillas.generar_libros(con, 2026, str(tmp_path / "L"), ids=[2])
    assert [os.path.basename(p) for p in r.generados] == ["SOSA, Eva.docx"]
    assert os.listdir(tmp_path / "L") == ["SOSA, Eva.docx"]


def test_libro_de_un_docente_que_no_estuvo_activo_ese_anio(con, tmp_path):
    docentes.cambiar_estado(con, 1, "baja", "2018-12-31", "")
    r = planillas.generar_libros(con, 2026, str(tmp_path / "L"), ids=[1])
    assert len(r.generados) == 1  # si lo eligieron a mano, se genera


# ---------- web ----------
def armar(tmp_path):
    ruta = str(tmp_path / "docentes.db")
    c = db.conectar(ruta)
    for i, (ap, no) in enumerate([("Pérez", "Ana"), ("Sosa", "Eva"), ("Gómez", "Luis")], 1):
        docentes.crear(c, ap, no, str(i), fecha_ingreso="2015-03-01")
    c.close()
    cfg = {"salida": str(tmp_path / "salida"), "respaldos": str(tmp_path / "bk"),
           "carpeta_firmas": "", "plantillas": str(tmp_path / "pl"),
           "listas": str(tmp_path / "listas"), "base": str(tmp_path)}
    app = crear_app(ruta, cfg)
    app.config["TESTING"] = True
    cl = app.test_client()
    tok = re.search(r'name="csrf" content="([^"]+)"',
                    cl.get("/").get_data(as_text=True)).group(1)

    def post(url, data=None, **kw):
        return cl.post(url, data={**(data or {}), "csrf": tok}, **kw)
    return app, cfg, cl, post


def test_pantalla_del_anio_permite_elegir_docentes(tmp_path):
    app, cfg, cl, post = armar(tmp_path)
    t = cl.get("/anio/2026").get_data(as_text=True)
    assert t.count('name="docentes"') == 3 and "Seleccionar todos" in t


def test_generar_libros_sin_elegir_a_nadie_no_hace_nada(tmp_path):
    app, cfg, cl, post = armar(tmp_path)
    r = post("/anio/2026/libros", {}, follow_redirects=True)
    assert "Elegí al menos un docente" in r.get_data(as_text=True)
    assert not os.path.exists(os.path.join(cfg["salida"], "Planillas 2026"))


def test_generar_libros_de_los_elegidos_y_ver_el_resultado(tmp_path):
    app, cfg, cl, post = armar(tmp_path)
    r = post("/anio/2026/libros", {"docentes": ["1", "3"]}, follow_redirects=True)
    t = r.get_data(as_text=True)
    assert "GÓMEZ, Luis.docx" in t and "PÉREZ, Ana.docx" in t and "SOSA" not in t
    assert sorted(os.listdir(os.path.join(cfg["salida"], "Planillas 2026"))) == [
        "GÓMEZ, Luis.docx", "PÉREZ, Ana.docx"]


def test_estado_del_trabajo_en_json(tmp_path):
    app, cfg, cl, post = armar(tmp_path)
    r = post("/anio/2026/libros", {"docentes": ["2"]})
    assert r.status_code == 302
    ident = re.search(r"/trabajo/(\d+)", r.headers["Location"]).group(1)
    d = cl.get(f"/trabajo/{ident}.json").get_json()
    assert d["estado"] == "terminado" and d["hechos"] == 1 and d["total"] == 1


def test_trabajo_inexistente_da_404(tmp_path):
    app, cfg, cl, post = armar(tmp_path)
    assert cl.get("/trabajo/99").status_code == 404
    assert post("/trabajo/99/cancelar").status_code == 404


def test_cancelar_desde_la_web(tmp_path):
    app, cfg, cl, post = armar(tmp_path)
    libre = threading.Event()
    t = app.config["TRABAJOS"].iniciar("x", 5, "c", lambda t: libre.wait(3))
    r = post(f"/trabajo/{t.id}/cancelar", follow_redirects=True)
    assert r.status_code == 200 and t.cancelado
    libre.set()


def test_libro_de_un_solo_docente_desde_su_ficha(tmp_path):
    app, cfg, cl, post = armar(tmp_path)
    r = post("/docente/2/libro", {"anio": "2026"}, follow_redirects=True)
    assert "SOSA, Eva.docx" in r.get_data(as_text=True)
    assert os.listdir(os.path.join(cfg["salida"], "Planillas 2026")) == ["SOSA, Eva.docx"]
    assert "Libro de asistencia" in cl.get("/docente/2").get_data(as_text=True)


def test_emitir_constancias_tambien_muestra_el_avance_y_el_resultado(tmp_path):
    app, cfg, cl, post = armar(tmp_path)
    post("/eventos", {"titulo": "J", "fecha": "2026-11-24", "horas": "4"})
    post("/evento/1/presentes", {"presentes": ["1", "2"]})
    r = post("/evento/1/emitir", {"formato": "docx"}, follow_redirects=True)
    t = r.get_data(as_text=True)
    assert "PÉREZ, Ana.docx" in t and "SOSA, Eva.docx" in t
    assert len(os.listdir(os.path.join(cfg["salida"], "Constancias 2026", "J"))) == 2
