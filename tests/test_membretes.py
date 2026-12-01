"""Pruebas de gestión, subida y selección de membretes propios (imágenes y .docx)."""
import io
import os
import re
import struct
import zipfile
import zlib

import pytest
from docx import Document
from docx.shared import Cm

from basedocentes import db, docentes, eventos, instituciones, plantillas_editor
from basedocentes.web.app import crear_app


def _hacer_png(ancho: int, alto: int, rgb: tuple[int, int, int] = (30, 58, 138)) -> bytes:
    """Genera un PNG RGB sintético válido en memoria (sin depender de Pillow)."""
    def _chunk(tipo: bytes, datos: bytes) -> bytes:
        crc = zlib.crc32(tipo + datos) & 0xFFFFFFFF
        return struct.pack(">I", len(datos)) + tipo + datos + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", ancho, alto, 8, 2, 0, 0, 0)
    fila = b"\x00" + bytes(rgb) * ancho
    raw = fila * alto
    idat = zlib.compress(raw)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", idat)
        + _chunk(b"IEND", b"")
    )


def _hacer_docx_con_membrete(ruta: str, hdr_png: bytes | None, ftr_png: bytes | None = None,
                             en_cuerpo: bool = False) -> str:
    """Crea un .docx sintético con imágenes en encabezado/pie (o inicio del cuerpo)."""
    doc = Document()
    sec = doc.sections[0]
    if hdr_png is not None:
        if en_cuerpo:
            p = doc.add_paragraph()
            p.add_run().add_picture(io.BytesIO(hdr_png), width=Cm(10))
        else:
            p = sec.header.paragraphs[0]
            p.add_run().add_picture(io.BytesIO(hdr_png), width=Cm(15))
    if ftr_png is not None:
        pf = sec.footer.paragraphs[0]
        pf.add_run().add_picture(io.BytesIO(ftr_png), width=Cm(15))
    doc.add_paragraph("CONSTANCIA DE PRUEBA")
    doc.save(ruta)
    return ruta


def _csrf(cliente, ruta="/plantillas"):
    html = cliente.get(ruta).get_data(as_text=True)
    m = re.search(r'name="csrf" content="([0-9a-f]+)"', html)
    assert m, "No se encontró el token CSRF"
    return m.group(1)


@pytest.fixture
def entorno(tmp_path):
    ruta_db = str(tmp_path / "docentes.db")
    con = db.conectar(ruta_db)
    esc = instituciones.crear(con, escuela="Escuela Ejemplo Sur", cue="0600099-00", diegep="9999")
    d1 = docentes.crear(
        con, "Fernández", "Elena", "31222333",
        tratamiento="Prof.", fecha_ingreso="2022-03-01", institucion_id=esc,
    )
    ev1 = eventos.crear(con, "Jornada Ejemplo 2026", "2026-10-15", 4)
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
    return app, cfg, {"d1": d1, "ev1": ev1}


def test_guardar_listar_y_eliminar_membretes_imagenes_y_docx(tmp_path):
    carp = str(tmp_path / "plantillas_usuario")
    hdr_banner = _hacer_png(800, 100, (20, 60, 140))
    ftr_banner = _hacer_png(800, 40, (90, 90, 90))

    # 1. Guardar desde imágenes (encabezado + pie)
    m1 = plantillas_editor.guardar_membrete_imagenes(
        carp, "Membrete Escuela 2026", hdr_banner, ftr_banner, origen="encabezado.png"
    )
    assert plantillas_editor.MEMBRETE_ID_RE.fullmatch(m1["id"])
    assert m1["tiene_header"] and m1["tiene_footer"]
    assert os.path.isfile(m1["header_path"]) and os.path.isfile(m1["footer_path"])

    # Leer bytes por clave
    res_h = plantillas_editor.leer_imagen_membrete(f"{m1['id']}_header", carp)
    res_f = plantillas_editor.leer_imagen_membrete(f"{m1['id']}_footer", carp)
    assert res_h == (hdr_banner, "image/png")
    assert res_f == (ftr_banner, "image/png")

    # 2. Guardar extrayendo automáticamente desde .docx (encabezado + pie)
    docx_mem = _hacer_docx_con_membrete(str(tmp_path / "nuevo.docx"), hdr_banner, ftr_banner)
    m2 = plantillas_editor.guardar_membrete_desde_docx(carp, "Desde Word Nuevo", docx_mem, origen="nuevo.docx")
    assert m2["tiene_header"] and m2["tiene_footer"]
    assert plantillas_editor.leer_imagen_membrete(f"{m2['id']}_header", carp)[0] == hdr_banner
    assert plantillas_editor.leer_imagen_membrete(f"{m2['id']}_footer", carp)[0] == ftr_banner

    # 3. Respaldo si el .docx pegó la imagen en el primer párrafo del cuerpo
    docx_cuerpo = _hacer_docx_con_membrete(str(tmp_path / "cuerpo.docx"), hdr_banner, None, en_cuerpo=True)
    m3 = plantillas_editor.guardar_membrete_desde_docx(carp, "Imagen en cuerpo", docx_cuerpo)
    assert m3["tiene_header"] and not m3["tiene_footer"]

    # 4. .docx sin imágenes devuelve error claro en español
    docx_vacio = str(tmp_path / "sin_img.docx")
    Document().save(docx_vacio)
    with pytest.raises(ValueError, match="no contiene una imagen"):
        plantillas_editor.guardar_membrete_desde_docx(carp, "Vacío", docx_vacio)

    # 5. Listado y borrado seguro
    lista = plantillas_editor.listar_membretes_propios(carp)
    assert len(lista) == 3
    assert plantillas_editor.eliminar_membrete(carp, m1["id"]) is True
    assert not os.path.exists(m1["header_path"])
    assert not os.path.exists(m1["footer_path"])
    assert plantillas_editor.obtener_membrete_propio(carp, m1["id"]) is None
    # Path traversal o ID inválido rechazado
    assert plantillas_editor.eliminar_membrete(carp, "../holters") is False
    assert plantillas_editor.leer_imagen_membrete("../../secret_header", carp) is None


def test_construir_docx_con_membrete_propio_escala_sin_deformar_y_compatibilidad(tmp_path):
    carp = str(tmp_path / "plantillas_usuario")
    # Banner ancho y logo cuadrado para probar ajuste de ancho y tope de alto
    hdr_ancho = _hacer_png(1200, 120, (15, 45, 110))
    ftr_ancho = _hacer_png(1200, 60, (120, 120, 120))
    m_ancho = plantillas_editor.guardar_membrete_imagenes(carp, "Banner Ancho", hdr_ancho, ftr_ancho)

    salida_ancho = str(tmp_path / "modelo_ancho.docx")
    plantillas_editor.construir_docx(
        {
            "uso": "laboral",
            "titulo": "CONSTANCIA",
            "membrete": m_ancho["id"],
            "cuerpo": "Se certifica que {{ nombre_completo }} trabajó aquí.",
            "pie_firma": "{{ pie_firma }}",
        },
        salida_ancho,
        carpeta_plantillas=carp,
    )
    doc = Document(salida_ancho)
    sec = doc.sections[0]
    assert round(sec.page_width.cm, 1) == 21.0
    assert round(sec.page_height.cm, 1) == 29.7
    assert sec.top_margin.cm >= 2.5
    assert sec.bottom_margin.cm >= 2.3
    # Verificar que el .docx contiene exactamente ambas imágenes incrustadas en header y footer
    hdr_out, ftr_out = plantillas_editor.extraer_membrete_de_docx(salida_ancho)
    assert hdr_out == hdr_ancho
    assert ftr_out == ftr_ancho

    # Imagen alta (cuadrada 300x300): debe acotar altura sin deformar ni romper márgenes
    hdr_alto = _hacer_png(300, 300, (40, 80, 160))
    m_alto = plantillas_editor.guardar_membrete_imagenes(carp, "Escudo Cuadrado", hdr_alto)
    salida_alto = str(tmp_path / "modelo_alto.docx")
    plantillas_editor.construir_docx(
        {"uso": "general", "titulo": "CONSTANCIA", "membrete": m_alto["id"], "cuerpo": "Hola {{ nombre_completo }}."},
        salida_alto,
        carpeta_plantillas=carp,
    )
    doc_alto = Document(salida_alto)
    # Margen superior ajustado al alto del encabezado + distancia (1.0 + 3.6 + 0.4 = 5.0 cm)
    assert doc_alto.sections[0].top_margin.cm >= 4.9

    # Compatibilidad hacia atrás: llamar construir_docx sin carpeta_plantillas funciona igual
    salida_compat = str(tmp_path / "compat.docx")
    plantillas_editor.construir_docx(
        {"uso": "laboral", "titulo": "CONSTANCIA", "membrete": "holters", "cuerpo": "Texto base."},
        salida_compat,
    )
    assert os.path.isfile(salida_compat)


def test_flujo_web_completo_subir_seleccionar_vista_previa_y_emitir_en_tres_constancias(entorno, tmp_path):
    app, cfg, ids = entorno
    cli = app.test_client()
    token = _csrf(cli, "/plantillas")

    hdr_img = _hacer_png(900, 110, (12, 52, 130))
    ftr_img = _hacer_png(900, 45, (70, 70, 70))

    # 1. Validaciones al subir membrete
    r_vacio = cli.post("/plantillas/membretes/subir", data={"csrf": token, "nombre": ""}, follow_redirects=True)
    assert "nombre descriptivo" in r_vacio.get_data(as_text=True)

    r_bad = cli.post(
        "/plantillas/membretes/subir",
        data={
            "csrf": token,
            "nombre": "Archivo falso",
            "archivo_encabezado": (io.BytesIO(b"no soy una imagen"), "falso.png"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert "imagen válida en formato PNG o JPG" in r_bad.get_data(as_text=True)

    # 2. Subir membrete por imágenes (PNG encabezado + pie)
    r_sub_img = cli.post(
        "/plantillas/membretes/subir",
        data={
            "csrf": token,
            "nombre": "Membrete Oficial 2026",
            "archivo_encabezado": (io.BytesIO(hdr_img), "enc_2026.png"),
            "archivo_pie": (io.BytesIO(ftr_img), "pie_2026.png"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert r_sub_img.status_code == 200
    html_pl = r_sub_img.get_data(as_text=True)
    assert "Membrete «Membrete Oficial 2026» guardado (encabezado y pie de página)" in html_pl
    assert "Membretes y encabezados" in html_pl
    assert "Membrete Oficial 2026" in html_pl

    # 3. Subir segundo membrete directamente desde un archivo .docx
    hdr_jor = _hacer_png(1000, 100, (16, 120, 70))
    ruta_docx_mem = _hacer_docx_con_membrete(str(tmp_path / "mem_jornada.docx"), hdr_jor, None)
    with open(ruta_docx_mem, "rb") as fh:
        r_sub_doc = cli.post(
            "/plantillas/membretes/subir",
            data={
                "csrf": token,
                "nombre": "Membrete Jornadas Nuevo",
                "archivo_encabezado": (fh, "mem_jornada.docx"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
    assert r_sub_doc.status_code == 200
    assert "Membrete «Membrete Jornadas Nuevo» guardado (encabezado)" in r_sub_doc.get_data(as_text=True)

    propios = {m["nombre"]: m for m in plantillas_editor.listar_membretes_propios(cfg["plantillas"])}
    mid_inst = propios["Membrete Oficial 2026"]["id"]
    mid_jor = propios["Membrete Jornadas Nuevo"]["id"]

    # Endpoints de imagen devuelven los bytes reales
    r_img_h = cli.get(f"/plantillas/membrete/{mid_inst}_header")
    assert r_img_h.status_code == 200 and r_img_h.data == hdr_img and r_img_h.mimetype == "image/png"
    r_img_f = cli.get(f"/plantillas/membrete/{mid_inst}_footer")
    assert r_img_f.status_code == 200 and r_img_f.data == ftr_img
    assert cli.get(f"/plantillas/membrete/{mid_jor}_footer").status_code == 404

    # 4. Crear modelos personalizados con los membretes subidos para las 3 constancias y dejarlos por defecto
    for nom, uso, mid, cuerpo in (
        ("Jornada Membrete Nuevo", "jornada", mid_jor,
         "Participó {{ tratamiento_art }} {{ nombre_completo }} (DNI {{ dni }}) en {{ jornada }}."),
        ("Laboral Membrete 2026", "laboral", mid_inst,
         "Se deja constancia que {{ tratamiento_art }} {{ nombre_completo }}, DNI {{ dni }}, {{ texto_laboral }}."),
        ("General Membrete 2026", "general", mid_inst,
         "Se hace constar que {{ persona_completa }} {{ motivo }}."),
    ):
        r_m = cli.post(
            "/plantillas/editor",
            data={
                "csrf": token,
                "nombre": nom,
                "uso": uso,
                "titulo": "CONSTANCIA",
                "membrete": mid,
                "cuerpo": cuerpo,
                "pie_firma": "{{ pie_firma }}",
                "usar_por_defecto": "1",
            },
            follow_redirects=True,
        )
        assert r_m.status_code == 200
        assert nom in r_m.get_data(as_text=True)

    # 5. Verificar que las 3 vistas de Constancias incluyen la URL del membrete propio en modelos_preview
    html_ev = cli.get(f"/evento/{ids['ev1']}").get_data(as_text=True)
    assert f"/plantillas/membrete/{mid_jor}_header" in html_ev
    assert "Membrete Jornadas Nuevo" in html_ev

    html_cd = cli.get(f"/constancias/docente?docente_id={ids['d1']}").get_data(as_text=True)
    assert f"/plantillas/membrete/{mid_inst}_header" in html_cd
    assert f"/plantillas/membrete/{mid_inst}_footer" in html_cd

    html_cg = cli.get("/constancias-generales").get_data(as_text=True)
    assert f"/plantillas/membrete/{mid_inst}_header" in html_cg
    assert f"/plantillas/membrete/{mid_inst}_footer" in html_cg

    # 6. Emitir constancia real en las 3 pestañas y confirmar que el .docx final lleva el membrete nuevo
    con = db.conectar(str(tmp_path / "docentes.db"), inicializar=False)
    pids = {r["nombre"]: r["id"] for r in con.execute("SELECT id, nombre FROM plantilla").fetchall()}
    con.close()

    # 6a. Jornada
    cli.post(
        f"/evento/{ids['ev1']}/emitir",
        data={"csrf": token, "plantilla": str(pids["Jornada Membrete Nuevo"]), "modo": "combinado", "formato": "docx"},
        follow_redirects=True,
    )
    arch_j = list((tmp_path / "Documentos" / "Constancias 2026" / "Jornada Ejemplo 2026").glob("*.docx"))
    assert len(arch_j) == 1
    assert plantillas_editor.extraer_membrete_de_docx(str(arch_j[0])) == (hdr_jor, None)

    # 6b. De un docente (laboral)
    cli.post(
        "/constancias/docente",
        data={
            "csrf": token,
            "docente_id": str(ids["d1"]),
            "texto_laboral": "trabaja en la escuela",
            "fecha": "2026-12-01",
            "plantilla": str(pids["Laboral Membrete 2026"]),
            "formato": "docx",
        },
        follow_redirects=True,
    )
    arch_l = tmp_path / "Documentos" / "Constancias 2026" / "Individuales" / "Constancia - FERNÁNDEZ, Elena.docx"
    assert arch_l.exists()
    assert plantillas_editor.extraer_membrete_de_docx(str(arch_l)) == (hdr_img, ftr_img)

    # 6c. General
    cli.post(
        "/constancias-generales",
        data={
            "csrf": token,
            "tratamiento": "Sra.",
            "nombre_completo": "Clara Torres",
            "motivo": "asistió a una entrevista",
            "fecha": "2026-12-01",
            "plantilla": str(pids["General Membrete 2026"]),
            "formato": "docx",
        },
        follow_redirects=True,
    )
    arch_g = tmp_path / "Documentos" / "Constancias 2026" / "Generales" / "2026-12-01 - Constancia - Clara Torres.docx"
    assert arch_g.exists()
    assert plantillas_editor.extraer_membrete_de_docx(str(arch_g)) == (hdr_img, ftr_img)

    # 7. Eliminar membrete propio desde la web: el modelo ya guardado sigue mostrando su membrete embebido
    r_del = cli.post(f"/plantillas/membretes/{mid_inst}/eliminar", data={"csrf": token}, follow_redirects=True)
    assert r_del.status_code == 200
    assert "eliminado" in r_del.get_data(as_text=True)
    assert cli.get(f"/plantillas/membrete/{mid_inst}_header").status_code == 404

    # Respaldo automático del endpoint del propio .docx guardado
    pid_lab = pids["Laboral Membrete 2026"]
    r_fallback = cli.get(f"/plantillas/{pid_lab}/membrete/header")
    assert r_fallback.status_code == 200 and r_fallback.data == hdr_img
    html_cd_post = cli.get("/constancias/docente").get_data(as_text=True)
    assert f"/plantillas/{pid_lab}/membrete/header" in html_cd_post

    # Eliminar un membrete inexistente o con ruta maliciosa -> 404
    assert cli.post("/plantillas/membretes/propio_00000000/eliminar", data={"csrf": token}).status_code == 404
    assert cli.post("/plantillas/membretes/holters/eliminar", data={"csrf": token}).status_code == 404
