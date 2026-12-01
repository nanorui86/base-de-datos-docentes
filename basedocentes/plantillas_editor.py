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

MEMBRETE_ID_RE = re.compile(r"^propio_[0-9a-f]{8}$")
MEMBRETE_IMG_RE = re.compile(r"^(propio_[0-9a-f]{8})_(header|footer)$")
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


def leer_meta(ruta_docx: str) -> dict | None:
    """Si la plantilla fue creada con el editor visual, devuelve sus campos editables."""
    meta = ruta_meta(ruta_docx)
    if not os.path.exists(meta):
        return None
    try:
        with open(meta, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return {**PRESET_LABORAL, **data}
    except (OSError, ValueError):
        return None
    return None


def _limpiar_cuerpo(doc: Document) -> None:
    """Borra los párrafos y tablas del cuerpo preservando sectPr (márgenes, header y footer)."""
    body = doc.element.body
    for hijo in list(body):
        if hijo.tag != qn("w:sectPr"):
            body.remove(hijo)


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
    m = {**PRESET_LABORAL, **(modelo or {})}
    membrete = (m.get("membrete") or "holters").strip()
    mem_propio = obtener_membrete_propio(carpeta_plantillas, membrete)
    claves_fijas = {k for k, _ in MEMBRETES}
    if mem_propio is None and membrete not in claves_fijas:
        membrete = "holters"

    base_holters = DIR_BASE / "constancia_laboral.docx"
    base_pnfp = DIR_BASE / "constancia_jornada.docx"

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
        top_cm = 2.5
        if mem_propio["header_path"]:
            h_hdr = _insertar_imagen_en_parte(sec.header, mem_propio["header_path"], ancho_util, 3.6)
            top_cm = max(2.5, 1.0 + h_hdr + 0.4)
        bot_cm = 2.3
        if mem_propio["footer_path"]:
            h_ftr = _insertar_imagen_en_parte(sec.footer, mem_propio["footer_path"], ancho_util, 2.2)
            bot_cm = max(2.3, 1.0 + h_ftr + 0.4)
        sec.top_margin = Cm(top_cm)
        sec.bottom_margin = Cm(bot_cm)
    elif membrete == "holters" and base_holters.exists():
        doc = Document(str(base_holters))
        _limpiar_cuerpo(doc)
    elif membrete == "pnfp" and base_pnfp.exists():
        doc = Document(str(base_pnfp))
        _limpiar_cuerpo(doc)
        sec = doc.sections[0]
        sec.top_margin = Cm(3.2)
        sec.bottom_margin = Cm(2.0)
        sec.left_margin = Cm(2.5)
        sec.right_margin = Cm(2.5)
    else:
        doc = Document()
        sec = doc.sections[0]
        sec.page_width = Cm(21.0)
        sec.page_height = Cm(29.7)
        sec.top_margin = Cm(2.4)
        sec.bottom_margin = Cm(2.2)
        sec.left_margin = Cm(2.5)
        sec.right_margin = Cm(2.5)

    fuente = "Times New Roman"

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
            r.font.name = fuente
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
        pt.paragraph_format.space_before = Pt(14 if (membrete in ("holters", "pnfp") or mem_propio is not None) else 8)
        pt.paragraph_format.space_after = Pt(18)
        rt = pt.add_run(titulo)
        rt.font.name = fuente
        rt.font.size = Pt(15)
        rt.bold = True
        rt.underline = True

    # Párrafos del cuerpo (separados por renglón vacío)
    cuerpo = (m.get("cuerpo") or "").replace("\r\n", "\n").strip()
    bloques = [b.strip() for b in cuerpo.split("\n\n") if b.strip()]
    for bloque in bloques:
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(11)
        p.paragraph_format.line_spacing = 1.45
        p.paragraph_format.first_line_indent = Cm(1.0)
        lineas_b = [ln.strip() for ln in bloque.split("\n")]
        for idx_l, ln in enumerate(lineas_b):
            if idx_l > 0:
                p.add_run().add_break()
            r = p.add_run(ln)
            r.font.name = fuente
            r.font.size = Pt(12)

    # Espacio + Firma (imagen opcional {{ firma }}) + Pie de firma
    p_firma = doc.add_paragraph()
    p_firma.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p_firma.paragraph_format.space_before = Pt(28)
    p_firma.paragraph_format.space_after = Pt(4)
    p_firma.paragraph_format.right_indent = Cm(0.8)
    rf = p_firma.add_run("{{ firma }}")
    rf.font.name = fuente
    rf.font.size = Pt(11)

    pie = (m.get("pie_firma") or "").strip()
    if pie:
        if pie != "{{ pie_firma }}":
            p_lin = doc.add_paragraph()
            p_lin.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            p_lin.paragraph_format.space_before = Pt(2)
            p_lin.paragraph_format.space_after = Pt(2)
            p_lin.paragraph_format.right_indent = Cm(0.6)
            rl = p_lin.add_run("_______________________________")
            rl.font.name = fuente
            rl.font.size = Pt(10.5)

        p_pie = doc.add_paragraph()
        p_pie.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        p_pie.paragraph_format.space_before = Pt(0)
        p_pie.paragraph_format.space_after = Pt(0)
        p_pie.paragraph_format.right_indent = Cm(0.6)
        rp = p_pie.add_run(pie)
        rp.font.name = fuente
        rp.font.size = Pt(10.5 if pie != "{{ pie_firma }}" else 12)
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
    }
    with open(ruta_meta(salida), "w", encoding="utf-8") as f:
        json.dump(meta_limpia, f, ensure_ascii=False, indent=2)
    return salida
