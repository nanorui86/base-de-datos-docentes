"""Planilla de horas planta por año: se guarda lo escrito en cada celda, el total y la
comparación con el año anterior se calculan (ver horas.py). Se importa de la planilla de
Excel que se venía usando y se exporta con el mismo diseño, con valores en vez de fórmulas."""
import re
from decimal import Decimal

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.properties import PageSetupProperties

from . import docentes, horas
from .db import sin_tildes
from .importar_listas import _clave, _clave_corta

# Las cinco columnas de horas, en el orden de la planilla: subvencionado y no subvencionado
# de cada una de las dos escuelas, y «fuera de planta».
COLUMNAS = ["sub_1", "sub_2", "nosub_1", "nosub_2", "fuera"]
EDITABLES = COLUMNAS + ["nota", "anterior"]
_LLAMADA = re.compile(r"\s*\*+\d*")
_NUMERO = re.compile(r"^\d+(?:[.,]\d+)?$")


# ---------- lectura ----------
def anios(con) -> list[int]:
    return [r[0] for r in con.execute("SELECT anio FROM hs_anio ORDER BY anio")]


def anio(con, n: int) -> dict:
    r = con.execute("SELECT * FROM hs_anio WHERE anio = ?", (n,)).fetchone()
    if r is None:
        raise KeyError(n)
    return dict(r)


def _total_de(fila) -> str:
    return horas.total([fila[c] for c in COLUMNAS])


def _clave_fila(f) -> tuple:
    return ("d", f["docente_id"]) if f["docente_id"] else ("n", sin_tildes(f["nombre"]).strip())


def filas(con, n: int) -> list[dict]:
    """Las filas del año con lo calculado: anterior, total, comparación y celdas dudosas."""
    previas = {}
    for f in con.execute("SELECT * FROM hs_fila WHERE anio = ?", (n - 1,)):
        previas[_clave_fila(f)] = _total_de(f)
    salida = []
    for f in con.execute("SELECT * FROM hs_fila WHERE anio = ? ORDER BY orden, id", (n,)):
        d = dict(f)
        d["anterior_fijo"] = f["anterior"] is not None
        d["anterior"] = f["anterior"] if f["anterior"] is not None else previas.get(_clave_fila(f), "")
        d["total"] = _total_de(f)
        d["comparacion"] = horas.comparar(d["anterior"], d["total"], f["nota"]).texto
        d["dudosas"] = horas.dudosos([d["anterior"], *[f[c] for c in COLUMNAS]])
        d["vinculada"] = f["docente_id"] is not None
        salida.append(d)
    return salida


def del_docente(con, docente_id: int) -> list[dict]:
    """Horas de un docente, año por año (para su ficha)."""
    return [f for n in anios(con) for f in filas(con, n) if f["docente_id"] == docente_id]


# ---------- escritura ----------
def _asegurar_anio(con, n: int) -> None:
    con.execute("INSERT OR IGNORE INTO hs_anio (anio) VALUES (?)", (n,))


def guardar_fila(con, fila_id: int, cambios: dict) -> None:
    malos = set(cambios) - set(EDITABLES)
    if malos:
        raise ValueError(f"Campos que no se pueden editar: {', '.join(sorted(malos))}")
    if not cambios:
        return
    con.execute(f"UPDATE hs_fila SET {', '.join(f'{c} = ?' for c in cambios)} WHERE id = ?",
                [str(v).strip() for v in cambios.values()] + [fila_id])
    con.commit()


def guardar_anio(con, n: int, corte: str | None = None, anotaciones: str | None = None,
                 escuela_1: str | None = None, escuela_2: str | None = None) -> None:
    datos = {"corte": corte, "anotaciones": anotaciones,
             "escuela_1": escuela_1, "escuela_2": escuela_2}
    datos = {k: v.strip() for k, v in datos.items() if v is not None}
    if datos:
        con.execute(f"UPDATE hs_anio SET {', '.join(f'{k} = ?' for k in datos)} WHERE anio = ?",
                    [*datos.values(), n])
        con.commit()


def _nombre_de(d) -> str:
    return f"{d['apellido'].upper()}, {d['nombre']}"


def _reordenar(con, n: int) -> None:
    filas_ = con.execute("SELECT id, nombre FROM hs_fila WHERE anio = ?", (n,)).fetchall()
    for orden, f in enumerate(sorted(filas_, key=lambda f: sin_tildes(f["nombre"])), 1):
        con.execute("UPDATE hs_fila SET orden = ? WHERE id = ?", (orden, f["id"]))


def agregar_docente(con, n: int, docente_id: int) -> int:
    d = con.execute("SELECT * FROM docente WHERE id = ?", (docente_id,)).fetchone()
    if d is None:
        raise KeyError(docente_id)
    if con.execute("SELECT 1 FROM hs_fila WHERE anio = ? AND docente_id = ?",
                   (n, docente_id)).fetchone():
        raise ValueError("Ese docente ya está en la planilla de ese año.")
    _asegurar_anio(con, n)
    cur = con.execute("INSERT INTO hs_fila (anio, docente_id, nombre) VALUES (?, ?, ?)",
                      (n, docente_id, _nombre_de(d)))
    _reordenar(con, n)
    con.commit()
    return cur.lastrowid


def fila(con, fila_id: int) -> dict:
    r = con.execute("SELECT * FROM hs_fila WHERE id = ?", (fila_id,)).fetchone()
    if r is None:
        raise KeyError(fila_id)
    return dict(r)


def vincular(con, fila_id: int, docente_id: int) -> None:
    """Une una fila que quedó sin ficha (el nombre no coincidía) con un docente existente."""
    f = fila(con, fila_id)
    if con.execute("SELECT 1 FROM docente WHERE id = ?", (docente_id,)).fetchone() is None:
        raise KeyError(docente_id)
    if con.execute("SELECT 1 FROM hs_fila WHERE anio = ? AND docente_id = ? AND id <> ?",
                   (f["anio"], docente_id, fila_id)).fetchone():
        raise ValueError("Ese docente ya está en la planilla de ese año.")
    con.execute("UPDATE hs_fila SET docente_id = ? WHERE id = ?", (docente_id, fila_id))
    con.commit()


def crear_ficha(con, fila_id: int) -> int:
    """Crea el docente (sin DNI, para completar después) a partir del nombre de la fila."""
    f = fila(con, fila_id)
    if f["docente_id"]:
        raise ValueError("Esa fila ya está vinculada a un docente.")
    if "," not in f["nombre"]:
        raise ValueError("El nombre no tiene el formato «APELLIDO, Nombre»: vinculala a mano.")
    apellido, nombre = (x.strip() for x in f["nombre"].split(",", 1))
    did = docentes.crear(con, apellido, nombre, None)
    con.execute("UPDATE hs_fila SET docente_id = ? WHERE id = ?", (did, fila_id))
    con.commit()
    return did


def quitar_fila(con, fila_id: int) -> None:
    con.execute("DELETE FROM hs_fila WHERE id = ?", (fila_id,))
    con.commit()


def _sin_llamadas(texto: str) -> str:
    return _LLAMADA.sub("", texto or "").strip()


def crear_anio(con, n: int, desde: int | None = None) -> None:
    """Abre la planilla de un año. Con `desde`, copia lo vigente de ese año para editar solo lo
    que cambió. Quien ya se había dado de baja en `desde` (total vacío) no se copia: su baja ya
    se informó. Las notas y las llamadas «*» no pasan: son de cada año. El «anterior» no se
    copia: se calcula siempre del total del año previo."""
    if con.execute("SELECT 1 FROM hs_anio WHERE anio = ?", (n,)).fetchone():
        raise ValueError(f"La planilla {n} ya existe.")
    base = None
    if desde is not None:
        base = con.execute("SELECT * FROM hs_anio WHERE anio = ?", (desde,)).fetchone()
        if base is None:
            raise ValueError(f"No hay planilla {desde} de la cual copiar.")
    leyenda = ""
    if base:
        leyenda = "\n".join(x for x in base["anotaciones"].splitlines()
                            if x.strip() and not x.lstrip().startswith("*"))
    con.execute("INSERT INTO hs_anio (anio, escuela_1, escuela_2, anotaciones) VALUES (?, ?, ?, ?)",
                (n, base["escuela_1"] if base else "", base["escuela_2"] if base else "", leyenda))
    if base:
        for f in con.execute("SELECT * FROM hs_fila WHERE anio = ? ORDER BY orden, id", (desde,)):
            if _total_de(f) in ("", "0"):
                continue
            con.execute(
                "INSERT INTO hs_fila (anio, docente_id, nombre, orden, sub_1, sub_2, nosub_1,"
                " nosub_2, fuera) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (n, f["docente_id"], f["nombre"], f["orden"],
                 *[_sin_llamadas(f[c]) for c in COLUMNAS]))
    con.commit()


# ---------- importar ----------
def _texto(v) -> str:
    if v is None:
        return ""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return horas.formatear(Decimal(str(v)))
    return str(v).strip()


def _buscar(con) :
    todos = con.execute("SELECT id, apellido, nombre FROM docente").fetchall()
    exacto: dict[str, list[int]] = {}
    corto: dict[str, list[int]] = {}
    for d in todos:
        exacto.setdefault(_clave(d["apellido"], d["nombre"]), []).append(d["id"])
        corto.setdefault(_clave_corta(d["apellido"], d["nombre"]), []).append(d["id"])

    def buscar(texto: str):
        if "," not in texto:
            return None
        ap, no = (x.strip() for x in texto.split(",", 1))
        ids = exacto.get(_clave(ap, no)) or corto.get(_clave_corta(ap, no)) or []
        return ids[0] if len(ids) == 1 else None
    return buscar


def importar_xlsx(con, ruta: str, n: int, reemplazar: bool = False) -> dict:
    """Carga la hoja del año `n` de la planilla de Excel. No descarta ninguna fila: las que no
    se pueden vincular a un docente quedan con el nombre tal cual figura en la planilla."""
    wb = openpyxl.load_workbook(ruta, data_only=True)
    try:
        hoja = next((ws for ws in wb if str(n) in ws.title), None)
        if hoja is None:
            raise ValueError(f"El archivo no tiene una hoja del año {n}.")
        if con.execute("SELECT 1 FROM hs_fila WHERE anio = ?", (n,)).fetchone() and not reemplazar:
            raise ValueError(f"El año {n} ya tiene horas cargadas. Si seguís, se reemplazan.")

        filas_ = list(hoja.iter_rows(values_only=True))
    finally:
        wb.close()
    enc = next((i for i, f in enumerate(filas_) if len(f) > 1 and str(f[1] or "").strip().upper()
                == "NOMBRE APELLIDO"), None)
    if enc is None:
        raise ValueError("No encuentro el encabezado «NOMBRE APELLIDO» en la hoja.")
    corte = next((str(f[1]).strip() for f in filas_[:enc] if len(f) > 1 and isinstance(f[1], str)
                  and f[1].strip().upper().startswith("AL ")), "")
    esc = [_texto(filas_[enc][i]) if len(filas_[enc]) > i else "" for i in (3, 4)]

    def celda(f, i):
        return f[i] if len(f) > i else None

    # La hoja está en páginas: cada una termina con su leyenda y sus notas, y la siguiente repite
    # el encabezado. Se clasifica fila por fila; nunca se corta la lectura de los datos.
    datos, leyenda, notas = [], [], []

    def agregar(lista, texto):
        if texto and texto not in lista:
            lista.append(texto)

    for f in filas_[enc + 1:]:
        b = celda(f, 1)
        if not isinstance(b, str) or not b.strip() or b.strip().upper() == "NOMBRE APELLIDO":
            for c in f[3:]:        # una nota suelta en otra columna
                if isinstance(c, str) and c.strip().startswith("*"):
                    agregar(notas, c.strip())
            continue
        b = b.strip()
        if b.startswith("*"):
            agregar(notas, b)
        elif "=" in b:
            agregar(leyenda, b)
            c = celda(f, 2)
            if isinstance(c, str) and "=" in c:
                agregar(leyenda, c.strip())
            for c in f[3:]:
                if isinstance(c, str) and c.strip().startswith("*"):
                    agregar(notas, c.strip())
        else:
            datos.append(f)

    buscar = _buscar(con)
    if reemplazar:
        con.execute("DELETE FROM hs_fila WHERE anio = ?", (n,))
    con.execute("DELETE FROM hs_anio WHERE anio = ?", (n,))
    con.execute("INSERT INTO hs_anio (anio, corte, escuela_1, escuela_2, anotaciones) "
                "VALUES (?, ?, ?, ?, ?)", (n, corte, esc[0], esc[1], "\n".join(leyenda + notas)))
    vistos: set[int] = set()
    sin_vincular, dudosas = [], []
    for orden, f in enumerate(datos, 1):
        nombre = str(f[1]).strip()
        did = buscar(nombre)
        if did in vistos:      # el mismo docente dos veces: la segunda queda sin vincular
            did = None
        if did:
            vistos.add(did)
        else:
            sin_vincular.append(nombre)
        crudas = [_texto(celda(f, i)) for i in (3, 4, 5, 6, 7)]
        ant = _texto(celda(f, 2))
        con.execute(
            "INSERT INTO hs_fila (anio, docente_id, nombre, orden, anterior, sub_1, sub_2,"
            " nosub_1, nosub_2, fuera, nota) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (n, did, nombre, orden, ant, *crudas, _texto(celda(f, 10))))
        for d in horas.dudosos([ant, *crudas]):
            dudosas.append(f"{nombre}: {d}")
    con.commit()
    return {"filas": len(datos), "vinculadas": len(datos) - len(sin_vincular),
            "sin_vincular": sin_vincular, "dudosas": dudosas}


# ---------- exportar ----------
_FINO = Side(style="thin", color="999999")
_BORDE = Border(left=_FINO, right=_FINO, top=_FINO, bottom=_FINO)
_ENCABEZADO = PatternFill("solid", fgColor="E8EAF6")
_GRUESO = Side(style="medium", color="555555")
# Un color por grupo de columnas (encabezado más intenso, cuerpo más suave), para distinguirlas
# a simple vista: año anterior, subvencionado, no subvencionado, fuera de planta y total.
_GRUPOS = {3: ("E0E0E0", "F5F5F5"), 4: ("BBDEFB", "E3F2FD"), 5: ("BBDEFB", "E3F2FD"),
           6: ("FFE0B2", "FFF3E0"), 7: ("FFE0B2", "FFF3E0"), 8: ("E1BEE7", "F3E5F5"),
           9: ("C5CAE9", "E8EAF6")}
_INICIO_DE_GRUPO = (3, 4, 6, 8, 9, 10)        # a la izquierda de estas columnas, una línea gruesa
_COLOR_OBS = (("BAJA", "B3261E"), ("En licencia", "1565C0"), ("Sube", "1B6E3A"),
              ("Cambia", "8A5A00"), ("Igual · Cambia", "8A5A00"))


def _borde(col: int) -> Border:
    return Border(left=_GRUESO if col in _INICIO_DE_GRUPO else _FINO, right=_FINO,
                  top=_FINO, bottom=_FINO)


def _color_obs(texto: str):
    if texto.startswith(("BAJA", "En licencia", "Sube")):
        return next(c for p, c in _COLOR_OBS if texto.startswith(p))
    return "8A5A00" if "Cambia" in texto else None


def _valor(texto: str):
    """Un número queda como número (para que Excel pueda sumarlo); lo demás, como texto."""
    t = (texto or "").strip()
    if t == "":
        return None
    if _NUMERO.match(t):
        d = Decimal(t.replace(",", "."))
        return int(d) if d == d.to_integral_value() else float(d)
    return t


def _poner(ws, fila: int, col: int, valor, **estilo):
    c = ws.cell(fila, col, valor)
    if isinstance(valor, str) and valor.startswith(("=", "@")):
        c.data_type = "s"          # un texto que empieza con «=» no debe tomarse como fórmula
    for k, v in estilo.items():
        setattr(c, k, v)
    return c


def exportar_xlsx(con, n: int, ruta: str) -> None:
    a = anio(con, n)
    lista = filas(con, n)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = f"Hs Planta (Personal) {n}"
    centro = Alignment(horizontal="center", vertical="center", wrap_text=True)
    negrita = Font(bold=True)
    if a["corte"]:
        _poner(ws, 1, 2, a["corte"], font=negrita)
    for col, v in ((2, n), (3, "Total de Hrs."), (4, "SUBVENCIONADO"), (6, "NO SUBVENCIONADO"),
                   (8, "Fuera de"), (9, "Total de Hrs."), (10, "Observaciones")):
        _poner(ws, 2, col, v)
    for col, v in ((2, "NOMBRE APELLIDO"), (3, n - 1), (4, _valor(a["escuela_1"])),
                   (5, _valor(a["escuela_2"])), (6, _valor(a["escuela_1"])),
                   (7, _valor(a["escuela_2"])), (8, "Planta"), (9, n)):
        _poner(ws, 3, col, v)
    for rango in ("D2:E2", "F2:G2", "J2:K3"):
        ws.merge_cells(rango)
    for r in (2, 3):
        for col in range(2, 12):
            c = ws.cell(r, col)
            c.font, c.alignment, c.border = negrita, centro, _borde(col)
            c.fill = PatternFill("solid", fgColor=_GRUPOS.get(col, (None, None))[0] or "E8EAF6")
    fila = 4
    for f in lista:
        valores = [f["nombre"], _valor(f["anterior"]), *[_valor(f[c]) for c in COLUMNAS],
                   _valor(f["total"]), f["comparacion"] or None, f["nota"] or None]
        for i, v in enumerate(valores):
            col = 2 + i
            c = _poner(ws, fila, col, v, border=_borde(col))
            if col in _GRUPOS:
                c.fill = PatternFill("solid", fgColor=_GRUPOS[col][1])
            c.alignment = Alignment(horizontal="left" if i in (0, 9, 10) else "center",
                                    vertical="center", wrap_text=i in (9, 10))
        ws.cell(fila, 9).font = negrita
        color = _color_obs(f["comparacion"])
        if color:
            ws.cell(fila, 10).font = Font(bold=True, color=color)
        fila += 1
    for linea in (x for x in a["anotaciones"].splitlines() if x.strip()):
        _poner(ws, fila, 2, linea.strip(), alignment=Alignment(wrap_text=True, vertical="top"))
        ws.merge_cells(start_row=fila, start_column=2, end_row=fila, end_column=11)
        ws.row_dimensions[fila].height = 15 * (1 + len(linea) // 120)
        fila += 1
    for col, ancho in zip("ABCDEFGHIJK", (2, 34, 12, 10, 10, 10, 10, 12, 12, 38, 26)):
        ws.column_dimensions[col].width = ancho
    ws.freeze_panes = "C4"
    ws.print_title_rows = "2:3"                 # los encabezados se repiten en cada hoja impresa
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    wb.save(ruta)
