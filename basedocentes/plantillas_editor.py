"""Editor visual de plantillas de constancias: construye archivos .docx reales con
marcadores {{ ... }} de docxtpl y guarda metadatos .json editables junto al archivo."""
import datetime
import json
import os
import re
import secrets
import zipfile
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.image.exceptions import UnrecognizedImageError
from docx.image.image import Image as DocxImage
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

RAIZ = Path(__file__).resolve().parent.parent
DIR_BASE = RAIZ / "plantillas"

MEMBRETES = (
    ("holters", "Membrete Hölters Schule (encabezado y pie oficiales)"),
    ("pnfp", "Membrete Buenos Aires Provincia (PNFP / Formación Situada)"),
    ("texto", "Encabezado de texto (3 líneas)"),
    ("ninguno", "Sin membrete (hoja preimpresa)"),
)

FUENTES = (
    ("Calibri", "Calibri (recomendada)"),
    ("Arial", "Arial"),
    ("Times New Roman", "Times New Roman (clásica)"),
    ("Georgia", "Georgia"),
)
FUENTES_VALIDAS = {k for k, _ in FUENTES}

TAMANOS_CUERPO = (11, 12, 13, 14)
TAMANOS_TITULO = (14, 16, 18)

INTERLINEADOS = (
    ("1.15", "Compacto (1,15)"),
    ("1.35", "Normal (1,35)"),
    ("1.5", "Amplio (1,5)"),
    ("2.0", "Doble (2,0)"),
)
INTERLINEADOS_VALIDOS = {1.15, 1.35, 1.5, 2.0}

ALINEACIONES = (
    ("justificado", "Justificado"),
    ("izquierda", "Izquierda"),
    ("centrado", "Centrado"),
)
ALINEACION_WD = {
    "justificado": WD_ALIGN_PARAGRAPH.JUSTIFY,
    "izquierda": WD_ALIGN_PARAGRAPH.LEFT,
    "centrado": WD_ALIGN_PARAGRAPH.CENTER,
}

# (clave, etiqueta, cm_extra_bajo_membrete, pt_space_before_sin_margen)
POSICIONES_VERTICALES = (
    ("pegado", "Pegado al membrete (~0,5 cm)", 0.5, 14),
    ("normal", "Normal (~1,5 cm — recomendado)", 1.5, 42),
    ("medio", "Medio (~2,8 cm)", 2.8, 80),
    ("centrado", "Centrado en la hoja (~4,5 cm)", 4.5, 128),
)
POSICION_POR_CLAVE = {k: (cm_extra, pt_sb) for k, _, cm_extra, pt_sb in POSICIONES_VERTICALES}

# (clave, etiqueta, pt_antes_firma, pt_after_ultimo_parrafo)
ESPACIOS_FIRMA = (
    ("compacto", "Compacto", 18, 12),
    ("normal", "Normal", 36, 18),
    ("amplio", "Amplio", 64, 28),
)
ESPACIO_FIRMA_POR_CLAVE = {k: (pt_f, pt_a) for k, _, pt_f, pt_a in ESPACIOS_FIRMA}

FORMATO_DEFECTO = {
    "fuente": "Calibri",
    "tamano_cuerpo": 12,
    "tamano_titulo": 16,
    "interlineado": 1.35,
    "alineacion": "justificado",
    "posicion_vertical": "normal",
    "espacio_firma": "normal",
    "titulo_negrita": True,
    "titulo_cursiva": False,
    "titulo_subrayado": True,
}

# Modelos creados antes del editor de formato se guardaban sin estos campos y usaban Times New Roman 12pt
FORMATO_LEGADO = {
    "fuente": "Times New Roman",
    "tamano_cuerpo": 12,
    "tamano_titulo": 16,
    "interlineado": 1.35,
    "alineacion": "justificado",
    "posicion_vertical": "pegado",
    "espacio_firma": "normal",
    "titulo_negrita": True,
    "titulo_cursiva": False,
    "titulo_subrayado": True,
}

MEMBRETE_ID_RE = re.compile(r"^propio_[0-9a-f]{8}$")
MEMBRETE_IMG_RE = re.compile(r"^(propio_[0-9a-f]{8})_(header|footer)$")
SELLO_ID_RE = re.compile(r"^sello_[0-9a-f]{8}$")
MIME_POR_EXT = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg"}

PRESET_LABORAL = {
    "uso": "laboral",
    "formato": "institucional",
    "titulo": "CONSTANCIA",
    "membrete": "holters",
    "membrete_l1": "{{ escuela }}",
    "membrete_l2": "DIEGEP {{ diegep }} · CUE {{ cue }} · Distrito {{ distrito }}",
    "membrete_l3": "{{ nivel }}",
    "cuerpo": (
        "Se deja constancia que {{ tratamiento_art }} {{ nombre_completo }}, "
        "DNI N° {{ dni }}, {{ texto_laboral }}.\n\n"
        "Se extiende la presente en {{ localidad }} {{ fecha_en_letras }} "
        "para ser presentada ante {{ destinatario }}."
    ),
    "pie_firma": "{{ pie_firma }}",
    **FORMATO_DEFECTO,
    "tamano_cuerpo": 14,
    "tamano_titulo": 18,
}

PRESET_JORNADA = {
    "uso": "jornada",
    "formato": "pnfp",
    "titulo": "CERTIFICADO",
    "membrete": "pnfp",
    "membrete_l1": "{{ escuela }}",
    "membrete_l2": "DIEGEP {{ diegep }} · CUE {{ cue }} · Distrito {{ distrito }} · Región {{ region }}",
    "membrete_l3": "{{ nivel }}",
    "cuerpo": (
        "Se deja constancia que {{ tratamiento_art }} {{ nombre_completo }}, DNI Nº {{ dni }}, "
        "participó {{ jornada }} en el establecimiento {{ escuela }} (CUE {{ cue }}), "
        "turno {{ turno }}, con una carga horaria de {{ horas }} horas reloj.\n\n"
        "Se extiende la presente constancia el día {{ dia }} de {{ mes }} de {{ anio }}."
    ),
    "pie_firma": "Dirección de Educación Secundaria",
    **FORMATO_DEFECTO,
}

PRESET_GENERAL = {
    "uso": "general",
    "formato": "institucional",
    "titulo": "CONSTANCIA",
    "membrete": "holters",
    "membrete_l1": "{{ escuela }}",
    "membrete_l2": "DIEGEP {{ diegep }} · CUE {{ cue }} · Distrito {{ distrito }}",
    "membrete_l3": "{{ nivel }}",
    "cuerpo": (
        "Se hace constar que {{ persona_completa }} {{ motivo }}.\n\n"
        "Se extiende la presente en {{ localidad }} {{ fecha_en_letras }} "
        "para ser presentada ante {{ destinatario }}.  "
        "---------------------------------------------------------------------"
    ),
    "pie_firma": "{{ pie_firma }}",
    **FORMATO_DEFECTO,
    "tamano_cuerpo": 14,
    "tamano_titulo": 18,
}

MEMBRETE_IMAGENES = {
    "holters_header": ("constancia_laboral.docx", "word/media/image1.png", "image/png"),
    "holters_footer": ("constancia_laboral.docx", "word/media/image2.png", "image/png"),
    "pnfp_header": ("constancia_jornada.docx", "word/media/image1.jpeg", "image/jpeg"),
}


def dir_membretes(carpeta_plantillas: str | None) -> str | None:
    """Carpeta donde se guardan los membretes propios subidos por el usuario."""
    if not carpeta_plantillas:
        return None
    return os.path.join(carpeta_plantillas, "membretes")


def dir_sellos(carpeta_plantillas: str | None) -> str | None:
    """Carpeta compartida donde se guardan los sellos de la escuela subidos por el usuario."""
    if not carpeta_plantillas:
        return None
    return os.path.join(carpeta_plantillas, "sellos")


def _validar_imagen_bytes(datos: bytes) -> tuple[str, int, int]:
    """Valida que los bytes correspondan a un PNG o JPG real y devuelve (ext, ancho_px, alto_px)."""
    if not datos:
        raise ValueError("El archivo de imagen está vacío.")
    try:
        im = DocxImage.from_blob(datos)
    except (UnrecognizedImageError, ValueError, OSError):
        raise ValueError("Elegí una imagen válida en formato PNG o JPG.") from None
    ext = (im.ext or "").lower()
    if ext == "jpeg":
        ext = "jpg"
    if ext not in ("png", "jpg"):
        raise ValueError("Formato de imagen no admitido. Usá PNG o JPG.")
    if not im.px_width or not im.px_height:
        raise ValueError("No se pudieron leer las dimensiones de la imagen.")
    return ext, int(im.px_width), int(im.px_height)


def _extraer_imagen_de_elemento(el_raiz, rels) -> bytes | None:
    """Devuelve los bytes de la primera imagen PNG/JPG referenciada dentro de un subárbol XML."""
    for el in el_raiz.iter():
        tag = el.tag.split("}")[-1]
        rid = None
        if tag == "blip":
            for k, v in el.attrib.items():
                if k.endswith("}embed") or k.endswith("}link"):
                    rid = v
                    break
        elif tag == "imagedata":
            for k, v in el.attrib.items():
                if k.endswith("}id"):
                    rid = v
                    break
        if rid and rid in rels:
            rel = rels[rid]
            if getattr(rel, "is_external", False):
                continue
            blob = rel.target_part.blob
            try:
                _validar_imagen_bytes(blob)
                return blob
            except ValueError:
                continue
    return None


def extraer_membrete_de_docx(ruta_docx: str) -> tuple[bytes | None, bytes | None]:
    """Extrae (bytes_encabezado, bytes_pie) en PNG/JPG desde un archivo .docx.

    Revisa encabezado/pie de primera página y principal de cada sección; si el encabezado
    no tiene imagen, busca como respaldo en los primeros párrafos/tabla superior del cuerpo.
    """
    doc = Document(ruta_docx)
    hdr_bytes: bytes | None = None
    ftr_bytes: bytes | None = None

    for sec in doc.sections:
        candidatos_hdr = [sec.first_page_header, sec.header] if sec.different_first_page_header_footer else [sec.header, sec.first_page_header]
        for h in candidatos_hdr:
            if hdr_bytes is not None:
                break
            try:
                b = _extraer_imagen_de_elemento(h._element, h.part.rels)
                if b is not None:
                    hdr_bytes = b
            except Exception:  # noqa: BLE001
                continue

        candidatos_ftr = [sec.first_page_footer, sec.footer] if sec.different_first_page_header_footer else [sec.footer, sec.first_page_footer]
        for f in candidatos_ftr:
            if ftr_bytes is not None:
                break
            try:
                b = _extraer_imagen_de_elemento(f._element, f.part.rels)
                if b is not None:
                    ftr_bytes = b
            except Exception:  # noqa: BLE001
                continue

    if hdr_bytes is None:
        # Respaldo: algunos Word tienen el membrete pegado en el inicio del cuerpo
        hijos = [h for h in doc.element.body if h.tag != qn("w:sectPr")][:3]
        for h in hijos:
            b = _extraer_imagen_de_elemento(h, doc.part.rels)
            if b is not None:
                hdr_bytes = b
                break

    return hdr_bytes, ftr_bytes


def obtener_membrete_propio(carpeta_plantillas: str | None, mid: str) -> dict | None:
    """Devuelve los metadatos y rutas de un membrete propio por su ID (`propio_xxxxxxxx`)."""
    d = dir_membretes(carpeta_plantillas)
    if not d or not mid or not MEMBRETE_ID_RE.fullmatch(mid):
        return None
    ruta_json = os.path.join(d, f"{mid}.json")
    if not os.path.isfile(ruta_json):
        return None
    try:
        with open(ruta_json, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None

    def _resolver(nombre_arch: str) -> tuple[str, str]:
        fn = (nombre_arch or "").strip()
        if not fn or fn != os.path.basename(fn):
            return "", ""
        ruta = os.path.join(d, fn)
        return (fn, ruta) if os.path.isfile(ruta) else ("", "")

    hdr_fn, hdr_path = _resolver(data.get("header", ""))
    ftr_fn, ftr_path = _resolver(data.get("footer", ""))
    if not hdr_fn and not ftr_fn:
        return None
    return {
        "id": mid,
        "nombre": (data.get("nombre") or mid).strip(),
        "header": hdr_fn,
        "footer": ftr_fn,
        "header_path": hdr_path,
        "footer_path": ftr_path,
        "tiene_header": bool(hdr_fn),
        "tiene_footer": bool(ftr_fn),
        "origen": (data.get("origen") or "").strip(),
        "creado": (data.get("creado") or "").strip(),
    }


def listar_membretes_propios(carpeta_plantillas: str | None) -> list[dict]:
    """Lista los membretes subidos por el usuario dentro de `plantillas_usuario/membretes`."""
    d = dir_membretes(carpeta_plantillas)
    if not d or not os.path.isdir(d):
        return []
    resultado = []
    for nombre in os.listdir(d):
        if not nombre.endswith(".json"):
            continue
        mid = nombre[:-5]
        if not MEMBRETE_ID_RE.fullmatch(mid):
            continue
        item = obtener_membrete_propio(carpeta_plantillas, mid)
        if item is not None:
            resultado.append(item)
    resultado.sort(key=lambda x: (x["nombre"].lower(), x["id"]))
    return resultado


def membretes_disponibles(carpeta_plantillas: str | None = None) -> list[tuple[str, str]]:
    """Devuelve todas las opciones de membrete para el selector del editor."""
    propios = [(m["id"], f"{m['nombre']} (membrete subido)") for m in listar_membretes_propios(carpeta_plantillas)]
    oficiales = [m for m in MEMBRETES if m[0] in ("holters", "pnfp")]
    otros = [m for m in MEMBRETES if m[0] not in ("holters", "pnfp")]
    return propios + oficiales + otros


def guardar_membrete_imagenes(
    carpeta_plantillas: str,
    nombre: str,
    header_bytes: bytes | None,
    footer_bytes: bytes | None = None,
    origen: str = "",
) -> dict:
    """Guarda un membrete propio (encabezado y pie opcional en PNG/JPG) en `membretes/`."""
    nombre_limpio = (nombre or "").strip()[:100]
    if not nombre_limpio:
        raise ValueError("Escribí un nombre descriptivo para el membrete.")
    if not header_bytes and not footer_bytes:
        raise ValueError("Elegí una imagen (.png o .jpg) o un archivo Word (.docx) con el membrete.")

    hdr_ext = ftr_ext = ""
    if header_bytes:
        hdr_ext, _, _ = _validar_imagen_bytes(header_bytes)
    if footer_bytes:
        ftr_ext, _, _ = _validar_imagen_bytes(footer_bytes)

    d = dir_membretes(carpeta_plantillas)
    assert d is not None
    os.makedirs(d, exist_ok=True)

    mid = f"propio_{secrets.token_hex(4)}"
    while os.path.exists(os.path.join(d, f"{mid}.json")):
        mid = f"propio_{secrets.token_hex(4)}"

    hdr_fn = f"{mid}_header.{hdr_ext}" if header_bytes else ""
    ftr_fn = f"{mid}_footer.{ftr_ext}" if footer_bytes else ""

    if header_bytes:
        with open(os.path.join(d, hdr_fn), "wb") as f:
            f.write(header_bytes)
    if footer_bytes:
        with open(os.path.join(d, ftr_fn), "wb") as f:
            f.write(footer_bytes)

    meta = {
        "id": mid,
        "nombre": nombre_limpio,
        "header": hdr_fn,
        "footer": ftr_fn,
        "origen": (origen or "").strip(),
        "creado": datetime.date.today().isoformat(),
    }
    with open(os.path.join(d, f"{mid}.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    guardado = obtener_membrete_propio(carpeta_plantillas, mid)
    assert guardado is not None
    return guardado


def guardar_membrete_desde_docx(
    carpeta_plantillas: str,
    nombre: str,
    ruta_docx: str,
    origen: str = "",
) -> dict:
    """Extrae el encabezado (y pie si trae) de un .docx y lo guarda como membrete propio."""
    try:
        hdr_bytes, ftr_bytes = extraer_membrete_de_docx(ruta_docx)
    except Exception:  # noqa: BLE001
        raise ValueError("No se pudo abrir ese archivo Word (.docx). Revisá que no esté dañado ni protegido.") from None
    if not hdr_bytes and not ftr_bytes:
        raise ValueError(
            "Ese archivo Word no contiene una imagen PNG o JPG en el encabezado ni en el pie de página. "
            "Probá subir la imagen suelta (.png o .jpg) o un Word con el membrete incrustado."
        )
    return guardar_membrete_imagenes(
        carpeta_plantillas, nombre, hdr_bytes, ftr_bytes, origen=origen
    )


def eliminar_membrete(carpeta_plantillas: str | None, mid: str) -> bool:
    """Elimina un membrete propio (archivos de imagen y metadatos). No toca oficiales."""
    d = dir_membretes(carpeta_plantillas)
    if not d or not mid or not MEMBRETE_ID_RE.fullmatch(mid):
        return False
    ruta_json = os.path.join(d, f"{mid}.json")
    if not os.path.isfile(ruta_json):
        return False
    info = obtener_membrete_propio(carpeta_plantillas, mid)
    rutas = [ruta_json]
    if info:
        if info["header_path"]:
            rutas.append(info["header_path"])
        if info["footer_path"]:
            rutas.append(info["footer_path"])
    for r in rutas:
        try:
            if os.path.exists(r):
                os.remove(r)
        except OSError:
            pass
    return True


def obtener_sello_propio(carpeta_plantillas: str | None, sid: str) -> dict | None:
    """Devuelve los metadatos y ruta de un sello propio por su ID (`sello_xxxxxxxx`)."""
    d = dir_sellos(carpeta_plantillas)
    if not d or not sid or not SELLO_ID_RE.fullmatch(sid):
        return None
    ruta_json = os.path.join(d, f"{sid}.json")
    if not os.path.isfile(ruta_json):
        return None
    try:
        with open(ruta_json, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    fn = (data.get("archivo") or "").strip()
    if not fn or fn != os.path.basename(fn):
        return None
    ruta_img = os.path.join(d, fn)
    if not os.path.isfile(ruta_img):
        return None
    return {
        "id": sid,
        "nombre": (data.get("nombre") or sid).strip(),
        "archivo": fn,
        "path": ruta_img,
        "origen": (data.get("origen") or "").strip(),
        "creado": (data.get("creado") or "").strip(),
    }


def listar_sellos_propios(carpeta_plantillas: str | None) -> list[dict]:
    """Lista los sellos subidos por el usuario dentro de `plantillas_usuario/sellos`."""
    d = dir_sellos(carpeta_plantillas)
    if not d or not os.path.isdir(d):
        return []
    resultado = []
    for nombre in os.listdir(d):
        if not nombre.endswith(".json"):
            continue
        sid = nombre[:-5]
        if not SELLO_ID_RE.fullmatch(sid):
            continue
        item = obtener_sello_propio(carpeta_plantillas, sid)
        if item is not None:
            resultado.append(item)
    resultado.sort(key=lambda x: (x["nombre"].lower(), x["id"]))
    return resultado


def guardar_sello_imagen(
    carpeta_plantillas: str,
    nombre: str,
    imagen_bytes: bytes | None,
    origen: str = "",
) -> dict:
    """Guarda un sello propio (PNG/JPG validado) en `plantillas_usuario/sellos/`."""
    nombre_limpio = (nombre or "").strip()[:100]
    if not nombre_limpio:
        raise ValueError("Escribí un nombre descriptivo para el sello.")
    if not imagen_bytes:
        raise ValueError("Elegí una imagen (.png o .jpg) del sello de la escuela.")
    ext, _, _ = _validar_imagen_bytes(imagen_bytes)

    d = dir_sellos(carpeta_plantillas)
    assert d is not None
    os.makedirs(d, exist_ok=True)

    sid = f"sello_{secrets.token_hex(4)}"
    while os.path.exists(os.path.join(d, f"{sid}.json")):
        sid = f"sello_{secrets.token_hex(4)}"

    fn = f"{sid}.{ext}"
    with open(os.path.join(d, fn), "wb") as f:
        f.write(imagen_bytes)

    meta = {
        "id": sid,
        "nombre": nombre_limpio,
        "archivo": fn,
        "origen": (origen or "").strip(),
        "creado": datetime.date.today().isoformat(),
    }
    with open(os.path.join(d, f"{sid}.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    guardado = obtener_sello_propio(carpeta_plantillas, sid)
    assert guardado is not None
    return guardado


def eliminar_sello(carpeta_plantillas: str | None, sid: str) -> bool:
    """Elimina un sello propio (imagen y metadatos)."""
    d = dir_sellos(carpeta_plantillas)
    if not d or not sid or not SELLO_ID_RE.fullmatch(sid):
        return False
    ruta_json = os.path.join(d, f"{sid}.json")
    if not os.path.isfile(ruta_json):
        return False
    info = obtener_sello_propio(carpeta_plantillas, sid)
    rutas = [ruta_json]
    if info and info["path"]:
        rutas.append(info["path"])
    for r in rutas:
        try:
            if os.path.exists(r):
                os.remove(r)
        except OSError:
            pass
    return True


def leer_imagen_sello(sid: str, carpeta_plantillas: str | None) -> tuple[bytes, str] | None:
    """Devuelve (bytes, mimetype) de un sello propio subido."""
    if not sid or not SELLO_ID_RE.fullmatch(sid) or not carpeta_plantillas:
        return None
    info = obtener_sello_propio(carpeta_plantillas, sid)
    if not info or not os.path.isfile(info["path"]):
        return None
    ext = os.path.splitext(info["path"])[1].lstrip(".").lower()
    mime = MIME_POR_EXT.get(ext, "image/png")
    try:
        with open(info["path"], "rb") as f:
            return f.read(), mime
    except OSError:
        return None


def leer_imagen_membrete(clave: str, carpeta_plantillas: str | None = None) -> tuple[bytes, str] | None:
    """Devuelve (bytes, mimetype) de una imagen oficial o de un membrete propio subido."""
    spec = MEMBRETE_IMAGENES.get(clave)
    if spec:
        archivo, interno, mime = spec
        ruta = DIR_BASE / archivo
        if not ruta.exists():
            return None
        with zipfile.ZipFile(ruta) as z:
            try:
                return z.read(interno), mime
            except KeyError:
                return None

    m = MEMBRETE_IMG_RE.fullmatch(clave or "")
    if m and carpeta_plantillas:
        mid, parte = m.group(1), m.group(2)
        info = obtener_membrete_propio(carpeta_plantillas, mid)
        if not info:
            return None
        ruta_img = info["header_path"] if parte == "header" else info["footer_path"]
        if not ruta_img or not os.path.isfile(ruta_img):
            return None
        ext = os.path.splitext(ruta_img)[1].lstrip(".").lower()
        mime = MIME_POR_EXT.get(ext, "image/png")
        try:
            with open(ruta_img, "rb") as f:
                return f.read(), mime
        except OSError:
            return None
    return None


def leer_imagen_de_docx(ruta_docx: str, parte: str) -> tuple[bytes, str] | None:
    """Devuelve (bytes, mimetype) de la imagen de header/footer incrustada en un .docx arbitrario."""
    if parte not in ("header", "footer") or not os.path.isfile(ruta_docx):
        return None
    try:
        hdr, ftr = extraer_membrete_de_docx(ruta_docx)
    except Exception:  # noqa: BLE001
        return None
    datos = hdr if parte == "header" else ftr
    if not datos:
        return None
    try:
        ext, _, _ = _validar_imagen_bytes(datos)
    except ValueError:
        return None
    return datos, MIME_POR_EXT.get(ext, "image/png")


def etiqueta_membrete(clave: str, carpeta_plantillas: str | None = None) -> str:
    """Nombre legible para mostrar en tarjetas de modelos."""
    fijos = {
        "holters": "Membrete Hölters Schule (oficial)",
        "pnfp": "Membrete Buenos Aires Provincia (PNFP)",
        "texto": "Encabezado de texto (3 líneas)",
        "ninguno": "Sin membrete",
    }
    if clave in fijos:
        return fijos[clave]
    propio = obtener_membrete_propio(carpeta_plantillas, clave or "")
    if propio:
        return propio["nombre"]
    return "Membrete personalizado"


def ruta_meta(ruta_docx: str) -> str:
    return ruta_docx + ".json"


def extraer_desde_docx(ruta_docx: str) -> dict:
    """Extrae título y párrafos de un .docx existente para cargarlo en el editor visual."""
    doc = Document(ruta_docx)
    parrafos = []
    for p in doc.paragraphs:
        txt = " ".join(p.text.split()).strip()
        if txt:
            parrafos.append(txt)
    if not parrafos:
        # Algunos modelos viejos ponen el texto dentro de una tabla
        for t in doc.tables:
            for fila in t.rows:
                for cel in fila.cells:
                    txt = " ".join(cel.text.split()).strip()
                    if txt and (not parrafos or parrafos[-1] != txt):
                        parrafos.append(txt)
    titulo = ""
    cuerpo_lista = list(parrafos)
    if cuerpo_lista and len(cuerpo_lista[0]) <= 60 and cuerpo_lista[0].isupper():
        titulo = cuerpo_lista.pop(0)
    return {
        "titulo": titulo or "CONSTANCIA",
        "cuerpo": "\n\n".join(cuerpo_lista),
    }


def _parsear_bool(valor, defecto: bool) -> bool:
    if isinstance(valor, bool):
        return valor
    if valor is None:
        return defecto
    s = str(valor).strip().lower()
    if s in ("1", "true", "si", "sí", "on", "yes"):
        return True
    if s in ("0", "false", "no", "off", ""):
        return False
    return defecto


def normalizar_formato(datos: dict | None, *, legado: bool = False) -> dict:
    """Devuelve un diccionario completo y validado con las opciones de formato del modelo."""
    base = dict(FORMATO_LEGADO if legado else FORMATO_DEFECTO)
    src = datos or {}

    fuente = str(src.get("fuente") or "").strip()
    if fuente in FUENTES_VALIDAS:
        base["fuente"] = fuente

    try:
        tc = int(src.get("tamano_cuerpo"))
    except (TypeError, ValueError):
        tc = None
    if tc in TAMANOS_CUERPO:
        base["tamano_cuerpo"] = tc

    try:
        tt = int(src.get("tamano_titulo"))
    except (TypeError, ValueError):
        tt = None
    if tt in TAMANOS_TITULO:
        base["tamano_titulo"] = tt
    elif tc in TAMANOS_CUERPO and "tamano_titulo" not in src:
        base["tamano_titulo"] = min(18, max(14, tc + 4))

    try:
        il = round(float(str(src.get("interlineado", "")).replace(",", ".")), 2)
    except (TypeError, ValueError):
        il = None
    if il in INTERLINEADOS_VALIDOS:
        base["interlineado"] = il

    al = str(src.get("alineacion") or "").strip().lower()
    if al in ALINEACION_WD:
        base["alineacion"] = al

    pv = str(src.get("posicion_vertical") or "").strip().lower()
    if pv in POSICION_POR_CLAVE:
        base["posicion_vertical"] = pv

    ef = str(src.get("espacio_firma") or "").strip().lower()
    if ef in ESPACIO_FIRMA_POR_CLAVE:
        base["espacio_firma"] = ef

    if "titulo_negrita" in src:
        base["titulo_negrita"] = _parsear_bool(src.get("titulo_negrita"), base["titulo_negrita"])
    if "titulo_cursiva" in src:
        base["titulo_cursiva"] = _parsear_bool(src.get("titulo_cursiva"), base["titulo_cursiva"])
    if "titulo_subrayado" in src:
        base["titulo_subrayado"] = _parsear_bool(src.get("titulo_subrayado"), base["titulo_subrayado"])

    return base


def normalizar_ajustes_formato(datos: dict | None) -> dict:
    """Normaliza las sobrescrituras puntuales de formato al emitir (vacío = según el modelo)."""
    if not datos:
        return {}
    out: dict = {}

    fuente = str(datos.get("fuente") or "").strip()
    if fuente in FUENTES_VALIDAS:
        out["fuente"] = fuente

    try:
        tc = int(str(datos.get("tamano_cuerpo") or "").strip())
    except ValueError:
        tc = None
    if tc in TAMANOS_CUERPO:
        out["tamano_cuerpo"] = tc

    raw_il = str(datos.get("interlineado") or "").strip().replace(",", ".")
    if raw_il:
        try:
            il = round(float(raw_il), 2)
            if il in INTERLINEADOS_VALIDOS:
                out["interlineado"] = il
        except ValueError:
            pass

    al = str(datos.get("alineacion") or "").strip().lower()
    if al in ALINEACION_WD:
        out["alineacion"] = al

    pv = str(datos.get("posicion_vertical") or "").strip().lower()
    if pv in POSICION_POR_CLAVE:
        out["posicion_vertical"] = pv

    ef = str(datos.get("espacio_firma") or "").strip().lower()
    if ef in ESPACIO_FIRMA_POR_CLAVE:
        out["espacio_firma"] = ef

    return out


_MARCADOR_JINJA_RE = re.compile(r"(\{\{.*?\}\}|\{%.*?%\})")
_INLINE_FORMATO_RE = re.compile(r"(\*\*|__|\*)")


def _parsear_inline_rec(texto: str, bold: bool = False, italic: bool = False,
                        underline: bool = False) -> list[tuple[str, bool, bool, bool]]:
    """Parser liviano y seguro para **negrita**, *cursiva* y __subrayado__ (con anidamiento)."""
    resultado: list[tuple[str, bool, bool, bool]] = []
    i = 0
    n = len(texto)
    buf: list[str] = []

    def volcar():
        if buf:
            resultado.append(("".join(buf), bold, italic, underline))
            buf.clear()

    while i < n:
        tok = None
        if texto.startswith("**", i) and not bold:
            tok = "**"
        elif texto.startswith("__", i) and not underline:
            tok = "__"
        elif texto[i] == "*" and not texto.startswith("**", i) and not italic:
            tok = "*"

        if tok is not None:
            # Buscar cierre correspondiente en la misma línea sin cruzar un delimitador vacío
            pos_busq = i + len(tok)
            cierre = -1
            while pos_busq < n:
                idx = texto.find(tok, pos_busq)
                if idx == -1:
                    break
                if tok == "*" and texto.startswith("**", idx):
                    # Saltar '**' salvo si hay '***' (cierre de '*' dentro de '**')
                    if texto.startswith("***", idx):
                        cierre = idx
                        break
                    pos_busq = idx + 2
                    continue
                if idx > i + len(tok):
                    cierre = idx
                    break
                pos_busq = idx + len(tok)

            if cierre != -1:
                volcar()
                interno = texto[i + len(tok):cierre]
                resultado.extend(
                    _parsear_inline_rec(
                        interno,
                        bold=bold or (tok == "**"),
                        italic=italic or (tok == "*"),
                        underline=underline or (tok == "__"),
                    )
                )
                i = cierre + len(tok)
                continue

        buf.append(texto[i])
        i += 1

    volcar()
    return resultado


def parsear_formato_inline(texto: str) -> list[tuple[str, bool, bool, bool]]:
    """Convierte **negrita**, *cursiva* y __subrayado__ en segmentos (texto, b, i, u)
    preservando íntegros los marcadores {{ ... }} y {% ... %} de docxtpl."""
    if not texto:
        return []
    marcadores: list[str] = []

    def _ocultar(m):
        idx = len(marcadores)
        marcadores.append(m.group(0))
        return f"\x00J{idx}\x00"

    protegido = _MARCADOR_JINJA_RE.sub(_ocultar, texto)
    segmentos = _parsear_inline_rec(protegido)

    def _restaurar(s: str) -> str:
        if not marcadores or "\x00J" not in s:
            return s
        return re.sub(r"\x00J(\d+)\x00", lambda m: marcadores[int(m.group(1))], s)

    finales: list[tuple[str, bool, bool, bool]] = []
    for txt, b, it, u in segmentos:
        rest = _restaurar(txt)
        if not rest:
            continue
        if finales and finales[-1][1:] == (b, it, u):
            finales[-1] = (finales[-1][0] + rest, b, it, u)
        else:
            finales.append((rest, b, it, u))
    return finales


def _aplicar_fuente_rpr(r_pr, fuente: str) -> None:
    r_fonts = r_pr.find(qn("w:rFonts"))
    if r_fonts is None:
        r_fonts = OxmlElement("w:rFonts")
        r_pr.insert(0, r_fonts)
    for attr in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
        key = qn(f"w:{attr}")
        if key in r_fonts.attrib:
            del r_fonts.attrib[key]
    for attr in ("ascii", "hAnsi", "cs", "eastAsia"):
        r_fonts.set(qn(f"w:{attr}"), fuente)


def _aplicar_fuente_run(run, fuente: str) -> None:
    run.font.name = fuente
    r_pr = run._r.get_or_add_rPr()
    _aplicar_fuente_rpr(r_pr, fuente)


def _aplicar_fuente_normal(doc: Document, fuente: str) -> None:
    try:
        estilo = doc.styles["Normal"]
        estilo.font.name = fuente
        r_pr = estilo.element.get_or_add_rPr()
        _aplicar_fuente_rpr(r_pr, fuente)
    except Exception:  # noqa: BLE001
        pass


def _altura_encabezado_cm(sec) -> tuple[bool, float]:
    """Devuelve (tiene_imagen_header, borde_inferior_header_en_cm)."""
    wp_extent = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}extent"
    max_h = 0.0
    for hdr in (sec.header, sec.first_page_header):
        try:
            for ext in hdr._element.findall(f".//{wp_extent}"):
                cy = int(ext.attrib.get("cy", "0"))
                if cy > 0:
                    max_h = max(max_h, cy / 360000.0)
        except Exception:  # noqa: BLE001
            continue
    if max_h <= 0:
        return False, 0.0
    dist = sec.header_distance.cm if sec.header_distance else 1.0
    return True, dist + max_h


def leer_meta(ruta_docx: str) -> dict | None:
    """Si la plantilla fue creada con el editor visual, devuelve sus campos editables."""
    meta = ruta_meta(ruta_docx)
    if not os.path.exists(meta):
        return None
    try:
        with open(meta, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            es_legado = "fuente" not in data
            fmt = normalizar_formato(data, legado=es_legado)
            return {**PRESET_LABORAL, **data, **fmt}
    except (OSError, ValueError):
        return None
    return None


def _limpiar_cuerpo(doc: Document) -> None:
    """Borra los párrafos y tablas del cuerpo preservando sectPr (márgenes, header y footer)."""
    body = doc.element.body
    for hijo in list(body):
        if hijo.tag != qn("w:sectPr"):
            body.remove(hijo)


def configurar_tabla_sello_firma(tbl, ancho_util_cm: float = 16.2) -> None:
    """Deja una tabla 1x2 completamente invisible, fija al ancho útil, con alineación vertical inferior
    (columna izquierda ~48% para sello, columna derecha ~52% para firma y pie)."""
    tbl.autofit = False
    tbl_pr = tbl._tbl.tblPr
    if tbl_pr is None:
        tbl_pr = OxmlElement("w:tblPr")
        tbl._tbl.insert(0, tbl_pr)

    ancho_dxa = max(4000, int(round(ancho_util_cm * 566.9291)))
    izq_dxa = int(round(ancho_dxa * 0.48))
    der_dxa = ancho_dxa - izq_dxa

    for tag in ("w:tblW", "w:tblBorders", "w:tblLayout", "w:tblCellMar"):
        prev = tbl_pr.find(qn(tag))
        if prev is not None:
            tbl_pr.remove(prev)

    tbl_w = OxmlElement("w:tblW")
    tbl_w.set(qn("w:w"), str(ancho_dxa))
    tbl_w.set(qn("w:type"), "dxa")
    tbl_pr.append(tbl_w)

    layout = OxmlElement("w:tblLayout")
    layout.set(qn("w:type"), "fixed")
    tbl_pr.append(layout)

    borders = OxmlElement("w:tblBorders")
    for lado in ("top", "left", "bottom", "right", "insideH", "insideV"):
        b = OxmlElement(f"w:{lado}")
        b.set(qn("w:val"), "none")
        b.set(qn("w:sz"), "0")
        b.set(qn("w:space"), "0")
        b.set(qn("w:color"), "auto")
        borders.append(b)
    tbl_pr.append(borders)

    cell_mar = OxmlElement("w:tblCellMar")
    for lado, val in (("top", "0"), ("left", "60"), ("bottom", "0"), ("right", "60")):
        m = OxmlElement(f"w:{lado}")
        m.set(qn("w:w"), val)
        m.set(qn("w:type"), "dxa")
        cell_mar.append(m)
    tbl_pr.append(cell_mar)

    tbl_grid = tbl._tbl.find(qn("w:tblGrid"))
    if tbl_grid is not None:
        tbl._tbl.remove(tbl_grid)
    tbl_grid = OxmlElement("w:tblGrid")
    for w in (izq_dxa, der_dxa):
        gc = OxmlElement("w:gridCol")
        gc.set(qn("w:w"), str(w))
        tbl_grid.append(gc)
    tbl_pr.addnext(tbl_grid)

    for cel, w_dxa in zip(tbl.rows[0].cells, (izq_dxa, der_dxa)):
        tc_pr = cel._tc.get_or_add_tcPr()
        for tag in ("w:tcW", "w:vAlign", "w:tcBorders"):
            prev = tc_pr.find(qn(tag))
            if prev is not None:
                tc_pr.remove(prev)
        tc_w = OxmlElement("w:tcW")
        tc_w.set(qn("w:w"), str(w_dxa))
        tc_w.set(qn("w:type"), "dxa")
        tc_pr.append(tc_w)
        v_align = OxmlElement("w:vAlign")
        v_align.set(qn("w:val"), "bottom")
        tc_pr.append(v_align)


def ancho_util_seccion_cm(sec) -> float:
    """Devuelve el ancho imprimible de la sección en cm (fallback 16,2 cm)."""
    try:
        ancho = sec.page_width.cm - sec.left_margin.cm - sec.right_margin.cm
        if 8.0 <= ancho <= 25.0:
            return ancho
    except Exception:  # noqa: BLE001
        pass
    return 16.2


def _borde_inferior(parrafo, color: str = "1E3A8A", sz: str = "10") -> None:
    p_pr = parrafo._p.get_or_add_pPr()
    pbdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), sz)
    bottom.set(qn("w:space"), "6")
    bottom.set(qn("w:color"), color)
    pbdr.append(bottom)
    p_pr.append(pbdr)


def _insertar_imagen_en_parte(parte, ruta_img: str, max_w_cm: float, max_h_cm: float) -> float:
    """Inserta una imagen centrada en un header o footer de python-docx, escalada
    proporcionalmente dentro de (max_w_cm, max_h_cm). Devuelve la altura real en cm."""
    im = DocxImage.from_file(ruta_img)
    ratio = (im.px_height / im.px_width) if im.px_width else 0.12
    if max_w_cm * ratio <= max_h_cm:
        w_cm = max_w_cm
        h_cm = max_w_cm * ratio
    else:
        h_cm = max_h_cm
        w_cm = max_h_cm / ratio
    p = parte.paragraphs[0] if parte.paragraphs else parte.add_paragraph()
    p.text = ""
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)
    run = p.add_run()
    run.add_picture(ruta_img, width=Cm(w_cm))
    return h_cm


def construir_docx(modelo: dict, salida: str, carpeta_plantillas: str | None = None) -> str:
    """Genera un archivo .docx válido para docxtpl a partir de la definición del editor visual."""
    src = modelo or {}
    uso_in = (src.get("uso") or "laboral").strip()
    preset_base = PRESET_JORNADA if uso_in == "jornada" else (
        PRESET_GENERAL if uso_in == "general" else PRESET_LABORAL
    )
    m = {**preset_base, **src}
    fmt = normalizar_formato(m, legado=False)
    membrete = (m.get("membrete") or "holters").strip()
    mem_propio = obtener_membrete_propio(carpeta_plantillas, membrete)
    claves_fijas = {k for k, _ in MEMBRETES}
    if mem_propio is None and membrete not in claves_fijas:
        membrete = "holters"

    base_holters = DIR_BASE / "constancia_laboral.docx"
    base_pnfp = DIR_BASE / "constancia_jornada.docx"

    cm_extra_pos, pt_sb_pos = POSICION_POR_CLAVE[fmt["posicion_vertical"]]
    pt_antes_firma, pt_after_ult = ESPACIO_FIRMA_POR_CLAVE[fmt["espacio_firma"]]

    if mem_propio is not None:
        doc = Document()
        sec = doc.sections[0]
        sec.page_width = Cm(21.0)
        sec.page_height = Cm(29.7)
        sec.left_margin = Cm(2.4)
        sec.right_margin = Cm(2.4)
        sec.header_distance = Cm(1.0)
        sec.footer_distance = Cm(1.0)
        ancho_util = 16.2
        top_cm = 2.0 + cm_extra_pos
        if mem_propio["header_path"]:
            h_hdr = _insertar_imagen_en_parte(sec.header, mem_propio["header_path"], ancho_util, 3.6)
            top_cm = max(2.5, 1.0 + h_hdr + cm_extra_pos)
        bot_cm = 2.3
        if mem_propio["footer_path"]:
            h_ftr = _insertar_imagen_en_parte(sec.footer, mem_propio["footer_path"], ancho_util, 2.2)
            bot_cm = max(2.3, 1.0 + h_ftr + 0.4)
        sec.top_margin = Cm(top_cm)
        sec.bottom_margin = Cm(bot_cm)
    elif membrete == "holters" and base_holters.exists():
        doc = Document(str(base_holters))
        _limpiar_cuerpo(doc)
        sec = doc.sections[0]
        tiene_hdr, hdr_bot = _altura_encabezado_cm(sec)
        base_hdr = hdr_bot if tiene_hdr else 2.75
        sec.top_margin = Cm(max(2.5, base_hdr + cm_extra_pos))
    elif membrete == "pnfp" and base_pnfp.exists():
        doc = Document(str(base_pnfp))
        _limpiar_cuerpo(doc)
        sec = doc.sections[0]
        tiene_hdr, hdr_bot = _altura_encabezado_cm(sec)
        base_hdr = hdr_bot if tiene_hdr else 3.0
        sec.top_margin = Cm(max(3.0, base_hdr + cm_extra_pos))
        sec.bottom_margin = Cm(2.0)
        sec.left_margin = Cm(2.5)
        sec.right_margin = Cm(2.5)
    else:
        doc = Document()
        sec = doc.sections[0]
        sec.page_width = Cm(21.0)
        sec.page_height = Cm(29.7)
        if membrete == "texto":
            sec.top_margin = Cm(2.4)
        else:
            sec.top_margin = Cm(max(2.4, 2.0 + cm_extra_pos))
        sec.bottom_margin = Cm(2.2)
        sec.left_margin = Cm(2.5)
        sec.right_margin = Cm(2.5)

    fuente = fmt["fuente"]
    tam_cuerpo = fmt["tamano_cuerpo"]
    tam_titulo = fmt["tamano_titulo"]
    interlineado = fmt["interlineado"]
    alineacion_wd = ALINEACION_WD[fmt["alineacion"]]
    _aplicar_fuente_normal(doc, fuente)

    # Encabezado de texto (3 líneas)
    if membrete == "texto":
        l1 = (m.get("membrete_l1") or "").strip()
        l2 = (m.get("membrete_l2") or "").strip()
        l3 = (m.get("membrete_l3") or "").strip()
        lineas = [(l1, 13, True, RGBColor(0x1E, 0x3A, 0x8A)),
                  (l2, 10, False, RGBColor(0x4B, 0x55, 0x63)),
                  (l3, 9.5, False, RGBColor(0x6B, 0x72, 0x80))]
        activas = [(t, sz, b, c) for t, sz, b, c in lineas if t]
        for idx, (texto, sz, negrita, color) in enumerate(activas):
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(2 if idx < len(activas) - 1 else 14)
            r = p.add_run(texto)
            _aplicar_fuente_run(r, fuente)
            r.font.size = Pt(sz)
            r.bold = negrita
            r.font.color.rgb = color
            if idx == len(activas) - 1:
                _borde_inferior(p)

    # Título principal
    titulo = (m.get("titulo") or "").strip()
    if titulo:
        pt = doc.add_paragraph()
        pt.alignment = WD_ALIGN_PARAGRAPH.CENTER
        pt.paragraph_format.space_before = Pt(pt_sb_pos if membrete == "texto" else 12)
        pt.paragraph_format.space_after = Pt(18)
        rt = pt.add_run(titulo)
        _aplicar_fuente_run(rt, fuente)
        rt.font.size = Pt(tam_titulo)
        rt.bold = fmt["titulo_negrita"]
        rt.italic = fmt["titulo_cursiva"]
        rt.underline = fmt["titulo_subrayado"]

    # Párrafos del cuerpo (separados por renglón vacío, con soporte **negrita**, *cursiva*, __subrayado__)
    cuerpo = (m.get("cuerpo") or "").replace("\r\n", "\n").strip()
    bloques = [b.strip() for b in cuerpo.split("\n\n") if b.strip()]
    for idx_b, bloque in enumerate(bloques):
        p = doc.add_paragraph()
        p.alignment = alineacion_wd
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(pt_after_ult if idx_b == len(bloques) - 1 else 12)
        p.paragraph_format.line_spacing = interlineado
        p.paragraph_format.first_line_indent = Cm(0.0 if fmt["alineacion"] == "centrado" else 1.0)
        lineas_b = [ln.strip() for ln in bloque.split("\n")]
        for idx_l, ln in enumerate(lineas_b):
            if idx_l > 0:
                p.add_run().add_break()
            segmentos = parsear_formato_inline(ln)
            if not segmentos:
                continue
            for seg_txt, seg_b, seg_i, seg_u in segmentos:
                r = p.add_run(seg_txt)
                _aplicar_fuente_run(r, fuente)
                r.font.size = Pt(tam_cuerpo)
                if seg_b:
                    r.bold = True
                if seg_i:
                    r.italic = True
                if seg_u:
                    r.underline = True

    # Espacio + Bloque inferior 1x2 invisible: izquierda {{ sello }}, derecha {{ firma }} + pie
    p_esp_firma = doc.add_paragraph()
    p_esp_firma.paragraph_format.space_before = Pt(pt_antes_firma)
    p_esp_firma.paragraph_format.space_after = Pt(0)
    p_esp_firma.paragraph_format.line_spacing = Pt(2)

    tbl_pie = doc.add_table(rows=1, cols=2)
    configurar_tabla_sello_firma(tbl_pie, ancho_util_seccion_cm(doc.sections[0]))

    cel_sello = tbl_pie.cell(0, 0)
    p_sello = cel_sello.paragraphs[0]
    p_sello.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p_sello.paragraph_format.space_before = Pt(0)
    p_sello.paragraph_format.space_after = Pt(0)
    p_sello.paragraph_format.left_indent = Cm(0.4)
    rs = p_sello.add_run("{{ sello }}")
    _aplicar_fuente_run(rs, fuente)
    rs.font.size = Pt(max(10, tam_cuerpo - 1))

    cel_firma = tbl_pie.cell(0, 1)
    p_firma = cel_firma.paragraphs[0]
    p_firma.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p_firma.paragraph_format.space_before = Pt(0)
    p_firma.paragraph_format.space_after = Pt(4)
    p_firma.paragraph_format.right_indent = Cm(0.4)
    rf = p_firma.add_run("{{ firma }}")
    _aplicar_fuente_run(rf, fuente)
    rf.font.size = Pt(max(10, tam_cuerpo - 1))

    pie = (m.get("pie_firma") or "").strip()
    if pie:
        if pie != "{{ pie_firma }}":
            p_lin = cel_firma.add_paragraph()
            p_lin.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            p_lin.paragraph_format.space_before = Pt(2)
            p_lin.paragraph_format.space_after = Pt(2)
            p_lin.paragraph_format.right_indent = Cm(0.4)
            rl = p_lin.add_run("_______________________________")
            _aplicar_fuente_run(rl, fuente)
            rl.font.size = Pt(10.5)

        p_pie = cel_firma.add_paragraph()
        p_pie.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        p_pie.paragraph_format.space_before = Pt(0)
        p_pie.paragraph_format.space_after = Pt(0)
        p_pie.paragraph_format.right_indent = Cm(0.4)
        rp = p_pie.add_run(pie)
        _aplicar_fuente_run(rp, fuente)
        rp.font.size = Pt(max(10.5, tam_cuerpo - 1) if pie == "{{ pie_firma }}" else 10.5)
        if pie == "{{ pie_firma }}":
            rp.bold = True
        else:
            rp.italic = True

    os.makedirs(os.path.dirname(os.path.abspath(salida)), exist_ok=True)
    doc.save(salida)

    meta_limpia = {
        "uso": m.get("uso", "jornada"),
        "formato": m.get("formato", "institucional"),
        "titulo": titulo,
        "membrete": membrete,
        "membrete_l1": m.get("membrete_l1", ""),
        "membrete_l2": m.get("membrete_l2", ""),
        "membrete_l3": m.get("membrete_l3", ""),
        "cuerpo": cuerpo,
        "pie_firma": pie,
        **fmt,
    }
    with open(ruta_meta(salida), "w", encoding="utf-8") as f:
        json.dump(meta_limpia, f, ensure_ascii=False, indent=2)
    return salida


def _tiene_borde_inferior(parrafo) -> bool:
    p_pr = parrafo._p.find(qn("w:pPr"))
    if p_pr is None:
        return False
    pbdr = p_pr.find(qn("w:pBdr"))
    return pbdr is not None and pbdr.find(qn("w:bottom")) is not None


def _tiene_imagen(parrafo) -> bool:
    el = parrafo._p
    return (
        next(el.iter(qn("w:drawing")), None) is not None
        or next(el.iter(qn("w:pict")), None) is not None
    )


def _es_tabla_bloque_firma(tbl) -> bool:
    """True si la tabla corresponde al bloque inferior invisible 1x2 de sello (izq.) y firma (der.)."""
    if len(tbl.rows) != 1 or len(tbl.columns) != 2:
        return False
    cel_der = tbl.cell(0, 1)
    return any(p.alignment == WD_ALIGN_PARAGRAPH.RIGHT for p in cel_der.paragraphs)


def _buscar_tabla_firma_final(doc: Document):
    """Devuelve (tabla_firma, elemento_parrafo_espaciador_previo_o_None) si el documento
    termina en una tabla 1x2 de sello/firma."""
    if not doc.tables:
        return None, None
    body = doc.element.body
    hijos = [h for h in body if h.tag != qn("w:sectPr")]
    # Ignorar párrafos vacíos finales (p.ej. el mínimo que agrega Word tras una tabla)
    idx_ult = len(hijos) - 1
    while idx_ult >= 0 and hijos[idx_ult].tag == qn("w:p"):
        el = hijos[idx_ult]
        txt = "".join(t.text for t in el.iter(qn("w:t")) if t.text).strip()
        tiene_img = (
            next(el.iter(qn("w:drawing")), None) is not None
            or next(el.iter(qn("w:pict")), None) is not None
        )
        if txt or tiene_img:
            break
        idx_ult -= 1
    if idx_ult < 0 or hijos[idx_ult].tag != qn("w:tbl"):
        return None, None
    tbl_el = hijos[idx_ult]
    tabla = next((t for t in doc.tables if t._tbl is tbl_el), None)
    if tabla is None or not _es_tabla_bloque_firma(tabla):
        return None, None
    esp_el = None
    if idx_ult - 1 >= 0 and hijos[idx_ult - 1].tag == qn("w:p"):
        prev = hijos[idx_ult - 1]
        txt = "".join(t.text for t in prev.iter(qn("w:t")) if t.text).strip()
        tiene_img = (
            next(prev.iter(qn("w:drawing")), None) is not None
            or next(prev.iter(qn("w:pict")), None) is not None
        )
        if not txt and not tiene_img:
            esp_el = prev
    return tabla, esp_el


def aplicar_formato_docx(ruta_docx: str, ajustes: dict | None) -> str:
    """Aplica sobrescrituras puntuales de formato sobre un .docx ya generado sin alterar plantillas base."""
    cfg = normalizar_ajustes_formato(ajustes)
    if not cfg:
        return ruta_docx

    doc = Document(ruta_docx)
    parrafos = list(doc.paragraphs)
    tabla_firma, esp_firma_el = _buscar_tabla_firma_final(doc)
    idx_esp_firma = None
    if esp_firma_el is not None:
        for i, p in enumerate(parrafos):
            if p._p is esp_firma_el:
                idx_esp_firma = i
                break

    # Clasificar encabezados de texto, título, cuerpo y bloque de firma al pie
    idx_enc_fin = -1
    for i, p in enumerate(parrafos[:5]):
        if _tiene_borde_inferior(p):
            idx_enc_fin = i
            break

    inicio_contenido = idx_enc_fin + 1
    idx_titulo = None
    for i in range(inicio_contenido, len(parrafos)):
        txt = parrafos[i].text.strip()
        if not txt and not _tiene_imagen(parrafos[i]):
            continue
        if len(txt) <= 80 and (
            parrafos[i].alignment == WD_ALIGN_PARAGRAPH.CENTER or txt.isupper()
        ):
            idx_titulo = i
        break

    # Bloque de firma legado: párrafos finales alineados a la derecha (firma, línea y/o pie)
    firma_indices: set[int] = set()
    if tabla_firma is None:
        for i in range(len(parrafos) - 1, inicio_contenido - 1, -1):
            p = parrafos[i]
            txt = p.text.strip()
            if i == idx_titulo:
                break
            if p.alignment == WD_ALIGN_PARAGRAPH.RIGHT:
                firma_indices.add(i)
            elif not txt and not _tiene_imagen(p) and firma_indices:
                # Párrafo vacío intermedio dentro del bloque de firma
                continue
            elif not txt and not _tiene_imagen(p):
                # Párrafos vacíos al final del archivo
                continue
            else:
                break

    cuerpo_indices: list[int] = []
    for i in range(inicio_contenido, len(parrafos)):
        if i == idx_titulo or i in firma_indices or i == idx_esp_firma:
            continue
        if parrafos[i].text.strip():
            cuerpo_indices.append(i)

    # 1. Tipografía
    if "fuente" in cfg:
        fuente = cfg["fuente"]
        _aplicar_fuente_normal(doc, fuente)
        for p in parrafos:
            for r in p.runs:
                _aplicar_fuente_run(r, fuente)
        for tbl in doc.tables:
            for row in tbl.rows:
                for cel in row.cells:
                    for p in cel.paragraphs:
                        for r in p.runs:
                            _aplicar_fuente_run(r, fuente)

    # 2. Tamaño de texto (cuerpo + título y pie proporcionales)
    if "tamano_cuerpo" in cfg:
        tc = cfg["tamano_cuerpo"]
        tt = min(18, max(14, tc + 4))
        tp = max(10, tc - 1)
        if idx_titulo is not None:
            for r in parrafos[idx_titulo].runs:
                r.font.size = Pt(tt)
        for i in cuerpo_indices:
            for r in parrafos[i].runs:
                r.font.size = Pt(tc)
        for i in sorted(firma_indices):
            for r in parrafos[i].runs:
                if not _tiene_imagen(parrafos[i]) and r.text.strip():
                    r.font.size = Pt(tp)
        if tabla_firma is not None:
            for p in tabla_firma.cell(0, 1).paragraphs:
                if not _tiene_imagen(p):
                    for r in p.runs:
                        if r.text.strip():
                            r.font.size = Pt(tp)

    # 3. Interlineado del cuerpo
    if "interlineado" in cfg:
        il = cfg["interlineado"]
        for i in cuerpo_indices:
            parrafos[i].paragraph_format.line_spacing = il

    # 4. Alineación del cuerpo
    if "alineacion" in cfg:
        al_clave = cfg["alineacion"]
        al_wd = ALINEACION_WD[al_clave]
        for i in cuerpo_indices:
            parrafos[i].alignment = al_wd
            if al_clave == "centrado":
                parrafos[i].paragraph_format.first_line_indent = Cm(0.0)

    # 5. Posición vertical («Bajar texto debajo del membrete»)
    if "posicion_vertical" in cfg:
        cm_extra, pt_sb = POSICION_POR_CLAVE[cfg["posicion_vertical"]]
        sec = doc.sections[0]
        if idx_enc_fin >= 0:
            # Encabezado de texto en el cuerpo: ajustar espacio antes del título/primer bloque
            objetivo = idx_titulo if idx_titulo is not None else (cuerpo_indices[0] if cuerpo_indices else None)
            if objetivo is not None:
                parrafos[objetivo].paragraph_format.space_before = Pt(pt_sb)
        else:
            tiene_hdr, hdr_bot = _altura_encabezado_cm(sec)
            if tiene_hdr:
                sec.top_margin = Cm(max(2.5, hdr_bot + cm_extra))
            else:
                sec.top_margin = Cm(max(2.4, 2.0 + cm_extra))
            if idx_titulo is not None:
                parrafos[idx_titulo].paragraph_format.space_before = Pt(12)

    # 6. Espacio antes de la firma (tabla 1x2 o párrafos legados a la derecha)
    if "espacio_firma" in cfg:
        pt_f, pt_a = ESPACIO_FIRMA_POR_CLAVE[cfg["espacio_firma"]]
        if tabla_firma is not None:
            if idx_esp_firma is not None:
                parrafos[idx_esp_firma].paragraph_format.space_before = Pt(pt_f)
            else:
                p_nuevo = OxmlElement("w:p")
                tabla_firma._tbl.addprevious(p_nuevo)
                p_obj = next((p for p in doc.paragraphs if p._p is p_nuevo), None)
                if p_obj is not None:
                    p_obj.paragraph_format.space_before = Pt(pt_f)
                    p_obj.paragraph_format.space_after = Pt(0)
                    p_obj.paragraph_format.line_spacing = Pt(2)
            if cuerpo_indices:
                parrafos[cuerpo_indices[-1]].paragraph_format.space_after = Pt(pt_a)
        elif firma_indices:
            # Primer párrafo visible del bloque de firma legado
            prim_firma = None
            for i in sorted(firma_indices):
                if parrafos[i].text.strip() or _tiene_imagen(parrafos[i]):
                    prim_firma = i
                    break
            if prim_firma is None:
                prim_firma = min(firma_indices)
            parrafos[prim_firma].paragraph_format.space_before = Pt(pt_f)
            if cuerpo_indices:
                parrafos[cuerpo_indices[-1]].paragraph_format.space_after = Pt(pt_a)

    doc.save(ruta_docx)
    return ruta_docx
