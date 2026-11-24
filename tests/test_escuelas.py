import datetime
import os
import sqlite3
import zipfile

import pytest

from basedocentes import (db, docentes, documentos, eventos, instituciones,
                          migracion, planillas)


@pytest.fixture
def con(tmp_path):
    return db.conectar(str(tmp_path / "t.db"))


def dos_escuelas(con):
    a = instituciones.crear(con, escuela="ESCUELA DE PRUEBA", cue="0600001-00", diegep="1111",
                            region="7", distrito="Distrito X", nivel="SECUNDARIA")
    b = instituciones.crear(con, escuela="INSTITUTO DE PRUEBA", cue="0600002-00", diegep="2222",
                            region="7", distrito="Distrito X", nivel="TÉCNICA")
    return a, b


def texto(ruta):
    import html
    import re
    x = zipfile.ZipFile(ruta).read("word/document.xml").decode("utf8")
    return html.unescape(re.sub(r"<[^>]+>", "", x))


def test_base_nueva_tiene_una_escuela_vacia_para_completar(con):
    assert len(instituciones.listar(con)) == 1


def test_crear_reutiliza_la_escuela_vacia_inicial(con):
    a, b = dos_escuelas(con)
    assert [i["escuela"] for i in instituciones.listar(con)] == [
        "ESCUELA DE PRUEBA", "INSTITUTO DE PRUEBA"]
    assert a == 1 and b == 2


def test_actualizar_escuela(con):
    a, _ = dos_escuelas(con)
    instituciones.actualizar(con, a, diegep="4258")
    assert instituciones.obtener(con, a)["diegep"] == "4258"


def test_para_docente_usa_la_suya_o_la_primera_o_la_forzada(con):
    a, b = dos_escuelas(con)
    d1 = docentes.crear(con, "Pérez", "Ana", "1", institucion_id=b)
    d2 = docentes.crear(con, "Sosa", "Eva", "2")
    assert instituciones.para_docente(con, docentes.obtener(con, d1))["id"] == b
    assert instituciones.para_docente(con, docentes.obtener(con, d2))["id"] == a
    assert instituciones.para_docente(con, docentes.obtener(con, d1), forzada_id=a)["id"] == a


def test_constancia_sale_con_la_escuela_de_cada_docente(con, tmp_path):
    a, b = dos_escuelas(con)
    d1 = docentes.crear(con, "Pérez", "Ana", "1", institucion_id=a)
    d2 = docentes.crear(con, "Sosa", "Eva", "2", institucion_id=b)
    e = eventos.crear(con, "J", "2026-11-24")
    eventos.marcar_presentes(con, e, [d1, d2])
    r = eventos.emitir_constancias(con, e, str(tmp_path / "out"), None)
    por = {os.path.basename(p): texto(p) for p in r.generados}
    assert "ESCUELA DE PRUEBA" in por["PÉREZ, Ana.docx"] and "0600001-00" in por["PÉREZ, Ana.docx"]
    assert "INSTITUTO DE PRUEBA" in por["SOSA, Eva.docx"] and "0600002-00" in por["SOSA, Eva.docx"]


def test_constancia_con_escuela_forzada(con, tmp_path):
    a, b = dos_escuelas(con)
    d1 = docentes.crear(con, "Pérez", "Ana", "1", institucion_id=a)
    e = eventos.crear(con, "J", "2026-11-24")
    eventos.marcar_presentes(con, e, [d1])
    r = eventos.emitir_constancias(con, e, str(tmp_path / "out"), None, institucion_id=b)
    assert "INSTITUTO DE PRUEBA" in texto(r.generados[0])


def test_libros_con_escuela_forzada_no_rompen(con, tmp_path):
    a, b = dos_escuelas(con)
    docentes.crear(con, "Pérez", "Ana", "1", fecha_ingreso="2015-03-01", institucion_id=a)
    r = planillas.generar_libros(con, 2026, str(tmp_path / "L"), institucion_id=b)
    assert len(r.generados) == 1 and r.fallidos == []


def test_migracion_crea_las_escuelas_y_asigna_cada_docente(con):
    filas = [
        {"Nombre": "Ana", "Apellidos": "Pérez", "DNI": 1, "ESCUELA": "ESCUELA DE PRUEBA",
         "CUE": "0600001-00"},
        {"Nombre": "Eva", "Apellidos": "Sosa", "DNI": 2, "ESCUELA": "INSTITUTO DE PRUEBA",
         "CUE": "0600002-00", "DIEGEP": "2222"},
        {"Nombre": "Luis", "Apellidos": "Gómez", "DNI": 3},
        {"Nombre": "Rosa", "Apellidos": "Díaz", "DNI": 4, "ESCUELA": "INSTITUTO DE PRUEBA",
         "CUE": "0600002-00", "DISTRITO": "Distrito X"},
    ]
    migracion.importar_filas(con, filas)
    esc = {i["cue"]: i for i in instituciones.listar(con)}
    assert len(esc) == 2
    assert esc["0600002-00"]["diegep"] == "2222" and esc["0600002-00"]["distrito"] == "Distrito X"
    por = {d["apellido"]: d["institucion_id"] for d in docentes.buscar(con)}
    assert por["Pérez"] == esc["0600001-00"]["id"]
    assert por["Sosa"] == por["Díaz"] == esc["0600002-00"]["id"]
    assert por["Gómez"] is None


def test_base_vieja_con_una_sola_escuela_se_actualiza(tmp_path):
    """Una base creada antes de existir varias escuelas se convierte sin perder datos."""
    ruta = str(tmp_path / "vieja.db")
    c = sqlite3.connect(ruta)
    c.executescript("""
        CREATE TABLE institucion (id INTEGER PRIMARY KEY CHECK (id = 1), escuela TEXT DEFAULT '',
            cue TEXT DEFAULT '', diegep TEXT DEFAULT '', distrito TEXT DEFAULT '',
            representante_legal TEXT DEFAULT '', nivel TEXT DEFAULT '', region TEXT DEFAULT '');
        INSERT INTO institucion (id, escuela, cue) VALUES (1, 'ESCUELA VIEJA', '0600009-00');
        CREATE TABLE docente (id INTEGER PRIMARY KEY AUTOINCREMENT, apellido TEXT NOT NULL,
            nombre TEXT NOT NULL, tratamiento TEXT DEFAULT '', dni TEXT UNIQUE,
            cohorte TEXT DEFAULT '', email TEXT DEFAULT '', telefono TEXT DEFAULT '',
            telefono2 TEXT DEFAULT '', fecha_nacimiento TEXT, cargo TEXT DEFAULT '',
            turno TEXT DEFAULT '', estado TEXT NOT NULL DEFAULT 'activo',
            fecha_ingreso TEXT, fecha_baja TEXT, observaciones TEXT DEFAULT '',
            busqueda TEXT NOT NULL DEFAULT '');
        INSERT INTO docente (apellido, nombre, dni, busqueda) VALUES ('Pérez', 'Ana', '1', 'perez ana 1');
    """)
    c.commit()
    c.close()
    con = db.conectar(ruta)
    assert instituciones.listar(con)[0]["escuela"] == "ESCUELA VIEJA"
    b = instituciones.crear(con, escuela="OTRA", cue="0600010-00")
    assert b == 2
    assert docentes.buscar(con)[0]["institucion_id"] is None
