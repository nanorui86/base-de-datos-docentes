"""Pruebas de Opción A: Centro único Constancias (3 pestañas), filtro de modelos y Plantillas en Configuración."""
import base64
import os
import re

import pytest
from docx import Document

from basedocentes import db, docentes, eventos, instituciones
from basedocentes.web.app import crear_app

PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


def _csrf(cliente, ruta="/"):
    html = cliente.get(ruta).get_data(as_text=True)
    m = re.search(r'name="csrf" content="([0-9a-f]+)"', html)
    assert m, "No se encontró el token CSRF"
    return m.group(1)


def _texto_docx(ruta):
    doc = Document(ruta)
    partes = [p.text for p in doc.paragraphs]
    for tbl in doc.tables:
        for fila in tbl.rows:
            for cel in fila.cells:
                partes.extend(p.text for p in cel.paragraphs)
    return "\n".join(partes)


@pytest.fixture
def entorno(tmp_path):
    ruta_db = str(tmp_path / "docentes.db")
    con = db.conectar(ruta_db)
    esc1 = instituciones.crear(con, escuela="Escuela Modelo Norte", cue="0600001-00", diegep="1111")
    d1 = docentes.crear(
        con, "Gómez", "Lucía", "30456789",
        tratamiento="Prof.", fecha_ingreso="2020-03-01", institucion_id=esc1,
    )
    d2 = docentes.crear(
        con, "Pérez", "Carlos", "28111222",
        tratamiento="Sr.", fecha_ingreso="2018-04-10", institucion_id=esc1,
    )
    ev1 = eventos.crear(con, "Jornada Institucional Uno", "2026-08-20", 4)
    con.close()

    firmas_dir = tmp_path / "firmas"
    firmas_dir.mkdir()
    (firmas_dir / "firma_dir.png").write_bytes(PNG_1X1)

    cfg = {
        "base": str(tmp_path),
        "salida": str(tmp_path / "Documentos"),
        "respaldos": str(tmp_path / "respaldos"),
        "plantillas": str(tmp_path / "plantillas_usuario"),
        "listas": str(tmp_path / "Listas guardadas"),
        "carpeta_firmas": str(firmas_dir),
    }
    app = crear_app(ruta_db, cfg)
    app.config["TESTING"] = True
    return app, cfg, {"d1": d1, "d2": d2, "ev1": ev1}


def test_barra_lateral_dos_bloques_y_estado_activo_constancias(entorno):
    app, _, ids = entorno
    cli = app.test_client()

    html_home = cli.get("/").get_data(as_text=True)
    # Solo 2 bloques en la barra lateral (sin "Archivo y modelos")
    assert "Gestión diaria" in html_home
    assert "Configuración" in html_home
    assert "Archivo y modelos" not in html_home
    # En Configuración figuran Plantillas y firmas e Importar listas
    bloque_cfg = html_home.split("Configuración", 1)[1]
    assert "Plantillas y firmas" in bloque_cfg
    assert "Importar listas" in bloque_cfg
    assert "Escuelas" in bloque_cfg
    assert "Carpetas" in bloque_cfg
    # En Gestión diaria figura Constancias y no el título viejo
    bloque_diaria = html_home.split("Gestión diaria", 1)[1].split("Configuración", 1)[0]
    assert "Constancias" in bloque_diaria
    assert "Jornadas y constancias" not in bloque_diaria

    # /constancias redirige limpiamente a /eventos
    r_red = cli.get("/constancias")
    assert r_red.status_code == 302
    assert r_red.headers["Location"].endswith("/eventos")

    # El ítem Constancias queda activo en las 3 pestañas y en el detalle de jornada
    for ruta, tab_esperada in (
        ("/eventos", "De jornadas (masivas)"),
        (f"/evento/{ids['ev1']}", "De jornadas (masivas)"),
        ("/constancias/docente", "De un docente (laboral)"),
        ("/constancias-generales", "Generales / Familias"),
    ):
        html = cli.get(ruta).get_data(as_text=True)
        assert 'href="/constancias" class="nav-item active"' in html, f"Nav Constancias inactivo en {ruta}"
        assert "Configurar modelos y firmas" in html
        assert "De jornadas (masivas)" in html
        assert "De un docente (laboral)" in html
        assert "Generales / Familias" in html
        # La pestaña correspondiente tiene clase active
        patron_tab = rf'class="constancia-tab active"[^>]*>\s*<span class="tab-title">{re.escape(tab_esperada)}</span>'
        assert re.search(patron_tab, html), f"Pestaña '{tab_esperada}' no activa en {ruta}"


def test_constancias_docente_preseleccion_emision_y_validaciones(entorno):
    app, cfg, ids = entorno
    cli = app.test_client()
    d1 = ids["d1"]

    # Desde la ficha del docente hay botón directo a /constancias/docente?docente_id=<id>
    ficha = cli.get(f"/docente/{d1}").get_data(as_text=True)
    assert f'/constancias/docente?docente_id={d1}' in ficha
    assert "Emitir constancia a este docente" in ficha

    # Al abrir con ?docente_id=<id>, viene preseleccionado y con vista previa A4
    html_cd = cli.get(f"/constancias/docente?docente_id={d1}").get_data(as_text=True)
    assert f'value="{d1}" selected' in html_cd
    assert 'id="cd-preview"' in html_cd
    assert "Vista previa en vivo" in html_cd

    token = _csrf(cli, "/constancias/docente")

    # Validación: sin docente
    r_err1 = cli.post("/constancias/docente", data={
        "csrf": token, "docente_id": "", "texto_laboral": "trabaja aquí", "formato": "docx",
    })
    assert r_err1.status_code == 200
    assert "Elegí un docente" in r_err1.get_data(as_text=True)

    # Validación: sin detalle
    r_err2 = cli.post("/constancias/docente", data={
        "csrf": token, "docente_id": str(d1), "texto_laboral": "", "formato": "docx",
    })
    assert r_err2.status_code == 200
    assert "Escribí el detalle laboral" in r_err2.get_data(as_text=True)

    # Validación: formato inválido / firma inválida
    assert cli.post("/constancias/docente", data={
        "csrf": token, "docente_id": str(d1), "texto_laboral": "ok", "formato": "bat",
    }).status_code == 400
    assert cli.post("/constancias/docente", data={
        "csrf": token, "docente_id": str(d1), "texto_laboral": "ok",
        "formato": "docx", "firma": "../otra.png",
    }).status_code == 400

    # Emisión real con localidad personalizada y firma
    r_ok = cli.post("/constancias/docente", data={
        "csrf": token,
        "docente_id": str(d1),
        "texto_laboral": "trabaja en nuestra institución desde el 01/03/2020 y continúa",
        "fecha": "2026-12-01",
        "localidad": "San Martín",
        "destinatario": "autoridades universitarias",
        "formato": "docx",
        "firma": "firma_dir.png",
        "pie_firma": "Dirección de Secundaria",
    }, follow_redirects=True)
    assert r_ok.status_code == 200
    html_ok = r_ok.get_data(as_text=True)
    assert "Constancia lista para Gómez, Lucía" in html_ok
    assert "Constancia - GÓMEZ, Lucía.docx" in html_ok

    carp = os.path.join(cfg["salida"], "Constancias 2026", "Individuales")
    arch1 = os.path.join(carp, "Constancia - GÓMEZ, Lucía.docx")
    assert os.path.exists(arch1)
    txt = _texto_docx(arch1)
    assert "GÓMEZ, LUCÍA" in txt
    assert "30.456.789" in txt
    assert "San Martín al primer día del mes de diciembre del año dos mil veintiséis" in txt
    assert "autoridades universitarias" in txt
    assert "Dirección de Secundaria" in txt

    # Segunda emisión para el mismo docente no pisa la primera
    r_ok2 = cli.post("/constancias/docente", data={
        "csrf": token,
        "docente_id": str(d1),
        "texto_laboral": "participó de la reunión de personal",
        "fecha": "2026-12-01",
        "formato": "docx",
    }, follow_redirects=True)
    assert r_ok2.status_code == 200
    arch2 = os.path.join(carp, "Constancia - GÓMEZ, Lucía (2).docx")
    assert os.path.exists(arch1) and os.path.exists(arch2)


def test_filtro_de_modelos_por_uso_en_las_tres_pestanas(entorno):
    app, _, ids = entorno
    cli = app.test_client()
    token = _csrf(cli, "/plantillas")

    modelos = [
        ("Modelo Solo Jornada", "jornada", "Participó en {{ jornada }}"),
        ("Modelo Solo Laboral", "laboral", "Detalle {{ texto_laboral }}"),
        ("Modelo Solo General", "general", "Motivo {{ motivo }}"),
        ("Modelo Mixto Docentes", "ambos", "Texto {{ nombre_completo }}"),
    ]
    for nom, uso, cuerpo in modelos:
        r = cli.post("/plantillas/editor", data={
            "csrf": token,
            "nombre": nom,
            "uso": uso,
            "titulo": "CONSTANCIA",
            "membrete": "holters",
            "cuerpo": cuerpo,
            "pie_firma": "Dirección",
        }, follow_redirects=True)
        assert r.status_code == 200

    # 1. En Jornada (/evento/<id>): solo jornada + ambos
    html_j = cli.get(f"/evento/{ids['ev1']}").get_data(as_text=True)
    sel_j = re.search(r'<select id="plantilla"[^>]*>(.*?)</select>', html_j, re.S).group(1)
    assert "Modelo Solo Jornada" in sel_j
    assert "Modelo Mixto Docentes" in sel_j
    assert "Modelo Solo Laboral" not in sel_j
    assert "Modelo Solo General" not in sel_j

    # 2. En De un docente (/constancias/docente): solo laboral + ambos
    html_l = cli.get("/constancias/docente").get_data(as_text=True)
    sel_l = re.search(r'<select id="cd-plantilla"[^>]*>(.*?)</select>', html_l, re.S).group(1)
    assert "Modelo Solo Laboral" in sel_l
    assert "Modelo Mixto Docentes" in sel_l
    assert "Modelo Solo Jornada" not in sel_l
    assert "Modelo Solo General" not in sel_l

    # 3. En Generales (/constancias-generales): solo general
    html_g = cli.get("/constancias-generales").get_data(as_text=True)
    sel_g = re.search(r'<select id="cg-plantilla"[^>]*>(.*?)</select>', html_g, re.S).group(1)
    assert "Modelo Solo General" in sel_g
    assert "Modelo Solo Jornada" not in sel_g
    assert "Modelo Solo Laboral" not in sel_g
    assert "Modelo Mixto Docentes" not in sel_g


def test_plantillas_solo_configuracion_y_editor_plegado(entorno):
    app, _, _ = entorno
    cli = app.test_client()

    # Al entrar a /plantillas sin parámetros: aviso de configuración + editor plegado (hidden)
    html_cerrado = cli.get("/plantillas").get_data(as_text=True)
    assert "Solo configuración:" in html_cerrado
    assert "Volver a emitir constancias" in html_cerrado
    assert re.search(r'<div id="editor-constancias" class="split-2"\s+hidden>', html_cerrado)

    # Al entrar con ?nuevo=1 o ?base=laboral: el editor aparece abierto y con aviso de vista previa de prueba
    for ruta in ("/plantillas?nuevo=1", "/plantillas?base=laboral", "/plantillas?base=jornada"):
        html_abierto = cli.get(ruta).get_data(as_text=True)
        assert not re.search(r'<div id="editor-constancias" class="split-2"\s+hidden>', html_abierto), ruta
        assert "Vista previa de prueba" in html_abierto
        assert "Cerrar editor" in html_abierto


def test_boton_deshacer_en_constancias_docente_y_plantillas(entorno):
    app, _, ids = entorno
    cli = app.test_client()

    html_cd = cli.get(f"/constancias/docente?docente_id={ids['d1']}").get_data(as_text=True)
    # Botón Deshacer presente, deshabilitado al inicio y coherente con Plantillas
    assert re.search(
        r'<button[^>]+type="button"[^>]+id="btn-deshacer-cd"[^>]+disabled[^>]*>↶ Deshacer</button>',
        html_cd,
    )
    # Historial conectado a todos los campos, motivos rápidos y vista previa A4
    for fragmento in (
        "var btnDeshacer = document.getElementById('btn-deshacer-cd');",
        "var fFormato = document.getElementById('cd-formato');",
        "function capturarEstado()",
        "function restaurarEstado(snap)",
        "function deshacer()",
        "ejecutarConHistorial(",
        "poblarOpcionesDocentes(",
        "btnDeshacer.addEventListener('click', deshacer)",
    ):
        assert fragmento in html_cd, f"Falta integración de Deshacer: {fragmento}"

    # Sin regresiones en el editor de plantillas
    html_pl = cli.get("/plantillas?base=laboral").get_data(as_text=True)
    assert re.search(
        r'<button[^>]+type="button"[^>]+id="btn-deshacer-cuerpo"[^>]+disabled[^>]*>↶ Deshacer</button>',
        html_pl,
    )
    assert "btnDeshacer.addEventListener('click', deshacerTexto)" in html_pl
