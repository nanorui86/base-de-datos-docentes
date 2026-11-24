"""Pruebas de los hallazgos de la revisión final (seguridad y pérdida de datos)."""
import io
import os
import re
import sqlite3
import time
from datetime import datetime

import openpyxl
import pytest
from docx import Document
from jinja2.exceptions import SecurityError

from basedocentes import (db, docentes, documentos, eventos, historial, lanzador,
                          migracion, planillas, respaldo)
from basedocentes.web import app as web
from basedocentes.web.app import crear_app


@pytest.fixture
def entorno(tmp_path):
    ruta = str(tmp_path / "docentes.db")
    con = db.conectar(ruta)
    docentes.crear(con, "BENÍTEZ", "Hugo", "20000001", fecha_ingreso="2015-03-01")
    con.close()
    cfg = {"salida": str(tmp_path / "salida"), "respaldos": str(tmp_path / "backups"),
           "carpeta_firmas": "", "plantillas": str(tmp_path / "plantillas")}
    return crear_app(ruta, cfg), ruta, cfg


def post(app, url, data=None, **kw):
    c = app.test_client()
    html = c.get("/").get_data(as_text=True)
    tok = re.search(r'name="csrf" content="([^"]+)"', html).group(1)
    return c.post(url, data={**(data or {}), "csrf": tok}, **kw), c


# ---- I1: otra página web no puede hablar con la app ----
def test_host_ajeno_se_rechaza(entorno):
    r = entorno[0].test_client().get("/", headers={"Host": "evil.example"})
    assert r.status_code == 400


def test_host_local_se_acepta(entorno):
    for host in ("127.0.0.1:5000", "localhost:5000"):
        assert entorno[0].test_client().get("/", headers={"Host": host}).status_code == 200


def test_cookie_de_sesion_estricta(entorno):
    assert entorno[0].config["SESSION_COOKIE_SAMESITE"] == "Strict"


# ---- I3: una plantilla subida no puede ejecutar código ----
def test_plantilla_con_codigo_malicioso_no_se_ejecuta(tmp_path):
    d = Document()
    d.add_paragraph("{{ ''.__class__.__mro__ }}")
    ruta = str(tmp_path / "mala.docx")
    d.save(ruta)
    with pytest.raises(SecurityError):
        documentos.generar(ruta, {}, str(tmp_path / "o.docx"))


def test_lote_sigue_si_una_plantilla_tiene_error(tmp_path):
    con = db.conectar(str(tmp_path / "t.db"))
    i = docentes.crear(con, "Pérez", "Ana", "1")
    e = eventos.crear(con, "J", "2026-11-24")
    eventos.marcar_presentes(con, e, [i])
    d = Document()
    d.add_paragraph("{{ nombre ")
    mala = str(tmp_path / "rota.docx")
    d.save(mala)
    r = eventos.emitir_constancias(con, e, str(tmp_path / "out"), None, mala)
    assert r.generados == [] and len(r.fallidos) == 1


# ---- I4: los cambios de estado necesitan fecha y no se rompen los años ----
@pytest.fixture
def con(tmp_path):
    return db.conectar(str(tmp_path / "t.db"))


def test_cambiar_estado_sin_fecha_queda_pendiente(con):
    """Decisión del usuario (24/11/2026): se puede cambiar sin fecha y cargarla después."""
    i = docentes.crear(con, "Pérez", "Ana", "1")
    docentes.cambiar_estado(con, i, "jubilado", None)
    assert docentes.obtener(con, i)["estado"] == "jubilado"
    assert docentes.con_fecha_pendiente(con) == {i}


def test_fecha_anterior_al_periodo_abierto_se_rechaza(con):
    i = docentes.crear(con, "Pérez", "Ana", "1", fecha_ingreso="2020-03-01")
    with pytest.raises(ValueError, match="anterior"):
        docentes.cambiar_estado(con, i, "baja", "2019-01-01")


def test_baja_deja_de_figurar_en_anios_posteriores(con):
    i = docentes.crear(con, "Pérez", "Ana", "1")
    docentes.cambiar_estado(con, i, "baja", "2026-03-01")
    assert historial.activos_en(con, 2030) == []


def test_cargar_fecha_de_ingreso_actualiza_el_primer_periodo(con):
    i = docentes.crear(con, "Pérez", "Ana", "1")
    assert len(historial.activos_en(con, 2015)) == 1
    docentes.actualizar(con, i, fecha_ingreso="2020-03-01")
    assert historial.activos_en(con, 2015) == []
    assert len(historial.activos_en(con, 2021)) == 1


def test_web_estado_sin_fecha_avisa_que_falta(entorno):
    app, ruta, _ = entorno
    r, c = post(app, "/docente/1/estado", {"estado": "baja", "fecha": ""},
                follow_redirects=True)
    assert "sin fecha" in r.get_data(as_text=True)
    assert sqlite3.connect(ruta).execute("SELECT estado FROM docente").fetchone()[0] == "baja"


# ---- I5: errores entendibles y sin confundir base bloqueada con dañada ----
def test_base_bloqueada_no_se_confunde_con_danada(tmp_path):
    ruta = tmp_path / "docentes.db"
    db.conectar(str(ruta)).close()
    c = sqlite3.connect(str(ruta), isolation_level=None)
    c.execute("BEGIN EXCLUSIVE")
    try:
        with pytest.raises(RuntimeError, match="en uso"):
            lanzador.preparar(str(tmp_path))
    finally:
        c.execute("ROLLBACK")
        c.close()


def test_config_ilegible_da_mensaje_claro(tmp_path):
    (tmp_path / "config.json").write_text('{"salida": "C:\\Mal\\Escapada"}', encoding="utf-8")
    with pytest.raises(RuntimeError, match="config.json"):
        lanzador.preparar(str(tmp_path))


def test_carpeta_inaccesible_da_mensaje_claro(tmp_path):
    (tmp_path / "archivo.txt").write_text("x")
    (tmp_path / "config.json").write_text(
        '{"salida": "archivo.txt/sub"}', encoding="utf-8")
    with pytest.raises(RuntimeError, match="carpeta"):
        lanzador.preparar(str(tmp_path))


def test_error_interno_se_muestra_en_castellano(entorno, monkeypatch):
    app, _, _ = entorno

    def roto(*a, **k):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(web.docentes, "buscar", roto)
    r = app.test_client().get("/")
    assert r.status_code == 500 and "No se pudo completar" in r.get_data(as_text=True)


def test_importar_archivo_roto_avisa_y_no_deja_basura(entorno):
    app, _, cfg = entorno
    r, _ = post(app, "/importar", {"anio": "2010",
                                   "archivo": (io.BytesIO(b"no es un zip"), "x.docx")},
                content_type="multipart/form-data")
    assert r.status_code == 200 and "No se pudo leer" in r.get_data(as_text=True)
    carpeta = os.path.join(cfg["salida"], "_importar")
    assert not os.path.isdir(carpeta) or os.listdir(carpeta) == []


def test_importaciones_pendientes_se_limpian_al_arrancar(tmp_path):
    ruta = str(tmp_path / "d.db")
    cfg = {"salida": str(tmp_path / "s"), "respaldos": str(tmp_path / "r"),
           "carpeta_firmas": "", "plantillas": str(tmp_path / "p")}
    os.makedirs(os.path.join(cfg["salida"], "_importar"))
    viejo = os.path.join(cfg["salida"], "_importar", "abc.xlsx")
    open(viejo, "wb").write(b"x")
    crear_app(ruta, cfg)
    assert not os.path.exists(viejo)


# ---- I6: respaldos por día ----
def test_tres_respaldos_por_dia_como_maximo(tmp_path):
    ruta = str(tmp_path / "docentes.db")
    db.conectar(ruta).close()
    carpeta = tmp_path / "backups"
    carpeta.mkdir()
    hoy = datetime.now().strftime("%Y-%m-%d")
    for i in range(6):
        (carpeta / f"docentes-{hoy}-0100{i:02d}.db").write_bytes(b"x")
    respaldo.hacer(ruta, str(carpeta))
    assert len(list(carpeta.glob(f"docentes-{hoy}-*.db"))) == 3


def test_no_se_respalda_si_la_app_no_pudo_abrir(tmp_path):
    db.conectar(str(tmp_path / "docentes.db")).close()
    cfg = lanzador.preparar(str(tmp_path), respaldar=False)
    assert os.listdir(cfg["respaldos"]) == []
    lanzador.respaldar(cfg)
    assert len(os.listdir(cfg["respaldos"])) == 1


# ---- I7: el bloqueo no se renueva si ya no es nuestro ----
def test_renovar_lock_propio(tmp_path):
    lanzador.tomar_lock(str(tmp_path))
    assert lanzador.renovar_lock(str(tmp_path)) is True


def test_renovar_lock_ajeno_avisa(tmp_path):
    lanzador.tomar_lock(str(tmp_path))
    (tmp_path / ".lock").write_text('{"host": "OTRA-PC", "pid": 1, "port": 1}')
    assert lanzador.renovar_lock(str(tmp_path)) is False


# ---- I8: libros de asistencia individuales ----
def test_generar_libros_de_un_anio(tmp_path):
    con = db.conectar(str(tmp_path / "t.db"))
    docentes.crear(con, "Pérez", "Ana", "1", fecha_ingreso="2015-03-01")
    docentes.crear(con, "Gómez", "Luis", "2", fecha_ingreso="2030-03-01")
    r = planillas.generar_libros(con, 2026, str(tmp_path / "Planillas 2026"))
    assert [os.path.basename(p) for p in r.generados] == ["PÉREZ, Ana.docx"]


def test_web_generar_libros(entorno):
    app, _, cfg = entorno
    r, c = post(app, "/anio/2026/libros", {"docentes": ["1"]})
    assert r.status_code == 302
    import time  # sin TESTING el trabajo corre en un hilo, como en la app real
    for _ in range(100):
        if c.get(r.headers["Location"] + ".json").get_json()["estado"] != "corriendo":
            break
        time.sleep(0.1)
    assert "BENÍTEZ, Hugo.docx" in c.get(r.headers["Location"]).get_data(as_text=True)
    assert os.path.exists(os.path.join(cfg["salida"], "Planillas 2026", "BENÍTEZ, Hugo.docx"))


# ---- Menores ----
def test_nombre_de_archivo_no_escapa_de_la_carpeta():
    n = eventos._nombre_archivo("..\\..\\X", "y")
    assert "\\" not in n and "/" not in n and not n.startswith(".")


def test_titulo_de_jornada_con_puntos_no_sube_de_carpeta():
    assert web._nombre_seguro("..") not in ("", "..", ".")


def test_reimportar_docentes_sin_dni_no_duplica(con):
    fila = {"Nombre": "Eva", "Apellidos": "Sosa", "DNI": None}
    migracion.importar_filas(con, [fila])
    r = migracion.importar_filas(con, [fila])
    assert r["importados"] == 0 and len(docentes.buscar(con)) == 1


def test_excel_no_escribe_formulas_de_texto_del_usuario(entorno):
    app, ruta, _ = entorno
    c = db.conectar(ruta)
    docentes.actualizar(c, 1, cohorte="=HYPERLINK(\"http://x\")")
    c.close()
    r = app.test_client().get("/anio/2026.xlsx")
    ws = openpyxl.load_workbook(io.BytesIO(r.data)).active
    assert not str(ws["C2"].value).startswith("=")


def test_subida_demasiado_grande_se_rechaza(entorno):
    assert entorno[0].config["MAX_CONTENT_LENGTH"] == 25 * 1024 * 1024
