"""Convierte un Word de ejemplo en plantilla con marcadores {{ }} (usa Word por COM).

Uso: python scripts/preparar_plantilla.py <constancia|libro> <entrada.doc|docx> <salida.docx>

Quita los datos de ejemplo de la persona: la plantilla resultante no lleva datos reales.
La constancia es un formulario con cuadros de texto; cada cuadro se reconoce por el
texto que traía el ejemplo. El libro trae el nombre y el año como campos de combinar.
"""
import sys
from pathlib import Path

import win32com.client

CONSTANCIA = {
    "7": "{{ region }}",
    "DISTRITO DE EJEMPLO": "{{ distrito }}",
    "ESCUELA DE EJEMPLO": "{{ escuela }}",
    "0600000-00": "{{ cue }}",
    "SECUNDARIA": "{{ nivel }}",
    "APELLIDO, NOMBRE": "{{ nombre_completo }}",
    "12.345.678": "{{ dni }}",
    "PRECEPTOR": "{{ cargo }}",
    "MAÑANA": "{{ turno }}",
    "SEGUNDA COHORTE": "{{ cohorte }}",
    "DE LA PRIMERA JORNADA DE NOVIEMBRE": "{{ jornada }}",
    "24": "{{ dia }}",
    "NOVIEMBRE": "{{ mes }}",
    "2026": "{{ anio }}",
    "4": "{{ horas }}",
}
LIBRO = {"APELLIDO, NOMBRE": "{{ nombre_completo }}", "2026": "{{ anio }}"}
MAPAS = {"constancia": CONSTANCIA, "libro": LIBRO}


def _rangos(doc):
    """Devuelve (es_cuerpo, rango): el cuerpo del documento y cada cuadro de texto."""
    yield True, doc.Content
    for forma in doc.Shapes:
        try:
            if forma.TextFrame.HasText:
                yield False, forma.TextFrame.TextRange
        except Exception:
            continue


def preparar(tipo: str, entrada: str, salida: str) -> list[str]:
    mapa = MAPAS[tipo]
    word = win32com.client.DispatchEx("Word.Application")
    word.Visible = False
    word.DisplayAlerts = 0
    cambios = []
    try:
        doc = word.Documents.Open(str(Path(entrada).resolve()))
        doc.Fields.Unlink()
        for es_cuerpo, rango in _rangos(doc):
            # un cuadro puede repetir su texto en varios párrafos (campo duplicado)
            lineas = {l.strip() for l in rango.Text.split("\r") if l.strip()}
            texto = lineas.pop() if len(lineas) == 1 else None
            if tipo == "constancia" and not es_cuerpo and texto in mapa:
                rango.Text = mapa[texto]
                cambios.append(f"{texto!r} -> {mapa[texto]}")
            elif tipo == "libro" and es_cuerpo:
                for origen, marcador in mapa.items():
                    encontrado = doc.Content  # tras Execute, el rango queda en lo hallado
                    if encontrado.Find.Execute(FindText=origen, MatchCase=True):
                        encontrado.Text = marcador
                        cambios.append(f"{origen!r} -> {marcador}")
        if tipo == "constancia":
            # lugar para la firma y el sello, justo arriba de la leyenda
            leyenda = doc.Content
            if leyenda.Find.Execute(FindText="FIRMA Y SELLO DE LA AUTORIDAD"):
                leyenda.InsertBefore("{{ firma }}\r")
                cambios.append("firma -> {{ firma }}")
        doc.SaveAs2(str(Path(salida).resolve()), FileFormat=16)  # wdFormatXMLDocument
        doc.Close(False)
    finally:
        word.Quit()
    return cambios


if __name__ == "__main__":
    for linea in preparar(*sys.argv[1:4]):
        print(linea)
