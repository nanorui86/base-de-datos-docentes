import pytest

from basedocentes import db, docentes, historial


@pytest.fixture
def con(tmp_path):
    return db.conectar(str(tmp_path / "t.db"))


def apellidos(filas):
    return [f["apellido"] for f in filas]


def test_baja_2026_figura_en_2025_no_en_2027(con):
    i = docentes.crear(con, "Pérez", "Ana", "1", fecha_ingreso="2010-03-01")
    docentes.cambiar_estado(con, i, "baja", "2026-03-01")
    assert apellidos(historial.activos_en(con, 2025)) == ["Pérez"]
    assert apellidos(historial.activos_en(con, 2026)) == ["Pérez"]
    assert historial.activos_en(con, 2027) == []


def test_jubilado_2026_sigue_figurando_en_2027(con):
    i = docentes.crear(con, "Pérez", "Ana", "1", fecha_ingreso="2010-03-01")
    docentes.cambiar_estado(con, i, "jubilado", "2026-03-01")
    assert apellidos(historial.activos_en(con, 2027)) == ["Pérez"]


def test_sin_fecha_de_ingreso_cuenta_como_activo(con):
    docentes.crear(con, "Gómez", "Luis", "2")
    assert apellidos(historial.activos_en(con, 2015)) == ["Gómez"]


def test_no_figura_antes_de_ingresar(con):
    docentes.crear(con, "Gómez", "Luis", "2", fecha_ingreso="2024-03-01")
    assert historial.activos_en(con, 2023) == []


def test_reincorporacion_dos_periodos(con):
    i = docentes.crear(con, "Sosa", "Eva", "3", fecha_ingreso="2015-03-01")
    docentes.cambiar_estado(con, i, "baja", "2018-12-31")
    docentes.cambiar_estado(con, i, "activo", "2022-03-01")
    assert apellidos(historial.activos_en(con, 2016)) == ["Sosa"]
    assert historial.activos_en(con, 2020) == []
    assert apellidos(historial.activos_en(con, 2023)) == ["Sosa"]


def test_agregar_periodo_pasado(con):
    i = docentes.crear(con, "Sosa", "Eva", "3", fecha_ingreso="2020-03-01")
    historial.agregar_periodo(con, i, "2015-03-01", "2017-12-31")
    assert apellidos(historial.activos_en(con, 2016)) == ["Sosa"]


def test_orden_con_enie_y_tildes(con):
    for ap, dni in [("Zárate", "4"), ("Muiño", "5"), ("Álvarez", "6"), ("Muñoz", "7")]:
        docentes.crear(con, ap, "X", dni)
    assert apellidos(historial.activos_en(con, 2026)) == [
        "Álvarez", "Muiño", "Muñoz", "Zárate"]
