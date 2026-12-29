export type EstadoDocente = 'activo' | 'baja' | 'jubilado' | 'licencia' | 'fallecido';
export type UsoPlantilla = 'laboral' | 'jornada' | 'general';
export type TipoAsset = 'membrete' | 'sello' | 'firma';

export interface InstitucionRow {
  id: number;
  escuela: string;
  cue: string;
  diegep: string;
  distrito: string;
  representante_legal: string;
  nivel: string;
  region: string;
  sello: string;
  actualizado_por?: string;
  actualizado_en?: string;
}

export interface DocenteRow {
  id: number;
  apellido: string;
  nombre: string;
  tratamiento: string;
  dni: string | null;
  cohorte: string;
  email: string;
  telefono: string;
  telefono2: string;
  fecha_nacimiento: string | null;
  cargo: string;
  turno: string;
  estado: EstadoDocente;
  fecha_ingreso: string | null;
  fecha_baja: string | null;
  observaciones: string;
  busqueda: string;
  institucion_id: number | null;
  en_listas: boolean;
  actualizado_por?: string;
  actualizado_en?: string;
}

export interface PeriodoRow {
  id: number;
  docente_id: number;
  desde: string | null;
  hasta: string | null;
  estado: EstadoDocente;
  motivo: string;
  hasta_desconocida: boolean;
  actualizado_por?: string;
  actualizado_en?: string;
}

export interface CampoExtraRow {
  id: number;
  nombre: string;
}

export interface ValorExtraRow {
  docente_id: number;
  campo_id: number;
  valor: string;
}

export interface EventoRow {
  id: number;
  titulo: string;
  fecha: string;
  horas: number;
  actualizado_por?: string;
  actualizado_en?: string;
}

export interface AsistenciaRow {
  evento_id: number;
  docente_id: number;
  emitida: string | null;
}

export interface FormatoConstancia {
  fuente: 'Calibri' | 'Arial' | 'Times New Roman' | 'Georgia';
  tamano_cuerpo: number;
  tamano_titulo: number;
  interlineado: number;
  alineacion: 'justificado' | 'izquierda' | 'centrado';
  posicion_vertical: 'pegado' | 'normal' | 'medio' | 'centrado';
  espacio_firma: 'compacto' | 'normal' | 'amplio';
  titulo_negrita: boolean;
  titulo_cursiva: boolean;
  titulo_subrayado: boolean;
  sello_tamano: number;
  firma_tamano: number;
  sello_posicion: 'balanceado' | 'izquierda' | 'juntos_derecha' | 'invertidos';
  sello_desplazamiento: number;
  sello_desplazamiento_y: number;
  firma_desplazamiento_x: number;
  firma_desplazamiento_y: number;
}

export interface PlantillaMeta extends Partial<FormatoConstancia> {
  uso?: UsoPlantilla;
  titulo?: string;
  membrete?: string; // 'holters' | 'pnfp' | 'texto' | 'ninguno' | asset.id
  membrete_l1?: string;
  membrete_l2?: string;
  membrete_l3?: string;
  cuerpo?: string;
  pie_firma?: string;
}

export interface PlantillaRow {
  id: number;
  nombre: string;
  uso: UsoPlantilla;
  predeterminada_para: string;
  editable: boolean;
  storage_path: string;
  meta: PlantillaMeta;
  actualizado_por?: string;
  actualizado_en?: string;
}

export interface AssetRow {
  id: string;
  tipo: TipoAsset;
  nombre: string;
  storage_path: string;
  footer_storage_path: string;
  mime: string;
  actualizado_por?: string;
  actualizado_en?: string;
}

export interface HsAnioRow {
  anio: number;
  corte: string;
  escuela_1: string;
  escuela_2: string;
  anotaciones: string;
  actualizado_por?: string;
  actualizado_en?: string;
}

export interface HsFilaRow {
  id: number;
  anio: number;
  docente_id: number | null;
  nombre: string;
  orden: number;
  anterior: string | null;
  sub_1: string;
  sub_2: string;
  nosub_1: string;
  nosub_2: string;
  fuera: string;
  nota: string;
  actualizado_por?: string;
  actualizado_en?: string;
}

export interface ConstanciaGeneralRow {
  id: number;
  emitida_en: string;
  fecha: string;
  tratamiento: string;
  nombre_completo: string;
  dni: string;
  vinculo: string;
  alumno: string;
  curso: string;
  motivo: string;
  localidad: string;
  destinatario: string;
  formato: string;
  firma: string;
  sello: string;
  pie_firma: string;
  plantilla_id: number | null;
  emitida_por: string;
}

export interface ConstanciaLaboralRow {
  id: number;
  emitida_en: string;
  docente_id: number | null;
  docente_nombre: string;
  docente_dni: string;
  fecha: string;
  texto_laboral: string;
  localidad: string;
  destinatario: string;
  formato: string;
  firma: string;
  sello: string;
  pie_firma: string;
  plantilla_id: number | null;
  emitida_por: string;
}

export interface UsuarioHabilitadoRow {
  email: string;
  rol: 'admin' | 'editor' | 'lectura';
  notas: string;
  activo: boolean;
  creado_en: string;
}

export interface FeriadoItem {
  fecha: string; // YYYY-MM-DD
  nombre: string;
  tipo: string;
}

export interface DatosCompletos {
  instituciones: InstitucionRow[];
  docentes: DocenteRow[];
  periodos: PeriodoRow[];
  camposExtra: CampoExtraRow[];
  valoresExtra: ValorExtraRow[];
  eventos: EventoRow[];
  asistencias: AsistenciaRow[];
  plantillas: PlantillaRow[];
  assets: AssetRow[];
  hsAnios: HsAnioRow[];
  hsFilas: HsFilaRow[];
  constanciasGenerales: ConstanciaGeneralRow[];
  constanciasLaborales: ConstanciaLaboralRow[];
  usuarios: UsuarioHabilitadoRow[];
  configApp: Record<string, string>;
}
