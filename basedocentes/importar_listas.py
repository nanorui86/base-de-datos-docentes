"""Lee listas viejas de personal (Word o Excel) y reconstruye el historial por año."""
import os
import re
import tempfile

from . import historial, word
from .db import sin_tildes
from .docentes import normalizar_dni

_LINEA = re.compile(r"^\s*([^,\t\r\n]{2,}?)\s*,\s*([^\t\r\n]+?)[\s.]*$")


def _texto(valor) -> str:
    if valor is None:
        return ""
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    return str(valor).strip()


def _desde_linea(linea: str) -> dict | None:
    m = _LINEA.match(linea.strip("\r\x07"))
    if not m:
        return None
    return {"apellido": m.group(1).strip(), "nombre": m.group(2).strip(), "dni": ""}


def _leer_xlsx(ruta: str) -> list[dict]:
    import openpyxl
    wb = openpyxl.load_workbook(ruta, read_only=True, data_only=True)
    try:
        filas = [list(f) for f in wb.worksheets[0].iter_rows(values_only=True)]
    finally:
        wb.close()  # si no, Windows no deja borrar el archivo subido
    return _extraer_tabla(filas)


def leer_xlsx_por_anio(ruta: str) -> dict[int, list[dict]]:
    """Un Excel con una hoja por año (el año va en el nombre de la hoja). Devuelve {}
    si no es de ese tipo, para tratarlo como una lista común."""
    import openpyxl
    wb = openpyxl.load_workbook(ruta, read_only=True, data_only=True)
    try:
        hojas = [(ws.title, [list(f) for f in ws.iter_rows(values_only=True)])
                 for ws in wb.worksheets]
    finally:
        wb.close()
    por_anio = {}
    for titulo, filas in hojas:
        m = re.search(r"(?<!\d)((?:19|20)\d\d)(?!\d)", titulo)
        if not m:
            continue
        try:
            por_anio[int(m.group(1))] = _extraer_tabla(filas)
        except ValueError:
            continue
    return por_anio if len(por_anio) >= 2 else {}


def _extraer_tabla(filas: list[list]) -> list[dict]:
    for i, fila in enumerate(filas):
        cab = [sin_tildes(_texto(c)) for c in fila]
        ap = next((j for j, c in enumerate(cab) if c.startswith("apellido")), None)
        mixto = next((j for j, c in enumerate(cab) if c.startswith("nombre")
                      and "apellido" in c), None)
        nom = next((j for j, c in enumerate(cab) if c == "nombre"), None)
        dni = next((j for j, c in enumerate(cab) if c.startswith("dni")), None)
        if ap is None and mixto is None:
            continue
        salida = []
        for fila in filas[i + 1:]:
            if ap is not None and nom is not None:
                d = {"apellido": _texto(fila[ap]), "nombre": _texto(fila[nom])}
            else:
                d = _desde_linea(_texto(fila[mixto])) or {}
            if not d.get("apellido"):
                continue
            d["dni"] = normalizar_dni(_texto(fila[dni])) if dni is not None else ""
            salida.append({"apellido": d["apellido"], "nombre": d["nombre"],
                           "dni": d["dni"]})
        return salida
    raise ValueError("No encontré las columnas de apellido y nombre en el Excel.")


def _leer_docx(ruta: str) -> list[dict]:
    from docx import Document
    doc = Document(ruta)
    lineas = [p.text for p in doc.paragraphs]
    for t in doc.tables:
        lineas += [" ".join(c.text for c in fila.cells) for fila in t.rows]
    salida = []
    for linea in lineas:
        d = _desde_linea(linea)
        if d:
            salida.append(d)
    return salida


def _doc_a_docx(ruta: str) -> str:
    destino = os.path.join(tempfile.mkdtemp(), "lista.docx")
    word.con_documento(ruta, lambda d: d.SaveAs2(destino, FileFormat=16))
    return destino


def leer_lista(ruta: str) -> list[dict]:
    """Devuelve [{apellido, nombre, dni}] de un .xlsx, .docx o .doc."""
    ext = os.path.splitext(ruta)[1].lower()
    if ext == ".xlsx":
        return _leer_xlsx(ruta)
    if ext == ".docx":
        return _leer_docx(ruta)
    if ext == ".doc":
        tmp = _doc_a_docx(ruta)
        try:
            return _leer_docx(tmp)
        finally:
            os.remove(tmp)
            os.rmdir(os.path.dirname(tmp))
    raise ValueError("Formato no admitido. Usá Word (.doc o .docx) o Excel (.xlsx).")


def _clave(apellido: str, nombre: str) -> str:
    return " ".join(sin_tildes(f"{apellido}, {nombre}").split())


def _clave_corta(apellido: str, nombre: str) -> str:
    """Apellido + primer nombre: tolera que a un lado le falte el segundo nombre."""
    partes = sin_tildes(nombre).split()
    return _clave(apellido, partes[0] if partes else "")


def reconstruir_historial(con, anio: int, filas: list[dict],
                          aplicar: bool = False) -> dict:
    """Compara la lista del año con la base. Solo modifica si aplicar=True:
    suma un período activo en ese año a cada docente que figura y no lo tenía."""
    todos = con.execute("SELECT id, apellido, nombre, dni FROM docente").fetchall()
    por_dni = {d["dni"]: d["id"] for d in todos if d["dni"]}
    por_nombre: dict[str, list[int]] = {}
    por_primer: dict[str, list[int]] = {}
    for d in todos:
        por_nombre.setdefault(_clave(d["apellido"], d["nombre"]), []).append(d["id"])
        por_primer.setdefault(_clave_corta(d["apellido"], d["nombre"]), []).append(d["id"])
    etiqueta = {d["id"]: f"{d['apellido']}, {d['nombre']}" for d in todos}

    coinciden, nuevos, ambiguos = set(), [], []
    for f in filas:
        dni = normalizar_dni(f.get("dni", ""))
        if dni and dni in por_dni:
            coinciden.add(por_dni[dni])
            continue
        ids = por_nombre.get(_clave(f["apellido"], f["nombre"]), [])
        if not ids:  # "Álvarez, María" vs "Álvarez, María Laura"
            ids = por_primer.get(_clave_corta(f["apellido"], f["nombre"]), [])
        if len(ids) == 1:
            coinciden.add(ids[0])
        elif len(ids) > 1:
            ambiguos.append(f"{f['apellido']}, {f['nombre']}")
        else:
            nuevos.append(f"{f['apellido']}, {f['nombre']}")

    activos = {d["id"] for d in historial.activos_en(con, anio)}
    ausentes = sorted(etiqueta[i] for i in activos - coinciden)
    if aplicar:
        for i in coinciden - activos:
            historial.agregar_periodo(con, i, f"{anio}-01-01", f"{anio}-12-31")
    return {"coinciden": len(coinciden), "nuevos": nuevos, "ausentes": ausentes,
            "ambiguos": ambiguos}
