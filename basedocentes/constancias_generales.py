"""Emisión e historial de constancias generales (familias, visitas, reuniones) sin tocar docentes."""
import datetime
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import NamedTuple

from . import db, documentos

PLANTILLA_GENERAL = str(
    Path(__file__).resolve().parent.parent / "plantillas" / "constancia_general.docx"
)

TRATAMIENTOS = (
    ("Sra.", "La Sra."),
    ("Sr.", "El Sr."),
    ("Srta.", "La Srta."),
    ("Prof.", "El/la Prof."),
    ("Lic.", "El/la Lic."),
    ("Dra.", "La Dra."),
    ("Dr.", "El Dr."),
    ("", "Sin tratamiento"),
)

MOTIVOS_RAPIDOS = (
    (
        "Reunión con Directivos",
        "ha concurrido en el día de la fecha a este establecimiento a una reunión "
        "con Directivos de nuestra Institución",
    ),
    (
        "Reunión informativa (Secundaria)",
        "ha concurrido en el día de la fecha a este establecimiento a una reunión "
        "informativa con los Directivos en la sección Secundaria",
    ),
    (
        "Entrevista / citación (con horario)",
        "ha concurrido en el día de la fecha a este establecimiento a una entrevista "
        "en el horario de ... a ... hs",
    ),
    (
        "Acto o evento escolar",
        "ha concurrido en el día de la fecha a este establecimiento con motivo de un "
        "acto escolar",
    ),
)


class ResultadoGeneral(NamedTuple):
    id: int
    generados: list[str]
    fallidos: list[str]
    carpeta: str


def tratamiento_general_con_articulo(tratamiento: str | None) -> str:
    """Devuelve el tratamiento con artículo o vacío si no se eligió tratamiento."""
    t = (tratamiento or "").strip()
    if not t:
        return ""
    low = t.lower()
    if low.startswith(("la ", "el ", "el/la ")):
        return t
    if low.startswith(("sra", "srta", "profesora", "prof.a", "lic.a", "dra")):
        return f"la {t}"
    if low.startswith(("sr", "prof", "lic", "ing", "dr")):
        return f"el {t}"
    return t


def formatear_dni_general(dni: str | None) -> str:
    """Limpia puntos/espacios y devuelve el DNI con puntos si es numérico."""
    bruto = (dni or "").strip()
    if not bruto:
        return ""
    solo_dig = re.sub(r"[.\s]", "", bruto)
    if solo_dig.isdigit():
        return documentos._formatear_dni(solo_dig)
    return bruto


def armar_referencia_alumno(vinculo: str = "", alumno: str = "", curso: str = "") -> str:
    """Arma el tramo opcional de vínculo familiar: 'mamá de Lucas Pérez (3° año)'."""
    v = (vinculo or "").strip()
    a = (alumno or "").strip()
    c = (curso or "").strip()
    if not (v or a or c):
        return ""
    partes = []
    if v and a:
        partes.append(f"{v} de {a}")
    elif a:
        partes.append(f"familiar de {a}")
    elif v:
        partes.append(v)
    if c:
        partes.append(f"({c})" if partes else c)
    return " ".join(partes)


def armar_persona_completa(
    tratamiento: str,
    nombre_completo: str,
    dni: str = "",
    vinculo: str = "",
    alumno: str = "",
    curso: str = "",
) -> str:
    """Compone la identificación limpia de la persona sin espacios ni comas sobrantes.

    Ejemplos:
      - 'la Sra. Ana Gómez, DNI N° 30.123.456,'
      - 'el Sr. Juan Pérez'
      - 'la Sra. Ana Gómez, DNI N° 30.123.456, mamá de Lucas Gómez (3° año),'
    """
    trat_art = tratamiento_general_con_articulo(tratamiento)
    nombre = (nombre_completo or "").strip()
    base = f"{trat_art} {nombre}".strip() if trat_art else nombre

    extras = []
    dni_fmt = formatear_dni_general(dni)
    if dni_fmt:
        extras.append(f"DNI N° {dni_fmt}")
    ref = armar_referencia_alumno(vinculo, alumno, curso)
    if ref:
        extras.append(ref)

    if extras:
        return f"{base}, {', '.join(extras)},"
    return base


def contexto(
    tratamiento: str,
    nombre_completo: str,
    motivo: str,
    fecha: datetime.date,
    dni: str = "",
    vinculo: str = "",
    alumno: str = "",
    curso: str = "",
    localidad: str = "Villa Ballester",
    destinatario: str = "quien corresponda",
    pie_firma: str = "",
    institucion=None,
) -> dict:
    """Construye el diccionario de marcadores para constancias generales."""
    nombre_limpio = (nombre_completo or "").strip()
    motivo_limpio = (motivo or "").strip().rstrip(".")
    dni_fmt = formatear_dni_general(dni)
    ref = armar_referencia_alumno(vinculo, alumno, curso)
    loc = (localidad or "").strip() or "Villa Ballester"
    dest = (destinatario or "").strip() or "quien corresponda"
    pie = (pie_firma or "").strip()

    esc = {}
    if institucion is not None:
        claves = institucion.keys() if hasattr(institucion, "keys") else ()
        esc = {
            "escuela": institucion["escuela"] if "escuela" in claves else "",
            "cue": institucion["cue"] if "cue" in claves else "",
            "diegep": institucion["diegep"] if "diegep" in claves else "",
            "distrito": institucion["distrito"] if "distrito" in claves else "",
            "region": institucion["region"] if "region" in claves else "",
            "nivel": institucion["nivel"] if "nivel" in claves else "",
        }
    else:
        esc = {"escuela": "", "cue": "", "diegep": "", "distrito": "", "region": "", "nivel": ""}

    return {
        "tratamiento": (tratamiento or "").strip(),
        "tratamiento_art": tratamiento_general_con_articulo(tratamiento),
        "nombre_completo": nombre_limpio,
        "dni": dni_fmt,
        "vinculo": (vinculo or "").strip(),
        "alumno": (alumno or "").strip(),
        "curso": (curso or "").strip(),
        "referencia_alumno": ref,
        "persona_completa": armar_persona_completa(
            tratamiento, nombre_limpio, dni=dni_fmt, vinculo=vinculo, alumno=alumno, curso=curso
        ),
        "motivo": motivo_limpio,
        "texto_laboral": motivo_limpio,
        "localidad": loc,
        "destinatario": dest,
        "dia": str(fecha.day),
        "mes": documentos.MESES[fecha.month - 1],
        "anio": str(fecha.year),
        "fecha_en_letras": documentos.fecha_en_letras(fecha),
        "pie_firma": pie,
        **esc,
    }


def _nombre_seguro_archivo(texto: str) -> str:
    prohibidos = {chr(c) for c in range(32)} | set(chr(92) + '/:*?"<>|')
    limpio = "".join(c for c in (texto or "") if c not in prohibidos)
    limpio = re.sub(r"\s+", " ", limpio).strip(" .")
    if not limpio or limpio.split(".")[0].upper() in {"CON", "PRN", "AUX", "NUL"}:
        return "SIN NOMBRE"
    return limpio[:90].strip(" .") or "SIN NOMBRE"


def nombre_base_archivo(fecha: datetime.date, nombre_completo: str) -> str:
    """'2026-12-01 - Constancia - Juan Pérez' seguro para Windows."""
    persona = _nombre_seguro_archivo(nombre_completo)
    return f"{fecha.isoformat()} - Constancia - {persona}"


def elegir_nombre_unico(carpeta: str, base: str, extensiones: tuple[str, ...]) -> str:
    """Devuelve `base` si no pisa archivos existentes, o `base (2)`, `base (3)`, etc."""
    candidato = base
    n = 2
    while any(os.path.exists(os.path.join(carpeta, candidato + ext)) for ext in extensiones):
        candidato = f"{base} ({n})"
        n += 1
    return candidato


def emitir(
    con,
    *,
    tratamiento: str,
    nombre_completo: str,
    motivo: str,
    fecha: datetime.date,
    carpeta: str,
    plantilla: str = PLANTILLA_GENERAL,
    formato: str = "docx",
    dni: str = "",
    vinculo: str = "",
    alumno: str = "",
    curso: str = "",
    localidad: str = "Villa Ballester",
    destinatario: str = "quien corresponda",
    firma: str | None = None,
    firma_nombre: str = "",
    sello: str | None = None,
    sello_nombre: str = "",
    pie_firma: str = "",
    institucion=None,
    ajustes_formato: dict | None = None,
) -> ResultadoGeneral:
    """Genera el Word y/o PDF sin pisar archivos previos y registra la emisión en el historial."""
    nombre_limpio = (nombre_completo or "").strip()
    motivo_limpio = (motivo or "").strip()
    if not nombre_limpio:
        raise ValueError("Escribí el nombre y apellido de la persona.")
    if not motivo_limpio:
        raise ValueError("Escribí el motivo de la constancia.")
    if formato not in ("docx", "pdf", "ambos"):
        raise ValueError("Ese formato no existe.")

    ctx = contexto(
        tratamiento=tratamiento,
        nombre_completo=nombre_limpio,
        motivo=motivo_limpio,
        fecha=fecha,
        dni=dni,
        vinculo=vinculo,
        alumno=alumno,
        curso=curso,
        localidad=localidad,
        destinatario=destinatario,
        pie_firma=pie_firma,
        institucion=institucion,
    )

    extensiones = (".docx",) if formato == "docx" else (".pdf",) if formato == "pdf" else (".docx", ".pdf")
    os.makedirs(carpeta, exist_ok=True)
    base = elegir_nombre_unico(carpeta, nombre_base_archivo(fecha, nombre_limpio), extensiones)

    generados: list[str] = []
    fallidos: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        local_docx = (
            documentos.generar(
                plantilla, ctx, os.path.join(tmp, base + ".docx"),
                firma=firma, sello=sello, ajustes_formato=ajustes_formato,
            )
            if ajustes_formato
            else documentos.generar(
                plantilla, ctx, os.path.join(tmp, base + ".docx"),
                firma=firma, sello=sello,
            )
        )
        finales = [local_docx]
        if formato != "docx":
            try:
                local_pdf = documentos.a_pdf(local_docx)
                finales = [local_pdf] if formato == "pdf" else [local_docx, local_pdf]
            except Exception as e:  # noqa: BLE001 - queda el Word como respaldo
                fallidos.append(f"{base} (PDF): {e}")
        for f in finales:
            destino = os.path.join(carpeta, os.path.basename(f))
            shutil.copyfile(f, destino)
            generados.append(destino)

    archivos_txt = ", ".join(os.path.basename(p) for p in generados)
    emitida_en = datetime.datetime.now().isoformat(sep=" ", timespec="minutes")
    cur = con.execute(
        "INSERT INTO constancia_general "
        "(emitida_en, fecha, tratamiento, nombre_completo, dni, vinculo, alumno, curso, "
        "motivo, localidad, destinatario, formato, firma, sello, pie_firma, archivo, carpeta) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            emitida_en,
            fecha.isoformat(),
            (tratamiento or "").strip(),
            nombre_limpio,
            formatear_dni_general(dni),
            (vinculo or "").strip(),
            (alumno or "").strip(),
            (curso or "").strip(),
            motivo_limpio,
            ctx["localidad"],
            ctx["destinatario"],
            formato,
            (firma_nombre or "").strip(),
            (sello_nombre or "").strip(),
            (pie_firma or "").strip(),
            archivos_txt,
            carpeta,
        ),
    )
    con.commit()
    return ResultadoGeneral(cur.lastrowid, generados, fallidos, carpeta)


def listar_historial(con, q: str = "", limite: int = 100) -> list:
    """Devuelve las últimas constancias generales emitidas (filtro sin tildes opcional)."""
    filas = con.execute(
        "SELECT * FROM constancia_general ORDER BY id DESC LIMIT ?", (limite,)
    ).fetchall()
    termino = db.sin_tildes(q).strip()
    if not termino:
        return filas
    partes = termino.split()
    resultado = []
    for f in filas:
        haystack = db.sin_tildes(
            f"{f['nombre_completo']} {f['dni']} {f['alumno']} {f['curso']} {f['motivo']} {f['fecha']}"
        )
        if all(p in haystack for p in partes):
            resultado.append(f)
    return resultado


def obtener(con, cid: int):
    fila = con.execute("SELECT * FROM constancia_general WHERE id = ?", (cid,)).fetchone()
    if fila is None:
        raise KeyError(cid)
    return fila


def eliminar_historial(con, cid: int) -> None:
    """Borra la entrada del historial (no borra los archivos Word/PDF ya generados)."""
    con.execute("DELETE FROM constancia_general WHERE id = ?", (cid,))
    con.commit()
