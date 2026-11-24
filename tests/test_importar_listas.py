import os

import openpyxl
import pytest
from docx import Document

from basedocentes import db, docentes, historial, importar_listas, word


@pytest.fixture
def con(tmp_path):
    c = db.conectar(str(tmp_path / "t.db"))
    docentes.crear(c, "Pérez", "Ana", "30111222", fecha_ingreso="2018-03-01")
    docentes.crear(c, "Muiño", "Rosa", None, fecha_ingreso="2018-03-01")
    docentes.crear(c, "Gómez", "Luis", "20000001", fecha_ingreso="2018-03-01")
    return c


def xlsx(ruta, filas, encabezado=("Nombre", "Apellidos", "DNI")):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(list(encabezado))
    for f in filas:
        ws.append(list(f))
    wb.save(ruta)
    return str(ruta)


def test_leer_xlsx_por_encabezados(tmp_path):
    r = xlsx(tmp_path / "l.xlsx", [("Ana", "Pérez", 30111222.0), ("Rosa", "Muiño", None)])
    assert importar_listas.leer_lista(r) == [
        {"apellido": "Pérez", "nombre": "Ana", "dni": "30111222"},
        {"apellido": "Muiño", "nombre": "Rosa", "dni": ""}]


def test_leer_docx_con_lineas_apellido_coma_nombre(tmp_path):
    d = Document()
    d.add_paragraph("LISTA DE PERSONAL 2020")
    d.add_paragraph("PÉREZ, Ana\t\t")
    d.add_paragraph("Muiño, Rosa María  \t\t\t")
    ruta = str(tmp_path / "l.docx")
    d.save(ruta)
    assert importar_listas.leer_lista(ruta) == [
        {"apellido": "PÉREZ", "nombre": "Ana", "dni": ""},
        {"apellido": "Muiño", "nombre": "Rosa María", "dni": ""}]


def test_leer_doc_antiguo_con_word(tmp_path):
    d = Document()
    d.add_paragraph("PÉREZ, Ana		")
    docx = str(tmp_path / "l.docx")
    d.save(docx)
    word.con_documento(docx, lambda doc: doc.SaveAs2(str(tmp_path / "l.doc"), FileFormat=0))
    assert importar_listas.leer_lista(str(tmp_path / "l.doc")) == [
        {"apellido": "PÉREZ", "nombre": "Ana", "dni": ""}]


def test_coincide_por_dni_y_por_nombre_sin_tildes(con):
    filas = [{"apellido": "PEREZ", "nombre": "ANA", "dni": "30.111.222"},
             {"apellido": "MUINO", "nombre": "rosa", "dni": ""}]
    r = importar_listas.reconstruir_historial(con, 2020, filas)
    assert r["coinciden"] == 2


def test_nuevos_y_ausentes_se_informan(con):
    filas = [{"apellido": "Pérez", "nombre": "Ana", "dni": ""},
             {"apellido": "Nadie", "nombre": "Nuevo", "dni": ""}]
    r = importar_listas.reconstruir_historial(con, 2020, filas)
    assert r["nuevos"] == ["Nadie, Nuevo"]
    assert sorted(r["ausentes"]) == ["Gómez, Luis", "Muiño, Rosa"]


def test_no_modifica_sin_confirmar(con):
    antes = con.execute("SELECT COUNT(*) FROM periodo").fetchone()[0]
    importar_listas.reconstruir_historial(
        con, 2010, [{"apellido": "Pérez", "nombre": "Ana", "dni": ""}])
    assert con.execute("SELECT COUNT(*) FROM periodo").fetchone()[0] == antes
    assert historial.activos_en(con, 2010) == []


def test_aplicar_suma_el_periodo_y_no_se_duplica(con):
    filas = [{"apellido": "Pérez", "nombre": "Ana", "dni": ""}]
    importar_listas.reconstruir_historial(con, 2010, filas, aplicar=True)
    assert [d["apellido"] for d in historial.activos_en(con, 2010)] == ["Pérez"]
    n = con.execute("SELECT COUNT(*) FROM periodo").fetchone()[0]
    importar_listas.reconstruir_historial(con, 2010, filas, aplicar=True)
    assert con.execute("SELECT COUNT(*) FROM periodo").fetchone()[0] == n


def test_coincide_por_apellido_y_primer_nombre(tmp_path):
    c = db.conectar(str(tmp_path / "t2.db"))
    docentes.crear(c, "Álvarez", "María Laura", "1")
    r = importar_listas.reconstruir_historial(
        c, 2020, [{"apellido": "ALVAREZ", "nombre": "Maria", "dni": ""}])
    assert r["coinciden"] == 1 and r["nuevos"] == []
