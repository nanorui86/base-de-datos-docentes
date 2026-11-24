"""Genera Word y PDF a partir de plantillas .docx con marcadores {{ }}."""
import datetime
import os

from docx.shared import Mm
from docxtpl import DocxTemplate, InlineImage

MESES = ["ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO", "JULIO",
         "AGOSTO", "SEPTIEMBRE", "OCTUBRE", "NOVIEMBRE", "DICIEMBRE"]
ANCHO_FIRMA_MM = 45


def _formatear_dni(dni: str | None) -> str:
    if not dni:
        return ""
    return f"{int(dni):,}".replace(",", ".") if dni.isdigit() else dni


def _jornada(titulo: str) -> str:
    t = titulo.strip().upper()
    return t if t.startswith(("DE LA ", "DEL ")) else f"DE LA {t}"


def contexto(docente, institucion, evento, fecha: datetime.date) -> dict:
    """Valores para los marcadores. `evento` puede ser None (libro, listas)."""
    return {
        "nombre_completo": f"{docente['apellido']}, {docente['nombre']}".upper(),
        "apellido": docente["apellido"], "nombre": docente["nombre"],
        "dni": _formatear_dni(docente["dni"]),
        "cargo": docente["cargo"] or "", "turno": docente["turno"] or "",
        "cohorte": docente["cohorte"] or "",
        "escuela": institucion["escuela"], "cue": institucion["cue"],
        "distrito": institucion["distrito"], "region": institucion["region"],
        "nivel": institucion["nivel"],
        "dia": str(fecha.day), "mes": MESES[fecha.month - 1], "anio": str(fecha.year),
        "jornada": _jornada(evento["titulo"]) if evento else "",
        "horas": str(evento["horas"]) if evento else "",
    }


def generar(plantilla: str, contexto: dict, salida: str,
            firma: str | None = None) -> str:
    doc = DocxTemplate(plantilla)
    datos = dict(contexto)
    datos["firma"] = (InlineImage(doc, firma, width=Mm(ANCHO_FIRMA_MM))
                      if firma else "")
    doc.render(datos, autoescape=True)
    os.makedirs(os.path.dirname(os.path.abspath(salida)), exist_ok=True)
    doc.save(salida)
    return salida


def a_pdf(docx: str) -> str:
    """Convierte con Word (instalado en todas las PCs de la escuela)."""
    import time

    import pythoncom
    import pywintypes
    import win32com.client
    pdf = os.path.splitext(os.path.abspath(docx))[0] + ".pdf"
    for intento in range(3):
        pythoncom.CoInitialize()
        # DispatchEx abre una instancia propia: nunca toca el Word que el usuario
        # tenga abierto con otros documentos (y Quit() tampoco se lo cierra).
        word = win32com.client.DispatchEx("Word.Application")
        try:
            word.Visible = False
            word.DisplayAlerts = 0
            d = word.Documents.Open(os.path.abspath(docx), ReadOnly=True)
            d.ExportAsFixedFormat(pdf, 17)  # wdExportFormatPDF
            d.Close(False)
            return pdf
        except pywintypes.com_error:
            if intento == 2:
                raise
            time.sleep(2)
        finally:
            try:
                word.Quit()
            except pywintypes.com_error:
                pass
            pythoncom.CoUninitialize()
    return pdf
