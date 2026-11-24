"""Pantallas de horas planta."""
import io
import re

import openpyxl
import pytest

from basedocentes import db, docentes, planilla_horas as ph
from basedocentes.web.app import crear_app
from tests.test_horas_planilla import armar_xlsx


@pytest.fixture
def entorno(tmp_path):
    ruta = str(tmp_path / "docentes.db")
    c = db.conectar(ruta)
    docentes.crear(c, "AGUIRRE", "Marta", "1", fecha_ingreso="2015-03-01")
    docentes.crear(c, "BENAVIDEZ", "Mario David", "2", fecha_ingreso="2015-03-01")
    docentes.crear(c, "CÁRDENAS", "Lucía", "3", fecha_ingreso="2015-03-01")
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

    xlsx = str(tmp_path / "hs.xlsx")
    armar_xlsx(xlsx)
    return app, ruta, cl, post, xlsx


def importar(post, xlsx, anio="2026", **extra):
    with open(xlsx, "rb") as f:
        return post(f"/horas/{anio}/importar", {"archivo": (io.BytesIO(f.read()), "hs.xlsx"),
                                                **extra}, content_type="multipart/form-data",
                    follow_redirects=True)


def texto(r):
    return r.get_data(as_text=True)


def test_horas_sin_planilla_ofrece_cargarla(entorno):
    app, ruta, cl, post, xlsx = entorno
    t = texto(cl.get("/horas/2026"))
    assert "Todavía no hay planilla" in t and "Cargar desde Excel" in t


def test_horas_redirige_al_ultimo_anio_con_datos(entorno):
    app, ruta, cl, post, xlsx = entorno
    importar(post, xlsx)
    assert cl.get("/horas").headers["Location"].endswith("/horas/2026")


def test_importar_desde_la_pantalla_y_ver_la_tabla(entorno):
    app, ruta, cl, post, xlsx = entorno
    t = texto(importar(post, xlsx))
    assert "AGUIRRE, Marta" in t and "BAJA 3 hs" in t and "AL 31/03/2026" in t
    assert "FERRERO ARIAS, Silvia" in t and "sin ficha" in t.lower()


def test_importar_dos_veces_no_pisa_sin_confirmar(entorno):
    app, ruta, cl, post, xlsx = entorno
    importar(post, xlsx)
    assert "ya tiene horas cargadas" in texto(importar(post, xlsx))
    c = db.conectar(ruta, inicializar=False)
    ph.guardar_fila(c, ph.filas(c, 2026)[0]["id"], {"nota": "mi nota"})
    c.close()
    importar(post, xlsx, reemplazar="1")
    c = db.conectar(ruta, inicializar=False)
    assert ph.filas(c, 2026)[0]["nota"] == ""        # se reemplazó, a pedido


def test_importar_un_archivo_que_no_es_excel(entorno):
    app, ruta, cl, post, xlsx = entorno
    r = post("/horas/2026/importar", {"archivo": (io.BytesIO(b"hola"), "x.txt")},
             content_type="multipart/form-data", follow_redirects=True)
    assert "Elegí la planilla de Excel" in texto(r)


def test_guardar_las_celdas_editadas(entorno):
    app, ruta, cl, post, xlsx = entorno
    importar(post, xlsx)
    c = db.conectar(ruta, inicializar=False)
    f = next(x for x in ph.filas(c, 2026) if x["nombre"].startswith("AGUIRRE"))
    c.close()
    r = post("/horas/2026/guardar", {f"f{f['id']}_sub_1": "6", f"f{f['id']}_nota": "Folio 4",
                                     "corte": "AL 30/06/2026"}, follow_redirects=True)
    assert "Guardado" in texto(r) and "AL 30/06/2026" in texto(r)
    c = db.conectar(ruta, inicializar=False)
    g = next(x for x in ph.filas(c, 2026) if x["nombre"].startswith("AGUIRRE"))
    assert g["sub_1"] == "6" and g["nota"] == "Folio 4" and g["total"] == "22"


def test_guardar_no_toca_filas_de_otro_anio_ni_campos_ajenos(entorno):
    app, ruta, cl, post, xlsx = entorno
    importar(post, xlsx)
    c = db.conectar(ruta, inicializar=False)
    ph.crear_anio(c, 2027, desde=2026)
    f27 = ph.filas(c, 2027)[0]
    c.close()
    r = post("/horas/2026/guardar", {f"f{f27['id']}_sub_1": "99", "f99999_sub_1": "1",
                                     f"f{f27['id']}_docente_id": "5"})
    assert r.status_code in (200, 302)
    c = db.conectar(ruta, inicializar=False)
    assert ph.filas(c, 2027)[0]["sub_1"] == f27["sub_1"]


def test_nuevo_anio_desde_la_pantalla(entorno):
    app, ruta, cl, post, xlsx = entorno
    importar(post, xlsx)
    t = texto(post("/horas/2027/crear", follow_redirects=True))
    assert "AGUIRRE, Marta" in t and "2027" in t
    assert "FERRERO ARIAS, Silvia" not in t


def test_crear_un_anio_que_ya_existe_avisa(entorno):
    app, ruta, cl, post, xlsx = entorno
    importar(post, xlsx)
    assert "ya existe" in texto(post("/horas/2026/crear", follow_redirects=True))


def test_descargar_en_excel(entorno):
    app, ruta, cl, post, xlsx = entorno
    importar(post, xlsx)
    r = cl.get("/horas/2026.xlsx")
    assert r.status_code == 200 and "spreadsheetml" in r.headers["Content-Type"]
    ws = openpyxl.load_workbook(io.BytesIO(r.data)).active
    assert ws["B4"].value == "AGUIRRE, Marta" and ws["J6"].value == "BAJA 3 hs"


def test_descargar_un_anio_inexistente_da_404(entorno):
    assert entorno[2].get("/horas/2030.xlsx").status_code == 404


def test_agregar_y_quitar_un_docente(entorno):
    app, ruta, cl, post, xlsx = entorno
    importar(post, xlsx)
    c = db.conectar(ruta, inicializar=False)
    nuevo = docentes.crear(c, "ZAPATA", "Hugo", "9")
    c.close()
    assert "ZAPATA, Hugo" in texto(post("/horas/2026/agregar", {"docente": str(nuevo)},
                                             follow_redirects=True))
    c = db.conectar(ruta, inicializar=False)
    fid = next(f["id"] for f in ph.filas(c, 2026) if f["nombre"].startswith("ZAPATA"))
    c.close()
    assert "Se quitó a ZAPATA, Hugo" in texto(post(f"/horas/fila/{fid}/quitar",
                                                        follow_redirects=True))
    c = db.conectar(ruta, inicializar=False)
    assert not any(f["nombre"].startswith("ZAPATA") for f in ph.filas(c, 2026))
    assert c.execute("SELECT COUNT(*) FROM docente WHERE apellido = 'ZAPATA'").fetchone()[0] == 1


def test_crear_ficha_desde_la_pantalla(entorno):
    app, ruta, cl, post, xlsx = entorno
    importar(post, xlsx)
    c = db.conectar(ruta, inicializar=False)
    fid = next(f["id"] for f in ph.filas(c, 2026) if f["nombre"].startswith("FERRERO"))
    c.close()
    assert "Se creó la ficha" in texto(post(f"/horas/fila/{fid}/ficha", follow_redirects=True))
    c = db.conectar(ruta, inicializar=False)
    assert c.execute(
        "SELECT COUNT(*) FROM docente WHERE apellido = 'FERRERO ARIAS'").fetchone()[0] == 1


def test_vincular_desde_la_pantalla(entorno):
    app, ruta, cl, post, xlsx = entorno
    importar(post, xlsx)
    c = db.conectar(ruta, inicializar=False)
    fid = next(f["id"] for f in ph.filas(c, 2026) if f["nombre"].startswith("FERRERO"))
    otro = docentes.crear(c, "FERRERO", "Silvia Beatriz", "77")
    c.close()
    assert "Vinculada" in texto(post(f"/horas/fila/{fid}/vincular", {"docente": str(otro)},
                                     follow_redirects=True))


def test_la_ficha_muestra_las_horas_por_anio(entorno):
    app, ruta, cl, post, xlsx = entorno
    importar(post, xlsx)
    c = db.conectar(ruta, inicializar=False)
    did = c.execute("SELECT id FROM docente WHERE apellido = 'AGUIRRE'").fetchone()[0]
    c.close()
    t = texto(cl.get(f"/docente/{did}"))
    assert "Horas planta" in t and "/horas/2026" in t


def test_el_menu_tiene_horas(entorno):
    assert "Horas planta" in texto(entorno[2].get("/"))


def test_fila_inexistente_da_404(entorno):
    app, ruta, cl, post, xlsx = entorno
    assert post("/horas/fila/999/quitar").status_code == 404
