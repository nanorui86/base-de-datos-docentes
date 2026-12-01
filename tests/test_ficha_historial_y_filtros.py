"""Pruebas de períodos duplicados, reubicación del historial y persistencia de filtros."""
import re
from urllib.parse import quote, unquote

import pytest

from basedocentes import db, docentes, historial
from basedocentes.web.app import _etiqueta_volver, _url_volver_segura, crear_app


def _armar(tmp_path):
    ruta = str(tmp_path / "docentes.db")
    con = db.conectar(ruta)
    d1 = docentes.crear(
        con, "Valdez", "Lucía", "31.222.333",
        email="lucia.valdez@ejemplo.test", fecha_ingreso="2020-03-01",
    )
    d2 = docentes.crear(
        con, "Suárez", "Martín", None,
        fecha_ingreso="2021-03-01",
    )
    d3 = docentes.crear(
        con, "Peralta", "Nora", None,
        fecha_ingreso="2022-03-01",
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


# ---------- 1. Prevención de períodos duplicados ----------

def test_cambiar_estado_no_duplica_misma_baja_y_fecha(tmp_path):
    con = db.conectar(str(tmp_path / "t.db"))
    did = docentes.crear(con, "Ríos", "Clara", "29.000.111", fecha_ingreso="2020-03-01")
    docentes.cambiar_estado(con, did, "baja", "2026-03-15", "Renuncia")
    antes = con.execute("SELECT COUNT(*) FROM periodo WHERE docente_id = ?", (did,)).fetchone()[0]
    assert antes == 2

    with pytest.raises(ValueError, match="ya figura con estado «Baja» desde el 15/03/2026"):
        docentes.cambiar_estado(con, did, "baja", "2026-03-15", "Renuncia")

    despues = con.execute("SELECT * FROM periodo WHERE docente_id = ? ORDER BY id", (did,)).fetchall()
    assert len(despues) == 2
    assert despues[-1]["estado"] == "baja"
    assert despues[-1]["desde"] == "2026-03-15"
    assert despues[-1]["hasta"] is None


def test_cambiar_estado_bloquea_baja_repetida_sin_fecha_o_con_otra_fecha(tmp_path):
    con = db.conectar(str(tmp_path / "t.db"))
    did = docentes.crear(con, "Ríos", "Clara", "29.000.111", fecha_ingreso="2020-03-01")
    docentes.cambiar_estado(con, did, "baja", "2026-03-15")

    with pytest.raises(ValueError, match="duplicado"):
        docentes.cambiar_estado(con, did, "baja", None)

    with pytest.raises(ValueError, match="Historial de períodos"):
        docentes.cambiar_estado(con, did, "baja", "2026-03-20")

    assert con.execute("SELECT COUNT(*) FROM periodo WHERE docente_id = ?", (did,)).fetchone()[0] == 2


def test_reincorporacion_y_licencias_distintas_siguen_permitidas(tmp_path):
    con = db.conectar(str(tmp_path / "t.db"))
    did = docentes.crear(con, "Ríos", "Clara", "29.000.111", fecha_ingreso="2020-03-01")
    docentes.cambiar_estado(con, did, "baja", "2022-12-31")
    docentes.cambiar_estado(con, did, "activo", "2024-03-01")
    docentes.cambiar_estado(con, did, "licencia", "2025-04-01", "Licencia médica")
    docentes.cambiar_estado(con, did, "licencia", "2025-09-01", "Licencia por estudio")
    with pytest.raises(ValueError, match="duplicado"):
        docentes.cambiar_estado(con, did, "licencia", "2025-09-01", "Repetida")
    assert con.execute("SELECT COUNT(*) FROM periodo WHERE docente_id = ?", (did,)).fetchone()[0] == 5


def test_agregar_periodo_historico_no_duplica(tmp_path):
    con = db.conectar(str(tmp_path / "t.db"))
    did = docentes.crear(con, "Ríos", "Clara", "29.000.111", fecha_ingreso="2020-03-01")
    assert historial.agregar_periodo(con, did, "2018-01-01", "2018-12-31") is True
    assert historial.agregar_periodo(con, did, "2018-01-01", "2018-12-31") is False
    total = con.execute("SELECT COUNT(*) FROM periodo WHERE docente_id = ?", (did,)).fetchone()[0]
    assert total == 2


def test_web_repetir_baja_muestra_aviso_y_no_duplica(tmp_path):
    _, ruta, cli, post, (d1, _, _) = _armar(tmp_path)
    r1 = post(f"/docente/{d1}/estado", {"estado": "baja", "fecha": "2026-03-15", "motivo": "Renuncia"},
              follow_redirects=True)
    assert "Estado actualizado" in r1.get_data(as_text=True)

    r2 = post(f"/docente/{d1}/estado", {"estado": "baja", "fecha": "2026-03-15", "motivo": "Renuncia"},
              follow_redirects=True)
    html = r2.get_data(as_text=True)
    assert "No se registró un período duplicado" in html
    con = db.conectar(ruta, inicializar=False)
    assert con.execute("SELECT COUNT(*) FROM periodo WHERE docente_id = ?", (d1,)).fetchone()[0] == 2
    con.close()


# ---------- 2. Detección visual y eliminación segura de períodos duplicados ----------

def _simular_baja_duplicada_heredada(ruta, docente_id):
    """Reproduce exactamente las filas que generaba la app vieja al cargar dos veces la misma baja."""
    con = db.conectar(ruta, inicializar=False)
    con.execute("UPDATE periodo SET hasta = '2026-03-15' WHERE docente_id = ?", (docente_id,))
    cur1 = con.execute(
        "INSERT INTO periodo (docente_id, desde, hasta, estado, motivo) "
        "VALUES (?, '2026-03-15', '2026-03-15', 'baja', 'Renuncia')",
        (docente_id,),
    )
    cur2 = con.execute(
        "INSERT INTO periodo (docente_id, desde, hasta, estado, motivo) "
        "VALUES (?, '2026-03-15', NULL, 'baja', 'Renuncia')",
        (docente_id,),
    )
    con.execute(
        "UPDATE docente SET estado = 'baja', fecha_baja = '2026-03-15', en_listas = 0 WHERE id = ?",
        (docente_id,),
    )
    con.commit()
    con.close()
    return cur1.lastrowid, cur2.lastrowid


def test_detectar_y_quitar_periodo_duplicado_cerrado_desde_ficha(tmp_path):
    _, ruta, cli, post, (d1, _, _) = _armar(tmp_path)
    pid_cerrado, pid_abierto = _simular_baja_duplicada_heredada(ruta, d1)

    html = cli.get(f"/docente/{d1}").get_data(as_text=True)
    assert "Duplicado" in html
    assert "1 período duplicado" in html
    assert f"/docente/{d1}/periodo/{pid_cerrado}/eliminar" in html

    r = post(f"/docente/{d1}/periodo/{pid_cerrado}/eliminar", follow_redirects=True)
    html_post = r.get_data(as_text=True)
    assert "Período quitado del historial" in html_post
    assert "es-duplicado" not in html_post

    con = db.conectar(ruta, inicializar=False)
    d = docentes.obtener(con, d1)
    assert d["estado"] == "baja"
    assert d["fecha_baja"] == "2026-03-15"
    assert d["dni"] == "31222333"
    assert d["email"] == "lucia.valdez@ejemplo.test"
    periodos = con.execute("SELECT * FROM periodo WHERE docente_id = ? ORDER BY id", (d1,)).fetchall()
    assert len(periodos) == 2
    assert periodos[-1]["id"] == pid_abierto and periodos[-1]["hasta"] is None
    con.close()


def test_quitar_periodo_duplicado_abierto_reabre_el_anterior(tmp_path):
    _, ruta, _, post, (d1, _, _) = _armar(tmp_path)
    pid_cerrado, pid_abierto = _simular_baja_duplicada_heredada(ruta, d1)

    r = post(f"/docente/{d1}/periodo/{pid_abierto}/eliminar", follow_redirects=True)
    assert r.status_code == 200
    con = db.conectar(ruta, inicializar=False)
    d = docentes.obtener(con, d1)
    assert d["estado"] == "baja" and d["fecha_baja"] == "2026-03-15"
    ultimo = con.execute(
        "SELECT * FROM periodo WHERE docente_id = ? ORDER BY id DESC LIMIT 1", (d1,),
    ).fetchone()
    assert ultimo["id"] == pid_cerrado
    assert ultimo["hasta"] is None and ultimo["hasta_desconocida"] == 0
    con.close()


def test_quitar_unica_baja_vuelve_a_activo_y_no_permite_quitar_ultimo_periodo(tmp_path):
    _, ruta, cli, post, (d1, d2, _) = _armar(tmp_path)
    post(f"/docente/{d1}/estado", {"estado": "baja", "fecha": "2026-03-15"})
    con = db.conectar(ruta, inicializar=False)
    periodos = con.execute("SELECT * FROM periodo WHERE docente_id = ? ORDER BY id", (d1,)).fetchall()
    pid_inicial, pid_baja = periodos[0]["id"], periodos[1]["id"]
    con.close()

    # Quitar la baja revierte limpiamente a activo
    post(f"/docente/{d1}/periodo/{pid_baja}/eliminar", follow_redirects=True)
    con = db.conectar(ruta, inicializar=False)
    d = docentes.obtener(con, d1)
    assert d["estado"] == "activo" and d["fecha_baja"] is None and d["en_listas"] == 1
    p_activo = con.execute("SELECT * FROM periodo WHERE id = ?", (pid_inicial,)).fetchone()
    assert p_activo["hasta"] is None and p_activo["hasta_desconocida"] == 0
    con.close()

    # Intentar quitar el único período restante falla con aviso claro
    r = post(f"/docente/{d1}/periodo/{pid_inicial}/eliminar", follow_redirects=True)
    assert "No se puede quitar el único período" in r.get_data(as_text=True)

    # Intentar quitar un período de otro docente da 404
    assert post(f"/docente/{d2}/periodo/{pid_inicial}/eliminar").status_code == 404


# ---------- 3. Reubicación de «Historial de períodos» y resumen en «Cambiar estado» ----------

def test_historial_visible_junto_a_cambiar_estado_y_resumen_vigente(tmp_path):
    _, _, cli, post, (d1, _, _) = _armar(tmp_path)
    post(f"/docente/{d1}/estado", {"estado": "baja", "fecha": "2026-03-15", "motivo": "Renuncia"})
    html = cli.get(f"/docente/{d1}").get_data(as_text=True)

    pos_historial = html.index('id="bloque-historial-periodos"')
    pos_cambiar = html.index('id="bloque-cambiar-estado"')
    pos_libro = html.index("Libro de asistencia")
    pos_constancia = html.index("Constancia individual / laboral")
    assert pos_historial < pos_cambiar < pos_libro < pos_constancia

    # Resumen compacto de estado vigente justo antes del campo fecha
    pos_resumen = html.index("estado-vigente-resumen")
    pos_input_fecha = html.index('id="fecha"')
    assert pos_cambiar < pos_resumen < pos_input_fecha
    fragmento = html[pos_resumen:pos_input_fecha]
    assert "Estado actual:" in fragmento
    assert "Baja" in fragmento
    assert "15/03/2026" in fragmento


# ---------- 4. Persistencia de filtros en Docentes y seguridad de `volver` ----------

def test_lista_filtrada_propaga_volver_y_muestra_quitar_filtro(tmp_path):
    _, _, cli, _, (d1, d2, d3) = _armar(tmp_path)
    for url in ("/?alerta=sin_dni", "/?parcial=1&alerta=sin_dni"):
        html = cli.get(url).get_data(as_text=True)
        assert "Suárez, Martín" in html and "Peralta, Nora" in html
        assert "Valdez, Lucía" not in html
        assert "Quitar filtro" in html
        esperado = f'/docente/{d2}?volver='
        assert esperado in html
        m = re.search(rf'href="(/docente/{d2}\?volver=[^"]+)"', html)
        assert m is not None
        assert unquote(m.group(1)).endswith("volver=/?alerta=sin_dni")


def test_ficha_preserva_filtro_en_post_y_guardar_y_volver(tmp_path):
    _, _, cli, post, (_, d2, d3) = _armar(tmp_path)
    volver = "/?alerta=sin_dni"
    url_ficha = f"/docente/{d2}?volver={quote(volver, safe='')}"

    html = cli.get(url_ficha).get_data(as_text=True)
    assert "← Volver a docentes (Sin DNI)" in html
    assert 'href="/?alerta=sin_dni"' in html
    assert "Guardar y volver (Sin DNI)" in html

    # Guardar cambios normal conserva volver en el redirect
    r_save = post(f"/docente/{d2}", {
        "apellido": "Suárez", "nombre": "Martín", "dni": "", "volver": volver, "accion": "guardar",
    })
    assert r_save.status_code == 302
    assert unquote(r_save.headers["Location"]) == f"/docente/{d2}?volver=/?alerta=sin_dni"

    # Guardar y volver completa el DNI y regresa directo a la lista filtrada sin DNI
    r_back = post(f"/docente/{d2}", {
        "apellido": "Suárez", "nombre": "Martín", "dni": "33.444.555",
        "volver": volver, "accion": "guardar_y_volver",
    })
    assert r_back.status_code == 302
    assert r_back.headers["Location"].endswith("/?alerta=sin_dni")

    lista_html = cli.get(r_back.headers["Location"]).get_data(as_text=True)
    assert "Cambios guardados." in lista_html
    assert "Peralta, Nora" in lista_html
    assert "Suárez, Martín" not in lista_html


def test_posts_secundarios_de_ficha_preservan_volver(tmp_path):
    _, ruta, _, post, (d1, _, _) = _armar(tmp_path)
    volver = "/?q=valdez&estado=todos"

    r_est = post(f"/docente/{d1}/estado", {
        "estado": "jubilado", "fecha": "", "volver": volver,
    })
    assert r_est.status_code == 302
    assert "volver=" in r_est.headers["Location"]
    assert unquote(r_est.headers["Location"]).endswith(f"volver={volver}")

    r_lis = post(f"/docente/{d1}/en-listas", {"en_listas": "0", "volver": volver})
    assert r_lis.status_code == 302
    assert unquote(r_lis.headers["Location"]).endswith(f"volver={volver}")

    r_fec = post(f"/docente/{d1}/fecha", {"fecha": "2026-04-01", "volver": volver})
    assert r_fec.status_code == 302
    assert unquote(r_fec.headers["Location"]).endswith(f"volver={volver}")

    con = db.conectar(ruta, inicializar=False)
    pid_jub = con.execute(
        "SELECT id FROM periodo WHERE docente_id = ? ORDER BY id DESC LIMIT 1", (d1,),
    ).fetchone()["id"]
    con.close()
    r_del = post(f"/docente/{d1}/periodo/{pid_jub}/eliminar", {"volver": volver})
    assert r_del.status_code == 302
    assert unquote(r_del.headers["Location"]).endswith(f"volver={volver}")


def test_volver_rechaza_urls_externas_y_esquemas_inseguros(tmp_path):
    _, _, cli, post, (d1, _, _) = _armar(tmp_path)
    inseguras = [
        "https://sitio-externo.example/phish",
        "http://evil.local/?alerta=sin_dni",
        "//evil.example/ruta",
        "/\\evil.example",
        "javascript:alert(1)",
        "/?a=1\r\nSet-Cookie: x=1",
    ]
    for mala in inseguras:
        assert _url_volver_segura(mala) == ""
        html = cli.get(f"/docente/{d1}?volver={quote(mala, safe='')}").get_data(as_text=True)
        assert 'href="/"' in html
        assert "evil" not in html and "externo" not in html
        r = post(f"/docente/{d1}", {
            "apellido": "Valdez", "nombre": "Lucía", "dni": "31222333",
            "volver": mala, "accion": "guardar_y_volver",
        })
        assert r.status_code == 302
        assert r.headers["Location"].endswith("/")

    assert _etiqueta_volver("/?alerta=sin_dni") == "Sin DNI"
    assert _etiqueta_volver("/?q=suarez&estado=baja") == "Bajas · «suarez»"
    assert _etiqueta_volver("/") == ""
