"""Pruebas de unificación y eliminación segura de fichas docentes duplicadas."""
import re
from urllib.parse import quote, unquote

import pytest

from basedocentes import db, docentes, eventos, historial, planilla_horas as ph
from basedocentes.web.app import crear_app


def _armar_web(tmp_path):
    ruta = str(tmp_path / "docentes.db")
    con = db.conectar(ruta)
    d1 = docentes.crear(
        con, "López", "Sofía", None,
        cargo="Profesora de Historia", fecha_ingreso="2020-03-01",
    )
    d2 = docentes.crear(
        con, "Lopez", "Sofia", "28.451.902",
        email="sofia.lopez@ejemplo.test", telefono="11-4000-1111",
    )
    d3 = docentes.crear(
        con, "Martínez", "Juan", "30.111.222",
        fecha_ingreso="2021-03-01",
    )
    con.close()
    cfg = {
        "salida": str(tmp_path / "salida"),
        "respaldos": str(tmp_path / "respaldos"),
        "carpeta_firmas": "",
        "plantillas": str(tmp_path / "plantillas"),
        "listas": str(tmp_path / "listas"),
    }
    app = crear_app(ruta, cfg)
    app.config["TESTING"] = True
    cli = app.test_client()
    tok = re.search(
        r'name="csrf" content="([^"]+)"',
        cli.get("/").get_data(as_text=True),
    ).group(1)

    def post(url, data=None, **kw):
        return cli.post(url, data={**(data or {}), "csrf": tok}, **kw)

    return app, ruta, cli, post, (d1, d2, d3)


# ---------- 1. Lógica de negocio: unificar ----------

def test_unificar_completo_campos_periodos_asistencias_horas_y_extras(tmp_path):
    con = db.conectar(str(tmp_path / "t.db"))
    esc_id = con.execute(
        "INSERT INTO institucion (escuela, diegep) VALUES ('Escuela Modelo', '9999')"
    ).lastrowid
    con.commit()

    prin = docentes.crear(
        con, "López", "Sofía", None,
        cargo="Profesora de Historia",
        observaciones="Observación principal",
    )
    dup = docentes.crear(
        con, "Lopez", "Sofia", "28.451.902",
        tratamiento="Prof.",
        email="sofia.lopez@ejemplo.test",
        telefono="11-5555-0101",
        cargo="Cargo distinto que no debe pisar",
        fecha_ingreso="2020-03-01",
        institucion_id=esc_id,
        observaciones="Nota del duplicado",
    )

    # Períodos: 1 repetido exacto y 1 distinto en el duplicado
    historial.agregar_periodo(con, prin, "2018-01-01", "2018-12-31")
    historial.agregar_periodo(con, dup, "2018-01-01", "2018-12-31")
    historial.agregar_periodo(con, dup, "2017-01-01", "2017-12-31")

    # Jornadas / asistencias: 2 compartidas (con emitida en distinto lado) + 1 solo en duplicado
    ev1 = eventos.crear(con, "Jornada 1", "2025-05-10", 4)
    ev2 = eventos.crear(con, "Jornada 2", "2025-06-10", 4)
    ev3 = eventos.crear(con, "Jornada 3", "2025-07-01", 4)
    eventos.marcar_presentes(con, ev1, [prin, dup])
    con.execute(
        "UPDATE asistencia SET emitida = '2025-05-10 10:00' WHERE evento_id = ? AND docente_id = ?",
        (ev1, dup),
    )
    eventos.marcar_presentes(con, ev2, [prin, dup])
    con.execute(
        "UPDATE asistencia SET emitida = '2025-06-10 09:00' WHERE evento_id = ? AND docente_id = ?",
        (ev2, prin),
    )
    eventos.marcar_presentes(con, ev3, [dup])
    con.execute(
        "UPDATE asistencia SET emitida = '2025-07-01 11:00' WHERE evento_id = ? AND docente_id = ?",
        (ev3, dup),
    )
    con.commit()

    # Horas planta: 2025 solo en duplicado (se reasigna); 2026 en ambos (sin IntegrityError, queda sin ficha)
    ph.crear_anio(con, 2025)
    f_dup_2025 = ph.agregar_docente(con, 2025, dup)
    ph.guardar_fila(con, f_dup_2025, {"sub_1": "6", "nota": "Titular 2025"})

    ph.crear_anio(con, 2026)
    f_prin_2026 = ph.agregar_docente(con, 2026, prin)
    ph.guardar_fila(con, f_prin_2026, {"sub_1": "8"})
    f_dup_2026 = ph.agregar_docente(con, 2026, dup)
    ph.guardar_fila(con, f_dup_2026, {"sub_2": "4", "nota": "Revisar 2026"})

    # Campos extra
    c_legajo = con.execute("INSERT INTO campo_extra (nombre) VALUES ('Legajo')").lastrowid
    c_obra = con.execute("INSERT INTO campo_extra (nombre) VALUES ('Obra social')").lastrowid
    c_cuit = con.execute("INSERT INTO campo_extra (nombre) VALUES ('CUIT')").lastrowid
    con.execute("INSERT INTO valor_extra (docente_id, campo_id, valor) VALUES (?, ?, '')", (prin, c_legajo))
    con.execute("INSERT INTO valor_extra (docente_id, campo_id, valor) VALUES (?, ?, 'L-402')", (dup, c_legajo))
    con.execute("INSERT INTO valor_extra (docente_id, campo_id, valor) VALUES (?, ?, 'OSDE')", (prin, c_obra))
    con.execute("INSERT INTO valor_extra (docente_id, campo_id, valor) VALUES (?, ?, 'IOMA')", (dup, c_obra))
    con.execute("INSERT INTO valor_extra (docente_id, campo_id, valor) VALUES (?, ?, '27-28451902-4')", (dup, c_cuit))
    con.commit()

    res = docentes.unificar(con, prin, dup)

    # Ficha duplicada eliminada y principal actualizada
    with pytest.raises(KeyError):
        docentes.obtener(con, dup)
    d = docentes.obtener(con, prin)
    assert d["dni"] == "28451902"
    assert "28451902" in d["busqueda"]
    assert d["tratamiento"] == "Prof."
    assert d["email"] == "sofia.lopez@ejemplo.test"
    assert d["telefono"] == "11-5555-0101"
    assert d["fecha_ingreso"] == "2020-03-01"
    assert d["institucion_id"] == esc_id
    assert d["cargo"] == "Profesora de Historia"  # conserva valor ya cargado
    assert "Observación principal" in d["observaciones"]
    assert "Nota del duplicado" in d["observaciones"]

    # Períodos: no duplicó 2018 ni el inicial de 2020, sí trajo 2017
    periodos = con.execute(
        "SELECT estado, desde, hasta FROM periodo WHERE docente_id = ? ORDER BY COALESCE(desde, ''), id",
        (prin,),
    ).fetchall()
    claves = [(p["estado"], p["desde"], p["hasta"]) for p in periodos]
    assert claves.count(("activo", "2018-01-01", "2018-12-31")) == 1
    assert ("activo", "2017-01-01", "2017-12-31") in claves
    assert ("activo", "2020-03-01", None) in claves
    assert len(claves) == 3

    # Asistencias: las 3 jornadas presentes con constancia emitida conservada
    asist = {
        r["evento_id"]: r["emitida"]
        for r in con.execute("SELECT evento_id, emitida FROM asistencia WHERE docente_id = ?", (prin,))
    }
    assert asist == {
        ev1: "2025-05-10 10:00",
        ev2: "2025-06-10 09:00",
        ev3: "2025-07-01 11:00",
    }

    # Horas planta: 2025 pasó al principal; 2026 conservó ambas filas (la del duplicado sin ficha)
    fila_2025 = ph.fila(con, f_dup_2025)
    assert fila_2025["docente_id"] == prin
    assert fila_2025["sub_1"] == "6"
    assert ph.fila(con, f_prin_2026)["docente_id"] == prin
    fila_2026_dup = ph.fila(con, f_dup_2026)
    assert fila_2026_dup["docente_id"] is None
    assert fila_2026_dup["sub_2"] == "4" and fila_2026_dup["nota"] == "Revisar 2026"

    # Campos extra: completó Legajo y CUIT, conservó Obra social
    extras = {
        r["campo_id"]: r["valor"]
        for r in con.execute("SELECT campo_id, valor FROM valor_extra WHERE docente_id = ?", (prin,))
    }
    assert extras[c_legajo] == "L-402"
    assert extras[c_obra] == "OSDE"
    assert extras[c_cuit] == "27-28451902-4"

    # Resumen y FK íntegras
    assert res["horas_movidas"] == 1
    assert res["horas_desvinculadas"] == 1
    assert res["periodos_movidos"] == 1
    assert res["asistencias_movidas"] == 1
    assert res["asistencias_combinadas"] == 1
    assert res["extras_movidos"] == 2
    assert "sin vincular" in res["resumen"]
    assert con.execute("PRAGMA foreign_key_check").fetchall() == []


def test_unificar_no_duplica_observacion_ni_copia_baja_a_docente_activo(tmp_path):
    con = db.conectar(str(tmp_path / "t.db"))
    prin = docentes.crear(
        con, "Gómez", "Laura", "27.100.200",
        fecha_ingreso="2021-03-01", observaciones="Turno mañana",
    )
    dup = docentes.crear(
        con, "Gomez", "Laura", None,
        observaciones="turno manana",
    )
    docentes.cambiar_estado(con, dup, "baja", "2024-12-31", "Error de carga")

    docentes.unificar(con, prin, dup)
    d = docentes.obtener(con, prin)
    assert d["estado"] == "activo"
    assert d["fecha_baja"] is None
    assert d["en_listas"] == 1
    assert d["observaciones"] == "Turno mañana"


def test_unificar_errores_controlados(tmp_path):
    con = db.conectar(str(tmp_path / "t.db"))
    d1 = docentes.crear(con, "Martínez", "Juan", "30.111.222")

    with pytest.raises(ValueError, match="consigo misma"):
        docentes.unificar(con, d1, d1)
    with pytest.raises(KeyError):
        docentes.unificar(con, 9999, d1)
    with pytest.raises(KeyError):
        docentes.unificar(con, d1, 9999)


# ---------- 2. Lógica de negocio: resumen_vinculos, candidatos y eliminar ----------

def test_resumen_vinculos_y_eliminar_ficha_vacia(tmp_path):
    con = db.conectar(str(tmp_path / "t.db"))
    d1 = docentes.crear(con, "Ferreyra", "Diego", None)

    v = docentes.resumen_vinculos(con, d1)
    assert v == {
        "periodos": 1,
        "asistencias": 0,
        "asistencias_emitidas": 0,
        "horas": 0,
        "extras": 0,
    }

    res = docentes.eliminar(con, d1)
    assert res["horas_desvinculadas"] == 0
    assert "Ferreyra, Diego" in res["resumen"]
    with pytest.raises(KeyError):
        docentes.obtener(con, d1)
    assert con.execute("SELECT COUNT(*) FROM periodo WHERE docente_id = ?", (d1,)).fetchone()[0] == 0
    assert con.execute("PRAGMA foreign_key_check").fetchall() == []


def test_eliminar_ficha_con_horas_planta_conserva_fila_desvinculada(tmp_path):
    con = db.conectar(str(tmp_path / "t.db"))
    d1 = docentes.crear(con, "Ramos", "Verónica", "31.555.666", fecha_ingreso="2022-03-01")
    ev = eventos.crear(con, "Jornada Institucional", "2026-04-15", 4)
    eventos.marcar_presentes(con, ev, [d1])
    ph.crear_anio(con, 2026)
    fila_id = ph.agregar_docente(con, 2026, d1)
    ph.guardar_fila(con, fila_id, {"sub_1": "12", "nota": "Suplente"})
    cid = con.execute("INSERT INTO campo_extra (nombre) VALUES ('Observación RRHH')").lastrowid
    con.execute("INSERT INTO valor_extra (docente_id, campo_id, valor) VALUES (?, ?, 'OK')", (d1, cid))
    con.commit()

    v = docentes.resumen_vinculos(con, d1)
    assert v["periodos"] == 1
    assert v["asistencias"] == 1
    assert v["horas"] == 1
    assert v["extras"] == 1

    res = docentes.eliminar(con, d1)
    assert res["horas_desvinculadas"] == 1
    assert "Horas planta" in res["resumen"]

    with pytest.raises(KeyError):
        docentes.obtener(con, d1)
    assert con.execute("SELECT COUNT(*) FROM periodo WHERE docente_id = ?", (d1,)).fetchone()[0] == 0
    assert con.execute("SELECT COUNT(*) FROM asistencia WHERE docente_id = ?", (d1,)).fetchone()[0] == 0
    assert con.execute("SELECT COUNT(*) FROM valor_extra WHERE docente_id = ?", (d1,)).fetchone()[0] == 0

    # La fila de Horas planta NO se pierde: queda sin ficha con sus horas intactas
    f = ph.fila(con, fila_id)
    assert f["docente_id"] is None
    assert f["sub_1"] == "12"
    assert f["nota"] == "Suplente"
    filas_2026 = ph.filas(con, 2026)
    assert len(filas_2026) == 1
    assert filas_2026[0]["vinculada"] is False
    assert filas_2026[0]["total"] == "12"
    assert con.execute("PRAGMA foreign_key_check").fetchall() == []


def test_candidatos_unificacion_prioriza_posibles_duplicados(tmp_path):
    con = db.conectar(str(tmp_path / "t.db"))
    d1 = docentes.crear(con, "López", "Sofía", None)
    d_dup = docentes.crear(con, "Lopez", "Sofia Belen", "28.451.902")
    d_ap = docentes.crear(con, "López", "Carlos", "29.000.001")
    d_otro = docentes.crear(con, "Benítez", "Ana", "30.000.002")

    cand = docentes.candidatos_unificacion(con, d1)
    assert [r["id"] for r in cand["coincidencias_fuertes"]] == [d_dup]
    assert [r["id"] for r in cand["sugeridos"]] == [d_dup, d_ap]
    assert [r["id"] for r in cand["resto"]] == [d_otro]


# ---------- 3. Flujo web (UI, POST unificar y eliminar, `volver`, errores) ----------

def test_web_ficha_muestra_bloque_duplicados_y_unifica_preservando_volver(tmp_path):
    _, ruta, cli, post, (d1, d2, _) = _armar_web(tmp_path)
    volver = "/?alerta=sin_dni"

    html = cli.get(f"/docente/{d1}?volver={quote(volver, safe='')}").get_data(as_text=True)
    assert 'id="aviso-posible-duplicado"' in html
    assert 'id="bloque-duplicados"' in html
    assert "¿Ficha duplicada? Unificar o eliminar" in html
    assert "Esta ficha queda (principal)" in html
    assert "Posibles coincidencias" in html
    assert "Eliminar esta ficha" in html

    # Validaciones de error en POST unificar (preservan volver)
    r_vacio = post(f"/docente/{d1}/unificar", {"duplicado_id": "", "volver": volver})
    assert r_vacio.status_code == 302
    assert unquote(r_vacio.headers["Location"]) == f"/docente/{d1}?volver={volver}"
    assert "Elegí primero la ficha duplicada" in cli.get(r_vacio.headers["Location"]).get_data(as_text=True)

    r_mismo = post(f"/docente/{d1}/unificar", {"duplicado_id": str(d1), "volver": volver})
    assert r_mismo.status_code == 302
    assert "consigo misma" in cli.get(r_mismo.headers["Location"]).get_data(as_text=True)

    r_inex = post(f"/docente/{d1}/unificar", {"duplicado_id": "99999", "volver": volver})
    assert r_inex.status_code == 302
    assert "ya no existe" in cli.get(r_inex.headers["Location"]).get_data(as_text=True)

    # Unificación válida preservando volver
    r_ok = post(f"/docente/{d1}/unificar", {"duplicado_id": str(d2), "volver": volver})
    assert r_ok.status_code == 302
    assert unquote(r_ok.headers["Location"]) == f"/docente/{d1}?volver={volver}"

    html_ok = cli.get(r_ok.headers["Location"]).get_data(as_text=True)
    assert "Se unificó" in html_ok
    assert "28451902" in html_ok
    assert "sofia.lopez@ejemplo.test" in html_ok
    assert cli.get(f"/docente/{d2}").status_code == 404

    con = db.conectar(ruta, inicializar=False)
    assert docentes.obtener(con, d1)["dni"] == "28451902"
    con.close()


def test_web_eliminar_preserva_volver_y_no_borra_horas_planta(tmp_path):
    _, ruta, cli, post, (_, _, d3) = _armar_web(tmp_path)
    con = db.conectar(ruta, inicializar=False)
    ph.crear_anio(con, 2026)
    fila_id = ph.agregar_docente(con, 2026, d3)
    ph.guardar_fila(con, fila_id, {"sub_1": "10", "nota": "Planta"})
    con.close()

    volver = "/?q=martinez&estado=todos"
    html_ficha = cli.get(f"/docente/{d3}?volver={quote(volver, safe='')}").get_data(as_text=True)
    assert "1 año en Horas planta" in html_ficha
    assert "conviene <strong>Unificar</strong>" in html_ficha

    r = post(f"/docente/{d3}/eliminar", {"volver": volver})
    assert r.status_code == 302
    assert r.headers["Location"].endswith(volver)

    html_lista = cli.get(r.headers["Location"]).get_data(as_text=True)
    assert "Se eliminó la ficha de «Martínez, Juan»" in html_lista
    assert "Horas planta" in html_lista
    assert cli.get(f"/docente/{d3}").status_code == 404

    con = db.conectar(ruta, inicializar=False)
    f = ph.fila(con, fila_id)
    assert f["docente_id"] is None
    assert f["sub_1"] == "10"
    con.close()

    # Eliminar docente inexistente da 404
    assert post("/docente/99999/eliminar").status_code == 404
