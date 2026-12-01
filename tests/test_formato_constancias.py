"""Pruebas del editor de formato y espaciado en Plantillas y ajuste rápido al emitir constancias."""
import datetime
import json
import os
import re

import pytest
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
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


def _csrf(cliente, ruta="/plantillas"):
    html = cliente.get(ruta).get_data(as_text=True)
    m = re.search(r'name="csrf" content="([0-9a-f]+)"', html)
    assert m, "No se encontró el token CSRF"
    return m.group(1)


@pytest.fixture
def entorno(tmp_path):
    ruta_db = str(tmp_path / "docentes.db")
    con = db.conectar(ruta_db)
    esc = instituciones.crear(
        con,
        escuela="Escuela Modelo Norte",
        cue="0600123-00",
        diegep="4321",
        distrito="General San Martín",
        region="7",
        nivel="Secundaria",
    )
    d1 = docentes.crear(
        con,
        "Sosa",
        "Valeria",
        "32111222",
        tratamiento="Prof.",
        fecha_ingreso="2021-03-01",
        institucion_id=esc,
    )
    ev1 = eventos.crear(con, "Jornada de Prueba 2026", "2026-11-10", 4)
    eventos.marcar_presentes(con, ev1, [d1])
    con.close()

    cfg = {
        "base": str(tmp_path),
        "salida": str(tmp_path / "Documentos"),
        "respaldos": str(tmp_path / "respaldos"),
        "plantillas": str(tmp_path / "plantillas_usuario"),
        "listas": str(tmp_path / "Listas guardadas"),
        "carpeta_firmas": "",
    }
    app = crear_app(ruta_db, cfg)
    app.config["TESTING"] = True
    return app, ruta_db, cfg, {"d1": d1, "ev1": ev1}


@pytest.mark.parametrize("fuente", ["Calibri", "Arial", "Times New Roman", "Georgia"])
@pytest.mark.parametrize("tam_cuerpo,tam_titulo", [(11, 14), (12, 16), (13, 16), (14, 18)])
def test_construir_docx_fuentes_y_tamanos(tmp_path, fuente, tam_cuerpo, tam_titulo):
    salida = str(tmp_path / f"modelo_{fuente}_{tam_cuerpo}.docx")
    plantillas_editor.construir_docx(
        {
            "uso": "laboral",
            "titulo": "CONSTANCIA",
            "membrete": "holters",
            "cuerpo": "Se deja constancia que {{ nombre_completo }} trabaja aquí.",
            "pie_firma": "{{ pie_firma }}",
            "fuente": fuente,
            "tamano_cuerpo": tam_cuerpo,
            "tamano_titulo": tam_titulo,
        },
        salida,
    )
    doc = Document(salida)
    assert doc.paragraphs[0].runs[0].font.name == fuente
    assert doc.paragraphs[0].runs[0].font.size == Pt(tam_titulo)
    assert doc.paragraphs[1].runs[0].font.name == fuente
    assert doc.paragraphs[1].runs[0].font.size == Pt(tam_cuerpo)

    meta = plantillas_editor.leer_meta(salida)
    assert meta["fuente"] == fuente
    assert meta["tamano_cuerpo"] == tam_cuerpo
    assert meta["tamano_titulo"] == tam_titulo


def test_construir_docx_interlineado_alineacion_posicion_y_titulo(tmp_path):
    margenes = {}
    for pos in ("pegado", "normal", "medio", "centrado"):
        ruta = str(tmp_path / f"pos_{pos}.docx")
        plantillas_editor.construir_docx(
            {
                "uso": "general",
                "titulo": "CONSTANCIA",
                "membrete": "holters",
                "cuerpo": "Se hace constar que {{ persona_completa }} {{ motivo }}.",
                "interlineado": 2.0,
                "alineacion": "centrado",
                "posicion_vertical": pos,
                "espacio_firma": "amplio",
                "titulo_negrita": False,
                "titulo_cursiva": True,
                "titulo_subrayado": False,
            },
            ruta,
        )
        doc = Document(ruta)
        margenes[pos] = doc.sections[0].top_margin.cm
        # Título con toggles propios
        rt = doc.paragraphs[0].runs[0]
        assert rt.bold is False
        assert rt.italic is True
        assert rt.underline is False
        # Cuerpo con interlineado 2.0, centrado y sin sangría corrida
        pc = doc.paragraphs[1]
        assert pc.alignment == WD_ALIGN_PARAGRAPH.CENTER
        assert pc.paragraph_format.line_spacing == 2.0
        assert pc.paragraph_format.first_line_indent.cm == 0.0
        # Firma con espacio amplio (64 pt)
        pf = doc.paragraphs[2]
        assert pf.paragraph_format.space_before == Pt(64)

    # Cada preset de bajada vertical debe bajar más que el anterior
    assert margenes["pegado"] < margenes["normal"] < margenes["medio"] < margenes["centrado"]
    assert margenes["centrado"] >= 7.0


def test_formato_inline_preserva_marcadores_y_renderiza_docxtpl(tmp_path):
    salida_tpl = str(tmp_path / "tpl_inline.docx")
    plantillas_editor.construir_docx(
        {
            "uso": "laboral",
            "titulo": "CONSTANCIA",
            "membrete": "holters",
            "cuerpo": (
                "Se deja constancia que **{{ nombre_completo }}**, "
                "DNI N° __**{{ dni }}**__, *trabaja* en {{ escuela }} "
                "el {{ fecha_en_letras }}."
            ),
            "pie_firma": "{{ pie_firma }}",
            "fuente": "Georgia",
            "tamano_cuerpo": 13,
            "interlineado": 1.5,
            "alineacion": "izquierda",
        },
        salida_tpl,
    )
    doc_tpl = Document(salida_tpl)
    p_cuerpo = doc_tpl.paragraphs[1]
    assert p_cuerpo.alignment == WD_ALIGN_PARAGRAPH.LEFT
    assert p_cuerpo.paragraph_format.line_spacing == 1.5

    # Ningún run debe contener delimitadores crudos ** ni __ ni dividir {{ ... }}
    texto_runs = [(r.text, bool(r.bold), bool(r.italic), bool(r.underline)) for r in p_cuerpo.runs]
    assert ("{{ nombre_completo }}", True, False, False) in texto_runs
    assert ("{{ dni }}", True, False, True) in texto_runs
    assert ("trabaja", False, True, False) in texto_runs
    assert "**" not in p_cuerpo.text
    assert "__" not in p_cuerpo.text

    # Render real con docxtpl preservando los runs con formato
    salida_final = str(tmp_path / "render_inline.docx")
    documentos.generar(
        salida_tpl,
        {
            "nombre_completo": "SOSA, VALERIA",
            "dni": "32.111.222",
            "escuela": "Escuela Modelo Norte",
            "fecha_en_letras": "a los diez días del mes de noviembre del año dos mil veintiséis",
            "pie_firma": "Dirección de Educación Secundaria",
        },
        salida_final,
    )
    doc_out = Document(salida_final)
    runs_out = [(r.text, bool(r.bold), bool(r.italic), bool(r.underline)) for r in doc_out.paragraphs[1].runs]
    assert ("SOSA, VALERIA", True, False, False) in runs_out
    assert ("32.111.222", True, False, True) in runs_out
    assert ("trabaja", False, True, False) in runs_out
    assert "{{" not in doc_out.paragraphs[1].text


def test_retrocompatibilidad_meta_json_viejo_sin_formato(tmp_path):
    ruta_docx = str(tmp_path / "viejo.docx")
    Document().save(ruta_docx)
    meta_vieja = {
        "uso": "laboral",
        "formato": "institucional",
        "titulo": "CONSTANCIA",
        "membrete": "holters",
        "membrete_l1": "",
        "membrete_l2": "",
        "membrete_l3": "",
        "cuerpo": "Texto previo {{ nombre_completo }}.",
        "pie_firma": "{{ pie_firma }}",
    }
    with open(plantillas_editor.ruta_meta(ruta_docx), "w", encoding="utf-8") as f:
        json.dump(meta_vieja, f)

    leido = plantillas_editor.leer_meta(ruta_docx)
    assert leido is not None
    assert leido["fuente"] == "Times New Roman"
    assert leido["tamano_cuerpo"] == 12
    assert leido["posicion_vertical"] == "pegado"
    assert leido["alineacion"] == "justificado"
    assert leido["titulo_negrita"] is True
    assert leido["titulo_subrayado"] is True


def test_plantillas_oficiales_no_quedan_pegadas_al_membrete():
    for nombre in ("constancia_general.docx", "constancia_laboral.docx"):
        doc = Document(str(plantillas_editor.DIR_BASE / nombre))
        # El membrete Hölters ocupa hasta ~2,75 cm; el margen superior debe dar ~1,5 cm de aire
        assert doc.sections[0].top_margin.cm >= 4.0


def test_web_editor_guarda_formato_y_emision_con_sobrescritura_puntual(entorno):
    app, _ruta_db, cfg, ids = entorno
    cli = app.test_client()

    # 1. Guardar un modelo desde el editor de Plantillas y firmas con formato propio
    csrf = _csrf(cli, "/plantillas?nuevo=1")
    r_save = cli.post(
        "/plantillas/editor",
        data={
            "csrf": csrf,
            "formato_enviado": "1",
            "nombre": "Modelo Editorial Georgia",
            "uso": "laboral",
            "titulo": "CONSTANCIA",
            "membrete": "holters",
            "cuerpo": "Se certifica que **{{ nombre_completo }}** DNI {{ dni }} {{ texto_laboral }}.",
            "pie_firma": "{{ pie_firma }}",
            "fuente": "Georgia",
            "tamano_cuerpo": "13",
            "tamano_titulo": "16",
            "interlineado": "1.5",
            "alineacion": "izquierda",
            "posicion_vertical": "medio",
            "espacio_firma": "amplio",
            "titulo_negrita": "1",
            "titulo_subrayado": "1",
        },
        follow_redirects=True,
    )
    assert r_save.status_code == 200
    assert "Modelo Editorial Georgia" in r_save.get_data(as_text=True)

    # 2. Emitir en Constancias -> De un docente sobre plantilla OFICIAL sobrescribiendo formato
    html_doc = cli.get("/constancias/docente").get_data(as_text=True)
    assert "Ajustar formato del texto y posición (opcional)" in html_doc
    assert 'name="fmt_fuente"' in html_doc
    assert 'name="fmt_posicion"' in html_doc

    plantilla_of_lab = str(plantillas_editor.DIR_BASE / "constancia_laboral.docx")
    top_original = Document(plantilla_of_lab).sections[0].top_margin.cm

    r_doc = cli.post(
        "/constancias/docente",
        data={
            "csrf": _csrf(cli, "/constancias/docente"),
            "docente_id": str(ids["d1"]),
            "texto_laboral": "trabaja en nuestra institución desde 2021",
            "fecha": "2026-12-01",
            "localidad": "Villa Ballester",
            "destinatario": "quien corresponda",
            "plantilla": "",
            "formato": "docx",
            "pie_firma": "Dirección de Educación Secundaria",
            "fmt_fuente": "Arial",
            "fmt_tamano": "12",
            "fmt_interlineado": "1.5",
            "fmt_alineacion": "centrado",
            "fmt_posicion": "centrado",
            "fmt_espacio_firma": "compacto",
        },
        follow_redirects=True,
    )
    assert r_doc.status_code == 200
    carp_ind = os.path.join(cfg["salida"], "Constancias 2026", "Individuales")
    archivos_ind = [f for f in os.listdir(carp_ind) if f.endswith(".docx")]
    assert len(archivos_ind) == 1
    doc_ind = Document(os.path.join(carp_ind, archivos_ind[0]))
    assert doc_ind.paragraphs[0].runs[0].font.name == "Arial"
    assert doc_ind.paragraphs[1].runs[0].font.name == "Arial"
    assert doc_ind.paragraphs[1].runs[0].font.size == Pt(12)
    assert doc_ind.paragraphs[1].paragraph_format.line_spacing == 1.5
    assert doc_ind.paragraphs[1].alignment == WD_ALIGN_PARAGRAPH.CENTER
    assert doc_ind.sections[0].top_margin.cm >= 7.0
    # La plantilla oficial original no debe haberse modificado
    assert Document(plantilla_of_lab).sections[0].top_margin.cm == top_original

    # 3. Emitir en Constancias -> Generales / Familias sobrescribiendo formato
    html_gen = cli.get("/constancias-generales").get_data(as_text=True)
    assert "Ajustar formato del texto y posición (opcional)" in html_gen
    r_gen = cli.post(
        "/constancias-generales",
        data={
            "csrf": _csrf(cli, "/constancias-generales"),
            "tratamiento": "Sra.",
            "nombre_completo": "Carolina Méndez",
            "dni": "30123456",
            "motivo": "asistió a una reunión con Directivos",
            "fecha": "2026-12-01",
            "localidad": "Villa Ballester",
            "destinatario": "quien corresponda",
            "plantilla": "",
            "formato": "docx",
            "fmt_fuente": "Times New Roman",
            "fmt_tamano": "11",
            "fmt_interlineado": "2.0",
            "fmt_alineacion": "izquierda",
            "fmt_posicion": "medio",
            "fmt_espacio_firma": "amplio",
        },
        follow_redirects=True,
    )
    assert r_gen.status_code == 200
    carp_gen = os.path.join(cfg["salida"], "Constancias 2026", "Generales")
    archivos_gen = [f for f in os.listdir(carp_gen) if f.endswith(".docx")]
    assert len(archivos_gen) == 1
    doc_gen = Document(os.path.join(carp_gen, archivos_gen[0]))
    assert doc_gen.paragraphs[1].runs[0].font.name == "Times New Roman"
    assert doc_gen.paragraphs[1].runs[0].font.size == Pt(11)
    assert doc_gen.paragraphs[1].paragraph_format.line_spacing == 2.0
    assert doc_gen.paragraphs[1].alignment == WD_ALIGN_PARAGRAPH.LEFT
    assert 5.3 <= doc_gen.sections[0].top_margin.cm <= 6.2
    assert doc_gen.paragraphs[3].paragraph_format.space_before == Pt(64)

    # 4. Emitir en Constancias -> De jornadas con sobrescritura puntual
    html_ev = cli.get(f"/evento/{ids['ev1']}").get_data(as_text=True)
    assert "Ajustar formato del texto y posición (opcional)" in html_ev
    r_ev = cli.post(
        f"/evento/{ids['ev1']}/emitir",
        data={
            "csrf": _csrf(cli, f"/evento/{ids['ev1']}"),
            "plantilla": "",
            "modo": "combinado",
            "formato": "docx",
            "fmt_fuente": "Georgia",
            "fmt_posicion": "medio",
        },
        follow_redirects=True,
    )
    assert r_ev.status_code == 200
    carp_ev = os.path.join(cfg["salida"], "Constancias 2026", "Jornada de Prueba 2026")
    archivos_ev = [f for f in os.listdir(carp_ev) if f.endswith(".docx")]
    assert len(archivos_ev) == 1
    doc_ev = Document(os.path.join(carp_ev, archivos_ev[0]))
    assert doc_ev.sections[0].top_margin.cm >= 5.5
    fuentes_ev = {r.font.name for p in doc_ev.paragraphs for r in p.runs if r.text.strip()}
    assert fuentes_ev == {"Georgia"}
