import base64
import datetime
import html
import re
import zipfile
from pathlib import Path

import pytest

from basedocentes import db, docentes, documentos

PLANTILLAS = Path(__file__).resolve().parent.parent / "plantillas"
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9"
    "awAAAABJRU5ErkJggg==")


@pytest.fixture
def con(tmp_path):
    c = db.conectar(str(tmp_path / "t.db"))
    c.execute("UPDATE institucion SET escuela='Escuela de Prueba', cue='0600000-00', "
              "distrito='Distrito X', region='7', nivel='SECUNDARIA'")
    c.commit()
    return c


def datos(con, apellido="Pérez", nombre="Ana", dni="12.345.678", **kw):
    i = docentes.crear(con, apellido, nombre, dni, cargo="PRECEPTOR",
                       cohorte="SEGUNDA COHORTE", turno="MAÑANA", **kw)
    ev = con.execute("INSERT INTO evento (titulo, fecha, horas) VALUES (?, ?, 4)",
                     ("Primera jornada de noviembre", "2026-11-24")).lastrowid
    inst = con.execute("SELECT * FROM institucion").fetchone()
    return (docentes.obtener(con, i), inst,
            con.execute("SELECT * FROM evento WHERE id=?", (ev,)).fetchone())


def texto(ruta):
    x = zipfile.ZipFile(ruta).read("word/document.xml").decode("utf8")
    return html.unescape(re.sub(r"<[^>]+>", "", x))


def test_contexto_formatea_dni_y_mes(con):
    d, inst, ev = datos(con)
    c = documentos.contexto(d, inst, ev, datetime.date(2026, 11, 24))
    assert c["dni"] == "12.345.678"
    assert c["mes"] == "NOVIEMBRE" and c["dia"] == "24" and c["anio"] == "2026"
    assert c["nombre_completo"] == "PÉREZ, ANA"
    assert c["jornada"] == "DE LA PRIMERA JORNADA DE NOVIEMBRE"
    assert (c["horas"], c["turno"], c["region"]) == ("4", "MAÑANA", "7")


def test_contexto_docente_sin_dni(con):
    d, inst, ev = datos(con, dni=None)
    assert documentos.contexto(d, inst, ev, datetime.date(2026, 1, 1))["dni"] == ""


def test_generar_reemplaza_marcadores(con, tmp_path):
    d, inst, ev = datos(con)
    c = documentos.contexto(d, inst, ev, datetime.date(2026, 11, 24))
    out = documentos.generar(str(PLANTILLAS / "constancia_jornada.docx"), c,
                             str(tmp_path / "c.docx"))
    t = texto(out)
    assert "PÉREZ, ANA" in t and "12.345.678" in t and "Escuela de Prueba" in t
    assert "{{" not in t and "{%" not in t
    assert "APELLIDO" not in t


def test_caracteres_especiales_no_rompen_el_archivo(con, tmp_path):
    d, inst, ev = datos(con, apellido="D'Amore & Sosa <Hnos>")
    c = documentos.contexto(d, inst, ev, datetime.date(2026, 11, 24))
    out = documentos.generar(str(PLANTILLAS / "constancia_jornada.docx"), c,
                             str(tmp_path / "c.docx"))
    assert "D'AMORE & SOSA <HNOS>" in texto(out)


def test_generar_sin_firma_no_deja_marcador(con, tmp_path):
    d, inst, ev = datos(con)
    c = documentos.contexto(d, inst, ev, datetime.date(2026, 11, 24))
    out = documentos.generar(str(PLANTILLAS / "constancia_jornada.docx"), c,
                             str(tmp_path / "c.docx"), firma=None)
    assert "firma" not in texto(out).replace("FIRMA", "")


def test_generar_con_firma_incluye_imagen(con, tmp_path):
    d, inst, ev = datos(con)
    png = tmp_path / "firma.png"
    png.write_bytes(PNG)
    c = documentos.contexto(d, inst, ev, datetime.date(2026, 11, 24))
    sin = documentos.generar(str(PLANTILLAS / "constancia_jornada.docx"), c,
                             str(tmp_path / "a.docx"))
    con_f = documentos.generar(str(PLANTILLAS / "constancia_jornada.docx"), c,
                               str(tmp_path / "b.docx"), firma=str(png))
    media = lambda p: [n for n in zipfile.ZipFile(p).namelist() if "media/" in n]
    assert len(media(con_f)) == len(media(sin)) + 1


def test_libro_lleva_nombre_y_anio(con, tmp_path):
    d, inst, ev = datos(con)
    c = documentos.contexto(d, inst, None, datetime.date(2027, 3, 1))
    out = documentos.generar(str(PLANTILLAS / "libro_asistencia.docx"), c,
                             str(tmp_path / "l.docx"))
    t = texto(out)
    assert "PÉREZ, ANA" in t and "2027" in t and "APELLIDO" not in t


def test_a_pdf_con_word(con, tmp_path):
    d, inst, ev = datos(con)
    c = documentos.contexto(d, inst, ev, datetime.date(2026, 11, 24))
    out = documentos.generar(str(PLANTILLAS / "constancia_jornada.docx"), c,
                             str(tmp_path / "c.docx"))
    pdf = documentos.a_pdf(out)
    assert pdf.endswith(".pdf") and Path(pdf).read_bytes().startswith(b"%PDF")
