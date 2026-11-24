"""Convierte un Word de ejemplo en plantilla con marcadores {{ }} (usa Word por COM).

Uso: python scripts/preparar_plantilla.py <constancia|libro> <entrada.doc|docx> <salida.docx> <mapa.json>

El mapa dice qué texto del ejemplo se reemplaza por qué marcador. Es un JSON como

    {"Texto de ejemplo": "{{ marcador }}", "Otro texto": "{{ otro }}"}

Los textos de ejemplo suelen ser datos reales de una persona o de la escuela: por eso el
mapa NO se guarda en el repositorio (se arma a mano para cada conversión) y la plantilla
resultante no lleva ningún dato real. En la constancia, cada cuadro de texto se reconoce
por su texto completo; en el libro se busca el texto en el cuerpo del documento.
Marcadores usados: nombre_completo, dni, cargo, turno, cohorte, escuela, cue, distrito,
region, nivel, jornada, dia, mes, anio, horas (la constancia agrega además {{ firma }}).
"""
import json
import sys
from pathlib import Path

import win32com.client

def cargar_mapa(ruta: str) -> dict:
    with open(ruta, encoding="utf-8") as f:
        return json.load(f)


def _rangos(doc):
    """Devuelve (es_cuerpo, rango): el cuerpo del documento y cada cuadro de texto."""
    yield True, doc.Content
    for forma in doc.Shapes:
        try:
            if forma.TextFrame.HasText:
                yield False, forma.TextFrame.TextRange
        except Exception:
            continue


def preparar(tipo: str, entrada: str, salida: str, mapa: dict) -> list[str]:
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
    for linea in preparar(sys.argv[1], sys.argv[2], sys.argv[3], cargar_mapa(sys.argv[4])):
        print(linea)
