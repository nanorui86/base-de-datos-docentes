/**
 * Generación e importación de documentos 100% en el navegador (sin Microsoft Word COM):
 * - Constancias .docx reales (membrete PNG/JPG, sello a la izquierda, firma a la derecha)
 * - Constancias PDF / Impresión A4 exacta (@page A4)
 * - Libros de asistencia .docx desde la plantilla oficial con diagonales XML (<w:tr2bl>)
 * - Lista oficial .docx, Tabla con DNI .docx y Lista .xlsx
 * - Horas Planta .xlsx (idéntico al diseño de RR.HH. con colores por grupo y hoja apaisada)
 * - Extracción de imágenes de membrete desde un archivo .docx subido por el usuario
 * - Importación de Horas Planta (.xlsx) y Listas históricas (.xlsx / .docx)
 */
import ExcelJS from 'exceljs';
import { jsPDF } from 'jspdf';
import JSZip from 'jszip';
import {
  AlignmentType,
  BorderStyle,
  Document,
  Footer,
  Header,
  ImageRun,
  Packer,
  Paragraph,
  Table,
  TableCell,
  TableRow,
  TextRun,
  UnderlineType,
  VerticalAlign,
  WidthType,
} from 'docx';
import type {
  DocenteRow,
  HsAnioRow,
  InstitucionRow,
  PlantillaMeta,
} from '../types';
import {
  escaparHtml,
  parsearBloqueCuerpo,
  parsearEstilosLinea,
  reemplazarMarcadores,
  renderLineaHtml,
} from './constancias';
import { formatearDni, sinTildes } from './historial';
import {
  HS_COLUMNAS,
  formatearHoras,
  leerCeldaHoras,
  type FilaHorasComputada,
} from './horas';

// ── HELPERS DE DESCARGA E IMÁGENES ──────────────────────────────────────────

export function descargarBlob(blob: Blob, nombreArchivo: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = nombreArchivo;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 4000);
}

export function nombreArchivoSeguro(nombre: string): string {
  return (nombre || 'documento').replace(/[\\/:*?"<>|]+/g, '').trim() || 'documento';
}

interface ImagenCargada {
  bytes: Uint8Array;
  dataUrl: string;
  type: 'png' | 'jpg';
  width: number;
  height: number;
}

function bytesADataUrl(bytes: Uint8Array, mime: string): string {
  let bin = '';
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) {
    bin += String.fromCharCode(...bytes.subarray(i, i + chunk));
  }
  return `data:${mime};base64,${btoa(bin)}`;
}

function dataUrlABytes(dataUrl: string): Uint8Array {
  const b64 = dataUrl.split(',')[1] || '';
  const bin = atob(b64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

function cargarImagenEnNavegador(blob: Blob): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const objUrl = URL.createObjectURL(blob);
    const img = new Image();
    img.onload = () => {
      URL.revokeObjectURL(objUrl);
      resolve(img);
    };
    img.onerror = (err) => {
      URL.revokeObjectURL(objUrl);
      reject(err);
    };
    img.src = objUrl;
  });
}

async function cargarImagenBytes(url: string): Promise<ImagenCargada | null> {
  if (!url) return null;
  try {
    const absUrl = url.startsWith('data:')
      ? url
      : new URL(url, window.location.origin).href;
    const res = await fetch(absUrl, { mode: 'cors', credentials: 'same-origin' });
    if (!res.ok) return null;
    const blob = await res.blob();
    const mimeRaw = (blob.type || res.headers.get('content-type') || '').toLowerCase();
    const imgEl = await cargarImagenEnNavegador(blob);
    const width = imgEl.naturalWidth || 600;
    const height = imgEl.naturalHeight || 120;

    const esPng = mimeRaw.includes('png') || /\.png(\?|$)/i.test(absUrl);
    const esJpg = mimeRaw.includes('jpeg') || mimeRaw.includes('jpg') || /\.jpe?g(\?|$)/i.test(absUrl);

    if (esPng || esJpg) {
      const buf = await blob.arrayBuffer();
      const bytes = new Uint8Array(buf);
      const mime = esJpg ? 'image/jpeg' : 'image/png';
      return {
        bytes,
        dataUrl: bytesADataUrl(bytes, mime),
        type: esJpg ? 'jpg' : 'png',
        width,
        height,
      };
    }

    // Convertir WebP / otros formatos a PNG real para compatibilidad total con jsPDF, Word e impresión
    const canvas = document.createElement('canvas');
    canvas.width = width;
    canvas.height = height;
    const ctx = canvas.getContext('2d');
    if (!ctx) return null;
    ctx.drawImage(imgEl, 0, 0);
    const dataUrl = canvas.toDataURL('image/png');
    return {
      bytes: dataUrlABytes(dataUrl),
      dataUrl,
      type: 'png',
      width,
      height,
    };
  } catch {
    return null;
  }
}

// ── CONSTANCIA EN WORD (.DOCX) ──────────────────────────────────────────────

export interface ParamsConstanciaDoc {
  meta: Required<PlantillaMeta>;
  ctx: Record<string, string>;
  headerImgUrl?: string;
  footerImgUrl?: string;
  selloImgUrl?: string;
  firmaImgUrl?: string;
  nombreArchivo: string;
}

const ALIGN_MAP = {
  justificado: AlignmentType.JUSTIFIED,
  izquierda: AlignmentType.LEFT,
  centrado: AlignmentType.CENTER,
} as const;

const POS_TWIPS = {
  pegado: 280,
  normal: 720,
  medio: 1400,
  centrado: 2200,
} as const;

const ESP_FIRMA_TWIPS = {
  compacto: 360,
  normal: 720,
  amplio: 1280,
} as const;

export async function generarConstanciaDocx(params: ParamsConstanciaDoc): Promise<Blob> {
  const { meta, ctx } = params;
  const [hdrImg, ftrImg, selloImg, firmaImg] = await Promise.all([
    params.headerImgUrl ? cargarImagenBytes(params.headerImgUrl) : Promise.resolve(null),
    params.footerImgUrl ? cargarImagenBytes(params.footerImgUrl) : Promise.resolve(null),
    params.selloImgUrl ? cargarImagenBytes(params.selloImgUrl) : Promise.resolve(null),
    params.firmaImgUrl ? cargarImagenBytes(params.firmaImgUrl) : Promise.resolve(null),
  ]);

  const fuente = meta.fuente || 'Calibri';
  const tamCuerpoHalfPt = (meta.tamano_cuerpo || 12) * 2;
  const tamTituloHalfPt = (meta.tamano_titulo || 16) * 2;
  const lineSpacing = Math.round((meta.interlineado || 1.35) * 240);
  const align = ALIGN_MAP[meta.alineacion || 'justificado'] || AlignmentType.JUSTIFIED;
  const spaceTop = POS_TWIPS[meta.posicion_vertical || 'normal'] || 720;
  const spaceFirma = ESP_FIRMA_TWIPS[meta.espacio_firma || 'normal'] || 720;

  const headerChildren: Paragraph[] = [];
  if (hdrImg) {
    const w = 610; // ~16.1 cm en 96 dpi
    const h = Math.max(40, Math.round((hdrImg.height / hdrImg.width) * w));
    headerChildren.push(
      new Paragraph({
        alignment: AlignmentType.CENTER,
        children: [
          new ImageRun({
            data: hdrImg.bytes,
            type: hdrImg.type,
            transformation: { width: w, height: h },
          }),
        ],
      })
    );
  } else if (meta.membrete === 'texto') {
    const l1 = reemplazarMarcadores(meta.membrete_l1 || '', ctx);
    const l2 = reemplazarMarcadores(meta.membrete_l2 || '', ctx);
    const l3 = reemplazarMarcadores(meta.membrete_l3 || '', ctx);
    if (l1) {
      headerChildren.push(
        new Paragraph({
          alignment: AlignmentType.CENTER,
          children: [new TextRun({ text: l1, bold: true, font: fuente, size: 24 })],
        })
      );
    }
    if (l2) {
      headerChildren.push(
        new Paragraph({
          alignment: AlignmentType.CENTER,
          children: [new TextRun({ text: l2, font: fuente, size: 18, color: '555555' })],
        })
      );
    }
    if (l3) {
      headerChildren.push(
        new Paragraph({
          alignment: AlignmentType.CENTER,
          children: [new TextRun({ text: l3, font: fuente, size: 18, color: '555555' })],
        })
      );
    }
  }

  const footerChildren: Paragraph[] = [];
  if (ftrImg) {
    const w = 610;
    const h = Math.max(24, Math.round((ftrImg.height / ftrImg.width) * w));
    footerChildren.push(
      new Paragraph({
        alignment: AlignmentType.CENTER,
        children: [
          new ImageRun({
            data: ftrImg.bytes,
            type: ftrImg.type,
            transformation: { width: w, height: h },
          }),
        ],
      })
    );
  }

  const children: Array<Paragraph | Table> = [];
  const tituloFinal = reemplazarMarcadores(meta.titulo || 'CONSTANCIA', ctx);
  if (tituloFinal.trim()) {
    children.push(
      new Paragraph({
        alignment: AlignmentType.CENTER,
        spacing: { before: spaceTop, after: 320 },
        children: [
          new TextRun({
            text: tituloFinal,
            font: fuente,
            size: tamTituloHalfPt,
            bold: meta.titulo_negrita !== false,
            italics: Boolean(meta.titulo_cursiva),
            underline: meta.titulo_subrayado !== false ? { type: UnderlineType.SINGLE } : undefined,
          }),
        ],
      })
    );
  }

  const alignCssBase =
    meta.alineacion === 'izquierda' ? 'left' : meta.alineacion === 'centrado' ? 'center' : 'justify';
  const alignDocxFromCss = {
    justify: AlignmentType.JUSTIFIED,
    left: AlignmentType.LEFT,
    center: AlignmentType.CENTER,
    right: AlignmentType.RIGHT,
  } as const;

  const cuerpoResuelto = reemplazarMarcadores(meta.cuerpo || '', ctx);
  const bloques = cuerpoResuelto.split(/\n{2,}/);
  const noBorderEarly = { style: BorderStyle.NONE, size: 0, color: 'FFFFFF' };
  const cellBordersEarly = {
    top: noBorderEarly,
    bottom: noBorderEarly,
    left: noBorderEarly,
    right: noBorderEarly,
  };

  bloques.forEach((bloque, idx) => {
    const parsed = parsearBloqueCuerpo(bloque, alignCssBase);
    if (parsed.tipo === 'espacio') {
      children.push(new Paragraph({ spacing: { before: 180, after: 180 }, children: [] }));
      return;
    }
    if (parsed.tipo === 'firmas') {
      const pct = Math.floor(100 / parsed.columnas.length);
      children.push(
        new Table({
          width: { size: 100, type: WidthType.PERCENTAGE },
          borders: { ...cellBordersEarly, insideHorizontal: noBorderEarly, insideVertical: noBorderEarly },
          rows: [
            new TableRow({
              children: parsed.columnas.map(
                (col) =>
                  new TableCell({
                    width: { size: pct, type: WidthType.PERCENTAGE },
                    borders: cellBordersEarly,
                    children: [
                      new Paragraph({
                        alignment: AlignmentType.CENTER,
                        spacing: { before: 280, after: 80 },
                        children: parsearEstilosLinea(col).map(
                          (r) =>
                            new TextRun({
                              text: r.texto,
                              font: fuente,
                              size: tamCuerpoHalfPt,
                              bold: r.negrita,
                              italics: r.cursiva,
                              underline: r.subrayado ? { type: UnderlineType.SINGLE } : undefined,
                            })
                        ),
                      }),
                    ],
                  })
              ),
            }),
          ],
        })
      );
      return;
    }

    const lineas = parsed.contenido.split('\n');
    const runs: TextRun[] = [];
    lineas.forEach((ln, li) => {
      if (li > 0) runs.push(new TextRun({ break: 1 }));
      for (const r of parsearEstilosLinea(ln)) {
        runs.push(
          new TextRun({
            text: r.texto,
            font: fuente,
            size: tamCuerpoHalfPt,
            bold: r.negrita,
            italics: r.cursiva,
            underline: r.subrayado ? { type: UnderlineType.SINGLE } : undefined,
          })
        );
      }
    });
    children.push(
      new Paragraph({
        alignment: alignDocxFromCss[parsed.align] || align,
        spacing: {
          before: idx === 0 && !tituloFinal.trim() ? spaceTop : 0,
          after: 220,
          line: lineSpacing,
        },
        children: runs,
      })
    );
  });

  // Bloque inferior invisible: Sello + Firma y pie respetando tamaño y posición
  const pieFinal = reemplazarMarcadores(meta.pie_firma ?? '{{ pie_firma }}', ctx);
  const noBorder = { style: BorderStyle.NONE, size: 0, color: 'FFFFFF' };
  const cellBorders = { top: noBorder, bottom: noBorder, left: noBorder, right: noBorder };
  const selloTam = Number(meta.sello_tamano) || 125;
  const firmaTam = Number(meta.firma_tamano) || 115;
  const selloPos = meta.sello_posicion || 'balanceado';
  const selloDesp = Number(meta.sello_desplazamiento) || 0;

  const selloAlignDocx =
    selloPos === 'izquierda'
      ? AlignmentType.LEFT
      : selloPos === 'juntos_derecha'
        ? AlignmentType.RIGHT
        : AlignmentType.CENTER;

  const selloIndentLeft = selloDesp > 0 ? Math.round(selloDesp * 56.7) : undefined;
  const selloIndentRight = selloDesp < 0 ? Math.round(Math.abs(selloDesp) * 56.7) : undefined;

  const leftCellKids: Paragraph[] = [];
  if (selloImg) {
    const w = Math.max(70, Math.round(140 * (selloTam / 100)));
    const h = Math.max(40, Math.round((selloImg.height / selloImg.width) * w));
    leftCellKids.push(
      new Paragraph({
        alignment: selloAlignDocx,
        indent: selloIndentLeft || selloIndentRight ? { left: selloIndentLeft, right: selloIndentRight } : undefined,
        children: [
          new ImageRun({
            data: selloImg.bytes,
            type: selloImg.type,
            transformation: { width: w, height: h },
          }),
        ],
      })
    );
  } else {
    leftCellKids.push(new Paragraph({ children: [] }));
  }

  const rightCellKids: Paragraph[] = [];
  if (firmaImg) {
    const w = Math.max(80, Math.round(165 * (firmaTam / 100)));
    const h = Math.max(36, Math.round((firmaImg.height / firmaImg.width) * w));
    rightCellKids.push(
      new Paragraph({
        alignment: AlignmentType.CENTER,
        children: [
          new ImageRun({
            data: firmaImg.bytes,
            type: firmaImg.type,
            transformation: { width: w, height: h },
          }),
        ],
      })
    );
  }
  if (pieFinal.trim()) {
    const lineasPie = pieFinal.trim().split(/\r?\n/).map((l) => l.trim());
    rightCellKids.push(
      new Paragraph({
        alignment: AlignmentType.CENTER,
        spacing: { before: firmaImg ? 60 : 280, line: 276 },
        children: [
          new TextRun({ text: '____________________________', font: fuente, size: 18, color: '444444' }),
          ...lineasPie.map((ln) => new TextRun({ break: 1, text: ln, font: fuente, size: 20 })),
        ],
      })
    );
  }
  if (!rightCellKids.length) rightCellKids.push(new Paragraph({ children: [] }));

  const selloCell = new TableCell({
    width: { size: selloPos === 'juntos_derecha' ? 34 : 50, type: WidthType.PERCENTAGE },
    verticalAlign: VerticalAlign.BOTTOM,
    borders: cellBorders,
    children: leftCellKids,
  });
  const firmaCell = new TableCell({
    width: { size: selloPos === 'juntos_derecha' ? 44 : 50, type: WidthType.PERCENTAGE },
    verticalAlign: VerticalAlign.BOTTOM,
    borders: cellBorders,
    children: rightCellKids,
  });

  const rowCells =
    selloPos === 'invertidos'
      ? [firmaCell, selloCell]
      : selloPos === 'juntos_derecha'
        ? [
            new TableCell({
              width: { size: 22, type: WidthType.PERCENTAGE },
              borders: cellBorders,
              children: [new Paragraph({ children: [] })],
            }),
            selloCell,
            firmaCell,
          ]
        : [selloCell, firmaCell];

  children.push(new Paragraph({ spacing: { before: spaceFirma, after: 0 }, children: [] }));
  children.push(
    new Table({
      width: { size: 100, type: WidthType.PERCENTAGE },
      borders: { ...cellBorders, insideHorizontal: noBorder, insideVertical: noBorder },
      rows: [new TableRow({ children: rowCells })],
    })
  );

  const doc = new Document({
    sections: [
      {
        properties: {
          page: {
            size: { width: 11906, height: 16838 }, // A4
            margin: {
              top: hdrImg ? 2000 : 1440,
              bottom: ftrImg ? 1600 : 1200,
              left: 1417,
              right: 1417,
              header: 567,
              footer: 567,
            },
          },
        },
        headers: headerChildren.length ? { default: new Header({ children: headerChildren }) } : undefined,
        footers: footerChildren.length ? { default: new Footer({ children: footerChildren }) } : undefined,
        children,
      },
    ],
  });

  return Packer.toBlob(doc);
}

// ── CONSTANCIA PDF / IMPRESIÓN A4 EXACTA (1 O VARIAS HOJAS) ────────────────

export interface PaginaConstanciaPdf {
  meta: Required<PlantillaMeta>;
  ctx: Record<string, string>;
  headerImgUrl?: string;
  footerImgUrl?: string;
  selloImgUrl?: string;
  firmaImgUrl?: string;
}

const POS_MM = { pegado: 6, normal: 16, medio: 28, centrado: 45 } as const;
const ESP_MM = { compacto: 10, normal: 21, amplio: 38 } as const;

export async function imprimirConstanciasA4(
  paginasInput: PaginaConstanciaPdf[] | (() => Promise<PaginaConstanciaPdf[]>),
  tituloVentana: string
): Promise<void> {
  // Abrir la ventana síncronamente dentro del clic para que el navegador no la bloquee
  const win = window.open('', '_blank', 'width=900,height=780');
  if (!win) {
    alert('Habilitá las ventanas emergentes para imprimir.');
    return;
  }
  win.document.write(
    `<!doctype html><html lang="es"><head><meta charset="utf-8"><title>${escaparHtml(tituloVentana)}</title></head><body style="font-family:system-ui,sans-serif;padding:40px;text-align:center;color:#334155">Preparando constancia con membrete, sello y firma…</body></html>`
  );
  win.document.close();

  const paginas = typeof paginasInput === 'function' ? await paginasInput() : paginasInput;

  // Descargar y embeber TODAS las imágenes en base64 (evita rutas relativas rotas o tokens vencidos en about:blank)
  const urlsUnicas = new Set<string>();
  for (const p of paginas) {
    if (p.headerImgUrl) urlsUnicas.add(p.headerImgUrl);
    if (p.footerImgUrl) urlsUnicas.add(p.footerImgUrl);
    if (p.selloImgUrl) urlsUnicas.add(p.selloImgUrl);
    if (p.firmaImgUrl) urlsUnicas.add(p.firmaImgUrl);
  }
  const mapaDataUrl = new Map<string, string>();
  await Promise.all(
    [...urlsUnicas].map(async (u) => {
      const cargada = await cargarImagenBytes(u);
      if (cargada?.dataUrl) mapaDataUrl.set(u, cargada.dataUrl);
    })
  );
  const imgSrc = (u?: string) => (u ? mapaDataUrl.get(u) || new URL(u, window.location.origin).href : '');

  const hojasHtml = paginas
    .map((p) => {
      const m = p.meta;
      const titulo = reemplazarMarcadores(m.titulo || '', p.ctx);
      const cuerpo = reemplazarMarcadores(m.cuerpo || '', p.ctx);
      const pie = reemplazarMarcadores(m.pie_firma ?? '{{ pie_firma }}', p.ctx);
      const alignCss =
        m.alineacion === 'izquierda' ? 'left' : m.alineacion === 'centrado' ? 'center' : 'justify';
      const padTop = POS_MM[m.posicion_vertical || 'normal'] || 16;
      const gapFirma = ESP_MM[m.espacio_firma || 'normal'] || 21;
      const selloTam = Number(m.sello_tamano) || 125;
      const firmaTam = Number(m.firma_tamano) || 115;
      const selloPos = m.sello_posicion || 'balanceado';
      const selloDespX = Number(m.sello_desplazamiento) || 0;
      const selloDespY = Number(m.sello_desplazamiento_y) || 0;
      const firmaDespX = Number(m.firma_desplazamiento_x) || 0;
      const firmaDespY = Number(m.firma_desplazamiento_y) || 0;
      const selloMaxW = Math.round(38 * (selloTam / 100));
      const selloMaxH = Math.round(32 * (selloTam / 100));
      const firmaMaxW = Math.round(46 * (firmaTam / 100));
      const firmaMaxH = Math.round(22 * (firmaTam / 100));
      const selloImgStyle = `max-width:${selloMaxW}mm;max-height:${selloMaxH}mm;object-fit:contain;${selloDespX || selloDespY ? `transform:translate(${selloDespX}mm,${selloDespY}mm);` : ''}`;
      const firmaImgStyle = `max-width:${firmaMaxW}mm;max-height:${firmaMaxH}mm;object-fit:contain;display:block;margin:0 auto 2mm;`;
      const firmaColStyle = firmaDespX || firmaDespY ? ` style="transform:translate(${firmaDespX}mm,${firmaDespY}mm)"` : '';

      const hdrData = imgSrc(p.headerImgUrl);
      const ftrData = imgSrc(p.footerImgUrl);
      const selloData = imgSrc(p.selloImgUrl);
      const firmaData = imgSrc(p.firmaImgUrl);

      let hdrHtml = '';
      if (hdrData) {
        hdrHtml = `<div class="hdr-img"><img src="${hdrData}" alt="Membrete" /></div>`;
      } else if (m.membrete === 'texto') {
        const l1 = reemplazarMarcadores(m.membrete_l1 || '', p.ctx);
        const l2 = reemplazarMarcadores(m.membrete_l2 || '', p.ctx);
        const l3 = reemplazarMarcadores(m.membrete_l3 || '', p.ctx);
        hdrHtml = `<div class="hdr-txt">
          ${l1 ? `<div class="l1">${escaparHtml(l1)}</div>` : ''}
          ${l2 ? `<div class="l2">${escaparHtml(l2)}</div>` : ''}
          ${l3 ? `<div class="l2">${escaparHtml(l3)}</div>` : ''}
        </div>`;
      }

      const parasHtml = cuerpo
        .split(/\n{2,}/)
        .map((bl) => {
          const parsed = parsearBloqueCuerpo(bl, alignCss);
          if (parsed.tipo === 'espacio') {
            return '<div style="height:9mm"></div>';
          }
          if (parsed.tipo === 'firmas') {
            const cols = parsed.columnas
              .map((c) => `<div style="flex:1;text-align:center">${renderLineaHtml(c)}</div>`)
              .join('');
            return `<div style="display:flex;justify-content:space-around;gap:12mm;margin:10mm 0 3mm">${cols}</div>`;
          }
          return `<p style="text-align:${parsed.align}">${parsed.contenido.split('\n').map(renderLineaHtml).join('<br/>')}</p>`;
        })
        .join('');

      const ftrHtml = ftrData
        ? `<div class="ftr-img"><img src="${ftrData}" alt="Pie" /></div>`
        : '';

      const hayFirmas = Boolean(selloData || firmaData || pie.trim());
      const firmasHtml = hayFirmas
        ? `<div class="firmas pos-${selloPos}" style="margin-top:${gapFirma}mm">
          <div class="sello-col">${selloData ? `<img src="${selloData}" alt="Sello" style="${selloImgStyle}" />` : ''}</div>
          <div class="firma-col"${firmaColStyle}>
            ${firmaData ? `<img src="${firmaData}" alt="Firma" style="${firmaImgStyle}" />` : pie.trim() ? '<div style="height:20mm"></div>' : ''}
            ${pie.trim() ? `<div class="linea-firma">${escaparHtml(pie.trim()).replace(/\r?\n/g, '<br/>')}</div>` : ''}
          </div>
        </div>`
        : '';

      return `<section class="hoja" style="font-family:'${escaparHtml(m.fuente)}',sans-serif;font-size:${m.tamano_cuerpo}pt;line-height:${m.interlineado}">
        ${hdrHtml}
        <div class="contenido" style="margin-top:${padTop}mm;text-align:${alignCss}">
          ${
            titulo.trim()
              ? `<div class="titulo" style="font-size:${m.tamano_titulo}pt;font-weight:${m.titulo_negrita !== false ? '700' : '400'};font-style:${m.titulo_cursiva ? 'italic' : 'normal'};text-decoration:${m.titulo_subrayado !== false ? 'underline' : 'none'}">${escaparHtml(titulo)}</div>`
              : ''
          }
          ${parasHtml}
        </div>
        ${firmasHtml}
        ${ftrHtml}
      </section>`;
    })
    .join('');

  win.document.open();
  win.document.write(`<!doctype html><html lang="es"><head><meta charset="utf-8"><title>${escaparHtml(tituloVentana)}</title>
  <style>
    @page { size: A4 portrait; margin: 0; }
    * { box-sizing: border-box; }
    html, body { margin: 0; padding: 0; background: #e5e7eb; }
    .toolbar { position: sticky; top: 0; background: #0f172a; color: #fff; padding: 10px 18px; display: flex; align-items: center; justify-content: space-between; font-family: system-ui, sans-serif; font-size: 13px; z-index: 10; }
    .toolbar button { background: #3b82f6; color: #fff; border: 0; padding: 7px 14px; border-radius: 7px; font-weight: 700; cursor: pointer; }
    .hoja { width: 210mm; min-height: 297mm; margin: 14px auto; background: #fff; color: #111; padding: 15mm 22mm 14mm; display: flex; flex-direction: column; box-shadow: 0 6px 24px rgba(0,0,0,.18); break-after: page; page-break-after: always; }
    .hoja:last-child { break-after: auto; page-break-after: auto; }
    .hdr-img img { width: 100%; max-height: 36mm; object-fit: contain; display: block; margin: 0 auto; }
    .hdr-txt { text-align: center; border-bottom: 1.5px solid #1e293b; padding-bottom: 6px; }
    .hdr-txt .l1 { font-weight: 700; font-size: 13pt; }
    .hdr-txt .l2 { font-size: 9.5pt; color: #475569; }
    .titulo { text-align: center; margin-bottom: 8mm; }
    .contenido p { margin: 0 0 4.5mm; }
    .firmas { display: flex; align-items: flex-end; justify-content: space-between; gap: 12mm; break-inside: avoid; page-break-inside: avoid; }
    .firmas.pos-balanceado .sello-col { width: 48%; display: flex; justify-content: center; }
    .firmas.pos-izquierda .sello-col { width: 45%; display: flex; justify-content: flex-start; }
    .firmas.pos-juntos_derecha { justify-content: flex-end; gap: 10mm; }
    .firmas.pos-juntos_derecha .sello-col { width: auto; display: flex; justify-content: flex-end; }
    .firmas.pos-juntos_derecha .firma-col { width: 46%; }
    .firmas.pos-invertidos { flex-direction: row-reverse; }
    .firmas.pos-invertidos .sello-col { width: 48%; display: flex; justify-content: center; }
    .firma-col { width: 48%; text-align: center; }
    .linea-firma { border-top: 1px solid #334155; padding-top: 2mm; font-size: 10.5pt; line-height: 1.32; text-align: center; }
    .ftr-img { margin-top: auto; padding-top: 4mm; break-inside: avoid; page-break-inside: avoid; }
    .ftr-img img { width: 100%; max-height: 20mm; object-fit: contain; display: block; margin: 0 auto; }
    @media print {
      html, body { background: #fff; margin: 0; padding: 0; }
      .toolbar { display: none; }
      .hoja { width: 100%; max-width: 210mm; min-height: 98.5vh; margin: 0 auto; padding: 12mm 18mm 10mm; box-shadow: none; }
    }
  </style></head><body>
    <div class="toolbar">
      <span>${escaparHtml(tituloVentana)} · Elegí tu impresora o <strong>Guardar como PDF</strong></span>
      <button onclick="window.print()">Imprimir</button>
    </div>
    ${hojasHtml}
    <script>
      (function(){
        var imgs = Array.prototype.slice.call(document.images || []);
        Promise.all(imgs.map(function(img){
          if (img.decode) return img.decode().catch(function(){});
          return Promise.resolve();
        })).then(function(){
          setTimeout(function(){ window.print(); }, 180);
        });
      })();
    </script>
  </body></html>`);
  win.document.close();
}

// ── DESCARGA DIRECTA DE CONSTANCIA(S) EN PDF VECTORIAL A4 (SIN POPUP) ──────

function sanitizarPdfTexto(s: string): string {
  return String(s || '')
    .replace(/[\u2018\u2019]/g, "'")
    .replace(/[\u201C\u201D]/g, '"')
    .replace(/[\u2013\u2014]/g, '-')
    .replace(/\u2026/g, '...')
    .replace(/\u00A0/g, ' ');
}

function pdfFontFamily(fuente: string): 'helvetica' | 'times' {
  const low = (fuente || '').toLowerCase();
  if (low.includes('times') || low.includes('georgia')) return 'times';
  return 'helvetica';
}

function pdfFontStyle(negrita?: boolean, cursiva?: boolean): 'normal' | 'bold' | 'italic' | 'bolditalic' {
  if (negrita && cursiva) return 'bolditalic';
  if (negrita) return 'bold';
  if (cursiva) return 'italic';
  return 'normal';
}

function ajustarCajaProporcional(
  natW: number,
  natH: number,
  maxW: number,
  maxH: number
): { w: number; h: number } {
  const r = natW > 0 && natH > 0 ? natW / natH : 2;
  let w = maxW;
  let h = w / r;
  if (h > maxH) {
    h = maxH;
    w = h * r;
  }
  return { w, h };
}

interface FragmentoPdf {
  texto: string;
  negrita?: boolean;
  cursiva?: boolean;
  subrayado?: boolean;
  width: number;
}

interface PalabraPdf {
  fragmentos: FragmentoPdf[];
  width: number;
}

function dibujarBloqueEstilizadoPdf(
  doc: jsPDF,
  bloque: string,
  params: {
    x: number;
    y: number;
    maxW: number;
    family: 'helvetica' | 'times';
    fontSizePt: number;
    lineHeightMm: number;
    align: 'justify' | 'left' | 'center' | 'right';
  }
): number {
  const { x, maxW, family, fontSizePt, lineHeightMm, align } = params;
  let y = params.y;
  doc.setFontSize(fontSizePt);
  doc.setTextColor(17, 24, 39);

  const sublineas = bloque.split('\n');
  for (let sIdx = 0; sIdx < sublineas.length; sIdx++) {
    const sublinea = sanitizarPdfTexto(sublineas[sIdx]);
    const runs = parsearEstilosLinea(sublinea);
    const palabras: PalabraPdf[] = [];
    let actualPal: PalabraPdf | null = null;

    // Agrupar fragmentos contiguos sin espacio (ej. "**NOMBRE**,") como una sola palabra indivisible
    for (const r of runs) {
      const style = pdfFontStyle(r.negrita, r.cursiva);
      doc.setFont(family, style);
      const partes = r.texto.split(/(\s+)/);
      for (const p of partes) {
        if (!p) continue;
        if (/^\s+$/.test(p)) {
          if (actualPal) {
            palabras.push(actualPal);
            actualPal = null;
          }
          continue;
        }
        const w = doc.getTextWidth(p);
        const frag: FragmentoPdf = {
          texto: p,
          negrita: r.negrita,
          cursiva: r.cursiva,
          subrayado: r.subrayado,
          width: w,
        };
        if (!actualPal) {
          actualPal = { fragmentos: [frag], width: w };
        } else {
          actualPal.fragmentos.push(frag);
          actualPal.width += w;
        }
      }
    }
    if (actualPal) palabras.push(actualPal);

    if (!palabras.length) {
      y += lineHeightMm;
      continue;
    }

    doc.setFont(family, 'normal');
    const spaceW = doc.getTextWidth(' ');

    // Word wrap por línea
    const lineas: PalabraPdf[][] = [];
    let actual: PalabraPdf[] = [];
    let anchoActual = 0;
    for (const w of palabras) {
      const agregado = actual.length ? spaceW + w.width : w.width;
      if (actual.length && anchoActual + agregado > maxW) {
        lineas.push(actual);
        actual = [w];
        anchoActual = w.width;
      } else {
        actual.push(w);
        anchoActual += agregado;
      }
    }
    if (actual.length) lineas.push(actual);

    for (let li = 0; li < lineas.length; li++) {
      const ln = lineas[li];
      const esUltima = li === lineas.length - 1;
      const sumWords = ln.reduce((acc, p) => acc + p.width, 0);
      const totalNatural = sumWords + spaceW * Math.max(0, ln.length - 1);

      let curX = x;
      let gap = spaceW;
      if (align === 'center') {
        curX = x + Math.max(0, (maxW - totalNatural) / 2);
      } else if (align === 'right') {
        curX = x + Math.max(0, maxW - totalNatural);
      } else if (align === 'justify' && !esUltima && ln.length > 1) {
        gap = (maxW - sumWords) / (ln.length - 1);
        // Evitar espacios exagerados si una línea quedó con solo 2 palabras muy cortas
        if (gap > spaceW * 3.8) gap = spaceW;
      }

      for (let wi = 0; wi < ln.length; wi++) {
        const w = ln[wi];
        let segX = curX;
        for (const frag of w.fragmentos) {
          doc.setFont(family, pdfFontStyle(frag.negrita, frag.cursiva));
          doc.text(frag.texto, segX, y);
          if (frag.subrayado) {
            doc.setDrawColor(17, 24, 39);
            doc.setLineWidth(0.25);
            doc.line(segX, y + 0.7, segX + frag.width, y + 0.7);
          }
          segX += frag.width;
        }
        curX += w.width + gap;
      }
      y += lineHeightMm;
    }
  }

  return y;
}

async function construirConstanciasPdf(paginas: PaginaConstanciaPdf[]): Promise<jsPDF | null> {
  if (!paginas.length) return null;

  // Descargar todas las imágenes únicas en paralelo (con conversión automática PNG/JPG)
  const urlsUnicas = new Set<string>();
  for (const p of paginas) {
    if (p.headerImgUrl) urlsUnicas.add(p.headerImgUrl);
    if (p.footerImgUrl) urlsUnicas.add(p.footerImgUrl);
    if (p.selloImgUrl) urlsUnicas.add(p.selloImgUrl);
    if (p.firmaImgUrl) urlsUnicas.add(p.firmaImgUrl);
  }
  const cacheImg = new Map<string, ImagenCargada>();
  await Promise.all(
    [...urlsUnicas].map(async (u) => {
      const cargada = await cargarImagenBytes(u);
      if (cargada) cacheImg.set(u, cargada);
    })
  );

  const doc = new jsPDF({ orientation: 'portrait', unit: 'mm', format: 'a4' });
  const pageW = 210;
  const pageH = 297;
  const marginX = 18;
  const contentW = pageW - marginX * 2; // 174 mm (alineado con vista previa A4 e impresión)

  paginas.forEach((p, idx) => {
    if (idx > 0) doc.addPage('a4', 'portrait');

    const m = p.meta;
    const family = pdfFontFamily(m.fuente);
    const titulo = sanitizarPdfTexto(reemplazarMarcadores(m.titulo || '', p.ctx));
    const cuerpo = reemplazarMarcadores(m.cuerpo || '', p.ctx);
    const pie = sanitizarPdfTexto(reemplazarMarcadores(m.pie_firma ?? '{{ pie_firma }}', p.ctx)).trim();

    let y = 14;

    // 1. Membrete superior
    const hdrImg = p.headerImgUrl ? cacheImg.get(p.headerImgUrl) : undefined;
    if (hdrImg) {
      const { w, h } = ajustarCajaProporcional(hdrImg.width, hdrImg.height, contentW, 36);
      const imgX = marginX + (contentW - w) / 2;
      doc.addImage(hdrImg.dataUrl, hdrImg.type === 'jpg' ? 'JPEG' : 'PNG', imgX, y, w, h, undefined, 'FAST');
      y += h + 3;
    } else if (m.membrete === 'texto') {
      const l1 = sanitizarPdfTexto(reemplazarMarcadores(m.membrete_l1 || '', p.ctx));
      const l2 = sanitizarPdfTexto(reemplazarMarcadores(m.membrete_l2 || '', p.ctx));
      const l3 = sanitizarPdfTexto(reemplazarMarcadores(m.membrete_l3 || '', p.ctx));
      if (l1) {
        doc.setFont(family, 'bold');
        doc.setFontSize(13);
        doc.setTextColor(17, 24, 39);
        doc.text(l1, pageW / 2, y + 5, { align: 'center' });
        y += 6.5;
      }
      doc.setFont(family, 'normal');
      doc.setFontSize(9.5);
      doc.setTextColor(71, 85, 105);
      if (l2) {
        doc.text(l2, pageW / 2, y + 4, { align: 'center' });
        y += 4.6;
      }
      if (l3) {
        doc.text(l3, pageW / 2, y + 4, { align: 'center' });
        y += 4.6;
      }
      doc.setDrawColor(30, 41, 59);
      doc.setLineWidth(0.45);
      doc.line(marginX, y + 2.5, pageW - marginX, y + 2.5);
      y += 5;
    }

    // 2. Bajar texto bajo membrete
    y += POS_MM[m.posicion_vertical || 'normal'] || 16;

    // 3. Título centrado
    if (titulo.trim()) {
      const tamTit = Number(m.tamano_titulo) || 16;
      const titStyle = pdfFontStyle(m.titulo_negrita !== false, Boolean(m.titulo_cursiva));
      doc.setFont(family, titStyle);
      doc.setFontSize(tamTit);
      doc.setTextColor(17, 24, 39);
      const titTxt = titulo.trim();
      doc.text(titTxt, pageW / 2, y, { align: 'center' });
      if (m.titulo_subrayado !== false) {
        const tw = doc.getTextWidth(titTxt);
        doc.setDrawColor(17, 24, 39);
        doc.setLineWidth(0.35);
        doc.line((pageW - tw) / 2, y + 1.1, (pageW + tw) / 2, y + 1.1);
      }
      y += 10;
    }

    // 4. Cuerpo (párrafos con negrita, cursiva, subrayado y alineación real)
    // Calibri es ~6% más estrecha que Helvetica en PDF estándar; compensamos para calcar saltos de línea
    const tamCuerpoRaw = Number(m.tamano_cuerpo) || 12;
    const tamCuerpo =
      family === 'helvetica' && (m.fuente || '').toLowerCase() === 'calibri'
        ? Number((tamCuerpoRaw * 0.94).toFixed(2))
        : tamCuerpoRaw;
    const inter = Number(m.interlineado) || 1.35;
    const lineHeightMm = tamCuerpoRaw * 0.3528 * inter;
    const alignPdf: 'justify' | 'left' | 'center' =
      m.alineacion === 'izquierda' ? 'left' : m.alineacion === 'centrado' ? 'center' : 'justify';

    const bloques = cuerpo.split(/\n{2,}/);
    for (const bl of bloques) {
      const parsed = parsearBloqueCuerpo(bl, alignPdf);
      if (parsed.tipo === 'espacio') {
        y += 9;
        continue;
      }
      if (parsed.tipo === 'firmas') {
        y += 10;
        doc.setFont(family, 'normal');
        doc.setFontSize(tamCuerpo);
        doc.setTextColor(17, 24, 39);
        const colW = contentW / parsed.columnas.length;
        parsed.columnas.forEach((col, ci) => {
          const cx = marginX + colW * ci + colW / 2;
          doc.text(sanitizarPdfTexto(col.replace(/\*\*|__|\*/g, '')), cx, y, { align: 'center' });
        });
        y += lineHeightMm + 3;
        continue;
      }
      y = dibujarBloqueEstilizadoPdf(doc, parsed.contenido, {
        x: marginX,
        y,
        maxW: contentW,
        family,
        fontSizePt: tamCuerpo,
        lineHeightMm,
        align: parsed.align,
      });
      y += 4.2;
    }

    // 5. Bloque Sello + Firma + Pie multilínea
    const gapFirma = ESP_MM[m.espacio_firma || 'normal'] || 21;
    const selloTam = Number(m.sello_tamano) || 125;
    const firmaTam = Number(m.firma_tamano) || 115;
    const selloPos = m.sello_posicion || 'balanceado';
    const selloDespX = Number(m.sello_desplazamiento) || 0;
    const selloDespY = Number(m.sello_desplazamiento_y) || 0;
    const firmaDespX = Number(m.firma_desplazamiento_x) || 0;
    const firmaDespY = Number(m.firma_desplazamiento_y) || 0;

    const selloImg = p.selloImgUrl ? cacheImg.get(p.selloImgUrl) : undefined;
    const firmaImg = p.firmaImgUrl ? cacheImg.get(p.firmaImgUrl) : undefined;

    const selloBox = selloImg
      ? ajustarCajaProporcional(selloImg.width, selloImg.height, 38 * (selloTam / 100), 32 * (selloTam / 100))
      : { w: 0, h: 0 };
    const firmaBox = firmaImg
      ? ajustarCajaProporcional(firmaImg.width, firmaImg.height, 46 * (firmaTam / 100), 22 * (firmaTam / 100))
      : { w: 0, h: 16 };

    const lineasPie = pie ? pie.split(/\r?\n/).map((l) => l.trim()).filter(Boolean) : [];
    const pieAltura = lineasPie.length ? 3 + lineasPie.length * 4.6 : 0;
    const firmaTotalH = firmaBox.h + (lineasPie.length ? 2 : 0) + pieAltura;
    const bloqueH = Math.max(selloBox.h, firmaTotalH, 22);

    // Reservar espacio para pie institucional si existe
    const ftrImg = p.footerImgUrl ? cacheImg.get(p.footerImgUrl) : undefined;
    const ftrBox = ftrImg ? ajustarCajaProporcional(ftrImg.width, ftrImg.height, contentW, 22) : { w: 0, h: 0 };
    const maxYBottom = pageH - 14 - (ftrBox.h ? ftrBox.h + 5 : 0);

    let yBloqueTop = y + gapFirma - 3;
    if (yBloqueTop + bloqueH > maxYBottom) {
      yBloqueTop = Math.max(y + 6, maxYBottom - bloqueH);
    }
    const yBottom = yBloqueTop + bloqueH;

    // Coordenadas horizontales según selloPos
    const colW = contentW * 0.48;
    let firmaCenterX = marginX + contentW - colW / 2;
    let selloX = marginX + (colW - selloBox.w) / 2;

    if (selloPos === 'izquierda') {
      selloX = marginX;
    } else if (selloPos === 'juntos_derecha') {
      firmaCenterX = marginX + contentW - (contentW * 0.44) / 2;
      selloX = firmaCenterX - (contentW * 0.44) / 2 - 8 - selloBox.w;
    } else if (selloPos === 'invertidos') {
      firmaCenterX = marginX + colW / 2;
      selloX = marginX + contentW - colW + (colW - selloBox.w) / 2;
    }
    selloX += selloDespX;
    firmaCenterX += firmaDespX;

    // Dibujar sello alineado al fondo del bloque (+ desplazamiento vertical del mouse)
    if (selloImg && selloBox.w > 0) {
      const selloY = yBottom - selloBox.h + selloDespY;
      doc.addImage(
        selloImg.dataUrl,
        selloImg.type === 'jpg' ? 'JPEG' : 'PNG',
        selloX,
        selloY,
        selloBox.w,
        selloBox.h,
        undefined,
        'FAST'
      );
    }

    // Dibujar firma + línea + pie multilínea centrado (+ desplazamiento vertical del mouse)
    const firmaBlockTop = yBottom - firmaTotalH + firmaDespY;
    if (firmaImg && firmaBox.w > 0) {
      doc.addImage(
        firmaImg.dataUrl,
        firmaImg.type === 'jpg' ? 'JPEG' : 'PNG',
        firmaCenterX - firmaBox.w / 2,
        firmaBlockTop,
        firmaBox.w,
        firmaBox.h,
        undefined,
        'FAST'
      );
    }
    if (lineasPie.length) {
      const yLinea = firmaBlockTop + firmaBox.h + 2;
      const anchoLinea = Math.min(72, colW - 4);
      doc.setDrawColor(51, 65, 85);
      doc.setLineWidth(0.3);
      doc.line(firmaCenterX - anchoLinea / 2, yLinea, firmaCenterX + anchoLinea / 2, yLinea);

      doc.setFont(family, 'bold');
      doc.setFontSize(10);
      doc.setTextColor(17, 24, 39);
      let yPie = yLinea + 4.2;
      for (const ln of lineasPie) {
        doc.text(ln, firmaCenterX, yPie, { align: 'center' });
        yPie += 4.5;
      }
    }

    // 6. Pie institucional anclado al fondo de la hoja A4
    if (ftrImg && ftrBox.w > 0) {
      const ftrX = marginX + (contentW - ftrBox.w) / 2;
      const ftrY = pageH - 12 - ftrBox.h;
      doc.addImage(
        ftrImg.dataUrl,
        ftrImg.type === 'jpg' ? 'JPEG' : 'PNG',
        ftrX,
        ftrY,
        ftrBox.w,
        ftrBox.h,
        undefined,
        'FAST'
      );
    }
  });

  return doc;
}

export async function generarConstanciasPdf(
  paginas: PaginaConstanciaPdf[],
  nombreArchivo: string
): Promise<void> {
  const doc = await construirConstanciasPdf(paginas);
  if (!doc) return;
  const finalName = nombreArchivo.toLowerCase().endsWith('.pdf')
    ? nombreArchivo
    : `${nombreArchivo}.pdf`;
  doc.save(finalName);
}

export async function generarConstanciasPdfBase64(
  paginas: PaginaConstanciaPdf[]
): Promise<string> {
  const doc = await construirConstanciasPdf(paginas);
  if (!doc) throw new Error('No hay páginas para generar el PDF.');
  const dataUri = doc.output('datauristring');
  const idx = dataUri.indexOf(',');
  return idx >= 0 ? dataUri.slice(idx + 1) : dataUri;
}

// ── LIBROS DE ASISTENCIA (.DOCX CON DIAGONALES XML EXACTAS) ────────────────

const MESES_LIBRO: Record<string, number> = {
  enero: 1, febrero: 2, marzo: 3, abril: 4, mayo: 5, junio: 6,
  julio: 7, agosto: 8, septiembre: 9, setiembre: 9, octubre: 10, noviembre: 11, diciembre: 12,
};

function aplicarCalendarioXml(xmlDoc: XMLDocument, anio: number, tacharEnero: boolean, feriadosSet: Set<string>): void {
  const nsW = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main';
  const tbls = xmlDoc.getElementsByTagNameNS(nsW, 'tbl');
  if (!tbls.length) return;
  const rows = tbls[0].getElementsByTagNameNS(nsW, 'tr');

  for (let r = 0; r < rows.length; r++) {
    const tcs = Array.from(rows[r].childNodes).filter(
      (n): n is Element => n.nodeType === 1 && (n as Element).localName === 'tc'
    );
    if (tcs.length < 32) continue;
    const textoMes = Array.from(tcs[0].getElementsByTagNameNS(nsW, 't'))
      .map((t) => t.textContent || '')
      .join('')
      .trim()
      .toLowerCase();
    const mes = MESES_LIBRO[textoMes];
    if (!mes) continue;

    const diasMes = new Date(anio, mes, 0).getDate();
    for (let dia = 1; dia <= 31; dia++) {
      const clave = `${String(mes).padStart(2, '0')}-${String(dia).padStart(2, '0')}`;
      let tachar = false;
      if (dia > diasMes) tachar = true;
      else if (tacharEnero && mes === 1) tachar = true;
      else if (feriadosSet.has(clave)) tachar = true;
      else {
        const dow = new Date(anio, mes - 1, dia).getDay();
        tachar = dow === 0 || dow === 6;
      }

      const tc = tcs[dia];
      let tcPr = Array.from(tc.childNodes).find(
        (n): n is Element => n.nodeType === 1 && (n as Element).localName === 'tcPr'
      );
      if (!tcPr) {
        if (!tachar) continue;
        tcPr = xmlDoc.createElementNS(nsW, 'w:tcPr');
        tc.insertBefore(tcPr, tc.firstChild);
      }
      let borders = Array.from(tcPr.childNodes).find(
        (n): n is Element => n.nodeType === 1 && (n as Element).localName === 'tcBorders'
      );
      if (!borders) {
        if (!tachar) continue;
        borders = xmlDoc.createElementNS(nsW, 'w:tcBorders');
        tcPr.appendChild(borders);
      }
      for (const tag of ['tr2bl', 'tl2br']) {
        const old = Array.from(borders.childNodes).find(
          (n): n is Element => n.nodeType === 1 && (n as Element).localName === tag
        );
        if (old) borders.removeChild(old);
      }
      if (tachar) {
        const diag = xmlDoc.createElementNS(nsW, 'w:tr2bl');
        diag.setAttributeNS(nsW, 'w:val', 'single');
        diag.setAttributeNS(nsW, 'w:sz', '4');
        diag.setAttributeNS(nsW, 'w:space', '0');
        diag.setAttributeNS(nsW, 'w:color', 'auto');
        borders.appendChild(diag);
      }
    }
  }
}

function reemplazarTokensEnXml(xmlStr: string, valores: Record<string, string>): string {
  // Normalizar posibles marcadores partidos por Word en runs contiguos
  let out = xmlStr;
  for (const [k, v] of Object.entries(valores)) {
    const safe = escaparHtml(v);
    const re = new RegExp(`\\{\\{\\s*${k}\\s*\\}\\}`, 'g');
    out = out.replace(re, safe);
  }
  return out;
}

export async function generarLibrosAsistenciaDocx(params: {
  docentes: DocenteRow[];
  institucionesById: Map<number, InstitucionRow>;
  institucionForzada?: InstitucionRow | null;
  anio: number;
  tacharEnero: boolean;
  feriadosMmDd: string[]; // ['02-16', '03-24', ...]
  combinado: boolean;
}): Promise<{ blob: Blob; nombre: string }> {
  const res = await fetch('/plantillas/libro_asistencia.docx');
  if (!res.ok) throw new Error('No se encontró la plantilla oficial libro_asistencia.docx');
  const baseBuf = await res.arrayBuffer();
  const ferSet = new Set(params.feriadosMmDd);
  const primeraInst = [...params.institucionesById.values()][0];

  const generarXmlDocente = async (d: DocenteRow): Promise<string> => {
    const zip = await JSZip.loadAsync(baseBuf);
    const docXml = await zip.file('word/document.xml')!.async('string');
    const parser = new DOMParser();
    const xmlDoc = parser.parseFromString(docXml, 'application/xml');
    aplicarCalendarioXml(xmlDoc, params.anio, params.tacharEnero, ferSet);
    const serialized = new XMLSerializer().serializeToString(xmlDoc);
    const inst = params.institucionForzada || (d.institucion_id ? params.institucionesById.get(d.institucion_id) : null) || primeraInst;
    return reemplazarTokensEnXml(serialized, {
      nombre_completo: `${d.apellido}, ${d.nombre}`.toUpperCase(),
      apellido: d.apellido,
      nombre: d.nombre,
      dni: formatearDni(d.dni),
      cargo: d.cargo || '',
      turno: d.turno || '',
      cohorte: d.cohorte || '',
      escuela: inst?.escuela || '',
      cue: inst?.cue || '',
      diegep: inst?.diegep || '',
      distrito: inst?.distrito || '',
      region: inst?.region || '',
      nivel: inst?.nivel || '',
      anio: String(params.anio),
    });
  };

  if (params.combinado || params.docentes.length === 1) {
    const baseZip = await JSZip.loadAsync(baseBuf);
    const parser = new DOMParser();
    const nsW = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main';

    const firstXml = await generarXmlDocente(params.docentes[0]);
    const mainDoc = parser.parseFromString(firstXml, 'application/xml');
    const mainBody = mainDoc.getElementsByTagNameNS(nsW, 'body')[0];
    const sectPr = Array.from(mainBody.childNodes).find(
      (n): n is Element => n.nodeType === 1 && (n as Element).localName === 'sectPr'
    );

    for (let i = 1; i < params.docentes.length; i++) {
      // Salto de página compacto antes del siguiente docente
      const pBr = mainDoc.createElementNS(nsW, 'w:p');
      const rBr = mainDoc.createElementNS(nsW, 'w:r');
      const br = mainDoc.createElementNS(nsW, 'w:br');
      br.setAttributeNS(nsW, 'w:type', 'page');
      rBr.appendChild(br);
      pBr.appendChild(rBr);
      if (sectPr) mainBody.insertBefore(pBr, sectPr);
      else mainBody.appendChild(pBr);

      const nextXml = await generarXmlDocente(params.docentes[i]);
      const nextDoc = parser.parseFromString(nextXml, 'application/xml');
      const nextBody = nextDoc.getElementsByTagNameNS(nsW, 'body')[0];
      for (const child of Array.from(nextBody.childNodes)) {
        if (child.nodeType === 1 && (child as Element).localName === 'sectPr') continue;
        const imported = mainDoc.importNode(child, true);
        if (sectPr) mainBody.insertBefore(imported, sectPr);
        else mainBody.appendChild(imported);
      }
    }

    baseZip.file('word/document.xml', new XMLSerializer().serializeToString(mainDoc));
    const blob = await baseZip.generateAsync({ type: 'blob' });
    const nombre =
      params.docentes.length === 1
        ? `${nombreArchivoSeguro(`${params.docentes[0].apellido}, ${params.docentes[0].nombre}`)} - Libro ${params.anio}.docx`
        : `Libros de asistencia ${params.anio} (${params.docentes.length} docentes).docx`;
    return { blob, nombre };
  }

  // Modo individual: empaquetar todos los .docx en un .zip listo para bajar
  const outZip = new JSZip();
  for (const d of params.docentes) {
    const z = await JSZip.loadAsync(baseBuf);
    const xml = await generarXmlDocente(d);
    z.file('word/document.xml', xml);
    const docBytes = await z.generateAsync({ type: 'uint8array' });
    outZip.file(`${nombreArchivoSeguro(`${d.apellido}, ${d.nombre}`)} - Libro ${params.anio}.docx`, docBytes);
  }
  const blob = await outZip.generateAsync({ type: 'blob' });
  return { blob, nombre: `Libros de asistencia ${params.anio} (${params.docentes.length} archivos).zip` };
}

// ── LISTA POR AÑO (.DOCX Y .XLSX) ───────────────────────────────────────────

export async function generarListaAnioDocx(docentes: DocenteRow[], anio: number, conDni: boolean): Promise<Blob> {
  const rows: TableRow[] = [
    new TableRow({
      tableHeader: true,
      children: (conDni ? ['Nº', 'Apellido y nombre', 'DNI', 'Cohorte'] : ['Nº', 'Apellido y nombre', 'Firma']).map(
        (txt) =>
          new TableCell({
            shading: { fill: 'EFE8DB' },
            children: [
              new Paragraph({
                children: [new TextRun({ text: txt, bold: true, font: 'Calibri', size: 20 })],
              }),
            ],
          })
      ),
    }),
  ];

  docentes.forEach((d, i) => {
    const nombre = `${d.apellido.toUpperCase()}, ${d.nombre}`;
    const firmaTxt = d.estado === 'licencia' ? 'LICENCIA' : '';
    const celdas = conDni
      ? [String(i + 1), nombre, formatearDni(d.dni), d.cohorte || '']
      : [String(i + 1), nombre, firmaTxt];
    rows.push(
      new TableRow({
        children: celdas.map(
          (val) =>
            new TableCell({
              children: [new Paragraph({ children: [new TextRun({ text: val, font: 'Calibri', size: 20 })] })],
            })
        ),
      })
    );
  });

  const doc = new Document({
    sections: [
      {
        children: [
          new Paragraph({
            alignment: AlignmentType.CENTER,
            spacing: { after: 240 },
            children: [
              new TextRun({
                text: `LISTA DE PERSONAL DOCENTE ${anio}${conDni ? ' (CON DNI)' : ''}`,
                bold: true,
                font: 'Calibri',
                size: 26,
              }),
            ],
          }),
          new Table({ width: { size: 100, type: WidthType.PERCENTAGE }, rows }),
        ],
      },
    ],
  });
  return Packer.toBlob(doc);
}

export async function generarListaAnioXlsx(docentes: DocenteRow[], anio: number): Promise<Blob> {
  const wb = new ExcelJS.Workbook();
  const ws = wb.addWorksheet(`Personal ${anio}`);
  ws.addRow(['Apellido y nombre', 'DNI', 'Cohorte', 'Email', 'Cargo', 'Estado']);
  ws.getRow(1).font = { bold: true };
  for (const d of docentes) {
    ws.addRow([`${d.apellido}, ${d.nombre}`, formatearDni(d.dni), d.cohorte, d.email, d.cargo, d.estado]);
  }
  ws.columns = [{ width: 32 }, { width: 14 }, { width: 18 }, { width: 28 }, { width: 26 }, { width: 14 }];
  const buf = await wb.xlsx.writeBuffer();
  return new Blob([buf], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' });
}

// ── HORAS PLANTA (.XLSX OFICIAL PARA RR.HH. CON COLORES POR GRUPO) ─────────

function seguroExcel(val: string): string {
  return /^[=+\-@]/.test(val) ? `'${val}` : val;
}

export async function exportarHorasPlantaXlsx(
  anioInfo: HsAnioRow,
  filas: FilaHorasComputada[]
): Promise<Blob> {
  const wb = new ExcelJS.Workbook();
  const ws = wb.addWorksheet(`Horas ${anioInfo.anio}`, {
    pageSetup: { orientation: 'landscape', paperSize: 9, fitToPage: true, fitToWidth: 1, fitToHeight: 0 },
  });

  const thinBorder: Partial<ExcelJS.Borders> = {
    top: { style: 'thin', color: { argb: 'FFCBD5E1' } },
    bottom: { style: 'thin', color: { argb: 'FFCBD5E1' } },
    left: { style: 'thin', color: { argb: 'FFCBD5E1' } },
    right: { style: 'thin', color: { argb: 'FFCBD5E1' } },
  };

  ws.mergeCells('A1:J1');
  const r1 = ws.getCell('A1');
  r1.value = `HORAS PLANTA ${anioInfo.anio} — ${anioInfo.corte || `AL 31/03/${anioInfo.anio}`}`;
  r1.font = { name: 'Calibri', size: 13, bold: true };
  r1.alignment = { horizontal: 'center', vertical: 'middle' };

  const headers = [
    'NOMBRE Y APELLIDO',
    String(anioInfo.anio - 1),
    `SUBV. ${anioInfo.escuela_1 || '4258'}`,
    `SUBV. ${anioInfo.escuela_2 || '4991'}`,
    `NO SUBV. ${anioInfo.escuela_1 || '4258'}`,
    `NO SUBV. ${anioInfo.escuela_2 || '4991'}`,
    'FUERA PLANTA',
    `TOTAL ${anioInfo.anio}`,
    'OBSERVACIONES',
    'NOTA',
  ];
  const headerColors = [
    'FFEFE8DB', 'FFE7E1D4', 'FFD4E4FA', 'FFD4E4FA', 'FFFBE1C8',
    'FFFBE1C8', 'FFE6D8FA', 'FFD5DCF4', 'FFEFE8DB', 'FFEFE8DB',
  ];
  const bodyColors = [
    'FFFFFFFF', 'FFF7F3EA', 'FFEEF5FE', 'FFEEF5FE', 'FFFFF5EB',
    'FFFFF5EB', 'FFF6F0FE', 'FFEEF1FB', 'FFFFFFFF', 'FFFFFFFF',
  ];

  const hdrRow = ws.addRow(headers);
  hdrRow.height = 24;
  hdrRow.eachCell((cell, colNumber) => {
    cell.font = { name: 'Calibri', size: 10, bold: true };
    cell.fill = { type: 'pattern', pattern: 'solid', fgColor: { argb: headerColors[colNumber - 1] } };
    cell.alignment = { horizontal: colNumber === 1 || colNumber >= 9 ? 'left' : 'center', vertical: 'middle', wrapText: true };
    cell.border = thinBorder;
  });

  const sumas = { ant: 0, sub_1: 0, sub_2: 0, nosub_1: 0, nosub_2: 0, fuera: 0, total: 0 };

  for (const f of filas) {
    sumas.ant += leerCeldaHoras(f.anteriorCalc).unidades;
    for (const c of HS_COLUMNAS) sumas[c] += leerCeldaHoras(f[c]).unidades;
    sumas.total += f.totalUnidades;

    const row = ws.addRow([
      seguroExcel(f.nombre),
      seguroExcel(f.anteriorCalc),
      seguroExcel(f.sub_1),
      seguroExcel(f.sub_2),
      seguroExcel(f.nosub_1),
      seguroExcel(f.nosub_2),
      seguroExcel(f.fuera),
      seguroExcel(f.total),
      seguroExcel(f.comparacion),
      seguroExcel(f.nota),
    ]);
    row.eachCell((cell, colNumber) => {
      cell.font = { name: 'Calibri', size: 10, bold: colNumber === 8 };
      cell.fill = { type: 'pattern', pattern: 'solid', fgColor: { argb: bodyColors[colNumber - 1] } };
      cell.alignment = { horizontal: colNumber === 1 || colNumber >= 9 ? 'left' : 'center', vertical: 'middle' };
      cell.border = thinBorder;
    });
  }

  const totRow = ws.addRow([
    'TOTALES (HS NUMÉRICAS)',
    formatearHoras(sumas.ant),
    formatearHoras(sumas.sub_1),
    formatearHoras(sumas.sub_2),
    formatearHoras(sumas.nosub_1),
    formatearHoras(sumas.nosub_2),
    formatearHoras(sumas.fuera),
    formatearHoras(sumas.total),
    '',
    '',
  ]);
  totRow.eachCell((cell, colNumber) => {
    cell.font = { name: 'Calibri', size: 10, bold: true };
    cell.fill = { type: 'pattern', pattern: 'solid', fgColor: { argb: headerColors[colNumber - 1] } };
    cell.alignment = { horizontal: colNumber === 1 ? 'left' : 'center', vertical: 'middle' };
    cell.border = thinBorder;
  });

  if (anioInfo.anotaciones?.trim()) {
    ws.addRow([]);
    for (const ln of anioInfo.anotaciones.split('\n')) {
      if (ln.trim()) {
        const r = ws.addRow([ln.trim()]);
        r.font = { name: 'Calibri', size: 9, italic: true };
      }
    }
  }

  ws.columns = [
    { width: 30 }, { width: 10 }, { width: 11 }, { width: 11 }, { width: 11 },
    { width: 11 }, { width: 12 }, { width: 12 }, { width: 26 }, { width: 16 },
  ];
  ws.pageSetup.printTitlesRow = '1:2';

  const buf = await wb.xlsx.writeBuffer();
  return new Blob([buf], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' });
}

// ── IMPORTAR HORAS PLANTA DESDE EXCEL (.XLSX) ──────────────────────────────

export interface PreviewHorasImport {
  corte: string;
  escuela_1: string;
  escuela_2: string;
  anotaciones: string;
  filas: Array<{
    nombre: string;
    anterior: string | null;
    sub_1: string;
    sub_2: string;
    nosub_1: string;
    nosub_2: string;
    fuera: string;
    nota: string;
  }>;
}

function textoCeldaExcel(val: unknown): string {
  if (val === null || val === undefined) return '';
  if (typeof val === 'object' && 'result' in (val as Record<string, unknown>)) {
    return textoCeldaExcel((val as Record<string, unknown>).result);
  }
  if (typeof val === 'number') return String(val).replace('.', ',');
  return String(val).trim();
}

export async function parsearHorasDesdeXlsx(file: File, anio: number): Promise<PreviewHorasImport> {
  const wb = new ExcelJS.Workbook();
  await wb.xlsx.load(await file.arrayBuffer());
  const ws = wb.worksheets.find((s) => s.name.includes(String(anio))) || wb.worksheets[0];
  if (!ws) throw new Error('El archivo Excel no contiene hojas legibles.');

  const rawRows: unknown[][] = [];
  ws.eachRow({ includeEmpty: true }, (row) => {
    rawRows.push((row.values as unknown[]).slice(1));
  });

  let enc = rawRows.findIndex((r) =>
    r.some((c) => /^NOMBRE\s*(Y\s*)?APELLIDO$/i.test(textoCeldaExcel(c)))
  );
  if (enc < 0) enc = 0;

  const hdr = rawRows[enc] || [];
  const colNombre = Math.max(
    0,
    hdr.findIndex((c) => /^NOMBRE\s*(Y\s*)?APELLIDO$/i.test(textoCeldaExcel(c)))
  );
  let corte = '';
  for (let i = 0; i < enc; i++) {
    const t = rawRows[i].map(textoCeldaExcel).find((s) => /^AL\s+/i.test(s));
    if (t) corte = t;
  }

  const filas: PreviewHorasImport['filas'] = [];
  const leyendas: string[] = [];

  for (let i = enc + 1; i < rawRows.length; i++) {
    const r = rawRows[i];
    const nom = textoCeldaExcel(r[colNombre]);
    if (!nom) continue;
    if (/^NOMBRE\s*(Y\s*)?APELLIDO$/i.test(nom) || /^TOTAL/i.test(nom)) continue;
    if (nom.startsWith('*') || nom.includes('=')) {
      if (!leyendas.includes(nom)) leyendas.push(nom);
      continue;
    }
    filas.push({
      nombre: nom,
      anterior: textoCeldaExcel(r[colNombre + 1]) || null,
      sub_1: textoCeldaExcel(r[colNombre + 2]),
      sub_2: textoCeldaExcel(r[colNombre + 3]),
      nosub_1: textoCeldaExcel(r[colNombre + 4]),
      nosub_2: textoCeldaExcel(r[colNombre + 5]),
      fuera: textoCeldaExcel(r[colNombre + 6]),
      nota: textoCeldaExcel(r[colNombre + 9]) || textoCeldaExcel(r[colNombre + 8]),
    });
  }

  return {
    corte,
    escuela_1: '4258',
    escuela_2: '4991',
    anotaciones: leyendas.join('\n'),
    filas,
  };
}

// ── EXTRAER MEMBRETE DESDE UN ARCHIVO .DOCX EN EL NAVEGADOR ─────────────────

export async function extraerMembreteDeDocx(file: File): Promise<{
  header?: { blob: Blob; ext: string; mime: string };
  footer?: { blob: Blob; ext: string; mime: string };
}> {
  const zip = await JSZip.loadAsync(await file.arrayBuffer());
  const mediaFiles = Object.keys(zip.files)
    .filter((k) => /^word\/media\/.+\.(png|jpe?g|webp)$/i.test(k))
    .sort();

  const leer = async (path: string) => {
    const ext = path.split('.').pop()!.toLowerCase();
    const mime = ext === 'png' ? 'image/png' : ext === 'webp' ? 'image/webp' : 'image/jpeg';
    const bytes = await zip.file(path)!.async('uint8array');
    return { blob: new Blob([bytes.buffer as ArrayBuffer], { type: mime }), ext, mime };
  };

  if (!mediaFiles.length) {
    throw new Error('Ese archivo Word (.docx) no contiene imágenes de encabezado ni pie.');
  }

  // Buscar relaciones explícitas en header*.xml.rels y footer*.xml.rels
  const findRelTarget = async (relPattern: RegExp): Promise<string | null> => {
    const rels = Object.keys(zip.files).filter((k) => relPattern.test(k));
    for (const rPath of rels) {
      const xml = await zip.file(rPath)!.async('string');
      const m = xml.match(/Target="(media\/[^"]+\.(?:png|jpe?g|webp))"/i);
      if (m) return `word/${m[1]}`;
    }
    return null;
  };

  const hdrTarget = (await findRelTarget(/^word\/_rels\/header\d*\.xml\.rels$/i)) || mediaFiles[0];
  const ftrTarget =
    (await findRelTarget(/^word\/_rels\/footer\d*\.xml\.rels$/i)) ||
    (mediaFiles.length > 1 && mediaFiles[1] !== hdrTarget ? mediaFiles[1] : null);

  return {
    header: hdrTarget && zip.file(hdrTarget) ? await leer(hdrTarget) : undefined,
    footer: ftrTarget && zip.file(ftrTarget) ? await leer(ftrTarget) : undefined,
  };
}

export interface ModeloImportadoDocx {
  nombre: string;
  titulo: string;
  titulo_negrita: boolean;
  titulo_cursiva: boolean;
  titulo_subrayado: boolean;
  cuerpo: string;
  pie_firma?: string;
  fuente?: 'Calibri' | 'Arial' | 'Times New Roman' | 'Georgia';
  tamano_cuerpo?: number;
  interlineado?: number;
  alineacion?: 'justificado' | 'izquierda' | 'centrado';
  posicion_vertical?: 'pegado' | 'normal' | 'medio' | 'centrado';
  header?: { blob: Blob; ext: string; mime: string };
  footer?: { blob: Blob; ext: string; mime: string };
}

function flagWordActivo(parent: Element | null, tag: string, ns: string): boolean {
  if (!parent) return false;
  const el = parent.getElementsByTagNameNS(ns, tag)[0];
  if (!el) return false;
  const val = (el.getAttribute('w:val') || el.getAttribute('val') || '').toLowerCase();
  if (val === '0' || val === 'false' || val === 'none') return false;
  return true;
}

function mapearFuenteWord(nombre: string): ModeloImportadoDocx['fuente'] {
  if (/arial/i.test(nombre)) return 'Arial';
  if (/times/i.test(nombre)) return 'Times New Roman';
  if (/georgia/i.test(nombre)) return 'Georgia';
  if (/calibri/i.test(nombre)) return 'Calibri';
  return undefined;
}

function mapearInterlineadoWord(lineVal: number): number | undefined {
  if (!lineVal || lineVal < 200) return undefined;
  const ratio = lineVal / 240;
  const opciones = [1.15, 1.35, 1.5, 1.75];
  let mejor = opciones[0];
  let bestDiff = Math.abs(ratio - mejor);
  for (const op of opciones) {
    const d = Math.abs(ratio - op);
    if (d < bestDiff) {
      bestDiff = d;
      mejor = op;
    }
  }
  return mejor;
}

export async function importarModeloDesdeDocx(file: File): Promise<ModeloImportadoDocx> {
  const ext = (file.name.split('.').pop() || '').toLowerCase();
  if (ext !== 'docx') {
    throw new Error('Subí un archivo Word moderno (.docx). Si es .doc antiguo, guardalo primero como .docx.');
  }

  const buf = await file.arrayBuffer();
  const zip = await JSZip.loadAsync(buf);
  const xml = await zip.file('word/document.xml')?.async('string');
  if (!xml) {
    throw new Error('El archivo no parece ser un documento Word (.docx) válido.');
  }

  const nsW = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main';
  const parser = new DOMParser();

  // Leer fuente y tamaño por defecto desde word/styles.xml (docDefaults)
  let fuenteDefaultWord: ModeloImportadoDocx['fuente'];
  let tamanoDefaultWord: number | undefined;
  const stylesXml = await zip.file('word/styles.xml')?.async('string');
  if (stylesXml) {
    const sDoc = parser.parseFromString(stylesXml, 'application/xml');
    const defRPr = sDoc.getElementsByTagNameNS(nsW, 'rPrDefault')[0]?.getElementsByTagNameNS(nsW, 'rPr')[0];
    if (defRPr) {
      const rFonts = defRPr.getElementsByTagNameNS(nsW, 'rFonts')[0];
      const fn = rFonts?.getAttribute('w:ascii') || rFonts?.getAttribute('ascii') || '';
      fuenteDefaultWord = mapearFuenteWord(fn);
      const szEl = defRPr.getElementsByTagNameNS(nsW, 'sz')[0];
      const szVal = Number(szEl?.getAttribute('w:val') || szEl?.getAttribute('val') || 0);
      if (szVal >= 18 && szVal <= 32) tamanoDefaultWord = Math.round(szVal / 2);
    }
  }

  const doc = parser.parseFromString(xml, 'application/xml');
  const body = doc.getElementsByTagNameNS(nsW, 'body')[0];
  if (!body) {
    throw new Error('No se encontró contenido legible en el archivo Word.');
  }

  interface ParrafoInfo {
    plain: string;
    rawFull: string;
    md: string;
    align: 'left' | 'center' | 'right' | 'justify';
    vaciosAntes: number;
    todoNegrita: boolean;
    todoCursiva: boolean;
    todoSubrayado: boolean;
  }

  const parrafos: ParrafoInfo[] = [];
  const fuentesCont = new Map<string, number>();
  const szCont = new Map<number, number>();
  const lineCont = new Map<number, number>();
  const alignCont = new Map<string, number>();

  // Recorrer párrafos del cuerpo (incluyendo tablas y controles de contenido, evitando mc:Fallback y eliminaciones)
  const pNodes: Element[] = [];
  const recolectarParrafos = (node: Element) => {
    for (const ch of Array.from(node.childNodes)) {
      if (ch.nodeType !== 1) continue;
      const el = ch as Element;
      const ln = el.localName;
      if (ln === 'Fallback' || ln === 'del') continue;
      if (ln === 'p') {
        pNodes.push(el);
      } else if (ln === 'tbl' || ln === 'tr' || ln === 'tc' || ln === 'sdt' || ln === 'sdtContent') {
        recolectarParrafos(el);
      }
    }
  };
  recolectarParrafos(body);

  let vaciosPendientes = 0;

  for (const p of pNodes) {
    const pPr = Array.from(p.childNodes).find(
      (n): n is Element => n.nodeType === 1 && (n as Element).localName === 'pPr'
    );
    const jcEl = pPr?.getElementsByTagNameNS(nsW, 'jc')[0];
    const jc = (jcEl?.getAttribute('w:val') || jcEl?.getAttribute('val') || '').toLowerCase();
    const align: ParrafoInfo['align'] =
      jc === 'center'
        ? 'center'
        : jc === 'right'
          ? 'right'
          : jc === 'both' || jc === 'distribute'
            ? 'justify'
            : 'left';

    const spEl = pPr?.getElementsByTagNameNS(nsW, 'spacing')[0];
    const lineVal = Number(spEl?.getAttribute('w:line') || spEl?.getAttribute('line') || 0);
    if (lineVal >= 200 && lineVal <= 600) {
      lineCont.set(lineVal, (lineCont.get(lineVal) || 0) + 1);
    }

    // Extraer solo runs activos (evitar duplicar texto de mc:Fallback o texto borrado w:del)
    const rNodes: Element[] = [];
    const recolectarRuns = (node: Element) => {
      for (const ch of Array.from(node.childNodes)) {
        if (ch.nodeType !== 1) continue;
        const el = ch as Element;
        const ln = el.localName;
        if (ln === 'Fallback' || ln === 'del' || ln === 'pPr') continue;
        if (ln === 'r') {
          rNodes.push(el);
        } else {
          recolectarRuns(el);
        }
      }
    };
    recolectarRuns(p);
    interface Seg {
      t: string;
      b: boolean;
      i: boolean;
      u: boolean;
    }
    const segs: Seg[] = [];

    for (const r of rNodes) {
      const rPr =
        Array.from(r.childNodes).find(
          (n): n is Element => n.nodeType === 1 && (n as Element).localName === 'rPr'
        ) || null;
      const b = flagWordActivo(rPr, 'b', nsW);
      const it = flagWordActivo(rPr, 'i', nsW);
      const u = flagWordActivo(rPr, 'u', nsW);

      const rFonts = rPr?.getElementsByTagNameNS(nsW, 'rFonts')[0];
      const fn =
        rFonts?.getAttribute('w:ascii') ||
        rFonts?.getAttribute('w:hAnsi') ||
        rFonts?.getAttribute('ascii') ||
        '';
      if (fn) fuentesCont.set(fn, (fuentesCont.get(fn) || 0) + 1);

      const szEl = rPr?.getElementsByTagNameNS(nsW, 'sz')[0];
      const szVal = Number(szEl?.getAttribute('w:val') || szEl?.getAttribute('val') || 0);
      if (szVal >= 18 && szVal <= 32) {
        const pt = Math.round(szVal / 2);
        szCont.set(pt, (szCont.get(pt) || 0) + 1);
      }

      let txt = '';
      for (const ch of Array.from(r.childNodes)) {
        if (ch.nodeType !== 1) continue;
        const el = ch as Element;
        if (el.localName === 't') txt += el.textContent || '';
        else if (el.localName === 'br' || el.localName === 'cr') txt += '\n';
        else if (el.localName === 'tab') txt += '        ';
      }
      if (!txt) continue;

      const prev = segs[segs.length - 1];
      if (prev && prev.b === b && prev.i === it && prev.u === u) {
        prev.t += txt;
      } else {
        segs.push({ t: txt, b, i: it, u });
      }
    }

    const rawFull = segs.map((s) => s.t).join('').replace(/\r/g, '');
    const plain = rawFull.trim();
    if (!plain) {
      vaciosPendientes++;
      continue;
    }

    if (/^[_\-–—\s.]{6,}$/.test(plain)) {
      vaciosPendientes++;
      continue;
    }

    if (plain.length > 45) {
      alignCont.set(align, (alignCont.get(align) || 0) + 1);
    }

    const md = segs
      .map((s) => {
        if (!s.t.trim()) return s.t;
        const mLead = s.t.match(/^(\s*)/)?.[1] || '';
        const mTrail = s.t.match(/(\s*)$/)?.[1] || '';
        let inner = s.t.trim();
        if (s.b) inner = `**${inner}**`;
        else if (s.u) inner = `__${inner}__`;
        else if (s.i) inner = `*${inner}*`;
        return `${mLead}${inner}${mTrail}`;
      })
      .join('')
      .trim();

    const conTexto = segs.filter((s) => s.t.trim().length > 0);
    parrafos.push({
      plain,
      rawFull,
      md,
      align,
      vaciosAntes: vaciosPendientes,
      todoNegrita: conTexto.length > 0 && conTexto.every((s) => s.b),
      todoCursiva: conTexto.length > 0 && conTexto.every((s) => s.i),
      todoSubrayado: conTexto.length > 0 && conTexto.every((s) => s.u),
    });
    vaciosPendientes = 0;
  }

  if (!parrafos.length) {
    throw new Error('No se encontró texto en el cuerpo del documento Word.');
  }

  // Determinar alineación general del cuerpo (justificado si predominan párrafos justificados)
  const topAlign = [...alignCont.entries()].sort((a, b) => b[1] - a[1])[0]?.[0] || 'justify';
  const alineacion: ModeloImportadoDocx['alineacion'] =
    topAlign === 'left' ? 'izquierda' : topAlign === 'center' ? 'centrado' : 'justificado';
  const alignCssGeneral: ParrafoInfo['align'] =
    alineacion === 'izquierda' ? 'left' : alineacion === 'centrado' ? 'center' : 'justify';

  // Detectar si el documento empieza DIRECTAMENTE con el título (sin líneas institucionales arriba)
  let titulo = '';
  let titulo_negrita = true;
  let titulo_cursiva = false;
  let titulo_subrayado = true;
  let startIdx = 0;

  const primero = parrafos[0];
  const hayCentroDespues = parrafos.slice(1, 5).some((p) => p.align === 'center' && p.plain.length <= 95);
  const primeroEsTitulo =
    parrafos.length > 1 &&
    !hayCentroDespues &&
    primero.plain.length <= 90 &&
    (primero.align === 'center' || primero.todoSubrayado);

  if (primeroEsTitulo) {
    titulo = primero.plain;
    titulo_negrita = primero.todoNegrita;
    titulo_cursiva = primero.todoCursiva;
    titulo_subrayado = primero.todoSubrayado;
    startIdx = 1;
  }

  // Armar bloques preservando saltos simples, espacios múltiples, alineación individual y doble firma
  let tieneDobleFirma = false;
  const bloquesOut: string[] = [];
  const restantes = parrafos.slice(startIdx);

  for (let idx = 0; idx < restantes.length; idx++) {
    const p = restantes[idx];

    // Si había varios renglones vacíos antes de este párrafo, preservar espacio real
    if (idx > 0 && p.vaciosAntes >= 2) {
      const nEsp = Math.min(3, Math.floor(p.vaciosAntes / 2));
      for (let e = 0; e < nEsp; e++) bloquesOut.push('[espacio]');
    }

    // Detectar fila de doble firma (ej. "Secretario/a         Director/a") al final del documento
    const esUltimos = idx >= restantes.length - 2;
    const partesFirma = p.rawFull
      .trim()
      .split(/\s{6,}/)
      .map((s) => s.trim())
      .filter(Boolean);
    if (esUltimos && partesFirma.length >= 2 && partesFirma.every((s) => s.length <= 42)) {
      tieneDobleFirma = true;
      bloquesOut.push(`[firmas] ${partesFirma.join(' | ')}`);
      continue;
    }

    // Unir con salto simple (\n) si el párrafo anterior NO tuvo líneas vacías en el medio y tiene la misma alineación
    const prefijo =
      p.align === alignCssGeneral
        ? ''
        : p.align === 'center'
          ? '[centro] '
          : p.align === 'right'
            ? '[der] '
            : p.align === 'left'
              ? '[izq] '
              : '[just] ';

    const prevP = idx > 0 ? restantes[idx - 1] : null;
    if (
      prevP &&
      p.vaciosAntes === 0 &&
      prevP.align === p.align &&
      bloquesOut.length > 0 &&
      !bloquesOut[bloquesOut.length - 1].startsWith('[espacio]') &&
      !bloquesOut[bloquesOut.length - 1].startsWith('[firmas]')
    ) {
      bloquesOut[bloquesOut.length - 1] += `\n${p.md}`;
    } else {
      bloquesOut.push(`${prefijo}${p.md}`);
    }
  }

  const cuerpo = bloquesOut.join('\n\n');

  // Fuente, tamaño e interlineado predominantes
  const topFuente = [...fuentesCont.entries()].sort((a, b) => b[1] - a[1])[0]?.[0] || '';
  const fuente = mapearFuenteWord(topFuente) || fuenteDefaultWord;

  const topSz = [...szCont.entries()].sort((a, b) => b[1] - a[1])[0]?.[0];
  const tamano_cuerpo = topSz || tamanoDefaultWord;

  const topLine = [...lineCont.entries()].sort((a, b) => b[1] - a[1])[0]?.[0] || 0;
  const interlineado = mapearInterlineadoWord(topLine);

  // Si hay encabezado de texto arriba del título, pegarlo cerca del membrete
  const posicion_vertical: ModeloImportadoDocx['posicion_vertical'] = hayCentroDespues ? 'pegado' : undefined;

  let header: { blob: Blob; ext: string; mime: string } | undefined;
  let footer: { blob: Blob; ext: string; mime: string } | undefined;
  try {
    const mem = await extraerMembreteDeDocx(file);
    header = mem.header;
    footer = mem.footer;
  } catch {
    // Sin imágenes de membrete
  }

  const nombre =
    file.name
      .replace(/\.[^.]+$/, '')
      .replace(/[_-]+/g, ' ')
      .trim() || 'Modelo importado';

  return {
    nombre,
    titulo,
    titulo_negrita,
    titulo_cursiva,
    titulo_subrayado,
    cuerpo,
    pie_firma: tieneDobleFirma ? '' : undefined,
    fuente,
    tamano_cuerpo,
    interlineado,
    alineacion,
    posicion_vertical,
    header,
    footer,
  };
}

// ── IMPORTAR LISTAS DE PERSONAL (.XLSX / .DOCX) ─────────────────────────────

export async function leerNombresDeLista(file: File): Promise<string[]> {
  const ext = file.name.split('.').pop()?.toLowerCase();
  const nombres: string[] = [];

  if (ext === 'xlsx') {
    const wb = new ExcelJS.Workbook();
    await wb.xlsx.load(await file.arrayBuffer());
    const ws = wb.worksheets[0];
    if (!ws) return [];
    ws.eachRow((row) => {
      const vals = (row.values as unknown[]).slice(1).map(textoCeldaExcel).filter(Boolean);
      const cand = vals.find((v) => v.includes(',') && v.length >= 5 && !/apellido|nombre/i.test(v));
      if (cand) nombres.push(cand);
    });
  } else if (ext === 'docx') {
    const zip = await JSZip.loadAsync(await file.arrayBuffer());
    const xml = await zip.file('word/document.xml')?.async('string');
    if (xml) {
      const parser = new DOMParser();
      const doc = parser.parseFromString(xml, 'application/xml');
      const ps = Array.from(doc.getElementsByTagName('w:p'));
      for (const p of ps) {
        const txt = Array.from(p.getElementsByTagName('w:t'))
          .map((t) => t.textContent || '')
          .join('')
          .trim();
        if (txt.includes(',') && txt.length >= 5 && !/apellido|nombre|lista de personal/i.test(txt)) {
          nombres.push(txt);
        }
      }
    }
  } else {
    throw new Error('Subí un archivo .xlsx o .docx (los .doc antiguos deben guardarse como .docx).');
  }

  // Quitar duplicados preservando orden
  const seen = new Set<string>();
  return nombres.filter((n) => {
    const k = sinTildes(n).trim();
    if (!k || seen.has(k)) return false;
    seen.add(k);
    return true;
  });
}
