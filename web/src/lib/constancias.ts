/**
 * Presets oficiales, marcadores amigables en español (sin código críptico),
 * formato en letras y renderizado de vista previa A4 en vivo.
 */
import type {
  DocenteRow,
  EventoRow,
  FormatoConstancia,
  InstitucionRow,
  PlantillaMeta,
  UsoPlantilla,
} from '../types';
import { formatearDni } from './historial';

export const MESES = [
  'ENERO', 'FEBRERO', 'MARZO', 'ABRIL', 'MAYO', 'JUNIO',
  'JULIO', 'AGOSTO', 'SEPTIEMBRE', 'OCTUBRE', 'NOVIEMBRE', 'DICIEMBRE',
];

const DIAS_LETRAS = [
  'cero', 'un', 'dos', 'tres', 'cuatro', 'cinco', 'seis', 'siete', 'ocho', 'nueve',
  'diez', 'once', 'doce', 'trece', 'catorce', 'quince', 'dieciséis', 'diecisiete',
  'dieciocho', 'diecinueve', 'veinte', 'veintiún', 'veintidós', 'veintitrés',
  'veinticuatro', 'veinticinco', 'veintiséis', 'veintisiete', 'veintiocho',
  'veintinueve', 'treinta', 'treinta y un',
];
const DECENAS = ['', '', 'veinte', 'treinta', 'cuarenta', 'cincuenta', 'sesenta', 'setenta', 'ochenta', 'noventa'];
const UNIDADES_ANIO = [
  '', 'uno', 'dos', 'tres', 'cuatro', 'cinco', 'seis', 'siete', 'ocho', 'nueve',
  'diez', 'once', 'doce', 'trece', 'catorce', 'quince', 'dieciséis', 'diecisiete',
  'dieciocho', 'diecinueve', 'veinte', 'veintiuno', 'veintidós', 'veintitrés',
  'veinticuatro', 'veinticinco', 'veintiséis', 'veintisiete', 'veintiocho', 'veintinueve',
];

export function fechaEnLetras(iso: string): string {
  const m = String(iso || '').match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (!m) return '';
  const anio = Number(m[1]);
  const mesIdx = Number(m[2]) - 1;
  const dia = Number(m[3]);
  const mes = (MESES[mesIdx] || '').toLowerCase();

  let anioTxt = String(anio);
  if (anio >= 2000 && anio <= 2099) {
    const resto = anio - 2000;
    if (resto === 0) anioTxt = 'dos mil';
    else if (resto < 30) anioTxt = `dos mil ${UNIDADES_ANIO[resto]}`;
    else {
      const d = Math.floor(resto / 10);
      const r = resto % 10;
      anioTxt = r ? `dos mil ${DECENAS[d]} y ${UNIDADES_ANIO[r]}` : `dos mil ${DECENAS[d]}`;
    }
  }
  if (dia === 1) return `al primer día del mes de ${mes} del año ${anioTxt}`;
  return `a los ${DIAS_LETRAS[dia] || dia} días del mes de ${mes} del año ${anioTxt}`;
}

/** Formato "18 de diciembre de 2026" (día en número, mes en letras, año en números). */
export function fechaDiaMesAnio(iso: string): string {
  const m = String(iso || '').match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (!m) return '';
  const anio = m[1];
  const mes = (MESES[Number(m[2]) - 1] || '').toLowerCase();
  const dia = Number(m[3]);
  return `${dia} de ${mes} de ${anio}`;
}

/** Convierte un promedio numérico (ej. "9.06", "8,50", "10") a palabras en español ("nueve con cero seis"). */
export function numeroHasta99EnLetras(n: number): string {
  if (!Number.isFinite(n) || n < 0 || n > 99) return String(n);
  if (n === 0) return 'cero';
  if (n < 30) return UNIDADES_ANIO[n] || String(n);
  const d = Math.floor(n / 10);
  const r = n % 10;
  return r ? `${DECENAS[d]} y ${UNIDADES_ANIO[r]}` : DECENAS[d];
}

export function promedioEnLetras(valor: string | number | null | undefined): string {
  const raw = String(valor ?? '').trim();
  if (!raw) return '';
  const m = raw.match(/^(\d{1,2})(?:[.,](\d{1,2}))?$/);
  if (!m) return '';
  const entero = Number(m[1]);
  const enteroTxt = numeroHasta99EnLetras(entero);
  const decStr = m[2];
  if (!decStr) return enteroTxt;
  const decNum = Number(decStr);
  if (decNum === 0) return enteroTxt;
  if (decStr.length === 2 && decStr.startsWith('0')) {
    return `${enteroTxt} con cero ${numeroHasta99EnLetras(decNum)}`;
  }
  return `${enteroTxt} con ${numeroHasta99EnLetras(decNum)}`;
}

export function formatearPromedioConLetras(valor: string | number | null | undefined): string {
  const raw = String(valor ?? '').trim();
  if (!raw) return '';
  if (raw.includes('(')) return raw;
  const letras = promedioEnLetras(raw);
  return letras ? `${raw} (${letras})` : raw;
}

export function tratamientoConArticulo(tratamiento: string | null | undefined): string {
  const t = String(tratamiento || '').trim();
  if (!t) return 'el/la docente';
  const low = t.toLowerCase();
  if (/^(sra|srta|profesora|prof\.a|lic\.a|dra|alumna)\b/.test(low)) return `la ${t}`;
  if (/^(sr|prof|lic|ing|dr|alumno)\b/.test(low)) return `el ${t}`;
  return t;
}

export function formatoJornada(titulo: string): string {
  const t = (titulo || '').trim().toUpperCase();
  if (!t) return '';
  return t.startsWith('DE LA ') || t.startsWith('DEL ') ? t : `DE LA ${t}`;
}

export const FORMATO_DEFECTO: FormatoConstancia = {
  fuente: 'Calibri',
  tamano_cuerpo: 12,
  tamano_titulo: 16,
  interlineado: 1.35,
  alineacion: 'justificado',
  posicion_vertical: 'normal',
  espacio_firma: 'normal',
  titulo_negrita: true,
  titulo_cursiva: false,
  titulo_subrayado: true,
  sello_tamano: 125,
  firma_tamano: 115,
  sello_posicion: 'balanceado',
  sello_desplazamiento: 0,
  sello_desplazamiento_y: 0,
  firma_desplazamiento_x: 0,
  firma_desplazamiento_y: 0,
};

export const PRESETS_OFICIALES: Record<UsoPlantilla, Required<PlantillaMeta>> = {
  laboral: {
    uso: 'laboral',
    titulo: 'CONSTANCIA',
    membrete: 'holters',
    membrete_l1: '{{ escuela }}',
    membrete_l2: 'DIEGEP {{ diegep }} · CUE {{ cue }} · Distrito {{ distrito }}',
    membrete_l3: '{{ nivel }}',
    cuerpo:
      'Se deja constancia que {{ tratamiento_art }} **{{ nombre_completo }}**, DNI N° **{{ dni }}**, {{ texto_laboral }}.\n\n' +
      'Se extiende la presente en {{ localidad }}, el {{ fecha }}, para ser presentada ante **{{ destinatario }}**.',
    pie_firma: '{{ pie_firma }}',
    ...FORMATO_DEFECTO,
    tamano_cuerpo: 13,
    tamano_titulo: 16,
  },
  jornada: {
    uso: 'jornada',
    titulo: 'CERTIFICADO',
    membrete: 'pnfp',
    membrete_l1: '{{ escuela }}',
    membrete_l2: 'DIEGEP {{ diegep }} · CUE {{ cue }} · Distrito {{ distrito }} · Región {{ region }}',
    membrete_l3: '{{ nivel }}',
    cuerpo:
      'Se deja constancia que {{ tratamiento_art }} **{{ nombre_completo }}**, DNI Nº **{{ dni }}**, ' +
      'participó {{ jornada }} en el establecimiento {{ escuela }} (CUE {{ cue }}), ' +
      'turno {{ turno }}, con una carga horaria de {{ horas }} horas reloj.\n\n' +
      'Se extiende la presente constancia el día {{ dia }} de {{ mes }} de {{ anio }}.',
    pie_firma: 'Dirección de Educación Secundaria',
    ...FORMATO_DEFECTO,
  },
  general: {
    uso: 'general',
    titulo: 'CONSTANCIA',
    membrete: 'holters',
    membrete_l1: '{{ escuela }}',
    membrete_l2: 'DIEGEP {{ diegep }} · CUE {{ cue }} · Distrito {{ distrito }}',
    membrete_l3: '{{ nivel }}',
    cuerpo:
      'Se hace constar que {{ persona_completa }} {{ motivo }}.\n\n' +
      'Se extiende la presente en {{ localidad }}, el {{ fecha }}, para ser presentada ante **{{ destinatario }}**.',
    pie_firma: '{{ pie_firma }}',
    ...FORMATO_DEFECTO,
    tamano_cuerpo: 13,
    tamano_titulo: 16,
  },
};

export interface CampoInsertable {
  clave: string;
  etiqueta: string;
  ejemplo: string;
}

export const CAMPOS_POR_USO: Record<UsoPlantilla, CampoInsertable[]> = {
  laboral: [
    { clave: 'tratamiento_art', etiqueta: 'Tratamiento (el Prof. / la Sra.)', ejemplo: 'la Prof.' },
    { clave: 'nombre_completo', etiqueta: 'Nombre completo', ejemplo: 'GARCÍA, LAURA BEATRIZ' },
    { clave: 'dni', etiqueta: 'DNI', ejemplo: '28.451.902' },
    { clave: 'texto_laboral', etiqueta: 'Detalle laboral', ejemplo: 'trabaja en esta Institución…' },
    { clave: 'cargo', etiqueta: 'Cargo', ejemplo: 'Profesora de Matemática' },
    { clave: 'turno', etiqueta: 'Turno', ejemplo: 'MAÑANA' },
    { clave: 'escuela', etiqueta: 'Escuela', ejemplo: 'Escuela Secundaria Hölters' },
    { clave: 'diegep', etiqueta: 'DIEGEP', ejemplo: '4258' },
    { clave: 'localidad', etiqueta: 'Localidad', ejemplo: 'Villa Ballester' },
    { clave: 'fecha', etiqueta: 'Fecha (día de mes de año)', ejemplo: '18 de diciembre de 2026' },
    { clave: 'destinatario', etiqueta: 'Ante quién', ejemplo: 'quien corresponda' },
  ],
  jornada: [
    { clave: 'tratamiento_art', etiqueta: 'Tratamiento', ejemplo: 'el Prof.' },
    { clave: 'nombre_completo', etiqueta: 'Nombre completo', ejemplo: 'MENDOZA, CARLOS ALBERTO' },
    { clave: 'dni', etiqueta: 'DNI', ejemplo: '24.118.740' },
    { clave: 'jornada', etiqueta: 'Nombre de la jornada', ejemplo: 'DE LA PRIMERA JORNADA' },
    { clave: 'horas', etiqueta: 'Carga horaria', ejemplo: '4' },
    { clave: 'turno', etiqueta: 'Turno', ejemplo: 'TARDE' },
    { clave: 'escuela', etiqueta: 'Escuela', ejemplo: 'Instituto Técnico Hölters' },
    { clave: 'cue', etiqueta: 'CUE', ejemplo: '061234500' },
    { clave: 'fecha', etiqueta: 'Fecha (día de mes de año)', ejemplo: '18 de diciembre de 2026' },
    { clave: 'dia', etiqueta: 'Día', ejemplo: '14' },
    { clave: 'mes', etiqueta: 'Mes', ejemplo: 'DICIEMBRE' },
    { clave: 'anio', etiqueta: 'Año', ejemplo: '2026' },
  ],
  general: [
    { clave: 'persona_completa', etiqueta: 'Persona + DNI + curso/vínculo', ejemplo: 'la Sra. PÉREZ, Ana (DNI 30.111.222), madre del alumno…' },
    { clave: 'tratamiento_art', etiqueta: 'Tratamiento (el alumno / la Sra.)', ejemplo: 'el alumno' },
    { clave: 'nombre_completo', etiqueta: 'Nombre y apellido', ejemplo: 'PÉREZ, TOMÁS' },
    { clave: 'dni', etiqueta: 'DNI', ejemplo: '46.111.222' },
    { clave: 'curso', etiqueta: 'Curso / año', ejemplo: '4º' },
    { clave: 'anios_cursados', etiqueta: 'Años cursados', ejemplo: '4 años completos' },
    { clave: 'anios_restantes', etiqueta: 'Años por cursar', ejemplo: '3º, 4º, 5º, 6º y 7º año' },
    { clave: 'modalidad', etiqueta: 'Modalidad', ejemplo: 'Bachiller en Cs. Sociales' },
    { clave: 'promedio', etiqueta: 'Promedio (número y letras)', ejemplo: '9.06 (nueve con cero seis)' },
    { clave: 'motivo', etiqueta: 'Motivo / detalle', ejemplo: 'cursó estudios y tramita analítico parcial…' },
    { clave: 'alumno', etiqueta: 'Alumno/a (si es familiar)', ejemplo: 'PÉREZ, Tomás' },
    { clave: 'vinculo', etiqueta: 'Vínculo familiar', ejemplo: 'madre del alumno' },
    { clave: 'escuela', etiqueta: 'Escuela', ejemplo: 'Escuela Secundaria Hölters' },
    { clave: 'diegep', etiqueta: 'DIEGEP', ejemplo: '4258' },
    { clave: 'localidad', etiqueta: 'Localidad', ejemplo: 'Villa Ballester' },
    { clave: 'fecha', etiqueta: 'Fecha (día de mes de año)', ejemplo: '18 de diciembre de 2026' },
    { clave: 'destinatario', etiqueta: 'Ante quién', ejemplo: 'quien corresponda' },
  ],
};

export function resolverMeta(uso: UsoPlantilla, meta?: PlantillaMeta | string | null): Required<PlantillaMeta> {
  const base = PRESETS_OFICIALES[uso];
  let obj: Partial<PlantillaMeta> = {};
  if (typeof meta === 'string') {
    try {
      const parsed = JSON.parse(meta);
      if (parsed && typeof parsed === 'object') obj = parsed as Partial<PlantillaMeta>;
    } catch {
      obj = {};
    }
  } else if (meta && typeof meta === 'object') {
    obj = meta;
  }
  const limpio: Partial<PlantillaMeta> = {};
  for (const [k, v] of Object.entries(obj)) {
    if (v !== undefined && v !== null) {
      (limpio as Record<string, unknown>)[k] = v;
    }
  }
  return { ...base, ...limpio, uso };
}

export function combinarFormatoMeta(
  base: Required<PlantillaMeta>,
  override?: Partial<FormatoConstancia> | null
): Required<PlantillaMeta> {
  if (!override) return base;
  const out: Required<PlantillaMeta> = { ...base };
  for (const [k, v] of Object.entries(override)) {
    if (v !== undefined && v !== null && String(v) !== '') {
      (out as Record<string, unknown>)[k] = v;
    }
  }
  return out;
}

export function armarContextoDocente(params: {
  docente: DocenteRow;
  institucion?: InstitucionRow | null;
  evento?: EventoRow | null;
  fecha: string;
  turno?: string;
  textoLaboral?: string;
  localidad?: string;
  destinatario?: string;
  pieFirma?: string;
}): Record<string, string> {
  const d = params.docente;
  const inst = params.institucion;
  const ev = params.evento;
  const m = String(params.fecha || '').match(/^(\d{4})-(\d{2})-(\d{2})/);
  const dia = m ? String(Number(m[3])) : '';
  const mes = m ? MESES[Number(m[2]) - 1] || '' : '';
  const anio = m ? m[1] : '';

  return {
    nombre_completo: `${d.apellido}, ${d.nombre}`.toUpperCase(),
    apellido: d.apellido,
    nombre: d.nombre,
    tratamiento: d.tratamiento || 'Prof.',
    tratamiento_art: tratamientoConArticulo(d.tratamiento),
    dni: formatearDni(d.dni) || '(sin DNI)',
    cargo: d.cargo || '',
    turno: params.turno || d.turno || '',
    cohorte: d.cohorte || '',
    escuela: inst?.escuela || 'Escuela Secundaria Hölters',
    cue: inst?.cue || '',
    diegep: inst?.diegep || '4258',
    distrito: inst?.distrito || 'General San Martín',
    region: inst?.region || '',
    nivel: inst?.nivel || 'Nivel Secundario',
    dia,
    mes,
    anio,
    fecha: fechaDiaMesAnio(params.fecha),
    fecha_en_letras: fechaEnLetras(params.fecha),
    jornada: ev ? formatoJornada(ev.titulo) : '',
    horas: ev ? String(ev.horas) : '',
    texto_laboral: (params.textoLaboral || '').trim(),
    localidad: (params.localidad || '').trim() || 'Villa Ballester',
    destinatario: (params.destinatario || '').trim() || 'quien corresponda',
    pie_firma:
      params.pieFirma !== undefined
        ? params.pieFirma.trim()
        : 'Dirección de Educación Secundaria',
  };
}

export function armarContextoGeneral(params: {
  tratamiento: string;
  nombreCompleto: string;
  dni?: string;
  vinculo?: string;
  alumno?: string;
  curso?: string;
  aniosCursados?: string;
  aniosRestantes?: string;
  modalidad?: string;
  promedio?: string;
  extras?: Record<string, string>;
  motivo: string;
  fecha: string;
  localidad?: string;
  destinatario?: string;
  pieFirma?: string;
  institucion?: InstitucionRow | null;
}): Record<string, string> {
  const inst = params.institucion;
  const trat = params.tratamiento.trim();
  const dniFmt = formatearDni(params.dni);
  let persona = `${trat ? `${tratamientoConArticulo(trat)} ` : ''}**${params.nombreCompleto.trim().toUpperCase()}**`;
  if (dniFmt) persona += `, DNI N° **${dniFmt}**`;
  if (params.alumno?.trim()) {
    const vinc = params.vinculo?.trim() || 'responsable de';
    persona += `, ${vinc} **${params.alumno.trim()}**${params.curso?.trim() ? ` (${params.curso.trim()})` : ''}`;
  } else if (params.curso?.trim()) {
    persona += `, de **${params.curso.trim()}**`;
  }
  persona += ',';

  const m = String(params.fecha || '').match(/^(\d{4})-(\d{2})-(\d{2})/);
  const nombreClean = params.nombreCompleto.trim();
  const alumnoClean = (params.alumno || '').trim();
  const extrasLimpios: Record<string, string> = {};
  if (params.extras) {
    for (const [k, v] of Object.entries(params.extras)) {
      extrasLimpios[k] = String(v || '').trim();
    }
  }
  const aniosCursados = (params.aniosCursados ?? extrasLimpios.anios_cursados ?? '').trim();
  const aniosRestantes = (params.aniosRestantes ?? extrasLimpios.anios_restantes ?? '').trim();
  const modalidad = (params.modalidad ?? extrasLimpios.modalidad ?? '').trim();
  const promedioRaw = (params.promedio ?? extrasLimpios.promedio ?? '').trim();
  const promedioFmt = formatearPromedioConLetras(promedioRaw);
  const promedioLetras = promedioEnLetras(promedioRaw);
  return {
    ...extrasLimpios,
    persona_completa: persona,
    tratamiento: trat,
    tratamiento_art: trat ? tratamientoConArticulo(trat) : '',
    nombre_completo: (nombreClean || alumnoClean).toUpperCase(),
    dni: dniFmt,
    vinculo: (params.vinculo || '').trim(),
    alumno: alumnoClean || nombreClean,
    curso: (params.curso || '').trim(),
    anios_cursados: aniosCursados,
    anios_restantes: aniosRestantes,
    modalidad,
    promedio: promedioFmt,
    promedio_numero: promedioRaw,
    promedio_en_letras: promedioLetras,
    motivo: params.motivo.trim(),
    escuela: inst?.escuela || 'Escuela Secundaria Hölters',
    cue: inst?.cue || '',
    diegep: inst?.diegep || '4258',
    distrito: inst?.distrito || 'General San Martín',
    region: inst?.region || '',
    nivel: inst?.nivel || 'Nivel Secundario',
    dia: m ? String(Number(m[3])) : '',
    mes: m ? MESES[Number(m[2]) - 1] || '' : '',
    anio: m ? m[1] : '',
    fecha: fechaDiaMesAnio(params.fecha),
    fecha_en_letras: fechaEnLetras(params.fecha),
    localidad: (params.localidad || '').trim() || 'Villa Ballester',
    destinatario: (params.destinatario || '').trim() || 'quien corresponda',
    pie_firma:
      params.pieFirma !== undefined
        ? params.pieFirma.trim()
        : 'Dirección de Educación Secundaria',
  };
}

const CLAVES_BASE_GENERAL = new Set([
  'persona_completa',
  'tratamiento',
  'tratamiento_art',
  'nombre_completo',
  'dni',
  'vinculo',
  'alumno',
  'curso',
  'motivo',
  'escuela',
  'cue',
  'diegep',
  'distrito',
  'region',
  'nivel',
  'dia',
  'mes',
  'anio',
  'fecha',
  'fecha_en_letras',
  'localidad',
  'destinatario',
  'pie_firma',
  'promedio_numero',
  'promedio_en_letras',
]);

/** Devuelve los marcadores adicionales (como anios_cursados u otros propios) presentes en el cuerpo de un modelo general. */
export function extraerCamposExtraGeneral(texto: string): string[] {
  const encontrados: string[] = [];
  const vistos = new Set<string>();
  const re = /\{\{\s*([a-zA-Z0-9_]+)\s*\}\}/g;
  let m: RegExpExecArray | null;
  while ((m = re.exec(String(texto || ''))) !== null) {
    const clave = m[1];
    if (!CLAVES_BASE_GENERAL.has(clave) && !vistos.has(clave)) {
      vistos.add(clave);
      encontrados.push(clave);
    }
  }
  return encontrados;
}

export function reemplazarMarcadores(texto: string, ctx: Record<string, string>): string {
  const res = String(texto || '').replace(/\{\{\s*([a-zA-Z0-9_]+)\s*\}\}/g, (_m, clave) => {
    return ctx[clave] !== undefined ? ctx[clave] : '';
  });
  // Evitar duplicaciones involuntarias cuando el modelo ya incluye "año" o "años completos"
  return res
    .replace(/(\baño\b(?:\*\*|\*|__)?)\s+año\b/gi, '$1')
    .replace(/(\baños?\s+completos?(?:\*\*|\*|__)?)\s+años?\s+completos?\b/gi, '$1')
    .replace(/(\baños(?:\*\*|\*|__)?)\s+años\b/gi, '$1');
}

export interface RunEstilo {
  texto: string;
  negrita?: boolean;
  cursiva?: boolean;
  subrayado?: boolean;
}

/** Parsea **negrita**, *cursiva* y __subrayado__ en runs limpios (compartido por vista previa A4 y Word .docx). */
export function parsearEstilosLinea(linea: string): RunEstilo[] {
  const runs: RunEstilo[] = [];
  const re = /(\*\*(?:(?!\*\*).)+\*\*|__(?:(?!__).)+__|\*[^*]+\*)/g;
  let last = 0;
  let match: RegExpExecArray | null;
  while ((match = re.exec(linea)) !== null) {
    if (match.index > last) {
      runs.push({ texto: linea.slice(last, match.index) });
    }
    const tok = match[0];
    if (tok.startsWith('**') && tok.endsWith('**')) {
      runs.push({ texto: tok.slice(2, -2), negrita: true });
    } else if (tok.startsWith('__') && tok.endsWith('__')) {
      runs.push({ texto: tok.slice(2, -2), subrayado: true });
    } else if (tok.startsWith('*') && tok.endsWith('*')) {
      runs.push({ texto: tok.slice(1, -1), cursiva: true });
    }
    last = re.lastIndex;
  }
  if (last < linea.length) {
    runs.push({ texto: linea.slice(last) });
  }
  return runs;
}

export function escaparHtml(s: string): string {
  return String(s || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

export function renderLineaHtml(linea: string): string {
  return parsearEstilosLinea(linea)
    .map((r) => {
      let t = escaparHtml(r.texto);
      if (r.negrita) t = `<strong>${t}</strong>`;
      if (r.cursiva) t = `<em>${t}</em>`;
      if (r.subrayado) t = `<u>${t}</u>`;
      return t;
    })
    .join('');
}

export type AlineacionCss = 'justify' | 'left' | 'center' | 'right';

export type BloqueParseado =
  | { tipo: 'espacio' }
  | { tipo: 'firmas'; columnas: string[] }
  | { tipo: 'texto'; align: AlineacionCss; contenido: string };

/**
 * Interpreta marcadores opcionales por párrafo (generados automáticamente al importar Word
 * o insertados desde el editor): [centro], [izq], [der], [just], [espacio] y [firmas] A | B.
 */
export function parsearBloqueCuerpo(
  bloque: string,
  alignDefecto: AlineacionCss
): BloqueParseado {
  const trimmed = String(bloque || '').trim();
  if (/^\[espacio\]$/i.test(trimmed)) {
    return { tipo: 'espacio' };
  }
  const mFirmas = trimmed.match(/^\[firmas\]\s*(.+)$/i);
  if (mFirmas) {
    const columnas = mFirmas[1]
      .split('|')
      .map((s) => s.trim())
      .filter(Boolean);
    if (columnas.length) return { tipo: 'firmas', columnas };
  }
  const mAlign = trimmed.match(/^\[(centro|izq|der|just)\]\s*([\s\S]*)$/i);
  if (mAlign) {
    const tag = mAlign[1].toLowerCase();
    const map: Record<string, AlineacionCss> = {
      centro: 'center',
      izq: 'left',
      der: 'right',
      just: 'justify',
    };
    return { tipo: 'texto', align: map[tag] || alignDefecto, contenido: mAlign[2] };
  }
  return { tipo: 'texto', align: alignDefecto, contenido: bloque };
}
