"""Pruebas integrales de Sellos de la escuela (izquierda) en constancias y predeterminado por escuela."""
import base64
import datetime
import io
import os
import re
import sqlite3
import zipfile

import pytest
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Pt

from basedocentes import (
    constancias_generales as cg,
    db,
    docentes,
    documentos,
    eventos,
    instituciones,
    plantillas_editor,
)
from basedocentes.web.app import crear_app

# Dos PNG sintéticos de 1x1 con bytes distintos (para diferenciar firma vs sello)
PNG_SELLO = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)
PNG_FIRMA = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def _csrf(cliente, ruta="/plantillas"):
    html = cliente.get(ruta).get_data(as_text=True)
    m = re.search(r'name="csrf" content="([0-9a-f]+)"', html)
    assert m, "No se encontró el token CSRF"
    return m.group(1)


def _contar_imagenes_celda(celda) -> int:
    return sum(
        1 for _ in celda._tc.iter(qn("w:drawing"))
    ) + sum(
        1 for _ in celda._tc.iter(qn("w:pict"))
    )


def _media_docx(ruta: str) -> list[str]:
    with zipfile.ZipFile(ruta) as z:
        return [n for n in z.namelist() if n.startswith("word/media/")]


@pytest.fixture
def entorno(tmp_path):
    ruta_db = str(tmp_path / "docentes.db")
    con = db.conectar(ruta_db)
    esc1 = instituciones.crear(
        con,
        escuela="Escuela Ficticia Norte",
        cue="0600991-00",
        diegep="9101",
        distrito="General San Martín",
        region="7",
        nivel="Secundaria",
    )
    esc2 = instituciones.crear(
        con,
        escuela="Escuela Ficticia Sur",
        cue="0600992-00",
        diegep="9102",
        distrito="General San Martín",
        region="7",
        nivel="Primaria",
    )
    d1 = docentes.crear(
        con, "Acosta", "Laura", "31111222",
        tratamiento="Prof.", fecha_ingreso="2020-03-01", institucion_id=esc1,
    )
    d2 = docentes.crear(
        con, "Bustos", "Martín", "29333444",
        tratamiento="Sr.", fecha_ingreso="2019-05-10", institucion_id=esc2,
    )
    ev1 = eventos.crear(con, "Jornada Ficticia 2026", "2026-11-15", 4)
    eventos.marcar_presentes(con, ev1, [d1])
    con.close()

    firmas_dir = tmp_path / "firmas"
    firmas_dir.mkdir()
    (firmas_dir / "firma_directiva.png").write_bytes(PNG_FIRMA)
    (firmas_dir / "sello_externo.png").write_bytes(PNG_SELLO)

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
    return app, ruta_db, cfg, {"esc1": esc1, "esc2": esc2, "d1": d1, "d2": d2, "ev1": ev1}


def test_migracion_retrocompatible_agrega_columnas_sello(tmp_path):
    """Una base vieja sin `institucion.sello` ni `constancia_general.sello` migra sin perder datos."""
    ruta_db = str(tmp_path / "vieja.db")
    con = sqlite3.connect(ruta_db)
    con.executescript("""
        CREATE TABLE institucion (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            escuela TEXT DEFAULT '', cue TEXT DEFAULT '', diegep TEXT DEFAULT '',
            distrito TEXT DEFAULT '', representante_legal TEXT DEFAULT '',
            nivel TEXT DEFAULT '', region TEXT DEFAULT ''
        );
        INSERT INTO institucion (id, escuela, cue) VALUES (1, 'Escuela Legada', '0600001-00');
        CREATE TABLE docente (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            apellido TEXT NOT NULL, nombre TEXT NOT NULL, tratamiento TEXT DEFAULT '',
            dni TEXT UNIQUE, cohorte TEXT DEFAULT '', email TEXT DEFAULT '',
            telefono TEXT DEFAULT '', telefono2 TEXT DEFAULT '', fecha_nacimiento TEXT,
            cargo TEXT DEFAULT '', turno TEXT DEFAULT '',
            estado TEXT NOT NULL DEFAULT 'activo'
                CHECK (estado IN ('activo','baja','jubilado','licencia','fallecido')),
            fecha_ingreso TEXT, fecha_baja TEXT, observaciones TEXT DEFAULT '',
            busqueda TEXT NOT NULL DEFAULT '',
            institucion_id INTEGER REFERENCES institucion(id),
            en_listas INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE periodo (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            docente_id INTEGER NOT NULL, desde TEXT, hasta TEXT,
            estado TEXT NOT NULL, motivo TEXT DEFAULT '',
            hasta_desconocida INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE asistencia (
            evento_id INTEGER NOT NULL, docente_id INTEGER NOT NULL, emitida TEXT,
            PRIMARY KEY (evento_id, docente_id)
        );
        CREATE TABLE plantilla (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nombre TEXT NOT NULL, archivo TEXT NOT NULL,
            tipo TEXT NOT NULL DEFAULT 'constancia',
            lleva_firma INTEGER NOT NULL DEFAULT 0,
            predeterminada_para TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE constancia_general (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            emitida_en TEXT NOT NULL, fecha TEXT NOT NULL,
            tratamiento TEXT NOT NULL DEFAULT '', nombre_completo TEXT NOT NULL,
            dni TEXT NOT NULL DEFAULT '', vinculo TEXT NOT NULL DEFAULT '',
            alumno TEXT NOT NULL DEFAULT '', curso TEXT NOT NULL DEFAULT '',
            motivo TEXT NOT NULL, localidad TEXT NOT NULL DEFAULT 'Villa Ballester',
            destinatario TEXT NOT NULL DEFAULT 'quien corresponda',
            formato TEXT NOT NULL DEFAULT 'docx',
            firma TEXT NOT NULL DEFAULT '', pie_firma TEXT NOT NULL DEFAULT '',
            archivo TEXT NOT NULL DEFAULT '', carpeta TEXT NOT NULL DEFAULT ''
        );
        INSERT INTO constancia_general (emitida_en, fecha, nombre_completo, motivo)
        VALUES ('2026-10-01 10:00', '2026-10-01', 'Ana Prueba', 'reunión informativa');
    """)
    con.commit()
    con.close()

    con2 = db.conectar(ruta_db)
    cols_inst = {f[1] for f in con2.execute("PRAGMA table_info(institucion)")}
    cols_cg = {f[1] for f in con2.execute("PRAGMA table_info(constancia_general)")}
    assert "sello" in cols_inst
    assert "sello" in cols_cg
    fila_inst = con2.execute("SELECT escuela, sello FROM institucion WHERE id = 1").fetchone()
    assert fila_inst["escuela"] == "Escuela Legada"
    assert fila_inst["sello"] == ""
    fila_cg = con2.execute("SELECT nombre_completo, sello FROM constancia_general").fetchone()
    assert fila_cg["nombre_completo"] == "Ana Prueba"
    assert fila_cg["sello"] == ""
    con2.close()


def test_crud_sellos_en_plantillas_y_respaldo_carpeta_firmas(entorno):
    app, _ruta_db, cfg, _ids = entorno
    cli = app.test_client()

    # Subir un sello propio desde Plantillas y firmas
    csrf = _csrf(cli, "/plantillas")
    r_up = cli.post(
        "/plantillas/sellos/subir",
        data={
            "csrf": csrf,
            "nombre": "Sello Escuela Norte",
            "archivo_sello": (io.BytesIO(PNG_SELLO), "sello_norte.png"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert r_up.status_code == 200
    html = r_up.get_data(as_text=True)
    assert "Sello Escuela Norte" in html
    assert "Sellos de la escuela" in html

    sellos = plantillas_editor.listar_sellos_propios(cfg["plantillas"])
    assert len(sellos) == 1
    sid = sellos[0]["id"]
    assert plantillas_editor.SELLO_ID_RE.fullmatch(sid)

    # Servir imagen del sello + rechazo de path traversal
    r_img = cli.get(f"/plantillas/sellos/{sid}")
    assert r_img.status_code == 200
    assert r_img.mimetype == "image/png"
    assert r_img.data == PNG_SELLO

    assert cli.get("/plantillas/sellos/..%2Fconfig.json").status_code == 404
    assert cli.get("/plantillas/sellos/sello_invalido").status_code == 404

    # En la pantalla de emisión aparecen ambos grupos: propios + respaldo de carpeta_firmas
    html_cd = cli.get("/constancias/docente").get_data(as_text=True)
    assert 'optgroup label="Sellos de la escuela"' in html_cd
    assert f'value="{sid}"' in html_cd
    assert 'optgroup label="Imágenes de carpeta de firmas"' in html_cd
    assert 'value="firma:sello_externo.png"' in html_cd

    # Rechaza archivo corrupto (no PNG/JPG real)
    r_bad = cli.post(
        "/plantillas/sellos/subir",
        data={
            "csrf": _csrf(cli, "/plantillas"),
            "nombre": "Sello Falso",
            "archivo_sello": (io.BytesIO(b"no soy una imagen"), "falso.png"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert r_bad.status_code == 200
    assert len(plantillas_editor.listar_sellos_propios(cfg["plantillas"])) == 1

    # Eliminar sello propio
    r_del = cli.post(
        f"/plantillas/sellos/{sid}/eliminar",
        data={"csrf": _csrf(cli, "/plantillas")},
        follow_redirects=True,
    )
    assert r_del.status_code == 200
    assert plantillas_editor.listar_sellos_propios(cfg["plantillas"]) == []
    assert cli.get(f"/plantillas/sellos/{sid}").status_code == 404


def test_sello_predeterminado_por_escuela_y_preseleccion(entorno):
    app, ruta_db, cfg, ids = entorno
    cli = app.test_client()

    guardado = plantillas_editor.guardar_sello_imagen(
        cfg["plantillas"], "Sello Oficial Norte", PNG_SELLO, origen="norte.png"
    )
    sid = guardado["id"]

    # Configurar sello predeterminado en Escuelas
    r_esc = cli.post(
        "/escuela",
        data={
            "csrf": _csrf(cli, "/escuela"),
            "id": str(ids["esc1"]),
            "escuela": "Escuela Ficticia Norte",
            "cue": "0600991-00",
            "diegep": "9101",
            "distrito": "General San Martín",
            "region": "7",
            "nivel": "Secundaria",
            "representante_legal": "",
            "sello": sid,
        },
        follow_redirects=True,
    )
    assert r_esc.status_code == 200
    con = db.conectar(ruta_db)
    assert instituciones.obtener(con, ids["esc1"])["sello"] == sid
    con.close()

    # Preseleccionado en De un docente (para d1 de esc1), Generales y De jornadas
    html_d1 = cli.get(f"/constancias/docente?docente_id={ids['d1']}").get_data(as_text=True)
    assert f'<option value="{sid}" selected>' in html_d1

    # Para d2 (esc2 sin sello predeterminado), no queda preseleccionado sid
    html_d2 = cli.get(f"/constancias/docente?docente_id={ids['d2']}").get_data(as_text=True)
    assert f'<option value="{sid}" selected>' not in html_d2

    html_cg = cli.get("/constancias-generales").get_data(as_text=True)
    assert f'<option value="{sid}" selected>' in html_cg

    html_ev = cli.get(f"/evento/{ids['ev1']}").get_data(as_text=True)
    assert f'<option value="{sid}" selected>' in html_ev

    # Al eliminar el sello, se limpia la referencia en institucion sin romper nada
    cli.post(
        f"/plantillas/sellos/{sid}/eliminar",
        data={"csrf": _csrf(cli, "/plantillas")},
        follow_redirects=True,
    )
    con = db.conectar(ruta_db)
    assert instituciones.obtener(con, ids["esc1"])["sello"] == ""
    con.close()


def test_docx_sello_izquierda_firma_derecha_oficial_editor_y_legada(tmp_path):
    """Verifica el bloque 1x2 con sello a la izquierda y firma a la derecha en:
    1) plantilla oficial, 2) plantilla creada con el editor, y 3) plantilla legada sin {{ sello }},
    además de aplicar_formato_docx(espacio_firma='amplio')."""
    ruta_sello = str(tmp_path / "sello.png")
    ruta_firma = str(tmp_path / "firma.png")
    with open(ruta_sello, "wb") as f:
        f.write(PNG_SELLO)
    with open(ruta_firma, "wb") as f:
        f.write(PNG_FIRMA)

    ctx_base = {
        "tratamiento_art": "la Prof.",
        "nombre_completo": "ACOSTA, LAURA",
        "dni": "31.111.222",
        "texto_laboral": "trabaja en nuestra institución desde 2020",
        "localidad": "Villa Ballester",
        "fecha_en_letras": "a los dos días del mes de diciembre del año dos mil veintiséis",
        "destinatario": "quien corresponda",
        "pie_firma": "Dirección de Educación Secundaria",
    }

    # 1. Plantilla oficial laboral
    out_of = str(tmp_path / "oficial.docx")
    documentos.generar(
        str(plantillas_editor.DIR_BASE / "constancia_laboral.docx"),
        ctx_base,
        out_of,
        firma=ruta_firma,
        sello=ruta_sello,
        ajustes_formato={"espacio_firma": "amplio", "tamano_cuerpo": 12},
    )
    doc_of = Document(out_of)
    assert len(doc_of.tables) == 1
    t_of = doc_of.tables[0]
    assert len(t_of.rows) == 1 and len(t_of.columns) == 2
    assert _contar_imagenes_celda(t_of.cell(0, 0)) == 1
    assert _contar_imagenes_celda(t_of.cell(0, 1)) == 1
    assert "Dirección de Educación Secundaria" in t_of.cell(0, 1).text
    assert doc_of.paragraphs[3].paragraph_format.space_before == Pt(64)

    # 2. Plantilla creada desde el editor visual
    tpl_ed = str(tmp_path / "modelo_editor.docx")
    plantillas_editor.construir_docx(
        {
            "uso": "laboral",
            "titulo": "CONSTANCIA",
            "membrete": "holters",
            "cuerpo": "Se certifica que {{ nombre_completo }} {{ texto_laboral }}.",
            "pie_firma": "{{ pie_firma }}",
            "espacio_firma": "normal",
        },
        tpl_ed,
    )
    out_ed = str(tmp_path / "editor_out.docx")
    documentos.generar(
        tpl_ed,
        ctx_base,
        out_ed,
        firma=ruta_firma,
        sello=ruta_sello,
        ajustes_formato={"espacio_firma": "amplio"},
    )
    doc_ed = Document(out_ed)
    assert len(doc_ed.tables) == 1
    assert _contar_imagenes_celda(doc_ed.tables[0].cell(0, 0)) == 1
    assert _contar_imagenes_celda(doc_ed.tables[0].cell(0, 1)) == 1
    assert doc_ed.paragraphs[2].paragraph_format.space_before == Pt(64)

    # 3. Plantilla legada SIN marcador {{ sello }} (solo párrafos a la derecha con {{ firma }})
    tpl_leg = str(tmp_path / "legada.docx")
    d_leg = Document()
    p_tit = d_leg.add_paragraph("CONSTANCIA")
    p_tit.alignment = WD_ALIGN_PARAGRAPH.CENTER
    d_leg.add_paragraph("Se deja constancia que {{ nombre_completo }} {{ texto_laboral }}.")
    p_f = d_leg.add_paragraph("{{ firma }}")
    p_f.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p_f.paragraph_format.space_before = Pt(30)
    p_p = d_leg.add_paragraph("{{ pie_firma }}")
    p_p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    d_leg.save(tpl_leg)

    out_leg = str(tmp_path / "legada_out.docx")
    documentos.generar(
        tpl_leg,
        ctx_base,
        out_leg,
        firma=ruta_firma,
        sello=ruta_sello,
        ajustes_formato={"espacio_firma": "amplio"},
    )
    doc_leg = Document(out_leg)
    assert len(doc_leg.tables) == 1
    t_leg = doc_leg.tables[0]
    assert _contar_imagenes_celda(t_leg.cell(0, 0)) == 1
    assert _contar_imagenes_celda(t_leg.cell(0, 1)) == 1
    assert "Dirección de Educación Secundaria" in t_leg.cell(0, 1).text
    assert "{{" not in "\n".join(p.text for p in doc_leg.paragraphs)
    # Sin sello sobre la misma plantilla legada: no crea tabla innecesaria
    out_leg_sin = str(tmp_path / "legada_sin_sello.docx")
    documentos.generar(tpl_leg, ctx_base, out_leg_sin, firma=ruta_firma, sello=None)
    assert len(Document(out_leg_sin).tables) == 0


def test_emision_web_con_sello_historial_y_reutilizar(entorno):
    app, ruta_db, cfg, ids = entorno
    cli = app.test_client()

    guardado = plantillas_editor.guardar_sello_imagen(
        cfg["plantillas"], "Sello Institucional", PNG_SELLO, origen="sello.png"
    )
    sid = guardado["id"]

    # 1. Emitir Constancia general con sello propio + firma y verificar historial y botón Reutilizar
    r_cg = cli.post(
        "/constancias-generales",
        data={
            "csrf": _csrf(cli, "/constancias-generales"),
            "tratamiento": "Sra.",
            "nombre_completo": "Silvina Duarte",
            "dni": "30999888",
            "motivo": "asistió a una reunión con Directivos",
            "fecha": "2026-12-02",
            "localidad": "Villa Ballester",
            "destinatario": "quien corresponda",
            "formato": "docx",
            "sello": sid,
            "firma": "firma_directiva.png",
            "pie_firma": "Dirección de Educación Secundaria",
        },
        follow_redirects=True,
    )
    assert r_cg.status_code == 200
    html_cg = r_cg.get_data(as_text=True)
    assert f'data-sello="{sid}"' in html_cg

    con = db.conectar(ruta_db)
    hist = cg.listar_historial(con)
    assert len(hist) == 1
    assert hist[0]["sello"] == sid
    assert hist[0]["firma"] == "firma_directiva.png"
    con.close()

    carp_cg = os.path.join(cfg["salida"], "Constancias 2026", "Generales")
    arch_cg = os.path.join(carp_cg, os.listdir(carp_cg)[0])
    doc_cg = Document(arch_cg)
    assert _contar_imagenes_celda(doc_cg.tables[0].cell(0, 0)) == 1
    assert _contar_imagenes_celda(doc_cg.tables[0].cell(0, 1)) == 1
    # 2 imágenes de membrete Hölters (header+footer) + 1 sello + 1 firma = 4
    assert len(_media_docx(arch_cg)) == 4

    # 2. Emitir Constancia de un docente usando sello de respaldo de carpeta_firmas
    r_cd = cli.post(
        "/constancias/docente",
        data={
            "csrf": _csrf(cli, "/constancias/docente"),
            "docente_id": str(ids["d1"]),
            "texto_laboral": "trabaja en nuestra institución",
            "fecha": "2026-12-02",
            "formato": "docx",
            "sello": "firma:sello_externo.png",
            "firma": "firma_directiva.png",
            "pie_firma": "Dirección de Secundaria",
        },
        follow_redirects=True,
    )
    assert r_cd.status_code == 200
    carp_cd = os.path.join(cfg["salida"], "Constancias 2026", "Individuales")
    arch_cd = os.path.join(carp_cd, os.listdir(carp_cd)[0])
    doc_cd = Document(arch_cd)
    assert _contar_imagenes_celda(doc_cd.tables[0].cell(0, 0)) == 1
    assert _contar_imagenes_celda(doc_cd.tables[0].cell(0, 1)) == 1

    # 3. Emitir Constancias de jornada con sello propio + firma
    r_ev = cli.post(
        f"/evento/{ids['ev1']}/emitir",
        data={
            "csrf": _csrf(cli, f"/evento/{ids['ev1']}"),
            "modo": "combinado",
            "formato": "docx",
            "sello": sid,
            "firma": "firma_directiva.png",
        },
        follow_redirects=True,
    )
    assert r_ev.status_code == 200
    carp_ev = os.path.join(cfg["salida"], "Constancias 2026", "Jornada Ficticia 2026")
    arch_ev = os.path.join(carp_ev, os.listdir(carp_ev)[0])
    doc_ev = Document(arch_ev)
    assert _contar_imagenes_celda(doc_ev.tables[-1].cell(0, 0)) == 1
    assert _contar_imagenes_celda(doc_ev.tables[-1].cell(0, 1)) == 1
