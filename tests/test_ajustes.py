"""Ajustes pedidos el 24/11/2026: estado sin fecha, turno, formato de salida, varias PCs,
importación de un Excel con una hoja por año."""
import datetime
import html
import io
import os
import re
import zipfile

import openpyxl
import pytest

from basedocentes import db, docentes, eventos, historial, importar_listas
from basedocentes.web.app import crear_app

HOY = datetime.date.today()


@pytest.fixture
def con(tmp_path):
    c = db.conectar(str(tmp_path / "t.db"))
    docentes.crear(c, "Pérez", "Ana", "1", fecha_ingreso="2015-03-01")
    return c


def anios(con, id):
    return {a for a in range(2015, HOY.year + 1)
            if id in {d["id"] for d in historial.activos_en(con, a)}}


# ---------- estado sin fecha ----------
def test_cambiar_estado_sin_fecha_se_permite(con):
    docentes.cambiar_estado(con, 1, "jubilado", None, "")
    d = docentes.obtener(con, 1)
    assert d["estado"] == "jubilado" and d["fecha_baja"] is None


def test_baja_sin_fecha_figura_en_el_pasado_pero_no_en_el_anio_actual(con):
    docentes.cambiar_estado(con, 1, "baja", None, "")
    a = anios(con, 1)
    assert 2015 in a and HOY.year - 1 in a and HOY.year not in a


def test_jubilado_sigue_en_las_listas_porque_puede_seguir_trabajando(con):
    docentes.cambiar_estado(con, 1, "jubilado", "2022-05-01", "")
    assert anios(con, 1) == set(range(2015, HOY.year + 1))
    assert docentes.obtener(con, 1)["fecha_baja"] is None  # jubilarse no es una baja


def test_jubilado_sin_fecha_tambien_sigue_en_las_listas(con):
    docentes.cambiar_estado(con, 1, "jubilado", None, "")
    assert anios(con, 1) == set(range(2015, HOY.year + 1))
    assert docentes.con_fecha_pendiente(con) == {1}


def test_jubilado_sin_fecha_no_aparece_antes_de_su_ingreso(con):
    i = docentes.crear(con, "Sosa", "Eva", "2", fecha_ingreso="2020-03-01")
    docentes.cambiar_estado(con, i, "jubilado", None, "")
    assert min(anios(con, i)) == 2020


def test_jubilado_que_despues_se_da_de_baja_deja_de_figurar(con):
    docentes.cambiar_estado(con, 1, "jubilado", "2022-05-01", "")
    docentes.cambiar_estado(con, 1, "baja", "2024-12-31", "")
    assert anios(con, 1) == set(range(2015, 2025))
    assert docentes.obtener(con, 1)["fecha_baja"] == "2024-12-31"


def test_fecha_pendiente_se_lista_y_se_completa(con):
    docentes.cambiar_estado(con, 1, "baja", None, "")
    assert docentes.con_fecha_pendiente(con) == {1}
    docentes.completar_fecha(con, 1, "2022-05-01")
    assert docentes.con_fecha_pendiente(con) == set()
    assert docentes.obtener(con, 1)["fecha_baja"] == "2022-05-01"
    assert anios(con, 1) == set(range(2015, 2023))


def test_completar_fecha_anterior_al_inicio_se_rechaza(con):
    docentes.cambiar_estado(con, 1, "jubilado", None, "")
    with pytest.raises(ValueError, match="anterior"):
        docentes.completar_fecha(con, 1, "2010-01-01")


def test_completar_fecha_sin_pendiente_falla(con):
    with pytest.raises(ValueError, match="no tiene"):
        docentes.completar_fecha(con, 1, "2022-05-01")


def test_cambio_con_fecha_sigue_funcionando(con):
    docentes.cambiar_estado(con, 1, "baja", "2020-06-30", "")
    assert anios(con, 1) == set(range(2015, 2021))
    assert docentes.con_fecha_pendiente(con) == set()


# ---------- web ----------
def armar(tmp_path):
    ruta = str(tmp_path / "docentes.db")
    c = db.conectar(ruta)
    docentes.crear(c, "Pérez", "Ana", "1", fecha_ingreso="2015-03-01")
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


def test_web_estado_sin_fecha_y_completarla_despues(tmp_path):
    app, cfg, cl, post = armar(tmp_path)
    r = post("/docente/1/estado", {"estado": "jubilado", "fecha": ""}, follow_redirects=True)
    t = r.get_data(as_text=True)
    assert "Falta la fecha" in t and "Estado actualizado" in t
    assert "fecha pendiente" in cl.get("/").get_data(as_text=True).lower()
    r = post("/docente/1/fecha", {"fecha": "2022-05-01"}, follow_redirects=True)
    assert "Falta la fecha" not in r.get_data(as_text=True)
    assert "fecha pendiente" not in cl.get("/").get_data(as_text=True).lower()


def test_web_completar_fecha_invalida_avisa(tmp_path):
    app, cfg, cl, post = armar(tmp_path)
    r = post("/docente/1/fecha", {"fecha": "2022-05-01"}, follow_redirects=True)
    assert "no tiene" in r.get_data(as_text=True)


# ---------- turno ----------
def texto(ruta):
    x = zipfile.ZipFile(ruta).read("word/document.xml").decode("utf8")
    return html.unescape(re.sub(r"<[^>]+>", "", x))


def test_constancia_con_turno_elegido(con, tmp_path):
    e = eventos.crear(con, "J", "2026-11-24")
    eventos.marcar_presentes(con, e, [1])
    r = eventos.emitir_constancias(con, e, str(tmp_path / "o"), None, turno="TARDE")
    assert "TARDE" in texto(r.generados[0])


def test_turno_elegido_no_pisa_si_se_deja_en_blanco(con, tmp_path):
    docentes.actualizar(con, 1, turno="MAÑANA")
    e = eventos.crear(con, "J", "2026-11-24")
    eventos.marcar_presentes(con, e, [1])
    r = eventos.emitir_constancias(con, e, str(tmp_path / "o"), None)
    assert "MAÑANA" in texto(r.generados[0])


def test_web_emitir_con_turno(tmp_path):
    app, cfg, cl, post = armar(tmp_path)
    post("/eventos", {"titulo": "J", "fecha": "2026-11-24", "horas": "4"})
    post("/evento/1/presentes", {"presentes": "1"})
    r = post("/evento/1/emitir", {"formato": "docx", "turno": "VESPERTINO"})
    assert r.status_code == 302 and "/trabajo/" in r.headers["Location"]
    docx = [f for f in os.listdir(os.path.join(cfg["salida"], "Constancias 2026", "J"))]
    assert "VESPERTINO" in texto(os.path.join(cfg["salida"], "Constancias 2026", "J", docx[0]))


# ---------- formato de salida ----------
def emitir(tmp_path, formato):
    app, cfg, cl, post = armar(tmp_path)
    post("/eventos", {"titulo": "J", "fecha": "2026-11-24", "horas": "4"})
    post("/evento/1/presentes", {"presentes": "1"})
    post("/evento/1/emitir", {"formato": formato})
    return sorted(os.listdir(os.path.join(cfg["salida"], "Constancias 2026", "J")))


def test_formato_word_deja_solo_word(tmp_path):
    assert emitir(tmp_path, "docx") == ["PÉREZ, Ana.docx"]


def test_formato_pdf_deja_solo_pdf(tmp_path):
    assert emitir(tmp_path, "pdf") == ["PÉREZ, Ana.pdf"]


def test_formato_ambos_deja_los_dos(tmp_path):
    assert emitir(tmp_path, "ambos") == ["PÉREZ, Ana.docx", "PÉREZ, Ana.pdf"]


# ---------- varias PCs ----------
def test_ruta_con_letra_de_unidad_avisa_que_solo_existe_en_esta_pc(tmp_path):
    app, cfg, cl, post = armar(tmp_path)
    r = post("/carpetas", {"salida": str(tmp_path / "x"), "respaldos": "respaldos",
                           "plantillas": "pl", "listas": "Listas guardadas",
                           "carpeta_firmas": ""}, follow_redirects=True)
    t = r.get_data(as_text=True)
    assert "Carpetas guardadas" in t and "solo existe en esta PC" in t


def test_ruta_relativa_o_de_red_no_avisa(tmp_path):
    app, cfg, cl, post = armar(tmp_path)
    r = post("/carpetas", {"salida": "Documentos", "respaldos": "respaldos",
                           "plantillas": "pl", "listas": "Listas guardadas",
                           "carpeta_firmas": ""}, follow_redirects=True)
    assert "solo existe en esta PC" not in r.get_data(as_text=True)


def test_la_pantalla_de_carpetas_dice_en_que_pc_esta(tmp_path):
    app, cfg, cl, post = armar(tmp_path)
    t = cl.get("/carpetas").get_data(as_text=True)
    assert "Esta PC" in t and "varias PCs" in t


# ---------- Excel con una hoja por año ----------
def libro_por_anio():
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for anio, nombres in ((2021, ["Pérez, Ana", "Gómez, Luis"]), (2022, ["Pérez, Ana"])):
        ws = wb.create_sheet(f"Hs Planta (Personal) {anio}")
        ws.append(["", f"{anio}", "Total de"])
        ws.append(["", "NOMBRE APELLIDO", "Hrs"])
        for n in nombres:
            ws.append(["", n, "3"])
        ws.append(["", "Total", "6"])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def test_leer_hojas_por_anio(tmp_path):
    ruta = tmp_path / "h.xlsx"
    ruta.write_bytes(libro_por_anio().getvalue())
    por = importar_listas.leer_xlsx_por_anio(str(ruta))
    assert sorted(por) == [2021, 2022]
    assert [f["apellido"] for f in por[2021]] == ["Pérez", "Gómez"]


def test_xlsx_comun_sin_anios_en_las_hojas_devuelve_vacio(tmp_path):
    wb = openpyxl.Workbook()
    wb.active.append(["Apellidos", "Nombre", "DNI"])
    ruta = tmp_path / "c.xlsx"
    wb.save(ruta)
    assert importar_listas.leer_xlsx_por_anio(str(ruta)) == {}


def test_web_importar_excel_con_varios_anios(tmp_path):
    app, cfg, cl, post = armar(tmp_path)
    r = post("/importar", {"anio": "2000", "archivo": (libro_por_anio(), "Horas.xlsx")},
             content_type="multipart/form-data")
    t = r.get_data(as_text=True)
    assert "2021" in t and "2022" in t and "una hoja por año" in t
    token = re.search(r'name="token" value="([0-9a-f]+)"', t).group(1)
    r = post("/importar/aplicar", {"token": token, "anio": "multi"}, follow_redirects=True)
    assert r.status_code == 200
    assert os.path.exists(os.path.join(cfg["listas"], "Varios años", "Horas.xlsx"))
