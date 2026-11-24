import io
import re

import pytest

from basedocentes import db, docentes
from basedocentes.web.app import crear_app


@pytest.fixture
def entorno(tmp_path):
    ruta = str(tmp_path / "docentes.db")
    con = db.conectar(ruta)
    docentes.crear(con, "BENÍTEZ", "Hugo", "20.000.001", cohorte="SEGUNDA COHORTE",
                   fecha_ingreso="2015-03-01")
    docentes.crear(con, "Muiño", "Rosa", None)
    con.close()
    firmas = tmp_path / "firmas"
    firmas.mkdir()
    (firmas / "Firma Prueba.png").write_bytes(b"png")
    cfg = {"salida": str(tmp_path / "salida"), "respaldos": str(tmp_path / "backups"),
           "carpeta_firmas": str(firmas), "plantillas": str(tmp_path / "plantillas")}
    app = crear_app(ruta, cfg)
    app.config["TESTING"] = True
    return app, ruta, cfg


class Cliente:
    """Cliente que mantiene la sesión y manda el token CSRF."""

    def __init__(self, app):
        self.c = app.test_client()

    def get(self, url, **kw):
        return self.c.get(url, **kw)

    def token(self):
        html = self.c.get("/").get_data(as_text=True)
        return re.search(r'name="csrf" content="([^"]+)"', html).group(1)

    def post(self, url, data=None, con_token=True, **kw):
        data = dict(data or {})
        if con_token:
            data["csrf"] = self.token()
        return self.c.post(url, data=data, **kw)


@pytest.fixture
def cli(entorno):
    return Cliente(entorno[0])


def texto(r):
    return r.get_data(as_text=True)


def test_lista_muestra_docentes(cli):
    t = texto(cli.get("/"))
    assert "BENÍTEZ, Hugo" in t and "Muiño, Rosa" in t


def test_sin_dni_se_marca(cli):
    assert "Sin DNI" in texto(cli.get("/"))


def test_busqueda_sin_tildes(cli):
    t = texto(cli.get("/?q=benitez"))
    assert "BENÍTEZ" in t and "Muiño" not in t


def test_filtro_por_estado(cli):
    t = texto(cli.get("/?estado=jubilado"))
    assert "BENÍTEZ" not in t


def test_alta_de_docente(cli):
    r = cli.post("/docente/nuevo", {"apellido": "Sosa", "nombre": "Eva",
                                    "dni": "30.111.222", "cohorte": "PRIMERA COHORTE"},
                 follow_redirects=True)
    assert "Sosa, Eva" in texto(r)


def test_dni_duplicado_muestra_mensaje(cli):
    r = cli.post("/docente/nuevo", {"apellido": "Otro", "nombre": "X", "dni": "20000001"})
    assert r.status_code == 200 and "Ya existe un docente con el DNI 20000001" in texto(r)


def test_baja_no_borra(cli, entorno):
    r = cli.post("/docente/1/estado", {"estado": "baja", "fecha": "2026-03-01",
                                        "motivo": "renuncia"}, follow_redirects=True)
    assert "Baja" in texto(r)
    assert "BENÍTEZ" in texto(cli.get("/?estado=baja"))
    assert "BENÍTEZ" not in texto(cli.get("/?estado=activo"))


def test_post_sin_token_se_rechaza(cli):
    r = cli.post("/docente/nuevo", {"apellido": "X", "nombre": "Y", "dni": "1"},
                 con_token=False)
    assert r.status_code == 400


def test_lista_del_anio_y_descargas(cli):
    assert "BENÍTEZ" in texto(cli.get("/anio/2026"))
    x = cli.get("/anio/2026.xlsx")
    assert x.status_code == 200 and x.data[:2] == b"PK"
    w = cli.get("/anio/2026.docx")
    assert w.status_code == 200 and w.data[:2] == b"PK"


def test_pagina_ayuda_responde(cli):
    assert cli.get("/ayuda").status_code == 200


def test_respaldo_manual(cli, entorno):
    r = cli.post("/respaldos/hacer", follow_redirects=True)
    assert r.status_code == 200 and "docentes-" in texto(r)


def test_restaurar_rechaza_rutas_fuera_de_la_carpeta(cli):
    r = cli.post("/respaldos/restaurar", {"archivo": "../../docentes.db"})
    assert r.status_code == 400


def test_datos_de_la_escuela(cli):
    cli.post("/escuela", {"escuela": "Escuela de Prueba", "cue": "1", "diegep": "2",
                          "distrito": "D", "region": "7", "nivel": "SECUNDARIA",
                          "representante_legal": "R"})
    assert "Escuela de Prueba" in texto(cli.get("/escuela"))


def test_jornada_y_constancias(cli, entorno):
    cli.post("/escuela", {"escuela": "Escuela de Prueba", "cue": "1", "diegep": "2",
                          "distrito": "D", "region": "7", "nivel": "SECUNDARIA",
                          "representante_legal": "R"})
    cli.post("/eventos", {"titulo": "Primera jornada de noviembre",
                          "fecha": "2026-11-24", "horas": "4"})
    cli.post("/evento/1/presentes", {"presentes": ["1"]})
    r = cli.post("/evento/1/emitir", {"firma": "", "formato": "docx"})
    assert r.status_code == 302
    assert "BENÍTEZ, Hugo.docx" in texto(cli.get(r.headers["Location"]))


def test_firma_con_ruta_fuera_de_la_carpeta_se_rechaza(cli):
    cli.post("/eventos", {"titulo": "J", "fecha": "2026-11-24", "horas": "4"})
    cli.post("/evento/1/presentes", {"presentes": ["1"]})
    r = cli.post("/evento/1/emitir", {"firma": "../x.png", "formato": "docx"})
    assert r.status_code == 400


def test_subir_plantilla(cli, entorno):
    r = cli.post("/plantillas", {"nombre": "Otra constancia", "tipo": "constancia",
                                 "archivo": (io.BytesIO(b"PK\x03\x04x"), "otra.docx")},
                 content_type="multipart/form-data", follow_redirects=True)
    assert "Otra constancia" in texto(r)


def test_campo_extra(cli):
    cli.post("/campos", {"nombre": "Título habilitante"})
    assert "Título habilitante" in texto(cli.get("/docente/1"))


def _lista_xlsx():
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Nombre", "Apellidos", "DNI"])
    ws.append(["Hugo", "BENÍTEZ", 20000001])
    ws.append(["Nuevo", "Nadie", None])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def test_importar_lista_vista_previa_no_modifica(cli):
    r = cli.post("/importar", {"anio": "2010", "archivo": (_lista_xlsx(), "lista.xlsx")},
                 content_type="multipart/form-data")
    t = texto(r)
    assert r.status_code == 200 and "Nadie, Nuevo" in t and "Aplicar" in t
    assert "BENÍTEZ" not in texto(cli.get("/anio/2010"))


def test_importar_lista_aplicar_suma_el_anio(cli):
    r = cli.post("/importar", {"anio": "2010", "archivo": (_lista_xlsx(), "lista.xlsx")},
                 content_type="multipart/form-data")
    token = re.search(r'name="token" value="([0-9a-f]+)"', texto(r)).group(1)
    r = cli.post("/importar/aplicar", {"token": token, "anio": "2010"}, follow_redirects=True)
    assert r.status_code == 200
    assert "BENÍTEZ" in texto(cli.get("/anio/2010"))


def test_importar_token_invalido_se_rechaza(cli):
    r = cli.post("/importar/aplicar", {"token": "../../x", "anio": "2010"})
    assert r.status_code == 400


def test_cerrar_la_app_llama_al_apagado(entorno):
    app, _, _ = entorno
    llamadas = []
    app.config["APAGAR"] = lambda: llamadas.append(1)
    c = Cliente(app)
    r = c.post("/salir")
    assert r.status_code == 200 and llamadas == [1]


def test_cerrar_la_app_llama_al_apagado(entorno):
    app, _, _ = entorno
    llamadas = []
    app.config["APAGAR"] = lambda: llamadas.append(1)
    c = Cliente(app)
    r = c.post("/salir")
    assert r.status_code == 200 and llamadas == [1]
