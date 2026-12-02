"""Genera Word y PDF a partir de plantillas .docx con marcadores {{ }}."""
from copy import deepcopy
import datetime
import os
import shutil
import tempfile
from typing import NamedTuple

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Mm, Pt
from jinja2.sandbox import SandboxedEnvironment
from docxtpl import DocxTemplate, InlineImage

from . import word

MESES = ["ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO", "JULIO",
         "AGOSTO", "SEPTIEMBRE", "OCTUBRE", "NOVIEMBRE", "DICIEMBRE"]
ANCHO_FIRMA_MM = 45
ANCHO_SELLO_MM = 38

_DIAS_LETRAS = [
    "cero", "un", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve",
    "diez", "once", "doce", "trece", "catorce", "quince", "dieciséis", "diecisiete",
    "dieciocho", "diecinueve", "veinte", "veintiún", "veintidós", "veintitrés",
    "veinticuatro", "veinticinco", "veintiséis", "veintisiete", "veintiocho",
    "veintinueve", "treinta", "treinta y un",
]
_DECENAS = ["", "", "veinte", "treinta", "cuarenta", "cincuenta",
            "sesenta", "setenta", "ochenta", "noventa"]
_UNIDADES_ANIO = [
    "", "uno", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve",
    "diez", "once", "doce", "trece", "catorce", "quince", "dieciséis", "diecisiete",
    "dieciocho", "diecinueve", "veinte", "veintiuno", "veintidós", "veintitrés",
    "veinticuatro", "veinticinco", "veintiséis", "veintisiete", "veintiocho", "veintinueve",
]


def fecha_en_letras(fecha: datetime.date) -> str:
    """'a los veinticinco días del mes de noviembre del año dos mil veintiséis'."""
    mes = MESES[fecha.month - 1].lower()
    if 2000 <= fecha.year <= 2099:
        resto = fecha.year - 2000
        if resto == 0:
            anio_txt = "dos mil"
        elif resto < 30:
            anio_txt = f"dos mil {_UNIDADES_ANIO[resto]}"
        else:
            d, r = divmod(resto, 10)
            anio_txt = f"dos mil {_DECENAS[d]} y {_UNIDADES_ANIO[r]}" if r else f"dos mil {_DECENAS[d]}"
    else:
        anio_txt = str(fecha.year)
    if fecha.day == 1:
        return f"al primer día del mes de {mes} del año {anio_txt}"
    return f"a los {_DIAS_LETRAS[fecha.day]} días del mes de {mes} del año {anio_txt}"


def tratamiento_con_articulo(tratamiento: str | None) -> str:
    t = (tratamiento or "").strip()
    if not t:
        return "el/la docente"
    low = t.lower()
    if low.startswith(("sra", "srta", "profesora", "prof.a", "lic.a", "dra")):
        return f"la {t}"
    if low.startswith(("sr", "prof", "lic", "ing", "dr")):
        return f"el {t}"
    return t


def nombre_tipo_titulo(texto: str | None) -> str:
    """Convierte nombres en MAYÚSCULAS a Tipo Título; si ya tienen minúsculas los respeta."""
    s = (texto or "").strip()
    if not s or s != s.upper():
        return s
    minus = {"de", "del", "la", "las", "los", "y", "e"}
    partes = s.lower().split()
    return " ".join(w if (i > 0 and w in minus) else w.capitalize() for i, w in enumerate(partes))


def _formatear_dni(dni: str | None) -> str:
    if not dni:
        return ""
    return f"{int(dni):,}".replace(",", ".") if dni.isdigit() else dni


def _jornada(titulo: str) -> str:
    t = titulo.strip().upper()
    return t if t.startswith(("DE LA ", "DEL ")) else f"DE LA {t}"


def contexto(docente, institucion, evento, fecha: datetime.date,
             turno: str | None = None, texto_laboral: str = "",
             destinatario: str = "quien corresponda",
             pie_firma: str | None = "Dirección de Educación Secundaria",
             localidad: str = "Villa Ballester") -> dict:
    """Valores para los marcadores. `evento` puede ser None (libro, listas, constancia laboral)."""
    trat = (docente["tratamiento"] or "").strip() if "tratamiento" in docente.keys() else ""
    pie_limpio = "Dirección de Educación Secundaria" if pie_firma is None else pie_firma.strip()
    return {
        "nombre_completo": f"{docente['apellido']}, {docente['nombre']}".upper(),
        "apellido": docente["apellido"], "nombre": docente["nombre"],
        "tratamiento": trat or "Prof.",
        "tratamiento_art": tratamiento_con_articulo(trat),
        "dni": _formatear_dni(docente["dni"]),
        "cargo": docente["cargo"] or "", "turno": turno or docente["turno"] or "",
        "cohorte": docente["cohorte"] or "",
        "escuela": institucion["escuela"], "cue": institucion["cue"],
        "diegep": institucion["diegep"] if "diegep" in institucion.keys() else "",
        "distrito": institucion["distrito"], "region": institucion["region"],
        "nivel": institucion["nivel"],
        "dia": str(fecha.day), "mes": MESES[fecha.month - 1], "anio": str(fecha.year),
        "fecha_en_letras": fecha_en_letras(fecha),
        "jornada": _jornada(evento["titulo"]) if evento else "",
        "horas": str(evento["horas"]) if evento else "",
        "texto_laboral": texto_laboral,
        "localidad": (localidad or "").strip() or "Villa Ballester",
        "destinatario": destinatario or "quien corresponda",
        "pie_firma": pie_limpio,
    }


def _inyectar_sello_en_plantilla_legada(ruta_docx: str, ruta_sello: str) -> None:
    """Retrocompatibilidad: si una plantilla vieja o subida a mano no tiene el marcador
    `{{ sello }}`, envuelve el bloque final de firma (párrafos a la derecha) en una tabla
    invisible 1x2 con el sello a la izquierda y la firma/pie intactos a la derecha."""
    from . import plantillas_editor

    doc = Document(ruta_docx)
    parrafos = list(doc.paragraphs)

    # Identificar párrafos finales alineados a la derecha (firma / línea / pie)
    bloque_indices: list[int] = []
    for i in range(len(parrafos) - 1, -1, -1):
        p = parrafos[i]
        txt = p.text.strip()
        tiene_img = (
            next(p._p.iter(qn("w:drawing")), None) is not None
            or next(p._p.iter(qn("w:pict")), None) is not None
        )
        if p.alignment == WD_ALIGN_PARAGRAPH.RIGHT:
            bloque_indices.append(i)
        elif not txt and not tiene_img and bloque_indices:
            bloque_indices.append(i)
        elif not txt and not tiene_img:
            continue
        else:
            break
    bloque_indices.reverse()
    # Quitar vacíos iniciales antes del primer párrafo real del bloque
    while bloque_indices:
        p0 = parrafos[bloque_indices[0]]
        if (
            p0.text.strip()
            or next(p0._p.iter(qn("w:drawing")), None) is not None
            or next(p0._p.iter(qn("w:pict")), None) is not None
        ):
            break
        bloque_indices.pop(0)

    ancho_cm = plantillas_editor.ancho_util_seccion_cm(doc.sections[0])
    p_esp = doc.add_paragraph()
    p_esp.paragraph_format.space_after = Pt(0)
    p_esp.paragraph_format.line_spacing = Pt(2)

    tbl = doc.add_table(rows=1, cols=2)
    plantillas_editor.configurar_tabla_sello_firma(tbl, ancho_cm)

    cel_izq = tbl.cell(0, 0)
    p_sello = cel_izq.paragraphs[0]
    p_sello.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p_sello.paragraph_format.space_before = Pt(0)
    p_sello.paragraph_format.space_after = Pt(0)
    p_sello.paragraph_format.left_indent = Cm(0.4)
    p_sello.add_run().add_picture(ruta_sello, width=Mm(ANCHO_SELLO_MM))

    cel_der = tbl.cell(0, 1)
    if bloque_indices:
        primero = parrafos[bloque_indices[0]]
        sb_orig = primero.paragraph_format.space_before
        p_esp.paragraph_format.space_before = sb_orig if sb_orig else Pt(24)
        # Ubicar espaciador y tabla exactamente donde comenzaba el bloque de firma
        primero._p.addprevious(p_esp._p)
        primero._p.addprevious(tbl._tbl)

        p_placeholder = cel_der.paragraphs[0]._p
        for idx_pos, idx_p in enumerate(bloque_indices):
            p_mov = parrafos[idx_p]
            if idx_pos == 0:
                p_mov.paragraph_format.space_before = Pt(0)
            cel_der._tc.append(p_mov._p)
        cel_der._tc.remove(p_placeholder)
    else:
        p_esp.paragraph_format.space_before = Pt(24)
        p_der = cel_der.paragraphs[0]
        p_der.alignment = WD_ALIGN_PARAGRAPH.RIGHT

    doc.save(ruta_docx)


def generar(plantilla: str, contexto: dict, salida: str,
            firma: str | None = None,
            ajustes_formato: dict | None = None,
            sello: str | None = None) -> str:
    doc = DocxTemplate(plantilla)
    env = SandboxedEnvironment()
    tiene_marcador_sello = False
    if sello:
        try:
            vars_tpl = doc.get_undeclared_template_variables(jinja_env=env)
            tiene_marcador_sello = "sello" in vars_tpl
        except Exception:  # noqa: BLE001
            tiene_marcador_sello = False
    datos = dict(contexto)
    datos["firma"] = (InlineImage(doc, firma, width=Mm(ANCHO_FIRMA_MM))
                      if firma else "")
    datos["sello"] = (InlineImage(doc, sello, width=Mm(ANCHO_SELLO_MM))
                      if sello else "")
    # entorno aislado: una plantilla subida no puede ejecutar código
    doc.render(datos, jinja_env=env, autoescape=True)
    os.makedirs(os.path.dirname(os.path.abspath(salida)), exist_ok=True)
    doc.save(salida)
    if sello and not tiene_marcador_sello:
        _inyectar_sello_en_plantilla_legada(salida, sello)
    if ajustes_formato:
        from . import plantillas_editor
        plantillas_editor.aplicar_formato_docx(salida, ajustes_formato)
    return salida


def a_pdf(docx: str, sesion=None) -> str:
    """Convierte con Word (instalado en todas las PCs de la escuela)."""
    pdf = os.path.splitext(os.path.abspath(docx))[0] + ".pdf"
    if sesion is not None:
        return sesion.exportar_pdf(docx, pdf)
    word.con_documento(docx, lambda d: d.ExportAsFixedFormat(pdf, 17))  # wdExportFormatPDF
    return pdf


def _es_parrafo_vacio(el) -> bool:
    if el.tag != qn("w:p"):
        return False
    if any(el.iter(qn("w:drawing"))) or any(el.iter(qn("w:pict"))) or any(el.iter(qn("w:br"))):
        return False
    texto = "".join(t.text for t in el.iter(qn("w:t")) if t.text)
    return texto.strip() == ""


def _parrafo_salto_pagina() -> OxmlElement:
    """Salto de página compacto (1pt) para que una tabla de página completa no genere hoja en blanco."""
    p = OxmlElement("w:p")
    p_pr = OxmlElement("w:pPr")
    sp = OxmlElement("w:spacing")
    sp.set(qn("w:before"), "0")
    sp.set(qn("w:after"), "0")
    sp.set(qn("w:line"), "20")
    sp.set(qn("w:lineRule"), "exact")
    p_pr.append(sp)
    r_pr = OxmlElement("w:rPr")
    sz = OxmlElement("w:sz")
    sz.set(qn("w:val"), "2")
    r_pr.append(sz)
    p_pr.append(r_pr)
    p.append(p_pr)
    r = OxmlElement("w:r")
    br = OxmlElement("w:br")
    br.set(qn("w:type"), "page")
    r.append(br)
    p.append(r)
    return p


def combinar_docx(rutas: list[str], salida: str) -> str:
    """Une varios archivos .docx de la misma plantilla en uno solo (un documento por página),
    preservando tablas, cuadros de texto flotantes, encabezados e imágenes sin duplicar media."""
    if not rutas:
        raise ValueError("No hay documentos para combinar.")
    os.makedirs(os.path.dirname(os.path.abspath(salida)), exist_ok=True)
    if len(rutas) == 1:
        shutil.copyfile(rutas[0], salida)
        return salida

    base = Document(rutas[0])
    body_base = base.element.body
    sect_pr = body_base.find(qn("w:sectPr"))

    # IDs únicos para wp:docPr y pic:cNvPr (evita aviso de archivo dañado en Word)
    max_id = 1
    for el in body_base.iter():
        if el.tag.endswith(("}docPr", "}cNvPr")):
            val = el.get("id")
            if val and val.isdigit():
                max_id = max(max_id, int(val))

    # Deduplicar imágenes incrustadas (ej. la misma firma en 40 páginas)
    media_por_blob: dict[bytes, str] = {}
    for rid, rel in base.part.rels.items():
        if "image" in rel.reltype and not rel.is_external:
            media_por_blob[rel.target_part.blob] = rid

    r_embed = qn("r:embed")
    r_id = qn("r:id")

    for ruta in rutas[1:]:
        otro = Document(ruta)
        remap: dict[str, str] = {}
        for rid, rel in otro.part.rels.items():
            if "image" in rel.reltype and not rel.is_external:
                blob = rel.target_part.blob
                if blob in media_por_blob:
                    remap[rid] = media_por_blob[blob]
                else:
                    nuevo_rid = base.part.relate_to(rel.target_part, rel.reltype)
                    media_por_blob[blob] = nuevo_rid
                    remap[rid] = nuevo_rid

        # Quitar párrafos vacíos al final de la hoja anterior (evita páginas en blanco tras tablas llenas)
        prev = sect_pr.getprevious() if sect_pr is not None else (body_base[-1] if len(body_base) else None)
        while prev is not None and _es_parrafo_vacio(prev):
            ant = prev.getprevious()
            body_base.remove(prev)
            prev = ant

        # Salto de página limpio antes del siguiente docente
        p_br = _parrafo_salto_pagina()
        if sect_pr is not None:
            sect_pr.addprevious(p_br)
        else:
            body_base.append(p_br)

        hijos_otro = [h for h in otro.element.body if h.tag != qn("w:sectPr")]
        while len(hijos_otro) > 1 and _es_parrafo_vacio(hijos_otro[-1]):
            hijos_otro.pop()

        for hijo in hijos_otro:
            copia = deepcopy(hijo)
            for el in copia.iter():
                if el.tag.endswith(("}docPr", "}cNvPr")) and el.get("id"):
                    max_id += 1
                    el.set("id", str(max_id))
                for attr in (r_embed, r_id):
                    viejo = el.get(attr)
                    if viejo and viejo in remap:
                        el.set(attr, remap[viejo])
            if sect_pr is not None:
                sect_pr.addprevious(copia)
            else:
                body_base.append(copia)

    # Si el documento termina en una tabla, Word requiere un párrafo mínimo antes de sectPr
    ultimo = sect_pr.getprevious() if sect_pr is not None else (body_base[-1] if len(body_base) else None)
    if ultimo is not None and ultimo.tag == qn("w:tbl"):
        p_fin = OxmlElement("w:p")
        p_pr = OxmlElement("w:pPr")
        sp = OxmlElement("w:spacing")
        sp.set(qn("w:before"), "0")
        sp.set(qn("w:after"), "0")
        sp.set(qn("w:line"), "20")
        sp.set(qn("w:lineRule"), "exact")
        p_pr.append(sp)
        p_fin.append(p_pr)
        if sect_pr is not None:
            sect_pr.addprevious(p_fin)
        else:
            body_base.append(p_fin)

    base.save(salida)
    return salida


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
         al_generar=None, combinado: bool = False,
         nombre_combinado: str | None = None,
         ajustes_formato: dict | None = None,
         sello: str | None = None) -> ResultadoLote:
    """Genera documentos para cada docente de `filas`.
    - Con `combinado=False`: un archivo por docente en `carpeta`.
    - Con `combinado=True`: une todos los docentes en un solo archivo (un docente por página),
      evitando llenar la carpeta de archivos sueltos y acelerando la conversión a PDF.
    Si uno falla se informa y el lote sigue. `formato`: docx, pdf o ambos."""
    generados, fallidos, usados = [], [], set()
    filas = list(filas)
    if not filas:
        return ResultadoLote(generados, fallidos)

    with tempfile.TemporaryDirectory() as tmp:
        if combinado:
            parciales: list[tuple[object, str]] = []
            for n, d in enumerate(filas, 1):
                if cancelado and cancelado():
                    break
                base = nombre_archivo(d["apellido"], d["nombre"])
                try:
                    kwargs_gen = {}
                    if ajustes_formato:
                        kwargs_gen["ajustes_formato"] = ajustes_formato
                    if sello:
                        kwargs_gen["sello"] = sello
                    local = generar(
                        plantilla, contexto_de(d),
                        os.path.join(tmp, f"{n:04d}_{base}.docx"), firma,
                        **kwargs_gen,
                    )
                    parciales.append((d, local))
                except Exception as e:  # noqa: BLE001
                    fallidos.append(f"{base}: {e}")
                if progreso:
                    progreso(n, len(filas), base)

            if parciales:
                if len(parciales) == 1 and not nombre_combinado:
                    titulo_out = nombre_archivo(parciales[0][0]["apellido"], parciales[0][0]["nombre"])
                else:
                    titulo_out = nombre_combinado or "Documentos combinados"
                titulo_out = "".join(
                    c for c in titulo_out if c not in ({chr(x) for x in range(32)} | set('\\/:*?"<>|'))
                ).strip(" .") or "Documentos combinados"
                docx_comb = combinar_docx([p for _, p in parciales],
                                          os.path.join(tmp, titulo_out + ".docx"))
                finales = [docx_comb]
                if formato != "docx":
                    try:
                        pdf = a_pdf(docx_comb)
                        finales = [pdf] if formato == "pdf" else [docx_comb, pdf]
                    except Exception as e:  # noqa: BLE001 - queda el Word
                        fallidos.append(f"{titulo_out} (PDF): {e}")
                os.makedirs(carpeta, exist_ok=True)
                for f in finales:
                    destino = os.path.join(carpeta, os.path.basename(f))
                    shutil.copyfile(f, destino)
                    generados.append(destino)
                if al_generar:
                    for d, _ in parciales:
                        al_generar(d)
            return ResultadoLote(generados, fallidos)

        # Modo individual: reutiliza una única sesión de Word si hay conversión a PDF
        usa_pdf = formato != "docx"
        with word.SesionWord() as sesion:
            for n, d in enumerate(filas, 1):
                if cancelado and cancelado():
                    break
                base = nombre_archivo(d["apellido"], d["nombre"])
                nombre = base
                if nombre.lower() in usados:  # homónimos: se distinguen por el id
                    nombre = f"{base} ({d['id']})"
                usados.add(nombre.lower())
                try:
                    kwargs_gen = {}
                    if ajustes_formato:
                        kwargs_gen["ajustes_formato"] = ajustes_formato
                    if sello:
                        kwargs_gen["sello"] = sello
                    local = generar(
                        plantilla, contexto_de(d),
                        os.path.join(tmp, nombre + ".docx"), firma,
                        **kwargs_gen,
                    )
                    finales = [local]
                    if usa_pdf:
                        try:
                            pdf = a_pdf(local, sesion=sesion)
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
