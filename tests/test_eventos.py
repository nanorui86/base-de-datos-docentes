import os

import pytest

from basedocentes import db, docentes, documentos, eventos


@pytest.fixture
def con(tmp_path):
    c = db.conectar(str(tmp_path / "t.db"))
    c.execute("UPDATE institucion SET escuela='Escuela de Prueba'")
    c.commit()
    return c


def alta(con, ap, nom, dni):
    return docentes.crear(con, ap, nom, dni, cargo="DOCENTE")


def test_crear_evento_con_horas_por_defecto(con):
    i = eventos.crear(con, "Primera jornada de noviembre", "2026-11-24")
    e = con.execute("SELECT * FROM evento WHERE id=?", (i,)).fetchone()
    assert (e["titulo"], e["fecha"], e["horas"]) == (
        "Primera jornada de noviembre", "2026-11-24", 4)


def test_marcar_presentes_reemplaza_la_lista(con):
    a, b, c = alta(con, "A", "a", "1"), alta(con, "B", "b", "2"), alta(con, "C", "c", "3")
    e = eventos.crear(con, "J", "2026-11-24")
    eventos.marcar_presentes(con, e, [a, b])
    eventos.marcar_presentes(con, e, [b, c])
    assert sorted(eventos.presentes(con, e)) == sorted([b, c])


def test_solo_presentes_reciben_constancia(con, tmp_path):
    a, b = alta(con, "Pérez", "Ana", "1"), alta(con, "Gómez", "Luis", "2")
    e = eventos.crear(con, "Primera jornada de noviembre", "2026-11-24")
    eventos.marcar_presentes(con, e, [a])
    r = eventos.emitir_constancias(con, e, str(tmp_path / "out"), None)
    assert [os.path.basename(p) for p in r.generados] == ["PÉREZ, Ana.docx"]
    assert r.fallidos == []
    assert os.listdir(tmp_path / "out") == ["PÉREZ, Ana.docx"]


def test_nombre_de_archivo_sin_caracteres_invalidos(con, tmp_path):
    a = alta(con, "D'Amore/Sosa: <Hnos>", "Ana?", "1")
    e = eventos.crear(con, "J", "2026-11-24")
    eventos.marcar_presentes(con, e, [a])
    r = eventos.emitir_constancias(con, e, str(tmp_path / "out"), None)
    nombre = os.path.basename(r.generados[0])
    assert not set(r'\/:*?"<>|') & set(nombre)
    assert nombre.endswith(".docx")


def test_homonimos_no_se_pisan(con, tmp_path):
    a, b = alta(con, "Pérez", "Ana", "1"), alta(con, "Pérez", "Ana", "2")
    e = eventos.crear(con, "J", "2026-11-24")
    eventos.marcar_presentes(con, e, [a, b])
    r = eventos.emitir_constancias(con, e, str(tmp_path / "out"), None)
    assert len(set(r.generados)) == 2


def test_archivo_bloqueado_no_corta_el_lote(con, tmp_path, monkeypatch):
    a, b = alta(con, "Pérez", "Ana", "1"), alta(con, "Sosa", "Eva", "2")
    e = eventos.crear(con, "J", "2026-11-24")
    eventos.marcar_presentes(con, e, [a, b])
    real = documentos.generar

    def generar(plantilla, ctx, salida, firma=None):
        if "PÉREZ" in salida:
            raise PermissionError("abierto en Word")
        return real(plantilla, ctx, salida, firma)

    monkeypatch.setattr(documentos, "generar", generar)
    r = eventos.emitir_constancias(con, e, str(tmp_path / "out"), None)
    assert [os.path.basename(p) for p in r.generados] == ["SOSA, Eva.docx"]
    assert len(r.fallidos) == 1 and "PÉREZ, Ana" in r.fallidos[0]
