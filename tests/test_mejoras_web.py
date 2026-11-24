"""Mejoras pedidas tras probar la app con datos reales (24/11/2026)."""
import io
import json
import os
import re

import openpyxl
import pytest

from basedocentes import db, docentes, instituciones, lanzador
from basedocentes.web.app import crear_app


def armar(tmp_path, con_base=True):
    ruta = str(tmp_path / "docentes.db")
    con = db.conectar(ruta)
    a = instituciones.crear(con, escuela="ESCUELA DE PRUEBA", cue="0600001-00")
    b = instituciones.crear(con, escuela="INSTITUTO DE PRUEBA", cue="0600002-00")
    docentes.crear(con, "BENÍTEZ", "Hugo", "20.000.001", fecha_ingreso="2015-03-01",
                   institucion_id=a)
    docentes.crear(con, "Muiño", "Rosa", "20.000.002", fecha_ingreso="2015-03-01",
                   institucion_id=b)
    con.close()
    cfg = {"salida": str(tmp_path / "salida"), "respaldos": str(tmp_path / "backups"),
           "carpeta_firmas": "", "plantillas": str(tmp_path / "plantillas"),
           "listas": str(tmp_path / "listas")}
    if con_base:
        cfg["base"] = str(tmp_path)
        with open(tmp_path / "config.json", "w", encoding="utf-8") as f:
            json.dump(lanzador.POR_DEFECTO, f)
    app = crear_app(ruta, cfg)
    app.config["TESTING"] = True
    return app, cfg, (a, b)


def cliente(app):
    c = app.test_client()
    html = c.get("/").get_data(as_text=True)
    tok = re.search(r'name="csrf" content="([^"]+)"', html).group(1)

    def post(url, data=None, **kw):
        return c.post(url, data={**(data or {}), "csrf": tok}, **kw)
    return c, post


def test_busqueda_parcial_devuelve_solo_la_tabla(tmp_path):
    app, _, _ = armar(tmp_path)
    c, _ = cliente(app)
    t = c.get("/?q=benitez&parcial=1").get_data(as_text=True)
    assert "BENÍTEZ" in t and "Muiño" not in t and "<html" not in t and "Todos (" in t


def test_lista_filtra_mientras_se_escribe(tmp_path):
    app, _, _ = armar(tmp_path)
    c, _ = cliente(app)
    t = c.get("/").get_data(as_text=True)
    assert 'id="resultado"' in t and "parcial=1" in t


def test_abrir_carpeta_dentro_de_las_configuradas(tmp_path):
    app, cfg, _ = armar(tmp_path)
    abiertas = []
    app.config["ABRIR"] = abiertas.append
    carpeta = os.path.join(cfg["salida"], "Constancias 2026", "Jornada")
    os.makedirs(carpeta)
    c, post = cliente(app)
    assert post("/abrir", {"ruta": carpeta}).status_code == 204
    assert abiertas == [carpeta]


def test_abrir_carpeta_rechaza_rutas_ajenas(tmp_path):
    app, cfg, _ = armar(tmp_path)
    abiertas = []
    app.config["ABRIR"] = abiertas.append
    c, post = cliente(app)
    ajena = os.environ.get("SystemRoot", "C:\\Windows")
    assert post("/abrir", {"ruta": ajena}).status_code == 400
    assert post("/abrir", {"ruta": os.path.join(cfg["salida"], "..", "..")}).status_code == 400
    assert abiertas == []


def test_carpetas_se_guardan_en_config_json_y_rigen_enseguida(tmp_path):
    app, cfg, _ = armar(tmp_path)
    c, post = cliente(app)
    nueva = str(tmp_path / "otra" / "constancias")
    r = post("/carpetas", {"salida": nueva, "respaldos": "respaldos",
                           "plantillas": "plantillas_usuario", "listas": "Listas guardadas",
                           "carpeta_firmas": ""}, follow_redirects=True)
    assert "Carpetas guardadas" in r.get_data(as_text=True)
    guardado = json.load(open(tmp_path / "config.json", encoding="utf-8"))
    assert guardado["salida"] == nueva and guardado["listas"] == "Listas guardadas"
    assert cfg["salida"] == nueva and os.path.isdir(nueva)


def test_carpeta_de_firmas_inexistente_no_cambia_nada(tmp_path):
    app, cfg, _ = armar(tmp_path)
    c, post = cliente(app)
    antes = open(tmp_path / "config.json", encoding="utf-8").read()
    r = post("/carpetas", {"salida": cfg["salida"], "respaldos": cfg["respaldos"],
                           "plantillas": cfg["plantillas"], "listas": cfg["listas"],
                           "carpeta_firmas": str(tmp_path / "no_existe")},
             follow_redirects=True)
    assert "no existe" in r.get_data(as_text=True)
    assert open(tmp_path / "config.json", encoding="utf-8").read() == antes


def _lista_xlsx():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Apellidos", "Nombre", "DNI"])
    ws.append(["BENÍTEZ", "Hugo", 20000001])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def test_lista_importada_se_guarda_en_la_carpeta_de_listas(tmp_path):
    app, cfg, _ = armar(tmp_path)
    c, post = cliente(app)
    r = post("/importar", {"anio": "2012", "archivo": (_lista_xlsx(), "Lista 2012.xlsx")},
             content_type="multipart/form-data")
    token = re.search(r'name="token" value="([0-9a-f]+)"', r.get_data(as_text=True)).group(1)
    post("/importar/aplicar", {"token": token, "anio": "2012"})
    guardada = os.path.join(cfg["listas"], "2012", "Lista 2012.xlsx")
    assert os.path.exists(guardada)
    assert "Lista 2012.xlsx" in c.get("/importar").get_data(as_text=True)


def test_importar_no_cambia_los_datos_actuales(tmp_path):
    app, cfg, _ = armar(tmp_path)
    c, post = cliente(app)
    antes = [tuple(r) for r in db.conectar(str(tmp_path / "docentes.db"), False).execute(
        "SELECT apellido, nombre, dni, cohorte, estado FROM docente ORDER BY id")]
    r = post("/importar", {"anio": "2012", "archivo": (_lista_xlsx(), "L.xlsx")},
             content_type="multipart/form-data")
    token = re.search(r'name="token" value="([0-9a-f]+)"', r.get_data(as_text=True)).group(1)
    post("/importar/aplicar", {"token": token, "anio": "2012"})
    despues = [tuple(r) for r in db.conectar(str(tmp_path / "docentes.db"), False).execute(
        "SELECT apellido, nombre, dni, cohorte, estado FROM docente ORDER BY id")]
    assert antes == despues


def test_guardar_lista_del_anio_en_la_carpeta(tmp_path):
    app, cfg, _ = armar(tmp_path)
    c, post = cliente(app)
    r = post("/anio/2026/guardar", follow_redirects=True)
    carpeta = os.path.join(cfg["listas"], "2026")
    assert sorted(os.listdir(carpeta)) == ["Lista de personal 2026.docx",
                                           "Lista de personal 2026.xlsx"]
    assert "Lista de personal 2026.xlsx" in r.get_data(as_text=True)


def test_escuelas_se_listan_crean_y_editan(tmp_path):
    app, _, (a, b) = armar(tmp_path)
    c, post = cliente(app)
    t = c.get("/escuela").get_data(as_text=True)
    assert "ESCUELA DE PRUEBA" in t and "INSTITUTO DE PRUEBA" in t
    post("/escuela", {"id": str(a), "escuela": "ESCUELA DE PRUEBA", "cue": "0600001-00",
                      "diegep": "4258"})
    post("/escuela", {"id": "", "escuela": "TERCERA", "cue": "0600003-00"})
    con = db.conectar(str(tmp_path / "docentes.db"), False)
    assert instituciones.obtener(con, a)["diegep"] == "4258"
    assert len(instituciones.listar(con)) == 3


def test_la_ficha_guarda_la_escuela_del_docente(tmp_path):
    app, _, (a, b) = armar(tmp_path)
    c, post = cliente(app)
    post("/docente/1", {"apellido": "BENÍTEZ", "nombre": "Hugo", "institucion_id": str(b)})
    con = db.conectar(str(tmp_path / "docentes.db"), False)
    assert docentes.obtener(con, 1)["institucion_id"] == b
    post("/docente/1", {"apellido": "BENÍTEZ", "nombre": "Hugo", "institucion_id": ""})
    assert docentes.obtener(con, 1)["institucion_id"] is None


def test_emitir_con_escuela_inexistente_se_rechaza(tmp_path):
    app, _, _ = armar(tmp_path)
    c, post = cliente(app)
    post("/eventos", {"titulo": "J", "fecha": "2026-11-24", "horas": "4"})
    assert post("/evento/1/emitir", {"institucion": "999"}).status_code == 400


def test_plantilla_base_se_puede_bajar_para_editarla(tmp_path):
    app, _, _ = armar(tmp_path)
    c, _ = cliente(app)
    r = c.get("/plantillas/base/constancia_jornada.docx")
    assert r.status_code == 200 and r.data[:4] == b"PK\x03\x04"
    assert c.get("/plantillas/base/../../app.py").status_code == 404
    assert c.get("/plantillas/base/otra.docx").status_code == 404


def test_las_acciones_largas_muestran_cartel_de_espera(tmp_path):
    app, _, _ = armar(tmp_path)
    c, post = cliente(app)
    post("/eventos", {"titulo": "J", "fecha": "2026-11-24", "horas": "4"})
    assert "data-ocupado" in c.get("/evento/1").get_data(as_text=True)
    assert "data-ocupado" in c.get("/anio/2026").get_data(as_text=True)
    assert 'id="ocupado"' in c.get("/").get_data(as_text=True)
