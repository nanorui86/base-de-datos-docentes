import pytest

from basedocentes import db, docentes, migracion


@pytest.fixture
def con(tmp_path):
    return db.conectar(str(tmp_path / "t.db"))


def fila(**kw):
    base = {
        "Tratamiento": "Prof.", "Nombre": "Ana", "Apellidos": "Pérez",
        "CARGO": "Docente", "DNI": 30111222, "COHORTE": "SEGUNDA COHORTE",
        "CUE": "600000000", "TELÉFONO": "2262 111111", "TELÉFONO 2": "",
        "Email": "ana@example.com", "REPRESENTANTE LEGAL": "Fulano de Tal",
        "DISTRITO": "Distrito X", "DIEGEP": "1234", "ESCUELA": "Escuela de Prueba",
    }
    return base | kw


def test_mapea_columnas(con):
    migracion.importar_filas(con, [fila()])
    d = docentes.buscar(con, "perez")[0]
    assert d["apellido"] == "Pérez"
    assert d["nombre"] == "Ana"
    assert d["dni"] == "30111222"
    assert d["cohorte"] == "SEGUNDA COHORTE"
    assert d["email"] == "ana@example.com"
    assert d["telefono"] == "2262 111111"
    assert d["tratamiento"] == "Prof."


def test_dni_numerico_con_decimal(con):
    migracion.importar_filas(con, [fila(DNI=30111222.0)])
    assert docentes.buscar(con)[0]["dni"] == "30111222"


def test_institucion_se_toma_una_vez(con):
    migracion.importar_filas(con, [fila(), fila(DNI=2, Apellidos="Gómez")])
    inst = con.execute("SELECT * FROM institucion").fetchone()
    assert inst["escuela"] == "Escuela de Prueba"
    assert inst["cue"] == "600000000"
    assert inst["diegep"] == "1234"
    assert inst["distrito"] == "Distrito X"
    assert inst["representante_legal"] == "Fulano de Tal"


def test_fila_sin_dni_se_importa_y_se_informa(con):
    r = migracion.importar_filas(con, [
        fila(), fila(DNI=None, Apellidos="Sosa"), fila(DNI="", Apellidos="Díaz")])
    assert r["importados"] == 3
    assert len(r["sin_dni"]) == 2 and "Sosa" in r["sin_dni"][0]
    assert docentes.buscar(con, "sosa")[0]["dni"] is None


def test_fila_vacia_se_omite(con):
    r = migracion.importar_filas(con, [fila(Nombre="", Apellidos="", DNI=None)])
    assert r["importados"] == 0
    assert len(r["omitidos"]) == 1


def test_reimportar_no_duplica(con):
    migracion.importar_filas(con, [fila()])
    r = migracion.importar_filas(con, [fila()])
    assert r["importados"] == 0
    assert len(docentes.buscar(con)) == 1


def test_tratamiento_que_repite_el_nombre_se_descarta(con):
    # En el Access, 'Tratamiento' suele traer "APELLIDO, NOMBRE" (se usa en la combinación).
    migracion.importar_filas(con, [
        fila(Tratamiento="PÉREZ, ANA"), fila(DNI=2, Apellidos="Gómez", Tratamiento="Prof.")])
    assert docentes.buscar(con, "perez")[0]["tratamiento"] == ""
    assert docentes.buscar(con, "gomez")[0]["tratamiento"] == "Prof."
