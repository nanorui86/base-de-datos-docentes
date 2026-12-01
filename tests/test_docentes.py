import pytest

from basedocentes import db, docentes


@pytest.fixture
def con(tmp_path):
    return db.conectar(str(tmp_path / "t.db"))


def test_normalizar_dni_quita_puntos():
    assert docentes.normalizar_dni("12.345.678") == "12345678"


def test_crear_y_obtener(con):
    i = docentes.crear(con, "Pérez", "Ana", "30.111.222", cohorte="SEGUNDA COHORTE")
    d = docentes.obtener(con, i)
    assert d["apellido"] == "Pérez"
    assert d["dni"] == "30111222"
    assert d["cohorte"] == "SEGUNDA COHORTE"
    assert d["estado"] == "activo"


def test_dni_duplicado_falla(con):
    docentes.crear(con, "Pérez", "Ana", "30111222")
    with pytest.raises(ValueError, match="DNI"):
        docentes.crear(con, "Gómez", "Luis", "30.111.222")


def test_varios_docentes_sin_dni_conviven(con):
    a = docentes.crear(con, "Sosa", "Eva", "")
    b = docentes.crear(con, "Díaz", "Ana", None)
    assert docentes.obtener(con, a)["dni"] is None
    assert docentes.obtener(con, b)["dni"] is None


def test_buscar_sin_tildes_ni_mayusculas(con):
    docentes.crear(con, "BENÍTEZ", "Hugo", "20000001")
    docentes.crear(con, "Muiño", "Rosa", "20000002")
    assert [r["apellido"] for r in docentes.buscar(con, "benitez")] == ["BENÍTEZ"]
    assert [r["apellido"] for r in docentes.buscar(con, "MUINO")] == ["Muiño"]


def test_cambiar_estado_no_borra(con):
    i = docentes.crear(con, "Pérez", "Ana", "30111222")
    docentes.cambiar_estado(con, i, "jubilado", "2026-03-01", "jubilación ordinaria")
    assert [r["id"] for r in docentes.buscar(con, estado="jubilado")] == [i]
    assert docentes.buscar(con, estado="activo") == []


def test_estado_invalido_falla(con):
    i = docentes.crear(con, "Pérez", "Ana", "30111222")
    with pytest.raises(ValueError, match="estado"):
        docentes.cambiar_estado(con, i, "inexistente", None)


def test_actualizar_refresca_busqueda(con):
    i = docentes.crear(con, "Perez", "Ana", "30111222")
    docentes.actualizar(con, i, apellido="Núñez")
    assert [r["id"] for r in docentes.buscar(con, "nunez")] == [i]
    assert docentes.buscar(con, "perez") == []


def test_actualizar_completa_dni_faltante_y_busca_por_dni(con):
    i = docentes.crear(con, "Sosa", "Eva", None)
    docentes.actualizar(con, i, dni="30.111.222")
    assert docentes.obtener(con, i)["dni"] == "30111222"
    assert [r["id"] for r in docentes.buscar(con, "30111222")] == [i]


def test_actualizar_dni_duplicado_falla(con):
    docentes.crear(con, "Pérez", "Ana", "30111222")
    i = docentes.crear(con, "Sosa", "Eva", None)
    with pytest.raises(ValueError, match="DNI"):
        docentes.actualizar(con, i, dni="30.111.222")
