"""Libros de asistencia individuales: calendario automático por año (fines de semana,
días inexistentes, enero y feriados) y generación combinada o individual."""
import calendar
import datetime
import os
import shutil
import tempfile
from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from . import documentos, historial, instituciones

PLANTILLA_LIBRO = str(
    Path(__file__).resolve().parent.parent / "plantillas" / "libro_asistencia.docx")

_MESES_ORDEN = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6,
    "julio": 7, "agosto": 8, "septiembre": 9, "setiembre": 9,
    "octubre": 10, "noviembre": 11, "diciembre": 12,
}


def _tachar_celda(tc, tachar: bool) -> None:
    """Agrega o quita la diagonal nativa de Word (/) en una celda de la grilla de días."""
    tc_pr = tc.find(qn("w:tcPr"))
    if tc_pr is None:
        if not tachar:
            return
        tc_pr = OxmlElement("w:tcPr")
        tc.insert(0, tc_pr)
    borders = tc_pr.find(qn("w:tcBorders"))
    if borders is None:
        if not tachar:
            return
        borders = OxmlElement("w:tcBorders")
        tc_pr.append(borders)
    for tag in ("w:tr2bl", "w:tl2br"):
        viejo = borders.find(qn(tag))
        if viejo is not None:
            borders.remove(viejo)
    if tachar:
        diag = OxmlElement("w:tr2bl")
        diag.set(qn("w:val"), "single")
        diag.set(qn("w:sz"), "4")
        diag.set(qn("w:space"), "0")
        diag.set(qn("w:color"), "auto")
        borders.append(diag)


def aplicar_calendario(ruta_docx: str, anio: int, tachar_enero: bool = True,
                       feriados: set[tuple[int, int]] | None = None) -> str:
    """Actualiza las tachaduras diagonales (/) del libro de asistencia para `anio`:
    tacha automáticamente sábados, domingos, días inexistentes del mes (respetando bisiestos),
    opcionalmente enero completo y los feriados (mes, dia) indicados."""
    feriados = feriados or set()
    doc = Document(ruta_docx)
    if not doc.tables:
        return ruta_docx
    tbl = doc.tables[0]._tbl
    for tr in tbl.findall(qn("w:tr")):
        tcs = tr.findall(qn("w:tc"))
        if len(tcs) < 32:
            continue
        nombre_mes = "".join(t.text for t in tcs[0].iter(qn("w:t")) if t.text).strip().lower()
        mes = _MESES_ORDEN.get(nombre_mes)
        if mes is None:
            continue
        dias_mes = calendar.monthrange(anio, mes)[1]
        for dia in range(1, 32):
            if dia > dias_mes:
                tachar = True
            elif tachar_enero and mes == 1:
                tachar = True
            elif (mes, dia) in feriados:
                tachar = True
            else:
                tachar = datetime.date(anio, mes, dia).weekday() in (5, 6)
            _tachar_celda(tcs[dia], tachar)
    doc.save(ruta_docx)
    return ruta_docx


def generar_libros(con, anio: int, carpeta: str, plantilla: str = PLANTILLA_LIBRO,
                   institucion_id: int | None = None, ids: list[int] | None = None,
                   progreso=None, cancelado=None, formato: str = "docx",
                   combinado: bool = False, tachar_enero: bool = True,
                   feriados: set[tuple[int, int]] | None = None) -> documentos.ResultadoLote:
    """Genera libros de asistencia para `anio` aplicando el calendario real del año.
    Con `combinado=True`, arma un solo archivo con todos los docentes elegidos (uno por hoja)."""
    fecha = datetime.date(anio, 1, 1)
    if ids is None:
        filas = historial.activos_en(con, anio)
    else:
        filas = sorted(con.execute(
            f"SELECT * FROM docente WHERE id IN ({', '.join('?' * len(ids))})", list(ids)
        ).fetchall(), key=lambda f: f["busqueda"])

    with tempfile.TemporaryDirectory() as tmp_tpl:
        tpl_anio = os.path.join(tmp_tpl, f"libro_{anio}.docx")
        shutil.copyfile(plantilla, tpl_anio)
        aplicar_calendario(tpl_anio, anio, tachar_enero=tachar_enero, feriados=feriados)

        nombre_comb = None
        if combinado and len(filas) > 1:
            nombre_comb = f"Libros de asistencia {anio} ({len(filas)} docentes)"
        elif combinado and len(filas) == 1:
            nombre_comb = f"{documentos.nombre_archivo(filas[0]['apellido'], filas[0]['nombre'])} - Libro {anio}"

        return documentos.lote(
            filas, tpl_anio, carpeta,
            lambda d: documentos.contexto(
                d, instituciones.para_docente(con, d, institucion_id), None, fecha),
            formato=formato, progreso=progreso, cancelado=cancelado,
            combinado=combinado, nombre_combinado=nombre_comb)
