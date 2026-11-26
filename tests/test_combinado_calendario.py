"""Pruebas del calendario dinámico del libro de asistencia, feriados y archivos combinados."""
import base64
import calendar
import datetime
import html
import re
import zipfile
from pathlib import Path

import pytest
from docx import Document
from docx.oxml.ns import qn

from basedocentes import db, docentes, documentos, eventos, feriados, planillas
from basedocentes.web.app import crear_app

PLANTILLAS = Path(__file__).resolve().parent.parent / "plantillas"
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9"
    "awAAAABJRU5ErkJggg==")


def _tachados_por_mes(ruta_docx: str) -> dict[int, set[int]]:
    doc = Document(ruta_docx)
    tbl = doc.tables[0]._tbl
    meses = {
        "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6,
        "julio": 7, "agosto": 8, "septiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12,
    }
    res: dict[int, set[int]] = {}
    for tr in tbl.findall(qn("w:tr")):
        tcs = tr.findall(qn("w:tc"))
        if len(tcs) < 32:
            continue
        etiqueta = "".join(t.text for t in tcs[0].iter(qn("w:t")) if t.text).strip().lower()
        mes = meses.get(etiqueta)
        if mes is None:
            continue
        dias = set()
        for d in range(1, 32):
            b = tcs[d].find(qn("w:tcPr"))
            borders = b.find(qn("w:tcBorders")) if b is not None else None
            diag = borders.find(qn("w:tr2bl")) if borders is not None else None
            if diag is not None and diag.get(qn("w:val")) not in (None, "none", "nil"):
                dias.add(d)
        res[mes] = dias
    return res


def _texto(ruta: str) -> str:
    x = zipfile.ZipFile(ruta).read("word/document.xml").decode("utf8")
    return html.unescape(re.sub(r"<[^>]+>", "", x))


def test_parsear_y_formatear_feriados():
    p = feriados.parsear_fechas("16/02, 17/02/2027; 2027-03-24 29/02 11/09 invalido", 2027)
    assert p == {(2, 16), (2, 17), (3, 24), (9, 11)}
    # 2028 es bisiesto: 29/02 es válido
    assert (2, 29) in feriados.parsear_fechas("29/02", 2028)
    txt = feriados.formatear_fechas([
        {"fecha": "2027-01-01", "nombre": "Año nuevo"},
        {"fecha": "2027-03-24", "nombre": "Memoria"},
        {"fecha": "2027-09-11", "nombre": "Maestro"},
    ], omitir_enero=True)
    assert txt == "24/03, 11/09"


def test_calendario_libro_2027_y_2028_bisiesto(tmp_path):
    # 2027: 1 de febrero es lunes (en 2026 era domingo y venía tachado en la plantilla)
    p2027 = tmp_path / "libro_2027.docx"
    p2027.write_bytes((PLANTILLAS / "libro_asistencia.docx").read_bytes())
    planillas.aplicar_calendario(str(p2027), 2027, tachar_enero=True, feriados={(5, 1), (9, 11)})
    t27 = _tachados_por_mes(str(p2027))

    assert t27[1] == set(range(1, 32))              # enero completo tachado
    assert 1 not in t27[2]                          # 1/2/2027 es lunes: se limpió lo de 2026
    assert {6, 7, 13, 14, 20, 21, 27, 28, 29, 30, 31}.issubset(t27[2])
    assert 1 in t27[5] and 11 in t27[9]             # feriados pasados a mano
    assert 31 in t27[4] and 31 not in t27[3]        # abril no tiene 31; marzo sí (miércoles)

    # 2028 bisiesto: 29/02/2028 es martes, NO debe tacharse; enero sin tachar solo fines de semana
    p2028 = tmp_path / "libro_2028.docx"
    p2028.write_bytes((PLANTILLAS / "libro_asistencia.docx").read_bytes())
    planillas.aplicar_calendario(str(p2028), 2028, tachar_enero=False, feriados=set())
    t28 = _tachados_por_mes(str(p2028))

    assert 29 not in t28[2] and {30, 31}.issubset(t28[2])
    esperado_ene_28 = {d for d in range(1, 32) if datetime.date(2028, 1, d).weekday() in (5, 6)}
    assert t28[1] == esperado_ene_28


def test_libros_combinados_varios_docentes_en_un_archivo(tmp_path):
    con = db.conectar(str(tmp_path / "t.db"))
    ids = [
        docentes.crear(con, "Pérez", "Ana", "20111222"),
        docentes.crear(con, "Gómez", "Luis", "25333444"),
        docentes.crear(con, "Sosa", "Clara", "30555666"),
    ]
    carpeta = tmp_path / "Planillas 2027"
    r = planillas.generar_libros(
        con, 2027, str(carpeta), ids=ids, formato="docx",
        combinado=True, tachar_enero=True, feriados={(5, 1)})
    assert len(r.generados) == 1
    assert not r.fallidos
    salida = r.generados[0]
    doc = Document(salida)
    assert len(doc.tables) == 3
    txt = _texto(salida)
    assert "PÉREZ, ANA" in txt and "GÓMEZ, LUIS" in txt and "SOSA, CLARA" in txt and "2027" in txt
    # Verificar que en la tercera tabla (tercer docente) también está aplicado el calendario 2027
    tbl3 = doc.tables[2]._tbl
    feb_row = [tr for tr in tbl3.findall(qn("w:tr"))
               if len(tr.findall(qn("w:tc"))) >= 32
               and "".join(t.text for t in tr.findall(qn("w:tc"))[0].iter(qn("w:t")) if t.text).strip().lower() == "febrero"][0]
    feb1 = feb_row.findall(qn("w:tc"))[1]
    diag1 = feb1.find(qn("w:tcPr"))
    b1 = diag1.find(qn("w:tcBorders")) if diag1 is not None else None
    assert (b1 is None) or (b1.find(qn("w:tr2bl")) is None)  # lunes 1/2/2027 libre


def test_constancias_combinadas_pdf_y_marca_emitidas(tmp_path):
    con = db.conectar(str(tmp_path / "t.db"))
    d1 = docentes.crear(con, "Pérez", "Ana", "20111222", cargo="PROFESORA", turno="MAÑANA", cohorte="PRIMERA COHORTE")
    d2 = docentes.crear(con, "Gómez", "Luis", "25333444", cargo="PRECEPTOR", turno="TARDE", cohorte="SEGUNDA COHORTE")
    ev = eventos.crear(con, "Jornada de prueba", "2026-11-24", 4)
    eventos.marcar_presentes(con, ev, [d1, d2])
    firma = tmp_path / "firma.png"
    firma.write_bytes(PNG)

    carpeta = tmp_path / "Constancias"
    r = eventos.emitir_constancias(
        con, ev, str(carpeta), str(firma), formato="ambos", combinado=True)
    assert not r.fallidos
    assert len(r.generados) == 2
    docx_files = [p for p in r.generados if p.endswith(".docx")]
    pdf_files = [p for p in r.generados if p.endswith(".pdf")]
    assert len(docx_files) == 1 and len(pdf_files) == 1
    assert Path(pdf_files[0]).read_bytes().startswith(b"%PDF")
    txt = _texto(docx_files[0])
    assert "PÉREZ, ANA" in txt and "GÓMEZ, LUIS" in txt
    # Ambos quedaron marcados como emitidos para no duplicarlos después
    assert set(eventos.emitidas(con, ev)) == {d1, d2}
    assert eventos.pendientes(con, ev) == []


def test_web_libros_combinados_y_api_feriados(tmp_path, monkeypatch):
    cfg = {
        "salida": str(tmp_path / "Documentos"),
        "respaldos": str(tmp_path / "respaldos"),
        "plantillas": str(tmp_path / "plantillas"),
        "listas": str(tmp_path / "listas"),
        "carpeta_firmas": "",
    }
    ruta_db = str(tmp_path / "docentes.db")
    con = db.conectar(ruta_db)
    d1 = docentes.crear(con, "Pérez", "Ana", "20111222", fecha_ingreso="2020-03-01")
    d2 = docentes.crear(con, "Gómez", "Luis", "25333444", fecha_ingreso="2020-03-01")
    con.close()

    app = crear_app(ruta_db, cfg)
    app.config["TESTING"] = True
    cli = app.test_client()

    # Probar API de feriados simulada
    monkeypatch.setattr(
        feriados, "obtener_feriados",
        lambda anio, incluir_escolares=True: [
            {"fecha": f"{anio}-01-01", "nombre": "Año nuevo", "tipo": "inamovible"},
            {"fecha": f"{anio}-05-01", "nombre": "Día del Trabajador", "tipo": "inamovible"},
            {"fecha": f"{anio}-09-11", "nombre": "Día del Maestro", "tipo": "escolar"},
        ],
    )
    resp = cli.get("/api/feriados/2027")
    assert resp.status_code == 200
    js = resp.get_json()
    assert js["ok"] is True and js["texto"] == "01/05, 11/09"

    # Generar libro combinado desde la vista de año
    page = cli.get("/anio/2027")
    csrf = re.search(r'name="csrf" value="([^"]+)"', page.get_data(as_text=True)).group(1)
    r = cli.post("/anio/2027/libros", data={
        "csrf": csrf,
        "docentes": [str(d1), str(d2)],
        "modo": "combinado",
        "formato": "docx",
        "calendario_enviado": "1",
        "tachar_enero": "1",
        "feriados": "01/05, 11/09",
    }, follow_redirects=True)
    assert r.status_code == 200
    generados = list((tmp_path / "Documentos" / "Planillas 2027").glob("*.docx"))
    assert len(generados) == 1
    assert len(Document(str(generados[0])).tables) == 2


def test_fecha_en_letras_y_tratamiento():
    assert documentos.fecha_en_letras(datetime.date(2026, 11, 25)) == (
        "a los veinticinco días del mes de noviembre del año dos mil veintiséis"
    )
    assert documentos.fecha_en_letras(datetime.date(2026, 3, 1)) == (
        "al primer día del mes de marzo del año dos mil veintiséis"
    )
    assert documentos.tratamiento_con_articulo("Prof.") == "el Prof."
    assert documentos.tratamiento_con_articulo("Sra.") == "la Sra."
    assert documentos.tratamiento_con_articulo("") == "el/la docente"
    assert documentos.nombre_tipo_titulo("MARIA DE LOS ÁNGELES") == "Maria de los Ángeles"


def test_web_lista_oficial_tabla_y_constancia_laboral(tmp_path):
    cfg = {
        "salida": str(tmp_path / "Documentos"),
        "respaldos": str(tmp_path / "respaldos"),
        "plantillas": str(tmp_path / "plantillas"),
        "listas": str(tmp_path / "listas"),
        "carpeta_firmas": "",
    }
    ruta_db = str(tmp_path / "docentes.db")
    con = db.conectar(ruta_db)
    d1 = docentes.crear(con, "Pérez", "MARIA DE LOS ÁNGELES", "28451902",
                        tratamiento="Sra.", fecha_ingreso="2020-03-01")
    con.close()

    app = crear_app(ruta_db, cfg)
    app.config["TESTING"] = True
    cli = app.test_client()

    # 1. Lista oficial .docx y tabla con DNI
    r_of = cli.get("/anio/2026.docx")
    assert r_of.status_code == 200 and r_of.data[:2] == b"PK"
    p_of = tmp_path / "lista_oficial.docx"
    p_of.write_bytes(r_of.data)
    t_of = _texto(str(p_of))
    assert "L I S T A   D E   P E R S O N A L   D O C E N T E   2026" in t_of
    assert "PÉREZ, Maria de los Ángeles" in t_of
    assert "...." in t_of

    r_tb = cli.get("/anio/2026-tabla.docx")
    assert r_tb.status_code == 200 and r_tb.data[:2] == b"PK"

    # 2. Emitir constancia laboral individual desde la ficha del docente
    ficha = cli.get(f"/docente/{d1}").get_data(as_text=True)
    assert "Constancia individual / laboral" in ficha
    csrf = re.search(r'name="csrf" content="([^"]+)"', ficha).group(1)
    r_c = cli.post(f"/docente/{d1}/constancia", data={
        "csrf": csrf,
        "texto_laboral": "trabaja en nuestra institución desde el 01/03/2020 y continúa",
        "destinatario": "autoridades de UNSAM",
        "fecha": "2026-11-25",
        "pie_firma": "Dirección de Educación Secundaria",
        "formato": "docx",
    }, follow_redirects=True)
    assert r_c.status_code == 200
    carp_ind = tmp_path / "Documentos" / "Constancias 2026" / "Individuales"
    archivos = list(carp_ind.glob("*.docx"))
    assert len(archivos) == 1
    t_c = _texto(str(archivos[0]))
    assert "la Sra. PÉREZ, MARIA DE LOS ÁNGELES" in t_c
    assert "28.451.902" in t_c
    assert "a los veinticinco días del mes de noviembre del año dos mil veintiséis" in t_c
    assert "autoridades de UNSAM" in t_c
    assert "{{" not in t_c



def test_web_eliminar_jornada_y_emitidas_ocultas(tmp_path):
    cfg = {
        "salida": str(tmp_path / "Documentos"),
        "respaldos": str(tmp_path / "respaldos"),
        "plantillas": str(tmp_path / "plantillas"),
        "listas": str(tmp_path / "listas"),
        "carpeta_firmas": "",
    }
    ruta_db = str(tmp_path / "docentes.db")
    con = db.conectar(ruta_db)
    d1 = docentes.crear(con, "Pérez", "Ana", "20111222", fecha_ingreso="2020-03-01")
    docentes.crear(con, "Gómez", "Luis", "25333444", fecha_ingreso="2020-03-01")
    ev = eventos.crear(con, "Jornada de Prueba", "2026-08-20", 4)
    eventos.marcar_presentes(con, ev, [d1])
    con.close()

    app = crear_app(ruta_db, cfg)
    app.config["TESTING"] = True
    cli = app.test_client()

    pag = cli.get(f"/evento/{ev}").get_data(as_text=True)
    csrf = re.search(r'name="csrf" value="([^"]+)"', pag).group(1)

    # Emitir constancia para d1
    r_em = cli.post(f"/evento/{ev}/emitir", data={
        "csrf": csrf, "modo": "combinado", "formato": "docx",
    }, follow_redirects=True)
    assert r_em.status_code == 200

    # Al volver a la jornada, d1 figura como hecha y oculta por defecto, y está el checkbox de reemitir
    pag2 = cli.get(f"/evento/{ev}").get_data(as_text=True)
    assert "ocultar-hechas" in pag2
    assert 'data-estado="hecha"' in pag2
    assert "Ya emitidas" in pag2
    assert 'id="chk-reemitir"' in pag2

    # Eliminar jornada borra evento y asistencia, pero no toca los archivos ya generados
    generados = list((tmp_path / "Documentos" / "Constancias 2026" / "Jornada de Prueba").glob("*.docx"))
    assert len(generados) == 1
    r_del = cli.post(f"/evento/{ev}/eliminar", data={"csrf": csrf}, follow_redirects=True)
    assert r_del.status_code == 200
    assert "eliminada" in r_del.get_data(as_text=True)
    assert cli.get(f"/evento/{ev}").status_code == 404
    assert generados[0].exists()


def test_web_editor_plantillas_in_situ(tmp_path):
    cfg = {
        "salida": str(tmp_path / "Documentos"),
        "respaldos": str(tmp_path / "respaldos"),
        "plantillas": str(tmp_path / "plantillas"),
        "listas": str(tmp_path / "listas"),
        "carpeta_firmas": "",
    }
    ruta_db = str(tmp_path / "docentes.db")
    con = db.conectar(ruta_db)
    d1 = docentes.crear(con, "Ruiz", "Sofía", "32111444", tratamiento="Prof.", fecha_ingreso="2021-03-01")
    ev = eventos.crear(con, "Taller de Lectura", "2026-09-10", 3)
    eventos.marcar_presentes(con, ev, [d1])
    con.close()

    app = crear_app(ruta_db, cfg)
    app.config["TESTING"] = True
    cli = app.test_client()

    # Imágenes de membrete disponibles para la vista previa
    assert cli.get("/plantillas/membrete/holters_header").status_code == 200
    assert cli.get("/plantillas/membrete/pnfp_header").status_code == 200

    pag = cli.get("/plantillas").get_data(as_text=True)
    csrf = re.search(r'name="csrf" value="([^"]+)"', pag).group(1)

    # 1. Crear modelo in situ
    r_new = cli.post("/plantillas/editor", data={
        "csrf": csrf,
        "nombre": "Constancia de Taller",
        "titulo": "CERTIFICADO DE TALLER",
        "membrete": "holters",
        "cuerpo": "Certificamos que {{ tratamiento_art }} {{ nombre_completo }} (DNI {{ dni }}) asistió al taller {{ jornada }}.",
        "pie_firma": "Rectoría",
    }, follow_redirects=True)
    assert r_new.status_code == 200
    assert "Constancia de Taller" in r_new.get_data(as_text=True)

    con2 = db.conectar(ruta_db)
    p = con2.execute("SELECT * FROM plantilla WHERE nombre = ?", ("Constancia de Taller",)).fetchone()
    con2.close()
    assert p is not None

    # 2. Editar el modelo in situ y verificar que actualiza el .docx
    pag_ed = cli.get(f"/plantillas?editar={p['id']}").get_data(as_text=True)
    assert "Editando: Constancia de Taller" in pag_ed
    r_upd = cli.post("/plantillas/editor", data={
        "csrf": csrf,
        "id": str(p["id"]),
        "nombre": "Constancia de Taller v2",
        "titulo": "CERTIFICADO ACTUALIZADO",
        "membrete": "texto",
        "membrete_l1": "{{ escuela }}",
        "membrete_l2": "CUE {{ cue }}",
        "membrete_l3": "",
        "cuerpo": "Se certifica que {{ nombre_completo }} con DNI {{ dni }} cursó {{ horas }} hs.",
        "pie_firma": "Dirección General",
    }, follow_redirects=True)
    assert r_upd.status_code == 200
    assert "Constancia de Taller v2" in r_upd.get_data(as_text=True)

    # 3. Emitir constancia real en Jornada usando la plantilla editada in situ
    r_em = cli.post(f"/evento/{ev}/emitir", data={
        "csrf": csrf, "plantilla": str(p["id"]), "modo": "combinado", "formato": "docx",
    }, follow_redirects=True)
    assert r_em.status_code == 200
    out = list((tmp_path / "Documentos" / "Constancias 2026" / "Taller de Lectura").glob("*.docx"))
    assert len(out) == 1
    txt = _texto(str(out[0]))
    assert "CERTIFICADO ACTUALIZADO" in txt
    assert "RUIZ, SOFÍA" in txt and "32.111.444" in txt and "3 hs." in txt

    # 4. Bajar y eliminar plantilla
    assert cli.get(f"/plantillas/{p['id']}/bajar").status_code == 200
    r_del = cli.post(f"/plantillas/{p['id']}/eliminar", data={"csrf": csrf}, follow_redirects=True)
    assert r_del.status_code == 200
    assert "eliminada" in r_del.get_data(as_text=True)
    assert cli.get(f"/plantillas/{p['id']}/bajar").status_code == 404
