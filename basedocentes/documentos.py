"""Genera Word y PDF a partir de plantillas .docx con marcadores {{ }}."""
import datetime
import os
import shutil
import tempfile
from typing import NamedTuple

from docx.shared import Mm
from jinja2.sandbox import SandboxedEnvironment
from docxtpl import DocxTemplate, InlineImage

from . import word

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


def contexto(docente, institucion, evento, fecha: datetime.date,
             turno: str | None = None) -> dict:
    """Valores para los marcadores. `evento` puede ser None (libro, listas)."""
    return {
        "nombre_completo": f"{docente['apellido']}, {docente['nombre']}".upper(),
        "apellido": docente["apellido"], "nombre": docente["nombre"],
        "dni": _formatear_dni(docente["dni"]),
        "cargo": docente["cargo"] or "", "turno": turno or docente["turno"] or "",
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
    # entorno aislado: una plantilla subida no puede ejecutar código
    doc.render(datos, jinja_env=SandboxedEnvironment(), autoescape=True)
    os.makedirs(os.path.dirname(os.path.abspath(salida)), exist_ok=True)
    doc.save(salida)
    return salida


def a_pdf(docx: str) -> str:
    """Convierte con Word (instalado en todas las PCs de la escuela)."""
    pdf = os.path.splitext(os.path.abspath(docx))[0] + ".pdf"
    word.con_documento(docx, lambda d: d.ExportAsFixedFormat(pdf, 17))  # wdExportFormatPDF
    return pdf


class ResultadoLote(NamedTuple):
    generados: list[str]
    fallidos: list[str]


def nombre_archivo(apellido: str, nombre: str) -> str:
    """'APELLIDO, Nombre' apto para Windows: sin separadores de ruta ni caracteres
    prohibidos, sin puntos o espacios al borde y sin nombres reservados."""
    prohibidos = {chr(c) for c in range(32)} | set(chr(92) + '/:*?"<>|')
    limpio = "".join(c for c in f"{apellido.upper()}, {nombre}" if c not in prohibidos)
    limpio = limpio.strip(" .")
    if not limpio or limpio.split(".")[0].upper() in {"CON", "PRN", "AUX", "NUL"}:
        return "SIN NOMBRE"
    return limpio


def lote(filas, plantilla: str, carpeta: str, contexto_de, firma: str | None = None,
         formato: str = "docx", progreso=None, cancelado=None,
         al_generar=None) -> ResultadoLote:
    """Un documento por docente. Si uno falla (archivo abierto en Word, plantilla con
    error), se informa y el lote sigue. Se arma en una carpeta temporal de esta PC y se
    copia a `carpeta` (que puede ser de red). `formato`: docx, pdf o ambos.
    `progreso(hechos, total, nombre)` se llama tras cada docente; si `cancelado()` da
    True se corta ahí, dejando lo ya generado. `al_generar(docente)` se llama cuando
    el documento de ese docente quedó guardado."""
    generados, fallidos, usados = [], [], set()
    filas = list(filas)
    with tempfile.TemporaryDirectory() as tmp:
        for n, d in enumerate(filas, 1):
            if cancelado and cancelado():
                break
            base = nombre_archivo(d["apellido"], d["nombre"])
            nombre = base
            if nombre.lower() in usados:  # homónimos: se distinguen por el id
                nombre = f"{base} ({d['id']})"
            usados.add(nombre.lower())
            try:
                local = generar(plantilla, contexto_de(d), os.path.join(tmp, nombre + ".docx"),
                                firma)
                finales = [local]
                if formato != "docx":
                    try:
                        pdf = a_pdf(local)
                        finales = [pdf] if formato == "pdf" else [local, pdf]
                    except Exception as e:  # noqa: BLE001 - queda el Word
                        fallidos.append(f"{base} (PDF): {e}")
                os.makedirs(carpeta, exist_ok=True)
                for f in finales:
                    destino = os.path.join(carpeta, os.path.basename(f))
                    shutil.copyfile(f, destino)
                    generados.append(destino)
                if al_generar:
                    al_generar(d)
            except Exception as e:  # noqa: BLE001 - se informa por docente y se sigue
                fallidos.append(f"{base}: {e}")
            if progreso:
                progreso(n, len(filas), base)
    return ResultadoLote(generados, fallidos)
