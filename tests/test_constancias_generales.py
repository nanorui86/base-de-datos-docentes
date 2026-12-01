"""Pruebas de Constancias generales (generación, historial, reutilización, plantillas y esquema)."""
import base64
import datetime
import os
import re
import sqlite3
import zipfile

import pytest
from docx import Document

from basedocentes import constancias_generales as cg, db, documentos, plantillas_editor
from basedocentes.web.app import crear_app

# PNG 1x1 válido para probar firma opcional sin depender de archivos externos
PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


def _csrf(cliente, ruta="/constancias-generales"):
    html = cliente.get(ruta).get_data(as_text=True)
    m = re.search(r'name="csrf" content="([0-9a-f]+)"', html)
    assert m, "No se encontró el token CSRF"
    return m.group(1)


@pytest.fixture
def app_y_rutas(tmp_path):
    ruta_db = str(tmp_path / "docentes.db")
    firmas_dir = tmp_path / "firmas"
    firmas_dir.mkdir()
    (firmas_dir / "firma_prueba.png").write_bytes(PNG_1X1)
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
    return app, ruta_db, cfg


def test_esquema_actualiza_base_vieja_sin_constancia_general(tmp_path):
    """Una base creada antes de existir `constancia_general` se actualiza sola sin perder datos."""
    ruta = str(tmp_path / "vieja.db")
    con = db.conectar(ruta)
    con.execute(
        "INSERT INTO docente (apellido, nombre, busqueda) VALUES ('Pérez', 'Juan', 'perez juan')"
    )
    con.execute("DROP TABLE constancia_general")
    con.commit()
    con.close()

    con2 = db.conectar(ruta)
    tablas = {r[0] for r in con2.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "constancia_general" in tablas
    assert con2.execute("SELECT COUNT(*) FROM docente").fetchone()[0] == 1
    con2.close()


def test_armar_persona_completa_variantes():
    assert (
        cg.armar_persona_completa("Sra.", "Ana Laura Gómez", dni="30123456")
        == "la Sra. Ana Laura Gómez, DNI N° 30.123.456,"
    )
    assert cg.armar_persona_completa("Sr.", "Juan Pérez") == "el Sr. Juan Pérez"
    assert (
        cg.armar_persona_completa("", "Lucía Fernández", dni="28.456.789")
        == "Lucía Fernández, DNI N° 28.456.789,"
    )
    assert (
        cg.armar_persona_completa(
            "Sra.",
            "Ana Laura Gómez",
            dni="30.123.456",
            vinculo="mamá",
            alumno="Lucas Gómez",
            curso="3° año",
        )
        == "la Sra. Ana Laura Gómez, DNI N° 30.123.456, mamá de Lucas Gómez (3° año),"
    )


def test_emitir_docx_sin_pisar_y_sin_tocar_docentes(tmp_path):
    ruta_db = str(tmp_path / "docentes.db")
    con = db.conectar(ruta_db)
    carpeta = str(tmp_path / "Documentos" / "Constancias 2026" / "Generales")
    fecha = datetime.date(2026, 12, 1)

    r1 = cg.emitir(
        con,
        tratamiento="Sra.",
        nombre_completo="Ana Laura Gómez",
        dni="30123456",
        vinculo="mamá",
        alumno="Lucas Gómez",
        curso="3° año",
        motivo="ha concurrido en el día de la fecha a este establecimiento a una reunión con Directivos.",
        fecha=fecha,
        carpeta=carpeta,
        localidad="Villa Ballester",
        destinatario="quien corresponda",
        pie_firma="",
    )
    assert len(r1.generados) == 1
    assert not r1.fallidos
    assert os.path.exists(r1.generados[0])
    assert os.path.basename(r1.generados[0]) == "2026-12-01 - Constancia - Ana Laura Gómez.docx"

    # Verificar contenido del Word y membrete nítido incrustado
    doc = Document(r1.generados[0])
    texto = "\n".join(p.text for p in doc.paragraphs)
    assert "CONSTANCIA" in texto
    assert "la Sra. Ana Laura Gómez, DNI N° 30.123.456, mamá de Lucas Gómez (3° año)," in texto
    assert "reunión con Directivos." in texto
    assert ".." not in texto
    assert "Villa Ballester al primer día del mes de diciembre del año dos mil veintiséis" in texto
    with zipfile.ZipFile(r1.generados[0]) as z:
        media = [n for n in z.namelist() if n.startswith("word/media/")]
        assert len(media) == 2

    # Emitir segunda constancia el mismo día para la misma persona: no pisa la primera
    r2 = cg.emitir(
        con,
        tratamiento="Sra.",
        nombre_completo="Ana Laura Gómez",
        motivo="ha concurrido a un acto escolar",
        fecha=fecha,
        carpeta=carpeta,
    )
    assert os.path.basename(r2.generados[0]) == "2026-12-01 - Constancia - Ana Laura Gómez (2).docx"
    assert os.path.exists(r1.generados[0])
    assert os.path.exists(r2.generados[0])

    # Nunca se tocan fichas de docentes
    assert con.execute("SELECT COUNT(*) FROM docente").fetchone()[0] == 0
    assert len(cg.listar_historial(con)) == 2
    assert len(cg.listar_historial(con, q="gomez")) == 2
    assert len(cg.listar_historial(con, q="acto")) == 1
    con.close()


def test_emitir_pdf_y_respaldo_si_falla_word(tmp_path, monkeypatch):
    ruta_db = str(tmp_path / "docentes.db")
    con = db.conectar(ruta_db)
    carpeta = str(tmp_path / "Generales")
    fecha = datetime.date(2026, 5, 19)

    def fake_a_pdf(docx_path, sesion=None):
        pdf_path = os.path.splitext(docx_path)[0] + ".pdf"
        with open(pdf_path, "wb") as f:
            f.write(b"%PDF-1.4 prueba")
        return pdf_path

    monkeypatch.setattr(documentos, "a_pdf", fake_a_pdf)
    r_ambos = cg.emitir(
        con,
        tratamiento="Sr.",
        nombre_completo="Juan Pérez",
        motivo="ha concurrido a una entrevista",
        fecha=fecha,
        carpeta=carpeta,
        formato="ambos",
    )
    exts = sorted(os.path.splitext(p)[1] for p in r_ambos.generados)
    assert exts == [".docx", ".pdf"]
    assert not r_ambos.fallidos

    # Si falla la conversión a PDF, queda guardado el Word y se informa el aviso
    def falla_pdf(_docx, sesion=None):
        raise RuntimeError("Word no disponible")

    monkeypatch.setattr(documentos, "a_pdf", falla_pdf)
    r_fail = cg.emitir(
        con,
        tratamiento="Sr.",
        nombre_completo="Juan Pérez",
        motivo="ha concurrido a una reunión",
        fecha=fecha,
        carpeta=carpeta,
        formato="pdf",
    )
    assert len(r_fail.generados) == 1
    assert r_fail.generados[0].endswith(".docx")
    assert len(r_fail.fallidos) == 1
    assert "Word no disponible" in r_fail.fallidos[0]
    con.close()


def test_web_emitir_historial_reutilizar_y_eliminar(app_y_rutas):
    app, ruta_db, cfg = app_y_rutas
    cliente = app.test_client()

    r0 = cliente.get("/constancias-generales")
    assert r0.status_code == 200
    html0 = r0.get_data(as_text=True)
    assert "Constancias generales" in html0
    assert "Vista previa en vivo" in html0
    assert "Todavía no emitiste constancias generales" in html0

    token = _csrf(cliente)
    resp = cliente.post(
        "/constancias-generales",
        data={
            "csrf": token,
            "tratamiento": "Sr.",
            "nombre_completo": "Carlos Martín López",
            "dni": "27654321",
            "vinculo": "papá",
            "alumno": "Sofía López",
            "curso": "4° año",
            "motivo": "ha concurrido en el día de la fecha a este establecimiento a una reunión con Directivos",
            "fecha": "2026-12-01",
            "localidad": "Villa Ballester",
            "destinatario": "su empleador",
            "formato": "docx",
            "firma": "firma_prueba.png",
            "pie_firma": "Dirección de Educación Secundaria",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    html1 = resp.get_data(as_text=True)
    assert "Constancia lista para Carlos Martín López" in html1
    assert "2026-12-01 - Constancia - Carlos Martín López.docx" in html1
    assert "Reutilizar datos" in html1
    assert 'data-nombre="Carlos Martín López"' in html1
    assert 'data-dni="27.654.321"' in html1
    assert 'data-alumno="Sofía López"' in html1
    assert 'data-curso="4° año"' in html1

    carpeta = os.path.join(cfg["salida"], "Constancias 2026", "Generales")
    archivo_creado = os.path.join(carpeta, "2026-12-01 - Constancia - Carlos Martín López.docx")
    assert os.path.exists(archivo_creado)

    # Verificar que la tabla docente sigue vacía y constancia_general tiene 1 registro
    con = db.conectar(ruta_db, inicializar=False)
    assert con.execute("SELECT COUNT(*) FROM docente").fetchone()[0] == 0
    fila = con.execute("SELECT * FROM constancia_general").fetchone()
    assert fila is not None
    cid = fila["id"]
    con.close()

    # Eliminar del historial no borra el archivo Word en disco
    resp_del = cliente.post(
        f"/constancias-generales/{cid}/eliminar",
        data={"csrf": token},
        follow_redirects=True,
    )
    assert resp_del.status_code == 200
    assert "Los archivos guardados en tu carpeta no se borraron" in resp_del.get_data(as_text=True)
    assert os.path.exists(archivo_creado)


def test_web_validaciones_constancias_generales(app_y_rutas):
    app, _, _ = app_y_rutas
    cliente = app.test_client()
    token = _csrf(cliente)

    # Falta nombre
    r1 = cliente.post(
        "/constancias-generales",
        data={"csrf": token, "nombre_completo": "", "motivo": "reunión"},
    )
    assert r1.status_code == 200
    assert "Escribí el nombre y apellido" in r1.get_data(as_text=True)

    # Falta motivo
    r2 = cliente.post(
        "/constancias-generales",
        data={"csrf": token, "nombre_completo": "María Ruiz", "motivo": ""},
    )
    assert r2.status_code == 200
    assert "Escribí el motivo" in r2.get_data(as_text=True)

    # Firma inexistente / path traversal
    r3 = cliente.post(
        "/constancias-generales",
        data={
            "csrf": token,
            "nombre_completo": "María Ruiz",
            "motivo": "reunión",
            "firma": "..\\otro.png",
        },
    )
    assert r3.status_code == 400

    # Formato inválido
    r4 = cliente.post(
        "/constancias-generales",
        data={
            "csrf": token,
            "nombre_completo": "María Ruiz",
            "motivo": "reunión",
            "formato": "exe",
        },
    )
    assert r4.status_code == 400


def test_integracion_plantillas_general_sin_afectar_jornada_ni_laboral(app_y_rutas):
    app, ruta_db, cfg = app_y_rutas
    cliente = app.test_client()
    token = _csrf(cliente, "/plantillas")

    # Abrir editor desde base=general
    r_base = cliente.get("/plantillas?base=general")
    assert r_base.status_code == 200
    assert "Personalizando Constancia general" in r_base.get_data(as_text=True)

    # Crear modelo propio para Constancias generales y marcarlo por defecto
    r_save = cliente.post(
        "/plantillas/editor",
        data={
            "csrf": token,
            "nombre": "Constancia reuniones propia",
            "uso": "general",
            "titulo": "CONSTANCIA DE ASISTENCIA",
            "membrete": "holters",
            "cuerpo": "Certificamos que {{ persona_completa }} {{ motivo }}.\n\nEmitida en {{ localidad }} {{ fecha_en_letras }}.",
            "pie_firma": "{{ pie_firma }}",
            "usar_por_defecto": "1",
        },
        follow_redirects=True,
    )
    assert r_save.status_code == 200
    html_pl = r_save.get_data(as_text=True)
    assert "Constancia reuniones propia" in html_pl
    assert "En uso en Generales" in html_pl

    # Verificar que en /constancias-generales aparece preseleccionada y se usa al emitir
    r_cg = cliente.get("/constancias-generales")
    html_cg = r_cg.get_data(as_text=True)
    assert "Constancia reuniones propia (en uso por defecto)" in html_cg

    con = db.conectar(ruta_db, inicializar=False)
    pid = con.execute("SELECT id FROM plantilla WHERE nombre = 'Constancia reuniones propia'").fetchone()["id"]
    con.close()

    r_emit = cliente.post(
        "/constancias-generales",
        data={
            "csrf": token,
            "tratamiento": "Sra.",
            "nombre_completo": "Paula Díaz",
            "motivo": "asistió a reunión de padres",
            "fecha": "2026-12-01",
            "plantilla": str(pid),
            "formato": "docx",
        },
        follow_redirects=True,
    )
    assert r_emit.status_code == 200
    arch = os.path.join(cfg["salida"], "Constancias 2026", "Generales", "2026-12-01 - Constancia - Paula Díaz.docx")
    assert os.path.exists(arch)
    texto = "\n".join(p.text for p in Document(arch).paragraphs)
    assert "CONSTANCIA DE ASISTENCIA" in texto
    assert "Certificamos que la Sra. Paula Díaz asistió a reunión de padres." in texto

    # Restablecer modelo oficial por defecto para general
    r_reset = cliente.post(
        "/plantillas/base/predeterminar",
        data={"csrf": token, "uso": "general"},
        follow_redirects=True,
    )
    assert r_reset.status_code == 200
    assert "En uso en Constancias generales" in r_reset.get_data(as_text=True)


def test_boton_deshacer_en_constancias_generales(app_y_rutas):
    app, _, _ = app_y_rutas
    cliente = app.test_client()

    html = cliente.get("/constancias-generales").get_data(as_text=True)
    assert re.search(
        r'<button[^>]+type="button"[^>]+id="btn-deshacer-cg"[^>]+disabled[^>]*>↶ Deshacer</button>',
        html,
    )
    for fragmento in (
        "var btnDeshacer = document.getElementById('btn-deshacer-cg');",
        "var fFormato = document.getElementById('cg-formato');",
        "function capturarEstado()",
        "function restaurarEstado(snap)",
        "function deshacer()",
        "ejecutarConHistorial(",
        "detFamOpen",
        "avisoReusVisible",
        "btnDeshacer.addEventListener('click', deshacer)",
    ):
        assert fragmento in html, f"Falta integración de Deshacer en Generales: {fragmento}"
