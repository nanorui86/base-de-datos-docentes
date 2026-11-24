"""Planilla de horas planta: guardar, importar de Excel, pasar de año y exportar."""
import openpyxl
import pytest

from basedocentes import db, docentes, planilla_horas as ph


@pytest.fixture
def con(tmp_path):
    c = db.conectar(str(tmp_path / "t.db"))
    docentes.crear(c, "AGUIRRE", "Marta", "1", fecha_ingreso="2015-03-01")
    docentes.crear(c, "BENAVIDEZ", "Mario David", "2", fecha_ingreso="2015-03-01")
    docentes.crear(c, "CÁRDENAS", "Lucía", "3", fecha_ingreso="2015-03-01")
    return c


def armar_xlsx(ruta):
    """Imita la hoja real: encabezado en 2 y 3, encabezado repetido a mitad, leyenda al pie."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Hs Planta (Personal) 2026"
    ws["B1"] = "AL 31/03/2026"
    ws["B2"], ws["C2"], ws["D2"], ws["F2"], ws["H2"], ws["I2"], ws["J2"] = (
        2026, "Total de Hrs.", "SUBVENCIONADO", "NO SUBVENCIONADO", "Fuera de",
        "Total de Hrs.", "Observaciones")
    ws["B3"], ws["C3"], ws["D3"], ws["E3"], ws["F3"], ws["G3"], ws["H3"], ws["I3"] = (
        "NOMBRE APELLIDO", 2025, 4991, 4258, 4991, 4258, "Planta", 2026)
    datos = [
        ("AGUIRRE, Marta", 19, 3, 3, 3, "-", "3+6+1", ""),
        ("BENAVIDEZ, Mario ", 36, 3, 19.5, 6, 4.5, 3, "LIC"),
        (None,),                                             # encabezado repetido (corte de página)
        ("CARDENAS, Lucía", "12+3*", None, 12, None, None, None, "*"),
        ("FERRERO ARIAS, Silvia", 6, None, None, None, None, None, ""),   # sin vincular, queda en 0
    ]
    fila = 4
    for d in datos:
        if d == (None,):               # fin de una página: leyenda, notas y encabezado repetido
            ws.cell(fila, 2, "C= CARGO")
            ws.cell(fila, 3, "LIC= LICENCIA")
            ws.cell(fila, 5, "* CARDENAS: BAJÓ 3HS")
            ws.cell(fila + 1, 2, "P= PRECEPTOR")
            ws.cell(fila + 3, 2, 2026)
            ws.cell(fila + 4, 2, "NOMBRE APELLIDO")
            fila += 5
            continue
        for col, v in zip((2, 3, 4, 5, 6, 7, 8, 11), d):
            if v not in (None, ""):
                ws.cell(fila, col, v)
        fila += 1
    ws.cell(fila, 2, "C= CARGO")
    ws.cell(fila + 1, 2, "P= PRECEPTOR")
    ws.cell(fila + 2, 2, "* PAZ = 1 HORA RELOJ PRECEPTOR")      # nota con «=» que no es leyenda
    wb.save(ruta)


@pytest.fixture
def importada(con, tmp_path):
    ruta = str(tmp_path / "hs.xlsx")
    armar_xlsx(ruta)
    informe = ph.importar_xlsx(con, ruta, 2026)
    return con, ruta, informe


def por_nombre(con, anio):
    return {f["nombre"].strip(): f for f in ph.filas(con, anio)}


# ---------- importar ----------
def test_importar_trae_las_filas_y_omite_encabezados_repetidos_y_leyenda(importada):
    con, _, informe = importada
    assert [f["nombre"].strip() for f in ph.filas(con, 2026)] == [
        "AGUIRRE, Marta", "BENAVIDEZ, Mario", "CARDENAS, Lucía", "FERRERO ARIAS, Silvia"]
    assert informe["filas"] == 4


def test_importar_vincula_por_nombre_sin_importar_tildes_ni_segundo_nombre(importada):
    con, _, informe = importada
    f = por_nombre(con, 2026)
    assert f["BENAVIDEZ, Mario"]["docente_id"] is not None
    assert f["CARDENAS, Lucía"]["docente_id"] is not None
    assert informe["sin_vincular"] == ["FERRERO ARIAS, Silvia"]


def test_una_fila_sin_vincular_no_se_pierde(importada):
    f = por_nombre(importada[0], 2026)["FERRERO ARIAS, Silvia"]
    assert f["docente_id"] is None and f["anterior"] == "6" and f["total"] == ""


def test_importar_guarda_el_texto_tal_como_esta_escrito(importada):
    f = por_nombre(importada[0], 2026)["AGUIRRE, Marta"]
    assert [f[c] for c in ph.COLUMNAS] == ["3", "3", "3", "-", "3+6+1"]
    assert f["anterior"] == "19" and f["total"] == "19" and f["nota"] == ""
    assert por_nombre(importada[0], 2026)["BENAVIDEZ, Mario"]["sub_2"] == "19,5"


def test_importar_guarda_fecha_de_corte_escuelas_y_notas_al_pie(importada):
    a = ph.anio(importada[0], 2026)
    assert a["corte"] == "AL 31/03/2026" and (a["escuela_1"], a["escuela_2"]) == ("4991", "4258")
    assert "C= CARGO" in a["anotaciones"] and "* CARDENAS: BAJÓ 3HS" in a["anotaciones"]
    assert "P= PRECEPTOR" in a["anotaciones"] and "* PAZ = 1 HORA RELOJ PRECEPTOR" in a["anotaciones"]
    assert a["anotaciones"].count("C= CARGO") == 1          # la leyenda repetida en cada página no se duplica


def test_la_baja_que_la_formula_vieja_no_veia(importada):
    f = por_nombre(importada[0], 2026)["CARDENAS, Lucía"]
    assert f["anterior"] == "12+3*" and f["total"] == "12"
    assert f["comparacion"] == "BAJA 3 hs" and f["nota"] == "*"


def test_baja_de_horas_a_cero_se_ve(importada):
    f = por_nombre(importada[0], 2026)["FERRERO ARIAS, Silvia"]
    assert f["comparacion"] == "BAJA 6 hs"


def test_reimportar_pide_confirmacion_y_reemplaza(importada, tmp_path):
    con, ruta, _ = importada
    with pytest.raises(ValueError, match="ya tiene"):
        ph.importar_xlsx(con, ruta, 2026)
    ph.importar_xlsx(con, ruta, 2026, reemplazar=True)
    assert len(ph.filas(con, 2026)) == 4


def test_importar_sin_la_hoja_del_anio_avisa(con, tmp_path):
    ruta = str(tmp_path / "hs.xlsx")
    armar_xlsx(ruta)
    with pytest.raises(ValueError, match="2030"):
        ph.importar_xlsx(con, ruta, 2030)


def test_celdas_dudosas_se_informan(con, tmp_path):
    ruta = str(tmp_path / "hs.xlsx")
    armar_xlsx(ruta)
    wb = openpyxl.load_workbook(ruta)
    wb.active["D4"] = "3hs"
    wb.save(ruta)
    ph.importar_xlsx(con, ruta, 2026)
    f = por_nombre(con, 2026)["AGUIRRE, Marta"]
    assert f["dudosas"] == ["3hs"]
    assert f["sub_1"] == "3hs"


# ---------- editar ----------
def test_guardar_cambios_de_una_fila(importada):
    con, _, _ = importada
    f = por_nombre(con, 2026)["AGUIRRE, Marta"]
    ph.guardar_fila(con, f["id"], {"sub_1": "6", "fuera": "C", "nota": "Folio 4"})
    g = por_nombre(con, 2026)["AGUIRRE, Marta"]
    assert g["sub_1"] == "6" and g["fuera"] == "C" and g["nota"] == "Folio 4"
    assert g["total"] == "C+12"


def test_guardar_ignora_campos_que_no_existen(importada):
    con, _, _ = importada
    f = por_nombre(con, 2026)["AGUIRRE, Marta"]
    with pytest.raises(ValueError):
        ph.guardar_fila(con, f["id"], {"docente_id": "9"})


def test_guardar_encabezado_del_anio(importada):
    con, _, _ = importada
    ph.guardar_anio(con, 2026, corte="AL 30/06/2026", anotaciones="uno\ndos")
    a = ph.anio(con, 2026)
    assert a["corte"] == "AL 30/06/2026" and a["anotaciones"] == "uno\ndos"


def test_agregar_y_quitar_un_docente(importada):
    con, _, _ = importada
    nuevo = docentes.crear(con, "ZAPATA", "Hugo", "9", fecha_ingreso="2020-03-01")
    fid = ph.agregar_docente(con, 2026, nuevo)
    assert "ZAPATA, Hugo" in [f["nombre"] for f in ph.filas(con, 2026)]
    with pytest.raises(ValueError, match="ya está"):
        ph.agregar_docente(con, 2026, nuevo)
    ph.quitar_fila(con, fid)
    assert "ZAPATA, Hugo" not in [f["nombre"] for f in ph.filas(con, 2026)]


# ---------- pasar de año ----------
def test_nuevo_anio_copia_lo_vigente_y_compara_con_el_anterior(importada):
    con, _, _ = importada
    f = por_nombre(con, 2026)["CARDENAS, Lucía"]
    ph.guardar_fila(con, f["id"], {"sub_2": "9"})
    ph.crear_anio(con, 2027, desde=2026)
    g = por_nombre(con, 2027)["CARDENAS, Lucía"]
    assert g["sub_2"] == "9" and g["anterior"] == "9" and g["comparacion"] == "Igual"
    assert g["nota"] == ""                                   # las notas no se arrastran
    assert ph.anio(con, 2027)["corte"] == "" and ph.anio(con, 2027)["escuela_1"] == "4991"
    notas = ph.anio(con, 2027)["anotaciones"]
    assert "C= CARGO" in notas and "CARDENAS" not in notas   # la leyenda pasa, las notas del año no
    assert "FERRERO ARIAS, Silvia" not in por_nombre(con, 2027)   # ya se informó su baja en 2026


def test_nuevo_anio_quita_las_llamadas_a_nota(importada):
    con, _, _ = importada
    f = por_nombre(con, 2026)["AGUIRRE, Marta"]
    ph.guardar_fila(con, f["id"], {"fuera": "3+6*2"})
    ph.crear_anio(con, 2027, desde=2026)
    assert por_nombre(con, 2027)["AGUIRRE, Marta"]["fuera"] == "3+6"


def test_el_anterior_de_2027_sale_del_total_de_2026_aunque_se_edite(importada):
    con, _, _ = importada
    ph.crear_anio(con, 2027, desde=2026)
    ph.guardar_fila(con, por_nombre(con, 2026)["AGUIRRE, Marta"]["id"], {"sub_1": "6"})
    assert por_nombre(con, 2027)["AGUIRRE, Marta"]["anterior"] == "22"


def test_no_se_pisa_un_anio_existente(importada):
    with pytest.raises(ValueError, match="ya existe"):
        ph.crear_anio(importada[0], 2026, desde=2026)


def test_anios_disponibles(importada):
    con, _, _ = importada
    ph.crear_anio(con, 2027, desde=2026)
    assert ph.anios(con) == [2026, 2027]


# ---------- exportar ----------
def test_exportar_deja_valores_numericos_y_sin_formulas(importada, tmp_path):
    con, _, _ = importada
    salida = str(tmp_path / "salida.xlsx")
    ph.exportar_xlsx(con, 2026, salida)
    ws = openpyxl.load_workbook(salida).active
    assert ws.title == "Hs Planta (Personal) 2026" and ws["B1"].value == "AL 31/03/2026"
    assert ws["B3"].value == "NOMBRE APELLIDO" and ws["D3"].value == 4991 and ws["C3"].value == 2025
    assert ws["B4"].value == "AGUIRRE, Marta" and ws["C4"].value == 19
    assert [ws.cell(4, c).value for c in (4, 5, 6, 7, 8)] == [3, 3, 3, "-", "3+6+1"]
    assert ws["I4"].value == 19 and ws["J4"].value == "Igual"
    assert ws["E5"].value == 19.5 and ws["K5"].value == "LIC"
    assert ws["C6"].value == "12+3*" and ws["J6"].value == "BAJA 3 hs" and ws["K6"].value == "*"
    assert all(not str(c.value).startswith("=") for r in ws.iter_rows() for c in r if c.value)
    assert "D2:E2" in {str(r) for r in ws.merged_cells.ranges}
    assert ws.print_title_rows == "$2:$3" and ws.page_setup.orientation == "landscape"


def test_exportar_incluye_la_leyenda_al_pie(importada, tmp_path):
    con, _, _ = importada
    salida = str(tmp_path / "salida.xlsx")
    ph.exportar_xlsx(con, 2026, salida)
    ws = openpyxl.load_workbook(salida).active
    pie = [ws.cell(r, 2).value for r in range(8, ws.max_row + 1) if ws.cell(r, 2).value]
    assert "C= CARGO" in pie and "* CARDENAS: BAJÓ 3HS" in pie and "P= PRECEPTOR" in pie
    assert "* PAZ = 1 HORA RELOJ PRECEPTOR" in pie


def test_exportar_el_nuevo_anio_muestra_las_columnas_de_los_dos_anios(importada, tmp_path):
    con, _, _ = importada
    ph.crear_anio(con, 2027, desde=2026)
    salida = str(tmp_path / "s.xlsx")
    ph.exportar_xlsx(con, 2027, salida)
    ws = openpyxl.load_workbook(salida).active
    assert (ws["B2"].value, ws["C3"].value, ws["I3"].value) == (2027, 2026, 2027)


# ---------- filas sin vincular ----------
def test_vincular_una_fila_a_un_docente_existente(importada):
    con, _, _ = importada
    nuevo = docentes.crear(con, "FERRERO", "Silvia Beatriz", "77", fecha_ingreso="2020-03-01")
    f = por_nombre(con, 2026)["FERRERO ARIAS, Silvia"]
    ph.vincular(con, f["id"], nuevo)
    g = por_nombre(con, 2026)["FERRERO ARIAS, Silvia"]
    assert g["docente_id"] == nuevo and g["vinculada"]


def test_no_se_vincula_a_un_docente_que_ya_esta_en_ese_anio(importada):
    con, _, _ = importada
    aguirre = con.execute("SELECT id FROM docente WHERE apellido = 'AGUIRRE'").fetchone()[0]
    f = por_nombre(con, 2026)["FERRERO ARIAS, Silvia"]
    with pytest.raises(ValueError, match="ya está"):
        ph.vincular(con, f["id"], aguirre)


def test_crear_la_ficha_desde_una_fila_sin_vincular(importada):
    con, _, _ = importada
    f = por_nombre(con, 2026)["FERRERO ARIAS, Silvia"]
    did = ph.crear_ficha(con, f["id"])
    d = docentes.obtener(con, did)
    assert (d["apellido"], d["nombre"], d["dni"]) == ("FERRERO ARIAS", "Silvia", None)
    assert por_nombre(con, 2026)["FERRERO ARIAS, Silvia"]["docente_id"] == did


def test_crear_ficha_de_una_fila_que_ya_tiene_docente_no_hace_nada_raro(importada):
    con, _, _ = importada
    f = por_nombre(con, 2026)["AGUIRRE, Marta"]
    with pytest.raises(ValueError, match="ya está vinculada"):
        ph.crear_ficha(con, f["id"])


def test_horas_de_un_docente_por_anio(importada):
    con, _, _ = importada
    ph.crear_anio(con, 2027, desde=2026)
    aguirre = con.execute("SELECT id FROM docente WHERE apellido = 'AGUIRRE'").fetchone()[0]
    assert [(f["anio"], f["total"]) for f in ph.del_docente(con, aguirre)] == [
        (2026, "19"), (2027, "19")]


# ---------- colores para distinguir las columnas ----------
def _relleno(c):
    return c.fill.fgColor.rgb[-6:] if c.fill and c.fill.fill_type == "solid" else None


def test_cada_grupo_de_columnas_tiene_su_color(importada, tmp_path):
    con, _, _ = importada
    salida = str(tmp_path / "salida.xlsx")
    ph.exportar_xlsx(con, 2026, salida)
    ws = openpyxl.load_workbook(salida).active
    sub1, sub2, no1, no2, fuera, total, anterior = (
        _relleno(ws.cell(4, c)) for c in (4, 5, 6, 7, 8, 9, 3))
    assert sub1 == sub2 and no1 == no2                       # las dos escuelas del mismo grupo
    assert len({sub1, no1, fuera, total, anterior}) == 5      # grupos distintos entre sí
    assert None not in (sub1, no1, fuera, total, anterior)
    assert _relleno(ws["D3"]) != _relleno(ws["D4"])           # el encabezado es más intenso
    assert _relleno(ws["D3"]) == _relleno(ws["E3"]) != _relleno(ws["F3"])


def test_la_observacion_se_pinta_segun_el_cambio(importada, tmp_path):
    con, _, _ = importada
    salida = str(tmp_path / "salida.xlsx")
    ph.exportar_xlsx(con, 2026, salida)
    ws = openpyxl.load_workbook(salida).active
    def rgb(celda):
        c = celda.font.color
        return c.rgb if c is not None and isinstance(c.rgb, str) else ""
    assert ws["J6"].value == "BAJA 3 hs" and rgb(ws["J6"]).endswith("B3261E")
    assert ws["J4"].value == "Igual" and not rgb(ws["J4"]).endswith("B3261E")


def test_licencia_en_la_planilla(importada):
    con, _, _ = importada
    f = por_nombre(con, 2026)["FERRERO ARIAS, Silvia"]
    ph.guardar_fila(con, f["id"], {"nota": "LIC"})
    assert por_nombre(con, 2026)["FERRERO ARIAS, Silvia"]["comparacion"] == \
        "En licencia · antes 6 hs"
