"""Editor visual de plantillas de constancias: construye archivos .docx reales con
marcadores {{ ... }} de docxtpl y guarda metadatos .json editables junto al archivo."""
import json
import os
import zipfile
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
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

PRESET_LABORAL = {
    "uso": "laboral",
    "formato": "institucional",
    "titulo": "CONSTANCIA",
    "membrete": "holters",
    "membrete_l1": "{{ escuela }}",
    "membrete_l2": "DIEGEP {{ diegep }} · CUE {{ cue }} · Distrito {{ distrito }}",
    "membrete_l3": "{{ nivel }}",
    "cuerpo": (
        "Por la presente se deja constancia que {{ tratamiento_art }} {{ nombre_completo }}, "
        "DNI Nº {{ dni }}, {{ texto_laboral }}.\n\n"
        "A pedido del interesado y para ser presentada ante {{ destinatario }}, "
        "se extiende la presente {{ fecha_en_letras }}."
    ),
    "pie_firma": "Dirección de Educación Secundaria",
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


def leer_imagen_membrete(clave: str) -> tuple[bytes, str] | None:
    """Devuelve (bytes, mimetype) de una imagen oficial incrustada en las plantillas base."""
    spec = MEMBRETE_IMAGENES.get(clave)
    if not spec:
        return None
    archivo, interno, mime = spec
    ruta = DIR_BASE / archivo
    if not ruta.exists():
        return None
    with zipfile.ZipFile(ruta) as z:
        try:
            return z.read(interno), mime
        except KeyError:
            return None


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


def construir_docx(modelo: dict, salida: str) -> str:
    """Genera un archivo .docx válido para docxtpl a partir de la definición del editor visual."""
    m = {**PRESET_LABORAL, **(modelo or {})}
    membrete = m.get("membrete", "holters")
    if membrete not in {k for k, _ in MEMBRETES}:
        membrete = "holters"

    base_holters = DIR_BASE / "constancia_laboral.docx"
    base_pnfp = DIR_BASE / "constancia_jornada.docx"

    if membrete == "holters" and base_holters.exists():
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
        pt.paragraph_format.space_before = Pt(14 if membrete in ("holters", "pnfp") else 8)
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
