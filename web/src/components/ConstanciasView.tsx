import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import {
  ArrowRight,
  Check,
  ChevronDown,
  CloudUpload,
  Download,
  ExternalLink,
  Eye,
  FileText,
  Loader2,
  Pencil,
  Plus,
  Printer,
  RotateCcw,
  Settings,
  SlidersHorizontal,
  Trash2,
  Users,
  X,
} from 'lucide-react';
import {
  DEFAULT_DRIVE_FOLDER_ID,
  crearEvento,
  eliminarConstanciaGeneral,
  eliminarConstanciaLaboral,
  eliminarEvento,
  guardarAsistentesEvento,
  guardarConfigApp,
  guardarConstanciaEnDrive,
  marcarConstanciasJornadaEmitidas,
  obtenerAssetUrl,
  registrarConstanciaGeneral,
  registrarConstanciaLaboral,
} from '../lib/api';
import {
  armarContextoDocente,
  armarContextoGeneral,
  combinarFormatoMeta,
  extraerCamposExtraGeneral,
  formatearPromedioConLetras,
  resolverMeta,
} from '../lib/constancias';
import {
  descargarBlob,
  generarConstanciaDocx,
  generarConstanciasPdf,
  generarConstanciasPdfBase64,
  imprimirConstanciasA4,
  nombreArchivoSeguro,
} from '../lib/documentos';
import { ESTADOS_INFO, activosEn, formatearDni, formatearFecha, sinTildes } from '../lib/historial';
import type {
  AssetRow,
  AsistenciaRow,
  ConstanciaGeneralRow,
  ConstanciaLaboralRow,
  DocenteRow,
  EventoRow,
  FormatoConstancia,
  InstitucionRow,
  PeriodoRow,
  PlantillaRow,
} from '../types';
import { HojaA4Preview } from './HojaA4Preview';

interface ConstanciasViewProps {
  docentes: DocenteRow[];
  periodos: PeriodoRow[];
  instituciones: InstitucionRow[];
  eventos: EventoRow[];
  asistencias: AsistenciaRow[];
  plantillas: PlantillaRow[];
  assets: AssetRow[];
  assetUrls: Record<string, string>;
  constanciasLaborales: ConstanciaLaboralRow[];
  constanciasGenerales: ConstanciaGeneralRow[];
  configApp: Record<string, string>;
  preselectDocenteId?: number | null;
  onClearPreselect?: () => void;
  userEmail: string;
  onIrModelos: () => void;
  onRefresh: () => Promise<void>;
  onToast: (msg: string, isError?: boolean) => void;
}

interface MotivoRapido {
  label: string;
  txt: string;
}

const MOTIVOS_LAB: MotivoRapido[] = [
  { label: 'Trabajo actual', txt: 'trabaja en la Institución sito en la calle Independencia 5886 de la localidad de Villa Ballester, partido de General San Martín' },
  { label: 'Días y horarios', txt: 'cumple funciones docentes en esta Institución los días lunes y miércoles de 07:45 a 12:15 hs' },
  { label: 'Servicios', txt: 'prestó servicios docentes en esta Institución desempeñándose con responsabilidad y compromiso' },
  { label: 'Reunión / acto', txt: 'asistió a la reunión institucional convocada por la Dirección del establecimiento' },
];

const MOTIVOS_GEN: MotivoRapido[] = [
  { label: 'Analítico parcial en trámite', txt: 'cursó estudios en este establecimiento educativo y se encuentra en trámite su certificado analítico parcial de estudios' },
  { label: 'Constancia de pase', txt: 'solicitó el pase de este establecimiento educativo para continuar sus estudios en otra institución' },
  { label: 'Alumno regular', txt: 'es alumno/a regular de este establecimiento educativo durante el ciclo lectivo vigente' },
  { label: 'Reunión escolar', txt: 'asistió a la reunión informativa convocada por la Dirección de Educación Secundaria' },
  { label: 'Entrevista', txt: 'concurrió a una entrevista pedagógica con el Equipo Directivo del establecimiento' },
  { label: 'Trámite / retiro', txt: 'concurrió al establecimiento educativo para realizar trámites administrativos escolares' },
  { label: 'Acto escolar', txt: 'participó del acto escolar realizado en las instalaciones del colegio' },
];

function parsearMotivos(raw: string | undefined, fallback: MotivoRapido[]): MotivoRapido[] {
  if (!raw) return fallback;
  try {
    const parsed = JSON.parse(raw);
    if (Array.isArray(parsed)) {
      const limpios = parsed
        .filter((x) => x && typeof x.label === 'string' && typeof x.txt === 'string')
        .map((x) => ({ label: x.label.trim(), txt: x.txt.trim() }))
        .filter((x) => x.label && x.txt);
      if (limpios.length) return limpios;
    }
  } catch {
    // usar fallback
  }
  return fallback;
}

const TRATAMIENTOS_DEFAULT: string[] = [
  'el/la alumno/a',
  'el alumno',
  'la alumna',
  'el/la egresado/a',
  'el egresado',
  'la egresada',
  'el/la estudiante',
  'el/la docente',
  'el Prof.',
  'la Prof.',
  'Sra.',
  'Sr.',
];

function parsearTratamientos(raw: string | undefined): string[] {
  if (!raw) return TRATAMIENTOS_DEFAULT;
  try {
    const parsed = JSON.parse(raw);
    if (Array.isArray(parsed)) {
      const vistos = new Set<string>();
      const validos = parsed
        .map((x) => String(x || '').trim())
        .filter((x) => {
          if (!x) return false;
          const k = x.toLowerCase();
          if (vistos.has(k)) return false;
          vistos.add(k);
          return true;
        });
      if (validos.length) return validos;
    }
  } catch {
    // usar predeterminados
  }
  return TRATAMIENTOS_DEFAULT;
}

function CampoTratamiento(props: {
  value: string;
  onChange: (val: string) => void;
  opciones: string[];
  onGuardarOpcion: (nuevo: string) => Promise<void>;
  onQuitarOpcion: (item: string) => Promise<void>;
  placeholder?: string;
}) {
  const [abierto, setAbierto] = useState(false);
  const [guardando, setGuardando] = useState(false);
  const wrapRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!abierto) return;
    const onDocDown = (e: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) {
        setAbierto(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setAbierto(false);
    };
    document.addEventListener('mousedown', onDocDown);
    window.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDocDown);
      window.removeEventListener('keydown', onKey);
    };
  }, [abierto]);

  const limpio = props.value.trim();
  const yaExiste =
    !limpio || props.opciones.some((o) => o.toLowerCase() === limpio.toLowerCase());

  async function guardarActual() {
    if (!limpio || yaExiste || guardando) return;
    setGuardando(true);
    try {
      await props.onGuardarOpcion(limpio);
    } finally {
      setGuardando(false);
    }
  }

  return (
    <div className="combo-trat" ref={wrapRef}>
      <div className="combo-trat-row">
        <input
          type="text"
          placeholder={props.placeholder || 'Escribí o elegí un tratamiento…'}
          value={props.value}
          onChange={(e) => props.onChange(e.target.value)}
          onFocus={() => setAbierto(true)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && limpio && !yaExiste) {
              e.preventDefault();
              void guardarActual();
            }
          }}
        />
        <button
          type="button"
          className="combo-trat-toggle"
          title="Ver opciones de tratamiento"
          onMouseDown={(e) => e.preventDefault()}
          onClick={() => setAbierto((v) => !v)}
        >
          <ChevronDown size={14} />
        </button>
      </div>

      {!abierto && !yaExiste && (
        <button
          type="button"
          className="combo-trat-save"
          disabled={guardando}
          onClick={() => void guardarActual()}
          title="Guardar este tratamiento para poder elegirlo en próximas constancias"
        >
          <Plus size={11} /> {guardando ? 'Guardando…' : `Guardar «${limpio}»`}
        </button>
      )}

      {abierto && (
        <div className="combo-trat-menu" role="listbox">
          {!yaExiste && (
            <button
              type="button"
              className="combo-trat-add"
              disabled={guardando}
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => {
                void guardarActual();
                setAbierto(false);
              }}
            >
              <Plus size={12} /> {guardando ? 'Guardando…' : `Guardar «${limpio}» en la lista`}
            </button>
          )}
          {props.opciones.map((op) => {
            const activo = op.toLowerCase() === limpio.toLowerCase();
            return (
              <div key={op} className={`combo-trat-item ${activo ? 'active' : ''}`}>
                <button
                  type="button"
                  className="combo-trat-opt"
                  onMouseDown={(e) => e.preventDefault()}
                  onClick={() => {
                    props.onChange(op);
                    setAbierto(false);
                  }}
                >
                  {op}
                </button>
                {props.opciones.length > 1 && (
                  <button
                    type="button"
                    className="combo-trat-del"
                    title={`Quitar «${op}» de la lista`}
                    onMouseDown={(e) => e.preventDefault()}
                    onClick={() => void props.onQuitarOpcion(op)}
                  >
                    <X size={12} />
                  </button>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

function EditorMotivosRapidos(props: {
  titulo: string;
  motivos: MotivoRapido[];
  textoActual: string;
  predeterminados: MotivoRapido[];
  guardando: boolean;
  onGuardar: (lista: MotivoRapido[]) => Promise<void>;
  onCerrar: () => void;
}) {
  const [lista, setLista] = useState<MotivoRapido[]>(() => props.motivos.map((m) => ({ ...m })));
  const bodyRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') props.onCerrar();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [props]);

  function actualizar(idx: number, campo: 'label' | 'txt', valor: string) {
    setLista((prev) => prev.map((it, i) => (i === idx ? { ...it, [campo]: valor } : it)));
  }

  function agregarItem(item: MotivoRapido) {
    setLista((prev) => [...prev, item]);
    requestAnimationFrame(() => {
      if (bodyRef.current) {
        bodyRef.current.scrollTo({ top: bodyRef.current.scrollHeight, behavior: 'smooth' });
      }
    });
  }

  return (
    <div
      className="modal-bg"
      role="dialog"
      aria-modal="true"
      aria-label={props.titulo}
      onClick={(e) => {
        if (e.target === e.currentTarget) props.onCerrar();
      }}
    >
      <div className="modal-card">
        <div className="modal-head">
          <div>
            <h3 style={{ margin: 0, fontSize: 16, fontWeight: 800 }}>{props.titulo}</h3>
            <p className="sub" style={{ margin: '2px 0 0' }}>
              Los cambios se guardan en Supabase y quedan disponibles en todas las PCs.
            </p>
          </div>
          <div className="row" style={{ gap: 6 }}>
            <button
              type="button"
              className="btn btn-sm btn-ghost"
              onClick={() => setLista(props.predeterminados.map((m) => ({ ...m })))}
              title="Volver a los 4 motivos originales"
            >
              <RotateCcw size={13} /> Predeterminados
            </button>
            <button
              type="button"
              className="btn btn-sm btn-ghost"
              onClick={props.onCerrar}
              aria-label="Cerrar"
            >
              <X size={16} />
            </button>
          </div>
        </div>

        <div className="modal-body" ref={bodyRef}>
          {lista.length === 0 ? (
            <p className="sub" style={{ margin: '12px 0', textAlign: 'center' }}>
              No hay motivos en la lista. Tocá <strong>+ Nuevo motivo</strong> abajo para agregar uno.
            </p>
          ) : (
            lista.map((m, i) => (
              <div key={i} className="motivo-edit-card">
                <div className="row" style={{ gap: 8 }}>
                  <span className="step-num">{i + 1}</span>
                  <input
                    type="text"
                    style={{ flex: 1, fontWeight: 700, fontSize: 13 }}
                    placeholder="Nombre del botón (ej. Viaje a Alemania, Trabajo actual…)"
                    value={m.label}
                    onChange={(e) => actualizar(i, 'label', e.target.value)}
                  />
                  <button
                    type="button"
                    className="btn btn-sm btn-danger"
                    title="Quitar este motivo"
                    onClick={() => setLista((prev) => prev.filter((_, idx) => idx !== i))}
                  >
                    <Trash2 size={13} /> Quitar
                  </button>
                </div>
                <textarea
                  rows={4}
                  style={{ lineHeight: 1.5, fontSize: 13, resize: 'vertical', minHeight: 88 }}
                  placeholder="Escribí el texto completo que se insertará al hacer clic en este botón…"
                  value={m.txt}
                  onChange={(e) => actualizar(i, 'txt', e.target.value)}
                />
              </div>
            ))
          )}
        </div>

        <div className="modal-foot">
          <div className="row" style={{ gap: 6 }}>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => agregarItem({ label: '', txt: '' })}
            >
              <Plus size={13} /> Nuevo motivo
            </button>
            {props.textoActual.trim() && (
              <button
                type="button"
                className="btn btn-sm"
                onClick={() =>
                  agregarItem({ label: 'Motivo personalizado', txt: props.textoActual.trim() })
                }
              >
                + Guardar texto actual
              </button>
            )}
          </div>
          <div className="row" style={{ gap: 8 }}>
            <button type="button" className="btn" onClick={props.onCerrar}>
              Cancelar
            </button>
            <button
              type="button"
              className="btn btn-primary"
              disabled={props.guardando}
              onClick={() => {
                const limpios = lista
                  .map((x) => ({ label: x.label.trim(), txt: x.txt.trim() }))
                  .filter((x) => x.label && x.txt);
                void props.onGuardar(limpios);
              }}
            >
              <Check size={14} /> {props.guardando ? 'Guardando…' : 'Guardar motivos'}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

const DOCENTE_PREVIEW_FALLBACK: DocenteRow = {
  id: 0,
  apellido: 'GARCÍA',
  nombre: 'Laura Beatriz',
  tratamiento: 'Prof.',
  dni: '28451902',
  cohorte: '2018',
  email: '',
  telefono: '',
  telefono2: '',
  fecha_nacimiento: null,
  cargo: 'Profesora',
  turno: 'MAÑANA',
  estado: 'activo',
  fecha_ingreso: null,
  fecha_baja: null,
  observaciones: '',
  busqueda: '',
  institucion_id: null,
  en_listas: true,
};

function PanelAjusteFormato(props: {
  fmt: Partial<FormatoConstancia>;
  metaBase: Required<FormatoConstancia>;
  onChange: (next: Partial<FormatoConstancia>) => void;
  onReset: () => void;
  onIrModelos: () => void;
}) {
  const { fmt, metaBase, onChange } = props;
  const hayAjustes = Object.values(fmt).some((v) => v !== undefined);
  const posActual = fmt.posicion_vertical ?? metaBase.posicion_vertical;
  const espActual = fmt.espacio_firma ?? metaBase.espacio_firma;
  const alignActual = fmt.alineacion ?? metaBase.alineacion;
  const interActual = Number(fmt.interlineado ?? metaBase.interlineado);
  const selloTamActual = Number(fmt.sello_tamano ?? metaBase.sello_tamano ?? 125);
  const firmaTamActual = Number(fmt.firma_tamano ?? metaBase.firma_tamano ?? 115);
  const selloPosActual = fmt.sello_posicion ?? metaBase.sello_posicion ?? 'balanceado';
  const hayPosManual =
    (Number(fmt.sello_desplazamiento ?? metaBase.sello_desplazamiento ?? 0) !== 0) ||
    (Number(fmt.sello_desplazamiento_y ?? metaBase.sello_desplazamiento_y ?? 0) !== 0) ||
    (Number(fmt.firma_desplazamiento_x ?? metaBase.firma_desplazamiento_x ?? 0) !== 0) ||
    (Number(fmt.firma_desplazamiento_y ?? metaBase.firma_desplazamiento_y ?? 0) !== 0) ||
    selloTamActual !== 125 ||
    firmaTamActual !== 115;

  function setCampo<K extends keyof FormatoConstancia>(clave: K, valor: FormatoConstancia[K] | undefined) {
    const next: Partial<FormatoConstancia> = { ...fmt };
    if (valor === undefined) delete next[clave];
    else next[clave] = valor;
    onChange(next);
  }

  return (
    <div className="stack-sm" style={{ paddingTop: 12, borderTop: '1px solid var(--border-soft)' }}>
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <strong style={{ fontSize: 12.5 }}>Ajustar formato de esta hoja</strong>
        <div className="row" style={{ gap: 4 }}>
          {hayAjustes && (
            <button type="button" className="btn btn-sm btn-ghost" onClick={props.onReset}>
              <RotateCcw size={12} /> Del modelo
            </button>
          )}
          <button
            type="button"
            className="btn btn-sm btn-ghost"
            onClick={props.onIrModelos}
            title="Ir a editar el modelo base, membretes, sellos o firmas para todas las constancias futuras"
          >
            <Settings size={12} /> Editar modelo base
          </button>
        </div>
      </div>

      <div className="form-2">
        <div className="field">
          <label>Tipografía</label>
          <select
            value={fmt.fuente || ''}
            onChange={(e) =>
              setCampo('fuente', (e.target.value || undefined) as FormatoConstancia['fuente'] | undefined)
            }
          >
            <option value="">Según el modelo ({metaBase.fuente})</option>
            <option value="Calibri">Calibri</option>
            <option value="Arial">Arial</option>
            <option value="Times New Roman">Times New Roman</option>
            <option value="Georgia">Georgia</option>
          </select>
        </div>
        <div className="field">
          <label>Tamaño de letra</label>
          <select
            value={fmt.tamano_cuerpo || ''}
            onChange={(e) =>
              setCampo('tamano_cuerpo', e.target.value ? Number(e.target.value) : undefined)
            }
          >
            <option value="">Según el modelo ({metaBase.tamano_cuerpo} pt)</option>
            <option value="10">10 pt</option>
            <option value="11">11 pt</option>
            <option value="12">12 pt</option>
            <option value="13">13 pt</option>
            <option value="14">14 pt</option>
            <option value="15">15 pt</option>
          </select>
        </div>
      </div>

      <div className="field">
        <label>Alineación</label>
        <div className="seg-ctrl">
          {([
            ['justificado', 'Justificado'],
            ['izquierda', 'Izquierda'],
            ['centrado', 'Centrado'],
          ] as const).map(([val, lbl]) => (
            <button
              key={val}
              type="button"
              className={`seg-btn ${alignActual === val ? 'on' : ''}`}
              onClick={() => setCampo('alineacion', val)}
            >
              {lbl}
            </button>
          ))}
        </div>
      </div>

      <div className="field">
        <label>Interlineado</label>
        <div className="seg-ctrl c4">
          {([
            [1.15, '1.15'],
            [1.35, '1.35'],
            [1.5, '1.50'],
            [1.75, '1.75'],
          ] as const).map(([val, lbl]) => (
            <button
              key={val}
              type="button"
              className={`seg-btn ${interActual === val ? 'on' : ''}`}
              onClick={() => setCampo('interlineado', val)}
            >
              {lbl}
            </button>
          ))}
        </div>
      </div>

      <div className="field">
        <label>Bajar texto debajo del membrete</label>
        <div className="seg-ctrl c4">
          {([
            ['pegado', 'Pegado'],
            ['normal', 'Normal'],
            ['medio', 'Más abajo'],
            ['centrado', 'Al medio'],
          ] as const).map(([val, lbl]) => (
            <button
              key={val}
              type="button"
              className={`seg-btn ${posActual === val ? 'on' : ''}`}
              onClick={() => setCampo('posicion_vertical', val)}
            >
              {lbl}
            </button>
          ))}
        </div>
      </div>

      <div className="field">
        <label>Espacio antes de la firma</label>
        <div className="seg-ctrl">
          {([
            ['compacto', 'Compacto'],
            ['normal', 'Normal'],
            ['amplio', 'Amplio'],
          ] as const).map(([val, lbl]) => (
            <button
              key={val}
              type="button"
              className={`seg-btn ${espActual === val ? 'on' : ''}`}
              onClick={() => setCampo('espacio_firma', val)}
            >
              {lbl}
            </button>
          ))}
        </div>
      </div>

      <div className="stack-sm" style={{ paddingTop: 10, borderTop: '1px solid var(--border-soft)' }}>
        <div className="row" style={{ justifyContent: 'space-between' }}>
          <strong style={{ fontSize: 12 }}>Sello y firma (ubicación con el mouse)</strong>
          {hayPosManual && (
            <button
              type="button"
              className="btn btn-sm btn-ghost"
              style={{ padding: '1px 6px', fontSize: 11 }}
              onClick={() =>
                onChange({
                  ...fmt,
                  sello_desplazamiento: 0,
                  sello_desplazamiento_y: 0,
                  firma_desplazamiento_x: 0,
                  firma_desplazamiento_y: 0,
                  sello_tamano: 125,
                  firma_tamano: 115,
                })
              }
            >
              <RotateCcw size={11} /> Restablecer
            </button>
          )}
        </div>
        <span className="hint" style={{ fontSize: 11, lineHeight: 1.35 }}>
          Arrastrá el <strong>sello</strong> o la <strong>firma</strong> directamente en la hoja A4 para ubicarlos donde quieras. Desde su esquina azul podés agrandarlos o achicarlos.
        </span>
        <div className="field">
          <label>Posición inicial rápida</label>
          <div className="seg-ctrl c4">
            {([
              ['balanceado', 'Más al centro'],
              ['izquierda', 'Extremos'],
              ['juntos_derecha', 'Juntos der.'],
              ['invertidos', 'Invertidos'],
            ] as const).map(([val, lbl]) => (
              <button
                key={val}
                type="button"
                className={`seg-btn ${selloPosActual === val ? 'on' : ''}`}
                onClick={() =>
                  onChange({
                    ...fmt,
                    sello_posicion: val,
                    sello_desplazamiento: 0,
                    sello_desplazamiento_y: 0,
                    firma_desplazamiento_x: 0,
                    firma_desplazamiento_y: 0,
                  })
                }
              >
                {lbl}
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

export function ConstanciasView(props: ConstanciasViewProps) {
  const [tab, setTab] = useState<'laboral' | 'jornadas' | 'generales'>('laboral');
  const [labSubTab, setLabSubTab] = useState<'fmt' | 'cont' | 'hist'>('fmt');
  const [genSubTab, setGenSubTab] = useState<'fmt' | 'cont' | 'hist'>('fmt');
  const [jornSubView, setJornSubView] = useState<'asist' | 'prev' | 'fmt'>('asist');
  const [editMotivosLab, setEditMotivosLab] = useState(false);
  const [editMotivosGen, setEditMotivosGen] = useState(false);
  const [guardandoMotivos, setGuardandoMotivos] = useState(false);
  const [accionEnCurso, setAccionEnCurso] = useState<null | 'pdf' | 'drive' | 'imprimir' | 'docx'>(null);
  const emitiendo = accionEnCurso !== null;
  const [ultimoDrive, setUltimoDrive] = useState<{
    nombre: string;
    url: string;
    carpeta: string;
  } | null>(null);

  const motivosLab = useMemo(
    () => parsearMotivos(props.configApp?.motivos_rapidos_laboral, MOTIVOS_LAB),
    [props.configApp?.motivos_rapidos_laboral]
  );
  const motivosGen = useMemo(
    () => parsearMotivos(props.configApp?.motivos_rapidos_general, MOTIVOS_GEN),
    [props.configApp?.motivos_rapidos_general]
  );
  const tratamientosOpciones = useMemo(
    () => parsearTratamientos(props.configApp?.tratamientos_guardados),
    [props.configApp?.tratamientos_guardados]
  );

  async function guardarListaTratamientos(nuevaLista: string[], mensaje?: string) {
    try {
      await guardarConfigApp('tratamientos_guardados', JSON.stringify(nuevaLista), props.userEmail);
      await props.onRefresh();
      if (mensaje) props.onToast(mensaje);
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'No se pudo guardar el tratamiento', true);
    }
  }

  async function handleAgregarTratamiento(valor: string, silencioso = false) {
    const limpio = valor.trim();
    if (!limpio) return;
    if (tratamientosOpciones.some((o) => o.toLowerCase() === limpio.toLowerCase())) return;
    const nueva = [...tratamientosOpciones, limpio];
    await guardarListaTratamientos(
      nueva,
      silencioso ? undefined : `Tratamiento «${limpio}» guardado en la lista`
    );
  }

  async function handleQuitarTratamiento(item: string) {
    const nueva = tratamientosOpciones.filter((o) => o.toLowerCase() !== item.toLowerCase());
    if (!nueva.length) return;
    await guardarListaTratamientos(nueva, `Quitado «${item}» de la lista`);
  }

  async function handleGuardarMotivos(tipo: 'laboral' | 'general', lista: MotivoRapido[]) {
    if (!lista.length) {
      props.onToast('Agregá al menos un motivo con nombre y texto.', true);
      return;
    }
    setGuardandoMotivos(true);
    try {
      const clave = tipo === 'laboral' ? 'motivos_rapidos_laboral' : 'motivos_rapidos_general';
      await guardarConfigApp(clave, JSON.stringify(lista), props.userEmail);
      await props.onRefresh();
      if (tipo === 'laboral') setEditMotivosLab(false);
      else setEditMotivosGen(false);
      props.onToast('Motivos rápidos guardados');
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'No se pudieron guardar los motivos', true);
    } finally {
      setGuardandoMotivos(false);
    }
  }

  const hoy = new Date().toISOString().slice(0, 10);

  const sellos = useMemo(() => props.assets.filter((a) => a.tipo === 'sello'), [props.assets]);
  const firmas = useMemo(() => props.assets.filter((a) => a.tipo === 'firma'), [props.assets]);
  const membretes = useMemo(() => props.assets.filter((a) => a.tipo === 'membrete'), [props.assets]);

  const resolverImagenes = (membreteClave: string, selloId: string, firmaId: string) => {
    let headerImgUrl = '';
    let footerImgUrl = '';
    if (membreteClave === 'holters') {
      headerImgUrl = '/membretes/holters_header.png';
      footerImgUrl = '/membretes/holters_footer.png';
    } else if (membreteClave === 'pnfp') {
      headerImgUrl = '/membretes/pnfp_header.jpeg';
    } else if (membreteClave && membreteClave !== 'texto' && membreteClave !== 'ninguno') {
      const m = membretes.find((x) => x.id === membreteClave);
      if (m) {
        headerImgUrl = props.assetUrls[m.storage_path] || '';
        footerImgUrl = m.footer_storage_path ? props.assetUrls[m.footer_storage_path] || '' : '';
      }
    }
    const selloObj = sellos.find((x) => x.id === selloId);
    const firmaObj = firmas.find((x) => x.id === firmaId);
    return {
      headerImgUrl,
      footerImgUrl,
      selloImgUrl: selloObj ? props.assetUrls[selloObj.storage_path] || '' : '',
      firmaImgUrl: firmaObj ? props.assetUrls[firmaObj.storage_path] || '' : '',
    };
  };

  /** Resuelve URLs frescas de Supabase Storage antes de imprimir o descargar (evita URLs firmadas vencidas). */
  const resolverImagenesFrescas = async (membreteClave: string, selloId: string, firmaId: string) => {
    let headerImgUrl = '';
    let footerImgUrl = '';
    if (membreteClave === 'holters') {
      headerImgUrl = '/membretes/holters_header.png';
      footerImgUrl = '/membretes/holters_footer.png';
    } else if (membreteClave === 'pnfp') {
      headerImgUrl = '/membretes/pnfp_header.jpeg';
    } else if (membreteClave && membreteClave !== 'texto' && membreteClave !== 'ninguno') {
      const m = membretes.find((x) => x.id === membreteClave);
      if (m) {
        headerImgUrl = (await obtenerAssetUrl(m.storage_path)) || props.assetUrls[m.storage_path] || '';
        footerImgUrl = m.footer_storage_path
          ? (await obtenerAssetUrl(m.footer_storage_path)) || props.assetUrls[m.footer_storage_path] || ''
          : '';
      }
    }
    const selloObj = sellos.find((x) => x.id === selloId);
    const firmaObj = firmas.find((x) => x.id === firmaId);
    const [selloImgUrl, firmaImgUrl] = await Promise.all([
      selloObj
        ? obtenerAssetUrl(selloObj.storage_path).then((u) => u || props.assetUrls[selloObj.storage_path] || '')
        : Promise.resolve(''),
      firmaObj
        ? obtenerAssetUrl(firmaObj.storage_path).then((u) => u || props.assetUrls[firmaObj.storage_path] || '')
        : Promise.resolve(''),
    ]);
    return { headerImgUrl, footerImgUrl, selloImgUrl, firmaImgUrl };
  };

  // ── ESTADO TAB LABORAL ───────────────────────────────────────────────────
  const docsOrdenados = useMemo(
    () =>
      [...props.docentes].sort((a, b) =>
        sinTildes(`${a.apellido} ${a.nombre}`).localeCompare(sinTildes(`${b.apellido} ${b.nombre}`))
      ),
    [props.docentes]
  );

  const [labBuscar, setLabBuscar] = useState('');
  const [labHistBuscar, setLabHistBuscar] = useState('');
  const [labDocId, setLabDocId] = useState<number>(docsOrdenados[0]?.id || 0);
  const [labTrat, setLabTrat] = useState('');
  const [labTexto, setLabTexto] = useState(MOTIVOS_LAB[0].txt);
  const [labFecha, setLabFecha] = useState(hoy);
  const [labLoc, setLabLoc] = useState('Villa Ballester');
  const [labDest, setLabDest] = useState('quien corresponda');
  const [labPlantillaId, setLabPlantillaId] = useState('');
  const [labSello, setLabSello] = useState('');
  const [labFirma, setLabFirma] = useState('');
  const [labPie, setLabPie] = useState('Dirección de Educación Secundaria');
  const [labFmt, setLabFmt] = useState<Partial<FormatoConstancia>>({});
  const [undoLab, setUndoLab] = useState<string[]>([]);

  useEffect(() => {
    if (props.preselectDocenteId) {
      setTab('laboral');
      setLabSubTab('cont');
      setLabDocId(props.preselectDocenteId);
      props.onClearPreselect?.();
    } else if (!labDocId && docsOrdenados[0]) {
      setLabDocId(docsOrdenados[0].id);
    }
  }, [props.preselectDocenteId, docsOrdenados]);

  const predLab = useMemo(
    () => props.plantillas.find((p) => p.predeterminada_para === 'laboral'),
    [props.plantillas]
  );
  const predGen = useMemo(
    () => props.plantillas.find((p) => p.predeterminada_para === 'general'),
    [props.plantillas]
  );
  const predJorn = useMemo(
    () => props.plantillas.find((p) => p.predeterminada_para === 'jornada'),
    [props.plantillas]
  );

  useEffect(() => {
    if (predLab && !labPlantillaId) setLabPlantillaId(String(predLab.id));
  }, [predLab]);

  const docLabSel = useMemo(
    () => props.docentes.find((d) => d.id === labDocId) || docsOrdenados[0] || null,
    [props.docentes, labDocId, docsOrdenados]
  );

  useEffect(() => {
    if (docLabSel) {
      setLabTrat(docLabSel.tratamiento || 'el/la docente');
    }
  }, [docLabSel?.id]);

  const instLab = useMemo(() => {
    if (!docLabSel) return props.instituciones[0] || null;
    return props.instituciones.find((i) => i.id === docLabSel.institucion_id) || props.instituciones[0] || null;
  }, [docLabSel, props.instituciones]);

  useEffect(() => {
    if (instLab?.sello && !labSello) setLabSello(instLab.sello);
  }, [instLab]);

  const metaLabBase = useMemo(() => {
    const pl = props.plantillas.find((p) => String(p.id) === labPlantillaId);
    return resolverMeta('laboral', pl?.meta);
  }, [props.plantillas, labPlantillaId]);

  const metaLab = useMemo(
    () => ({ ...combinarFormatoMeta(metaLabBase, labFmt), pie_firma: labPie }),
    [metaLabBase, labFmt, labPie]
  );

  function seleccionarModeloLab(nuevoId: string) {
    setLabPlantillaId(nuevoId);
    setLabFmt({});
    const pl = props.plantillas.find((p) => String(p.id) === nuevoId);
    const m = resolverMeta('laboral', pl?.meta);
    if (m.pie_firma !== undefined && !m.pie_firma.includes('{{')) {
      setLabPie(m.pie_firma);
    }
  }

  const ctxLab = useMemo(() => {
    if (!docLabSel) return {};
    return armarContextoDocente({
      docente: { ...docLabSel, tratamiento: labTrat },
      institucion: instLab,
      fecha: labFecha,
      textoLaboral: labTexto,
      localidad: labLoc,
      destinatario: labDest,
      pieFirma: labPie,
    });
  }, [docLabSel, labTrat, instLab, labFecha, labTexto, labLoc, labDest, labPie]);

  const imgsLab = resolverImagenes(metaLab.membrete, labSello, labFirma);

  function pushUndoLab() {
    setUndoLab((prev) => [...prev.slice(-30), labTexto]);
  }

  const driveFolderUrl = `https://drive.google.com/drive/folders/${
    (props.configApp?.drive_folder_id || '').trim() || DEFAULT_DRIVE_FOLDER_ID
  }`;

  async function emitirLaboral(modo: 'pdf' | 'imprimir' | 'docx' | 'drive') {
    if (!docLabSel || emitiendo) return;
    setAccionEnCurso(modo);
    try {
      const nombre = `Constancia - ${nombreArchivoSeguro(`${docLabSel.apellido}, ${docLabSel.nombre}`)}`;
      if (modo === 'imprimir') {
        await imprimirConstanciasA4(async () => {
          const imgs = await resolverImagenesFrescas(metaLab.membrete, labSello, labFirma);
          return [{ meta: metaLab, ctx: ctxLab, ...imgs }];
        }, nombre);
      } else {
        const imgs = await resolverImagenesFrescas(metaLab.membrete, labSello, labFirma);
        if (modo === 'pdf') {
          await generarConstanciasPdf([{ meta: metaLab, ctx: ctxLab, ...imgs }], `${nombre}.pdf`);
        } else if (modo === 'drive') {
          const pdfBase64 = await generarConstanciasPdfBase64([{ meta: metaLab, ctx: ctxLab, ...imgs }]);
          const resDrive = await guardarConstanciaEnDrive({
            nombreArchivo: `${nombre}.pdf`,
            pdfBase64,
            anio: (labFecha || hoy).slice(0, 4),
            categoria: 'Docentes',
          });
          setUltimoDrive({ nombre: resDrive.nombre, url: resDrive.url, carpeta: resDrive.carpeta });
        } else {
          const blob = await generarConstanciaDocx({
            meta: metaLab,
            ctx: ctxLab,
            ...imgs,
            nombreArchivo: `${nombre}.docx`,
          });
          descargarBlob(blob, `${nombre}.docx`);
        }
      }
      const formatoHist = modo === 'docx' ? 'docx' : modo === 'drive' ? 'drive' : 'pdf';
      await handleAgregarTratamiento(labTrat, true);
      await registrarConstanciaLaboral({
        docente_id: docLabSel.id,
        docente_nombre: `${docLabSel.apellido}, ${docLabSel.nombre}`,
        docente_dni: docLabSel.dni || '',
        fecha: labFecha,
        texto_laboral: labTexto,
        localidad: labLoc,
        destinatario: labDest,
        formato: formatoHist,
        firma: labFirma,
        sello: labSello,
        pie_firma: labPie,
        plantilla_id: labPlantillaId ? Number(labPlantillaId) : null,
        emitida_por: props.userEmail,
      });
      props.onToast(
        modo === 'pdf'
          ? 'PDF descargado y guardado en historial'
          : modo === 'drive'
            ? 'Constancia guardada en Google Drive y en historial'
            : modo === 'imprimir'
              ? 'Constancia lista para imprimir y guardada en historial'
              : 'Word (.docx) descargado y guardado en historial'
      );
      await props.onRefresh();
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'Error generando constancia', true);
    } finally {
      setAccionEnCurso(null);
    }
  }

  const histLabFiltrado = useMemo(() => {
    const q = sinTildes(labHistBuscar).trim();
    const lista = props.constanciasLaborales;
    if (!q) return lista.slice(0, 30);
    return lista
      .filter((h) => sinTildes(`${h.docente_nombre} ${h.texto_laboral} ${h.destinatario}`).includes(q))
      .slice(0, 30);
  }, [props.constanciasLaborales, labHistBuscar]);

  // ── ESTADO TAB ALUMNOS Y GENERALES ───────────────────────────────────────
  const [genTrat, setGenTrat] = useState('el/la alumno/a');
  const [genNombre, setGenNombre] = useState('');
  const [genDni, setGenDni] = useState('');
  const [genVinc, setGenVinc] = useState('');
  const [genAlum, setGenAlum] = useState('');
  const [genCurso, setGenCurso] = useState('');
  const [genExtras, setGenExtras] = useState<Record<string, string>>({});
  const [genMotivo, setGenMotivo] = useState(MOTIVOS_GEN[0].txt);
  const [genFecha, setGenFecha] = useState(hoy);
  const [genLoc, setGenLoc] = useState('Villa Ballester');
  const [genDest, setGenDest] = useState('quien corresponda');
  const [genPlantillaId, setGenPlantillaId] = useState('');
  const [genSello, setGenSello] = useState(props.instituciones[0]?.sello || '');
  const [genFirma, setGenFirma] = useState('');
  const [genPie, setGenPie] = useState('Dirección de Educación Secundaria');
  const [genFmt, setGenFmt] = useState<Partial<FormatoConstancia>>({});
  const [genHistBuscar, setGenHistBuscar] = useState('');

  useEffect(() => {
    if (predGen && !genPlantillaId) setGenPlantillaId(String(predGen.id));
  }, [predGen]);

  const metaGenBase = useMemo(() => {
    const pl = props.plantillas.find((p) => String(p.id) === genPlantillaId);
    return resolverMeta('general', pl?.meta);
  }, [props.plantillas, genPlantillaId]);

  const metaGen = useMemo(
    () => ({ ...combinarFormatoMeta(metaGenBase, genFmt), pie_firma: genPie }),
    [metaGenBase, genFmt, genPie]
  );
  const modeloGenUsaTratamiento = useMemo(
    () => /\{\{\s*(tratamiento_art|tratamiento|persona_completa)\s*\}\}/.test(metaGen.cuerpo || ''),
    [metaGen.cuerpo]
  );
  const camposExtraGen = useMemo(
    () => extraerCamposExtraGeneral(metaGen.cuerpo || ''),
    [metaGen.cuerpo]
  );

  function seleccionarModeloGen(nuevoId: string) {
    setGenPlantillaId(nuevoId);
    setGenFmt({});
    const pl = props.plantillas.find((p) => String(p.id) === nuevoId);
    const m = resolverMeta('general', pl?.meta);
    if (m.pie_firma !== undefined && !m.pie_firma.includes('{{')) {
      setGenPie(m.pie_firma);
    }
  }

  const ctxGen = useMemo(
    () =>
      armarContextoGeneral({
        tratamiento: genTrat,
        nombreCompleto: genNombre.trim() || genAlum.trim() || 'APELLIDO, Nombre',
        dni: genDni,
        vinculo: genVinc,
        alumno: genAlum,
        curso: genCurso,
        extras: genExtras,
        motivo: genMotivo,
        fecha: genFecha,
        localidad: genLoc,
        destinatario: genDest,
        pieFirma: genPie,
        institucion: props.instituciones[0] || null,
      }),
    [genTrat, genNombre, genDni, genVinc, genAlum, genCurso, genExtras, genMotivo, genFecha, genLoc, genDest, genPie, props.instituciones]
  );

  const imgsGen = resolverImagenes(metaGen.membrete, genSello, genFirma);

  async function emitirGeneral(modo: 'pdf' | 'imprimir' | 'docx' | 'drive') {
    if (emitiendo) return;
    const nombrePrincipal = genNombre.trim() || genAlum.trim();
    if (!nombrePrincipal) {
      props.onToast('Escribí el nombre y apellido de la persona o alumno/a.', true);
      return;
    }
    setAccionEnCurso(modo);
    try {
      const nombre = `Constancia - ${nombreArchivoSeguro(nombrePrincipal)}`;
      if (modo === 'imprimir') {
        await imprimirConstanciasA4(async () => {
          const imgs = await resolverImagenesFrescas(metaGen.membrete, genSello, genFirma);
          return [{ meta: metaGen, ctx: ctxGen, ...imgs }];
        }, nombre);
      } else {
        const imgs = await resolverImagenesFrescas(metaGen.membrete, genSello, genFirma);
        if (modo === 'pdf') {
          await generarConstanciasPdf([{ meta: metaGen, ctx: ctxGen, ...imgs }], `${nombre}.pdf`);
        } else if (modo === 'drive') {
          const pdfBase64 = await generarConstanciasPdfBase64([{ meta: metaGen, ctx: ctxGen, ...imgs }]);
          const resDrive = await guardarConstanciaEnDrive({
            nombreArchivo: `${nombre}.pdf`,
            pdfBase64,
            anio: (genFecha || hoy).slice(0, 4),
            categoria: 'Alumnos y generales',
          });
          setUltimoDrive({ nombre: resDrive.nombre, url: resDrive.url, carpeta: resDrive.carpeta });
        } else {
          const blob = await generarConstanciaDocx({
            meta: metaGen,
            ctx: ctxGen,
            ...imgs,
            nombreArchivo: `${nombre}.docx`,
          });
          descargarBlob(blob, `${nombre}.docx`);
        }
      }
      const formatoHist = modo === 'docx' ? 'docx' : modo === 'drive' ? 'drive' : 'pdf';
      await handleAgregarTratamiento(genTrat, true);
      await registrarConstanciaGeneral({
        fecha: genFecha,
        tratamiento: genTrat,
        nombre_completo: nombrePrincipal,
        dni: genDni.trim(),
        vinculo: genVinc.trim(),
        alumno: genAlum.trim(),
        curso: genCurso.trim(),
        motivo: genMotivo.trim(),
        localidad: genLoc.trim(),
        destinatario: genDest.trim(),
        formato: formatoHist,
        firma: genFirma,
        sello: genSello,
        pie_firma: genPie.trim(),
        plantilla_id: genPlantillaId ? Number(genPlantillaId) : null,
        emitida_por: props.userEmail,
      });
      props.onToast(
        modo === 'pdf'
          ? 'PDF descargado y guardado en historial'
          : modo === 'drive'
            ? 'Constancia guardada en Google Drive y en historial'
            : modo === 'imprimir'
              ? 'Constancia lista para imprimir'
              : 'Word (.docx) descargado'
      );
      await props.onRefresh();
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'Error generando constancia', true);
    } finally {
      setAccionEnCurso(null);
    }
  }

  const histGenFiltrado = useMemo(() => {
    const q = sinTildes(genHistBuscar).trim();
    const lista = props.constanciasGenerales;
    if (!q) return lista.slice(0, 30);
    return lista
      .filter((h) => sinTildes(`${h.nombre_completo} ${h.motivo} ${h.alumno}`).includes(q))
      .slice(0, 30);
  }, [props.constanciasGenerales, genHistBuscar]);

  // ── ESTADO TAB JORNADAS ──────────────────────────────────────────────────
  const [evFormAbierto, setEvFormAbierto] = useState(false);
  const [evTitulo, setEvTitulo] = useState('');
  const [evFecha, setEvFecha] = useState(hoy);
  const [evHoras, setEvHoras] = useState(4);
  const [evAbiertoId, setEvAbiertoId] = useState<number | null>(props.eventos[0]?.id ?? null);
  const [jornBuscar, setJornBuscar] = useState('');
  const [ocultarEmitidas, setOcultarEmitidas] = useState(true);
  const [jornSelEmit, setJornSelEmit] = useState<Set<number>>(new Set());
  const [jornPlantillaId, setJornPlantillaId] = useState('');
  const [jornSello, setJornSello] = useState(props.instituciones[0]?.sello || '');
  const [jornFirma, setJornFirma] = useState('');
  const [jornTrat, setJornTrat] = useState('');
  const [jornFmt, setJornFmt] = useState<Partial<FormatoConstancia>>({});

  useEffect(() => {
    if (predJorn && !jornPlantillaId) setJornPlantillaId(String(predJorn.id));
  }, [predJorn]);

  useEffect(() => {
    if (!evAbiertoId && props.eventos[0]) {
      setEvAbiertoId(props.eventos[0].id);
    }
  }, [props.eventos, evAbiertoId]);

  const evAbierto = props.eventos.find((e) => e.id === evAbiertoId) || null;
  const asistDelEv = useMemo(
    () => (evAbierto ? props.asistencias.filter((a) => a.evento_id === evAbierto.id) : []),
    [evAbierto, props.asistencias]
  );
  const docActivosEv = useMemo(() => {
    if (!evAbierto) return [];
    const y = Number(evAbierto.fecha.slice(0, 4)) || new Date().getFullYear();
    const lista = activosEn(props.docentes, props.periodos, y, { excluirBajas: y >= new Date().getFullYear() });
    const q = sinTildes(jornBuscar).trim();
    if (!q) return lista;
    return lista.filter((d) => sinTildes(`${d.apellido} ${d.nombre} ${d.dni || ''}`).includes(q));
  }, [evAbierto, props.docentes, props.periodos, jornBuscar]);

  const metaJornBase = useMemo(() => {
    const pl = props.plantillas.find((p) => String(p.id) === jornPlantillaId);
    return resolverMeta('jornada', pl?.meta);
  }, [props.plantillas, jornPlantillaId]);

  const metaJorn = useMemo(() => combinarFormatoMeta(metaJornBase, jornFmt), [metaJornBase, jornFmt]);
  const imgsJorn = resolverImagenes(metaJorn.membrete, jornSello, jornFirma);

  const ctxJornPreview = useMemo(() => {
    if (!evAbierto) return {};
    const primerPresenteId = asistDelEv[0]?.docente_id;
    const docEjemplo =
      props.docentes.find((d) => d.id === primerPresenteId) || docsOrdenados[0] || DOCENTE_PREVIEW_FALLBACK;
    const inst =
      props.instituciones.find((i) => i.id === docEjemplo.institucion_id) || props.instituciones[0] || null;
    return armarContextoDocente({
      docente: jornTrat.trim() ? { ...docEjemplo, tratamiento: jornTrat.trim() } : docEjemplo,
      institucion: inst,
      evento: evAbierto,
      fecha: evAbierto.fecha,
    });
  }, [evAbierto, asistDelEv, props.docentes, docsOrdenados, props.instituciones, jornTrat]);

  async function handleCrearEvento(e: FormEvent) {
    e.preventDefault();
    if (!evTitulo.trim()) return;
    try {
      const nuevo = await crearEvento(evTitulo, evFecha, evHoras, props.userEmail);
      setEvTitulo('');
      setEvFormAbierto(false);
      props.onToast('Jornada creada');
      await props.onRefresh();
      setEvAbiertoId(nuevo.id);
      setJornSubView('asist');
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'Error creando jornada', true);
    }
  }

  async function handleTogglePresente(docId: number) {
    if (!evAbierto) return;
    const actualesIds = asistDelEv.map((a) => a.docente_id);
    const ya = actualesIds.includes(docId);
    const nuevos = ya ? actualesIds.filter((x) => x !== docId) : [...actualesIds, docId];
    await guardarAsistentesEvento(evAbierto.id, nuevos, props.asistencias);
    await props.onRefresh();
  }

  async function handleEmitirLoteJornada(modo: 'pdf' | 'imprimir' | 'drive') {
    if (emitiendo) return;
    if (!evAbierto || !jornSelEmit.size) {
      props.onToast('Seleccioná al menos un docente presente pendiente.', true);
      return;
    }
    setAccionEnCurso(modo);
    try {
      const elegidos = props.docentes.filter((d) => jornSelEmit.has(d.id));
      const nombreLote = `Constancias - ${nombreArchivoSeguro(evAbierto.titulo)} (${elegidos.length})`;
      if (modo === 'pdf' || modo === 'drive') {
        const imgs = await resolverImagenesFrescas(metaJorn.membrete, jornSello, jornFirma);
        const paginas = elegidos.map((d) => {
          const inst =
            props.instituciones.find((i) => i.id === d.institucion_id) || props.instituciones[0] || null;
          const docConTrat = jornTrat.trim() ? { ...d, tratamiento: jornTrat.trim() } : d;
          return {
            meta: metaJorn,
            ctx: armarContextoDocente({ docente: docConTrat, institucion: inst, evento: evAbierto, fecha: evAbierto.fecha }),
            ...imgs,
          };
        });
        if (modo === 'pdf') {
          await generarConstanciasPdf(paginas, `${nombreLote}.pdf`);
        } else {
          const pdfBase64 = await generarConstanciasPdfBase64(paginas);
          const resDrive = await guardarConstanciaEnDrive({
            nombreArchivo: `${nombreLote}.pdf`,
            pdfBase64,
            anio: (evAbierto.fecha || hoy).slice(0, 4),
            categoria: 'Jornadas',
          });
          setUltimoDrive({ nombre: resDrive.nombre, url: resDrive.url, carpeta: resDrive.carpeta });
        }
      } else {
        await imprimirConstanciasA4(async () => {
          const imgs = await resolverImagenesFrescas(metaJorn.membrete, jornSello, jornFirma);
          return elegidos.map((d) => {
            const inst =
              props.instituciones.find((i) => i.id === d.institucion_id) || props.instituciones[0] || null;
            const docConTrat = jornTrat.trim() ? { ...d, tratamiento: jornTrat.trim() } : d;
            return {
              meta: metaJorn,
              ctx: armarContextoDocente({ docente: docConTrat, institucion: inst, evento: evAbierto, fecha: evAbierto.fecha }),
              ...imgs,
            };
          });
        }, nombreLote);
      }
      if (jornTrat.trim()) await handleAgregarTratamiento(jornTrat, true);
      await marcarConstanciasJornadaEmitidas(evAbierto.id, elegidos.map((d) => d.id));
      setJornSelEmit(new Set());
      props.onToast(
        modo === 'pdf'
          ? `PDF con ${elegidos.length} constancia(s) descargado y marcado como emitido`
          : modo === 'drive'
            ? `PDF con ${elegidos.length} constancia(s) guardado en Google Drive`
            : `${elegidos.length} constancia(s) de jornada listas para imprimir y marcadas como emitidas`
      );
      await props.onRefresh();
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'Error generando constancias', true);
    } finally {
      setAccionEnCurso(null);
    }
  }

  const docsFiltradosLab = useMemo(() => {
    const q = sinTildes(labBuscar).trim();
    if (!q) return docsOrdenados;
    return docsOrdenados.filter((d) => sinTildes(`${d.apellido} ${d.nombre} ${d.dni || ''}`).includes(q));
  }, [docsOrdenados, labBuscar]);

  // Al filtrar en el buscador, seleccionar automáticamente el primer docente coincidente
  useEffect(() => {
    if (!docsFiltradosLab.length) return;
    if (!docsFiltradosLab.some((d) => d.id === labDocId)) {
      setLabDocId(docsFiltradosLab[0].id);
    }
  }, [docsFiltradosLab, labDocId]);

  function handleBuscarDocLab(valor: string) {
    setLabBuscar(valor);
    const q = sinTildes(valor).trim();
    if (!q) return;
    const primero = docsOrdenados.find((d) =>
      sinTildes(`${d.apellido} ${d.nombre} ${d.dni || ''}`).includes(q)
    );
    if (primero) setLabDocId(primero.id);
  }

  const emitidasEvCount = asistDelEv.filter((a) => a.emitida).length;
  const pendientesEvCount = asistDelEv.length - emitidasEvCount;

  const textoAccionEnCurso =
    accionEnCurso === 'drive'
      ? 'Guardando constancia PDF en Google Drive… Por favor esperá unos segundos.'
      : accionEnCurso === 'pdf'
        ? 'Generando archivo PDF…'
        : accionEnCurso === 'imprimir'
          ? 'Preparando vista de impresión…'
          : accionEnCurso === 'docx'
            ? 'Generando documento Word (.docx)…'
            : '';

  return (
    <div className={`c-studio ${emitiendo ? 'is-busy' : ''}`}>
      {/* ── BARRA SUPERIOR COMPACTA Y FIJA ──────────────────────────────── */}
      <div className="c-studio-top">
        <div className="c-mode-seg" role="tablist" aria-label="Tipo de constancia">
          <button
            type="button"
            className={`c-mode-btn ${tab === 'laboral' ? 'on' : ''}`}
            onClick={() => setTab('laboral')}
          >
            <FileText size={14} /> De un docente <span className="pill-cnt">Laboral</span>
          </button>
          <button
            type="button"
            className={`c-mode-btn ${tab === 'generales' ? 'on' : ''}`}
            onClick={() => setTab('generales')}
          >
            <FileText size={14} /> Alumnos y generales
          </button>
          <button
            type="button"
            className={`c-mode-btn ${tab === 'jornadas' ? 'on' : ''}`}
            onClick={() => setTab('jornadas')}
          >
            <Users size={14} /> De jornadas (masivas)
            {props.eventos.length > 0 && <span className="pill-cnt">{props.eventos.length}</span>}
          </button>
        </div>

        <div className="row ml-auto" style={{ gap: 6 }}>
          <a
            href={driveFolderUrl}
            target="_blank"
            rel="noreferrer"
            className="btn btn-sm btn-ghost"
            title="Abrir la carpeta de Constancias en Google Drive"
          >
            <ExternalLink size={13} /> Carpeta Drive
          </a>
          <button
            type="button"
            className="btn btn-sm"
            onClick={props.onIrModelos}
            title="Editar plantillas base, membretes, sellos y firmas"
          >
            <Settings size={13} /> Editar modelos y membretes
          </button>
        </div>
      </div>

      {accionEnCurso && (
        <div className="busy-banner" role="status" aria-live="polite">
          <Loader2 size={16} className="spin" />
          <span>{textoAccionEnCurso}</span>
        </div>
      )}

      {ultimoDrive && !accionEnCurso && (
        <div
          className="banner banner-info"
          style={{
            margin: '8px 14px 0',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: 10,
            flexShrink: 0,
          }}
        >
          <span>
            <strong>Guardado en Google Drive:</strong> {ultimoDrive.nombre}{' '}
            <span style={{ opacity: 0.85 }}>({ultimoDrive.carpeta})</span>
          </span>
          <div className="row" style={{ gap: 6 }}>
            <a
              href={ultimoDrive.url}
              target="_blank"
              rel="noreferrer"
              className="btn btn-sm btn-primary"
            >
              <ExternalLink size={12} /> Abrir en Drive
            </a>
            <button
              type="button"
              className="btn btn-sm btn-ghost"
              onClick={() => setUltimoDrive(null)}
              title="Cerrar aviso"
            >
              <X size={13} />
            </button>
          </div>
        </div>
      )}

      {/* ══ MODO 1: DE UN DOCENTE (LABORAL) ═══════════════════════════════ */}
      {tab === 'laboral' && (
        <div className="ed-studio-body">
          <div className="ed-studio-left">
            <div className="ed-studio-tabs">
              <button
                type="button"
                className={`ed-studio-tab ${labSubTab === 'fmt' ? 'on' : ''}`}
                onClick={() => setLabSubTab('fmt')}
              >
                1. Formato y firma
              </button>
              <button
                type="button"
                className={`ed-studio-tab ${labSubTab === 'cont' ? 'on' : ''}`}
                onClick={() => setLabSubTab('cont')}
              >
                2. Contenido
              </button>
              <button
                type="button"
                className={`ed-studio-tab ${labSubTab === 'hist' ? 'on' : ''}`}
                onClick={() => setLabSubTab('hist')}
              >
                3. Historial ({props.constanciasLaborales.length})
              </button>
            </div>

            {labSubTab === 'cont' && (
              <div className="ed-studio-pane">
                <div className="field">
                  <label>Docente</label>
                  <div className="form-2" style={{ gap: 7 }}>
                    <input
                      type="search"
                      placeholder="Buscar apellido o DNI…"
                      value={labBuscar}
                      onChange={(e) => handleBuscarDocLab(e.target.value)}
                    />
                    <select
                      value={docsFiltradosLab.length ? labDocId : ''}
                      onChange={(e) => setLabDocId(Number(e.target.value))}
                    >
                      {docsFiltradosLab.length === 0 ? (
                        <option value="">Sin coincidencias para «{labBuscar}»</option>
                      ) : (
                        docsFiltradosLab.map((d) => (
                          <option key={d.id} value={d.id}>
                            {d.apellido}, {d.nombre} · {d.dni ? `DNI ${formatearDni(d.dni)}` : 'Sin DNI'}
                          </option>
                        ))
                      )}
                    </select>
                  </div>
                </div>

                {docLabSel && (
                  <div className="item-box">
                    <span>
                      <strong>{instLab?.escuela || 'Escuela Hölters'}</strong> · {docLabSel.cargo || 'Docente'}
                    </span>
                    <span className={`badge ${ESTADOS_INFO[docLabSel.estado].badge}`}>
                      {ESTADOS_INFO[docLabSel.estado].label}
                    </span>
                  </div>
                )}

                <div className="field">
                  <label>Tratamiento</label>
                  <CampoTratamiento
                    value={labTrat}
                    onChange={setLabTrat}
                    opciones={tratamientosOpciones}
                    onGuardarOpcion={(v) => handleAgregarTratamiento(v)}
                    onQuitarOpcion={handleQuitarTratamiento}
                    placeholder="el Prof., la Prof., el/la docente…"
                  />
                </div>

                <div className="field">
                  <div className="row" style={{ justifyContent: 'space-between', marginBottom: 4 }}>
                    <label style={{ margin: 0 }}>Motivos rápidos (1 clic)</label>
                    <div className="row" style={{ gap: 4 }}>
                      <button
                        type="button"
                        className="btn btn-sm btn-ghost"
                        onClick={() => setEditMotivosLab((v) => !v)}
                        title="Agregar, editar o quitar botones de motivos rápidos"
                      >
                        <Pencil size={12} /> {editMotivosLab ? 'Cerrar' : 'Editar motivos'}
                      </button>
                      <button
                        type="button"
                        className="btn btn-sm btn-ghost"
                        disabled={!undoLab.length}
                        onClick={() => {
                          const prev = undoLab[undoLab.length - 1];
                          setUndoLab((s) => s.slice(0, -1));
                          setLabTexto(prev);
                        }}
                      >
                        <RotateCcw size={12} /> Deshacer
                      </button>
                    </div>
                  </div>
                  <div className="row" style={{ gap: 5 }}>
                    {motivosLab.map((m, idx) => (
                      <button
                        key={`${m.label}-${idx}`}
                        type="button"
                        className="chip"
                        style={{ padding: '3.5px 9px', fontSize: 11.5 }}
                        onClick={() => {
                          pushUndoLab();
                          setLabTexto(m.txt);
                        }}
                      >
                        {m.label}
                      </button>
                    ))}
                  </div>
                  {editMotivosLab && (
                    <EditorMotivosRapidos
                      titulo="Editar motivos rápidos · De un docente"
                      motivos={motivosLab}
                      textoActual={labTexto}
                      predeterminados={MOTIVOS_LAB}
                      guardando={guardandoMotivos}
                      onGuardar={(lista) => handleGuardarMotivos('laboral', lista)}
                      onCerrar={() => setEditMotivosLab(false)}
                    />
                  )}
                </div>

                <div className="field" style={{ flex: 1, display: 'flex', flexDirection: 'column' }}>
                  <label>Texto de la constancia</label>
                  <textarea
                    rows={5}
                    style={{ flex: 1, minHeight: 110, resize: 'vertical', lineHeight: 1.48 }}
                    value={labTexto}
                    onChange={(e) => {
                      pushUndoLab();
                      setLabTexto(e.target.value);
                    }}
                  />
                </div>

                <div className="form-3">
                  <div className="field">
                    <label>Fecha</label>
                    <input type="date" value={labFecha} onChange={(e) => setLabFecha(e.target.value)} />
                  </div>
                  <div className="field">
                    <label>Localidad</label>
                    <input type="text" value={labLoc} onChange={(e) => setLabLoc(e.target.value)} />
                  </div>
                  <div className="field">
                    <label>Ante quién</label>
                    <input type="text" value={labDest} onChange={(e) => setLabDest(e.target.value)} />
                  </div>
                </div>
              </div>
            )}

            {labSubTab === 'fmt' && (
              <div className="ed-studio-pane">
                <div className="form-2">
                  <div className="field">
                    <label>Modelo</label>
                    <select value={labPlantillaId} onChange={(e) => seleccionarModeloLab(e.target.value)}>
                      <option value="">Constancia laboral oficial (Hölters)</option>
                      {props.plantillas
                        .filter((p) => p.uso === 'laboral')
                        .map((p) => (
                          <option key={p.id} value={p.id}>
                            {p.nombre}
                          </option>
                        ))}
                    </select>
                  </div>
                  <div className="field">
                    <label>Pie de firma (podés usar Enter para varias líneas)</label>
                    <textarea
                      rows={3}
                      style={{ lineHeight: 1.38, resize: 'vertical' }}
                      value={labPie}
                      placeholder={'Ej.: Dirección de Educación Secundaria\n(Dejá vacío si no querés línea ni aclaración)'}
                      onChange={(e) => setLabPie(e.target.value)}
                    />
                  </div>
                </div>

                <div className="form-2">
                  <div className="field">
                    <label>Sello de la escuela (izquierda)</label>
                    <select value={labSello} onChange={(e) => setLabSello(e.target.value)}>
                      <option value="">Sin sello</option>
                      {sellos.map((s) => (
                        <option key={s.id} value={s.id}>
                          {s.nombre}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="field">
                    <label>Firma (derecha, opcional)</label>
                    <select value={labFirma} onChange={(e) => setLabFirma(e.target.value)}>
                      <option value="">Sin firma</option>
                      {firmas.map((f) => (
                        <option key={f.id} value={f.id}>
                          {f.nombre}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                <PanelAjusteFormato
                  fmt={labFmt}
                  metaBase={metaLabBase}
                  onChange={setLabFmt}
                  onReset={() => setLabFmt({})}
                  onIrModelos={props.onIrModelos}
                />

                <div className="row" style={{ justifyContent: 'flex-end', paddingTop: 6 }}>
                  <button
                    type="button"
                    className="btn btn-sm btn-primary"
                    onClick={() => setLabSubTab('cont')}
                  >
                    Siguiente: 2. Contenido <ArrowRight size={13} />
                  </button>
                </div>
              </div>
            )}

            {labSubTab === 'hist' && (
              <div className="ed-studio-pane">
                <input
                  type="search"
                  placeholder="Filtrar historial por docente o motivo…"
                  value={labHistBuscar}
                  onChange={(e) => setLabHistBuscar(e.target.value)}
                />
                {histLabFiltrado.length === 0 ? (
                  <p className="sub" style={{ margin: 0 }}>
                    {props.constanciasLaborales.length === 0
                      ? 'Todavía no se emitieron constancias laborales desde la web.'
                      : 'Ninguna constancia coincide con el filtro.'}
                  </p>
                ) : (
                  histLabFiltrado.map((h) => (
                    <div key={h.id} className="item-box">
                      <div style={{ minWidth: 0, flex: 1 }}>
                        <strong>{h.docente_nombre}</strong>{' '}
                        <span className="text-11">
                          · {formatearFecha(h.fecha)} · {h.formato.toUpperCase()}
                        </span>
                        <div className="text-11">{h.texto_laboral.slice(0, 78)}…</div>
                      </div>
                      <div className="row" style={{ gap: 5 }}>
                        <button
                          type="button"
                          className="btn btn-sm"
                          onClick={() => {
                            if (h.docente_id) setLabDocId(h.docente_id);
                            setLabTexto(h.texto_laboral);
                            setLabDest(h.destinatario);
                            setLabLoc(h.localidad);
                            if (h.pie_firma) setLabPie(h.pie_firma);
                            setLabSubTab('cont');
                            props.onToast('Datos cargados en el formulario');
                          }}
                        >
                          Reutilizar
                        </button>
                        <button
                          type="button"
                          className="btn btn-danger btn-sm"
                          onClick={async () => {
                            if (!window.confirm('¿Borrar del historial?')) return;
                            await eliminarConstanciaLaboral(h.id);
                            await props.onRefresh();
                          }}
                        >
                          <Trash2 size={12} />
                        </button>
                      </div>
                    </div>
                  ))
                )}
              </div>
            )}
          </div>

          <HojaA4Preview
            studioMode
            meta={metaLab}
            ctx={ctxLab}
            {...imgsLab}
            etiqueta="Hoja A4"
            onAjustarFormato={(patch) => setLabFmt((prev) => ({ ...prev, ...patch }))}
            toolbarExtra={
              <div className="row" style={{ gap: 6 }}>
                <button
                  type="button"
                  className="btn btn-sm btn-primary"
                  disabled={!docLabSel || emitiendo}
                  onClick={() => emitirLaboral('pdf')}
                  title="Descargar archivo PDF directo a tu PC"
                >
                  {accionEnCurso === 'pdf' ? <Loader2 size={13} className="spin" /> : <Download size={13} />}{' '}
                  {accionEnCurso === 'pdf' ? 'Generando PDF…' : 'Descargar PDF'}
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  disabled={!docLabSel || emitiendo}
                  onClick={() => emitirLaboral('drive')}
                  title="Guardar el PDF en la carpeta de Constancias en Google Drive"
                >
                  {accionEnCurso === 'drive' ? <Loader2 size={13} className="spin" /> : <CloudUpload size={13} />}{' '}
                  {accionEnCurso === 'drive' ? 'Guardando…' : 'Guardar en Drive'}
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  disabled={!docLabSel || emitiendo}
                  onClick={() => emitirLaboral('imprimir')}
                  title="Abrir vista de impresión directa"
                >
                  {accionEnCurso === 'imprimir' ? <Loader2 size={13} className="spin" /> : <Printer size={13} />}{' '}
                  {accionEnCurso === 'imprimir' ? 'Preparando…' : 'Imprimir'}
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  disabled={!docLabSel || emitiendo}
                  onClick={() => emitirLaboral('docx')}
                >
                  {accionEnCurso === 'docx' ? <Loader2 size={13} className="spin" /> : <Download size={13} />}{' '}
                  {accionEnCurso === 'docx' ? 'Generando…' : 'Word'}
                </button>
                <button
                  type="button"
                  className={`btn btn-sm ${labSubTab === 'fmt' ? 'btn-primary' : ''}`}
                  onClick={() => setLabSubTab((cur) => (cur === 'fmt' ? 'cont' : 'fmt'))}
                  title="Ajustar letra, posición del texto, sello, firma o modelo"
                >
                  <SlidersHorizontal size={13} /> Ajustar formato
                </button>
              </div>
            }
          />
        </div>
      )}

      {/* ══ MODO 2: GENERALES / FAMILIAS ══════════════════════════════════ */}
      {tab === 'generales' && (
        <div className="ed-studio-body">
          <div className="ed-studio-left">
            <div className="ed-studio-tabs">
              <button
                type="button"
                className={`ed-studio-tab ${genSubTab === 'fmt' ? 'on' : ''}`}
                onClick={() => setGenSubTab('fmt')}
              >
                1. Formato y firma
              </button>
              <button
                type="button"
                className={`ed-studio-tab ${genSubTab === 'cont' ? 'on' : ''}`}
                onClick={() => setGenSubTab('cont')}
              >
                2. Alumno / persona
              </button>
              <button
                type="button"
                className={`ed-studio-tab ${genSubTab === 'hist' ? 'on' : ''}`}
                onClick={() => setGenSubTab('hist')}
              >
                3. Historial ({props.constanciasGenerales.length})
              </button>
            </div>

            {genSubTab === 'cont' && (
              <div className="ed-studio-pane">
                <div className="form-3">
                  <div className="field">
                    <label>Tratamiento</label>
                    <CampoTratamiento
                      value={genTrat}
                      onChange={setGenTrat}
                      opciones={tratamientosOpciones}
                      onGuardarOpcion={(v) => handleAgregarTratamiento(v)}
                      onQuitarOpcion={handleQuitarTratamiento}
                      placeholder="el/la alumno/a, el egresado, Sra.…"
                    />
                    {!modeloGenUsaTratamiento && (
                      <span className="hint" style={{ fontSize: 10.5, lineHeight: 1.3 }}>
                        Este modelo no usa «Tratamiento» (si lo querés mostrar, insertá «+ Tratamiento» en el modelo).
                      </span>
                    )}
                  </div>
                  <div className="field" style={{ gridColumn: 'span 2' }}>
                    <label>Nombre y apellido *</label>
                    <input
                      type="text"
                      placeholder="Ej.: PÉREZ, Tomás (alumno o familiar)"
                      value={genNombre}
                      onChange={(e) => setGenNombre(e.target.value)}
                    />
                  </div>
                </div>

                <div className="form-3">
                  <div className="field">
                    <label>DNI (opcional)</label>
                    <input type="text" value={genDni} onChange={(e) => setGenDni(e.target.value)} />
                  </div>
                  <div className="field">
                    <label>Vínculo (solo si es familiar)</label>
                    <input
                      type="text"
                      placeholder="madre del alumno"
                      value={genVinc}
                      onChange={(e) => setGenVinc(e.target.value)}
                    />
                  </div>
                  <div className="field">
                    <label>Hijo/a (solo si es familiar)</label>
                    <input
                      type="text"
                      placeholder="Dejar vacío si es para el alumno"
                      value={genAlum}
                      onChange={(e) => setGenAlum(e.target.value)}
                    />
                  </div>
                </div>

                <div className="form-2">
                  <div className="field">
                    <label>Año / curso (opcional)</label>
                    <input
                      type="text"
                      list="cursos-gen-list"
                      placeholder="Ej.: 5º  ó  4º año Cs. Sociales"
                      value={genCurso}
                      onChange={(e) => setGenCurso(e.target.value)}
                    />
                    <datalist id="cursos-gen-list">
                      <option value="1º" />
                      <option value="2º" />
                      <option value="3º" />
                      <option value="4º" />
                      <option value="5º" />
                      <option value="6º" />
                      <option value="7º" />
                    </datalist>
                  </div>
                  <div className="field">
                    <label>Fecha</label>
                    <input type="date" value={genFecha} onChange={(e) => setGenFecha(e.target.value)} />
                  </div>
                </div>

                {camposExtraGen.length > 0 && (
                  <div className={camposExtraGen.length > 1 ? 'form-2' : undefined}>
                    {camposExtraGen.map((clave) => {
                      const esAnios = clave === 'anios_cursados';
                      const esRestantes = clave === 'anios_restantes';
                      const esModalidad = clave === 'modalidad';
                      const esPromedio = clave === 'promedio';
                      const etiqueta = esAnios
                        ? 'Años cursados'
                        : esRestantes
                          ? 'Años por cursar / aprobar'
                          : esModalidad
                            ? 'Modalidad'
                            : esPromedio
                              ? 'Promedio general (en números)'
                              : clave.replace(/_/g, ' ').replace(/^\w/, (c) => c.toUpperCase());
                      const listId = esAnios
                        ? 'anios-cursados-gen-list'
                        : esRestantes
                          ? 'anios-restantes-gen-list'
                          : esModalidad
                            ? 'modalidades-gen-list'
                            : undefined;
                      const placeholder = esAnios
                        ? 'Ej.: 4 años completos  ó  4'
                        : esRestantes
                          ? 'Ej.: 3º, 4º, 5º, 6º y 7º año'
                          : esModalidad
                            ? 'Elegí o escribí la modalidad…'
                            : esPromedio
                              ? 'Ej.: 9.06  ó  8,75'
                              : `Completá ${etiqueta.toLowerCase()}…`;
                      const valorActual = genExtras[clave] || '';
                      const previewPromedio = esPromedio && valorActual.trim()
                        ? formatearPromedioConLetras(valorActual)
                        : '';
                      return (
                        <div className="field" key={clave}>
                          <label>{etiqueta}</label>
                          <input
                            type="text"
                            inputMode={esPromedio ? 'decimal' : undefined}
                            list={listId}
                            placeholder={placeholder}
                            value={valorActual}
                            onChange={(e) =>
                              setGenExtras((prev) => ({ ...prev, [clave]: e.target.value }))
                            }
                          />
                          {previewPromedio && (
                            <span className="hint" style={{ fontSize: 11 }}>
                              Saldrá: <strong>{previewPromedio}</strong>
                            </span>
                          )}
                          {esAnios && (
                            <datalist id="anios-cursados-gen-list">
                              <option value="1 año completo" />
                              <option value="2 años completos" />
                              <option value="3 años completos" />
                              <option value="4 años completos" />
                              <option value="5 años completos" />
                              <option value="6 años completos" />
                            </datalist>
                          )}
                          {esRestantes && (
                            <datalist id="anios-restantes-gen-list">
                              <option value="2º, 3º, 4º, 5º, 6º y 7º año" />
                              <option value="3º, 4º, 5º, 6º y 7º año" />
                              <option value="4º, 5º, 6º y 7º año" />
                              <option value="5º, 6º y 7º año" />
                              <option value="6º y 7º año" />
                              <option value="7º año" />
                              <option value="2º, 3º, 4º, 5º y 6º año" />
                              <option value="3º, 4º, 5º y 6º año" />
                              <option value="4º, 5º y 6º año" />
                              <option value="5º y 6º año" />
                              <option value="6º año" />
                            </datalist>
                          )}
                          {esModalidad && (
                            <datalist id="modalidades-gen-list">
                              <option value="Bachiller en Cs. Naturales" />
                              <option value="Bachiller en Cs. Sociales" />
                              <option value="Bachiller en Economía y Administración" />
                              <option value="Técnico en Electrónica" />
                            </datalist>
                          )}
                        </div>
                      );
                    })}
                  </div>
                )}

                <div className="field">
                  <div className="row" style={{ justifyContent: 'space-between', marginBottom: 4 }}>
                    <label style={{ margin: 0 }}>Motivos rápidos y detalle *</label>
                    <button
                      type="button"
                      className="btn btn-sm btn-ghost"
                      onClick={() => setEditMotivosGen((v) => !v)}
                      title="Agregar, editar o quitar botones de motivos rápidos"
                    >
                      <Pencil size={12} /> {editMotivosGen ? 'Cerrar' : 'Editar motivos'}
                    </button>
                  </div>
                  <div className="row" style={{ gap: 5, marginBottom: 6 }}>
                    {motivosGen.map((m, idx) => (
                      <button
                        key={`${m.label}-${idx}`}
                        type="button"
                        className="chip"
                        style={{ padding: '3.5px 9px', fontSize: 11.5 }}
                        onClick={() => setGenMotivo(m.txt)}
                      >
                        {m.label}
                      </button>
                    ))}
                  </div>
                  {editMotivosGen && (
                    <EditorMotivosRapidos
                      titulo="Editar motivos rápidos · Alumnos y generales"
                      motivos={motivosGen}
                      textoActual={genMotivo}
                      predeterminados={MOTIVOS_GEN}
                      guardando={guardandoMotivos}
                      onGuardar={(lista) => handleGuardarMotivos('general', lista)}
                      onCerrar={() => setEditMotivosGen(false)}
                    />
                  )}
                  <textarea rows={3} value={genMotivo} onChange={(e) => setGenMotivo(e.target.value)} />
                </div>

                <div className="form-2">
                  <div className="field">
                    <label>Localidad</label>
                    <input type="text" value={genLoc} onChange={(e) => setGenLoc(e.target.value)} />
                  </div>
                  <div className="field">
                    <label>Ante quién</label>
                    <input type="text" value={genDest} onChange={(e) => setGenDest(e.target.value)} />
                  </div>
                </div>
              </div>
            )}

            {genSubTab === 'fmt' && (
              <div className="ed-studio-pane">
                <div className="form-2">
                  <div className="field">
                    <label>Modelo</label>
                    <select value={genPlantillaId} onChange={(e) => seleccionarModeloGen(e.target.value)}>
                      <option value="">Constancia general oficial (Hölters)</option>
                      {props.plantillas
                        .filter((p) => p.uso === 'general')
                        .map((p) => (
                          <option key={p.id} value={p.id}>
                            {p.nombre}
                          </option>
                        ))}
                    </select>
                  </div>
                  <div className="field">
                    <label>Pie de firma (podés usar Enter para varias líneas)</label>
                    <textarea
                      rows={3}
                      style={{ lineHeight: 1.38, resize: 'vertical' }}
                      value={genPie}
                      placeholder={'Ej.: Dirección de Educación Secundaria\n(Dejá vacío si no querés línea ni aclaración)'}
                      onChange={(e) => setGenPie(e.target.value)}
                    />
                  </div>
                </div>

                <div className="form-2">
                  <div className="field">
                    <label>Sello (izquierda)</label>
                    <select value={genSello} onChange={(e) => setGenSello(e.target.value)}>
                      <option value="">Sin sello</option>
                      {sellos.map((s) => (
                        <option key={s.id} value={s.id}>
                          {s.nombre}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="field">
                    <label>Firma (derecha)</label>
                    <select value={genFirma} onChange={(e) => setGenFirma(e.target.value)}>
                      <option value="">Sin firma</option>
                      {firmas.map((f) => (
                        <option key={f.id} value={f.id}>
                          {f.nombre}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                <PanelAjusteFormato
                  fmt={genFmt}
                  metaBase={metaGenBase}
                  onChange={setGenFmt}
                  onReset={() => setGenFmt({})}
                  onIrModelos={props.onIrModelos}
                />

                <div className="row" style={{ justifyContent: 'flex-end', paddingTop: 6 }}>
                  <button
                    type="button"
                    className="btn btn-sm btn-primary"
                    onClick={() => setGenSubTab('cont')}
                  >
                    Siguiente: 2. Alumno / persona <ArrowRight size={13} />
                  </button>
                </div>
              </div>
            )}

            {genSubTab === 'hist' && (
              <div className="ed-studio-pane">
                <input
                  type="search"
                  placeholder="Filtrar por persona, alumno o motivo…"
                  value={genHistBuscar}
                  onChange={(e) => setGenHistBuscar(e.target.value)}
                />
                {histGenFiltrado.length === 0 ? (
                  <p className="sub" style={{ margin: 0 }}>
                    {props.constanciasGenerales.length === 0
                      ? 'Todavía no se emitieron constancias generales.'
                      : 'Ninguna constancia coincide con el filtro.'}
                  </p>
                ) : (
                  histGenFiltrado.map((h) => (
                    <div key={h.id} className="item-box">
                      <div style={{ minWidth: 0, flex: 1 }}>
                        <strong>{h.nombre_completo}</strong>{' '}
                        <span className="text-11">· {formatearFecha(h.fecha)}</span>
                        <div className="text-11">{h.motivo.slice(0, 78)}…</div>
                      </div>
                      <div className="row" style={{ gap: 5 }}>
                        <button
                          type="button"
                          className="btn btn-sm"
                          onClick={() => {
                            setGenTrat(h.tratamiento);
                            setGenNombre(h.nombre_completo);
                            setGenDni(h.dni);
                            setGenVinc(h.vinculo);
                            setGenAlum(h.alumno);
                            setGenCurso(h.curso);
                            setGenMotivo(h.motivo);
                            setGenDest(h.destinatario);
                            setGenLoc(h.localidad);
                            setGenSubTab('cont');
                            props.onToast('Datos cargados para reutilizar');
                          }}
                        >
                          Reutilizar
                        </button>
                        <button
                          type="button"
                          className="btn btn-danger btn-sm"
                          onClick={async () => {
                            if (!window.confirm('¿Borrar del historial?')) return;
                            await eliminarConstanciaGeneral(h.id);
                            await props.onRefresh();
                          }}
                        >
                          <Trash2 size={12} />
                        </button>
                      </div>
                    </div>
                  ))
                )}
              </div>
            )}
          </div>

          <HojaA4Preview
            studioMode
            meta={metaGen}
            ctx={ctxGen}
            {...imgsGen}
            etiqueta="Hoja A4"
            onAjustarFormato={(patch) => setGenFmt((prev) => ({ ...prev, ...patch }))}
            toolbarExtra={
              <div className="row" style={{ gap: 6 }}>
                <button
                  type="button"
                  className="btn btn-sm btn-primary"
                  disabled={emitiendo}
                  onClick={() => emitirGeneral('pdf')}
                  title="Descargar archivo PDF directo a tu PC"
                >
                  {accionEnCurso === 'pdf' ? <Loader2 size={13} className="spin" /> : <Download size={13} />}{' '}
                  {accionEnCurso === 'pdf' ? 'Generando PDF…' : 'Descargar PDF'}
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  disabled={emitiendo}
                  onClick={() => emitirGeneral('drive')}
                  title="Guardar el PDF en la carpeta de Constancias en Google Drive"
                >
                  {accionEnCurso === 'drive' ? <Loader2 size={13} className="spin" /> : <CloudUpload size={13} />}{' '}
                  {accionEnCurso === 'drive' ? 'Guardando…' : 'Guardar en Drive'}
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  disabled={emitiendo}
                  onClick={() => emitirGeneral('imprimir')}
                  title="Abrir vista de impresión directa"
                >
                  {accionEnCurso === 'imprimir' ? <Loader2 size={13} className="spin" /> : <Printer size={13} />}{' '}
                  {accionEnCurso === 'imprimir' ? 'Preparando…' : 'Imprimir'}
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  disabled={emitiendo}
                  onClick={() => emitirGeneral('docx')}
                >
                  {accionEnCurso === 'docx' ? <Loader2 size={13} className="spin" /> : <Download size={13} />}{' '}
                  {accionEnCurso === 'docx' ? 'Generando…' : 'Word'}
                </button>
                <button
                  type="button"
                  className={`btn btn-sm ${genSubTab === 'fmt' ? 'btn-primary' : ''}`}
                  onClick={() => setGenSubTab((cur) => (cur === 'fmt' ? 'cont' : 'fmt'))}
                  title="Ajustar letra, posición del texto, sello, firma o modelo"
                >
                  <SlidersHorizontal size={13} /> Ajustar formato
                </button>
              </div>
            }
          />
        </div>
      )}

      {/* ══ MODO 3: DE JORNADAS (MASIVAS) — 2 PANELES FIJOS + PREVIEW A4 ══ */}
      {tab === 'jornadas' && (
        <div className="j-body">
          {/* Panel izquierdo: Lista de jornadas + crear nueva */}
          <div className="j-list-pane">
            <div className="j-list-head">
              <div className="row" style={{ justifyContent: 'space-between' }}>
                <strong style={{ fontSize: 13 }}>Jornadas ({props.eventos.length})</strong>
                <button
                  type="button"
                  className="btn btn-sm btn-primary"
                  onClick={() => setEvFormAbierto((v) => !v)}
                >
                  <Plus size={13} /> {evFormAbierto ? 'Cerrar' : 'Nueva'}
                </button>
              </div>

              {evFormAbierto && (
                <form onSubmit={handleCrearEvento} className="card p-sm stack-sm">
                  <div className="field">
                    <label>Nombre de la jornada *</label>
                    <input
                      type="text"
                      required
                      placeholder="Ej.: Primera jornada institucional"
                      value={evTitulo}
                      onChange={(e) => setEvTitulo(e.target.value)}
                    />
                  </div>
                  <div className="form-2">
                    <div className="field">
                      <label>Fecha *</label>
                      <input type="date" required value={evFecha} onChange={(e) => setEvFecha(e.target.value)} />
                    </div>
                    <div className="field">
                      <label>Horas</label>
                      <input
                        type="number"
                        min={1}
                        max={24}
                        value={evHoras}
                        onChange={(e) => setEvHoras(Number(e.target.value))}
                      />
                    </div>
                  </div>
                  <button type="submit" className="btn btn-primary btn-sm">
                    <Plus size={13} /> Crear jornada
                  </button>
                </form>
              )}
            </div>

            <div className="j-list">
              {props.eventos.length === 0 ? (
                <p className="sub" style={{ padding: 12, margin: 0 }}>
                  Sin jornadas registradas todavía. Tocá «+ Nueva» arriba para crear una.
                </p>
              ) : (
                props.eventos.map((ev) => {
                  const asis = props.asistencias.filter((a) => a.evento_id === ev.id);
                  const emit = asis.filter((a) => a.emitida).length;
                  const pend = asis.length - emit;
                  const activa = evAbiertoId === ev.id;
                  return (
                    <div
                      key={ev.id}
                      className={`j-card ${activa ? 'on' : ''}`}
                      onClick={() => {
                        setEvAbiertoId(ev.id);
                        setJornSelEmit(new Set());
                      }}
                    >
                      <div className="row" style={{ justifyContent: 'space-between', alignItems: 'flex-start' }}>
                        <strong style={{ fontSize: 13 }}>{ev.titulo}</strong>
                        <button
                          type="button"
                          className="btn btn-sm btn-ghost"
                          style={{ padding: '2px 5px' }}
                          title={`Eliminar "${ev.titulo}"`}
                          onClick={async (e) => {
                            e.stopPropagation();
                            if (!window.confirm(`¿Eliminar la jornada "${ev.titulo}"?`)) return;
                            await eliminarEvento(ev.id);
                            if (evAbiertoId === ev.id) setEvAbiertoId(null);
                            await props.onRefresh();
                          }}
                        >
                          <Trash2 size={12} />
                        </button>
                      </div>
                      <div className="text-11">
                        {formatearFecha(ev.fecha)} · {ev.horas} hs
                      </div>
                      <div className="row" style={{ gap: 5 }}>
                        {emit > 0 && <span className="badge b-ok">{emit} emitida(s)</span>}
                        {pend > 0 && <span className="badge b-warn">{pend} pendiente(s)</span>}
                        {!asis.length && <span className="badge b-mut">Sin presentes</span>}
                      </div>
                    </div>
                  );
                })
              )}
            </div>
          </div>

          {/* Panel derecho: Asistencia, Formato y Vista previa A4 */}
          <div className="j-detail">
            {!evAbierto ? (
              <div className="ed-studio-pane" style={{ justifyContent: 'center', alignItems: 'center' }}>
                <p className="sub">Elegí una jornada a la izquierda o creá una nueva para tomar asistencia y emitir certificados.</p>
              </div>
            ) : (
              <>
                <div className="j-detail-top">
                  <div>
                    <strong style={{ fontSize: 14 }}>{evAbierto.titulo}</strong>
                    <span className="sub" style={{ marginLeft: 8 }}>
                      {formatearFecha(evAbierto.fecha)} · {evAbierto.horas} hs
                    </span>
                  </div>
                  <div className="fmt-bar">
                    <button
                      type="button"
                      className={`fmt-btn ${jornSubView === 'asist' ? 'on' : ''}`}
                      onClick={() => setJornSubView('asist')}
                    >
                      <Users size={12} style={{ verticalAlign: -1, marginRight: 4 }} />
                      Asistencia y emisión
                    </button>
                    <button
                      type="button"
                      className={`fmt-btn ${jornSubView === 'fmt' ? 'on' : ''}`}
                      onClick={() => setJornSubView('fmt')}
                    >
                      <SlidersHorizontal size={12} style={{ verticalAlign: -1, marginRight: 4 }} />
                      Ajustar formato
                    </button>
                    <button
                      type="button"
                      className={`fmt-btn ${jornSubView === 'prev' ? 'on' : ''}`}
                      onClick={() => setJornSubView('prev')}
                    >
                      <Eye size={12} style={{ verticalAlign: -1, marginRight: 4 }} />
                      Vista previa A4
                    </button>
                  </div>
                </div>

                {jornSubView === 'asist' && (
                  <div className="j-pres-stage">
                    <div className="row" style={{ justifyContent: 'space-between' }}>
                      <input
                        type="search"
                        style={{ maxWidth: 280 }}
                        placeholder="Filtrar docente…"
                        value={jornBuscar}
                        onChange={(e) => setJornBuscar(e.target.value)}
                      />
                      <label className="check-inline">
                        <input
                          type="checkbox"
                          checked={ocultarEmitidas}
                          onChange={(e) => setOcultarEmitidas(e.target.checked)}
                        />
                        Ocultar ya emitidas ({emitidasEvCount})
                      </label>
                    </div>

                    <div className="pres-grid" style={{ maxHeight: 'none', flex: 1 }}>
                      {docActivosEv.map((d) => {
                        const asis = asistDelEv.find((a) => a.docente_id === d.id);
                        if (ocultarEmitidas && asis?.emitida) return null;
                        return (
                          <div key={d.id} className={`pres-item ${asis?.emitida ? 'hecha' : ''}`}>
                            <label className="check-inline" style={{ flex: 1 }}>
                              <input
                                type="checkbox"
                                checked={Boolean(asis)}
                                onChange={() => handleTogglePresente(d.id)}
                              />
                              <span>
                                <strong>
                                  {d.apellido}, {d.nombre}
                                </strong>
                              </span>
                            </label>
                            {asis?.emitida ? (
                              <span className="badge b-ok">Emitida</span>
                            ) : asis ? (
                              <label className="check-inline text-11">
                                <input
                                  type="checkbox"
                                  checked={jornSelEmit.has(d.id)}
                                  onChange={() =>
                                    setJornSelEmit((prev) => {
                                      const n = new Set(prev);
                                      if (n.has(d.id)) n.delete(d.id);
                                      else n.add(d.id);
                                      return n;
                                    })
                                  }
                                />
                                Emitir
                              </label>
                            ) : (
                              <span className="text-11">Ausente</span>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  </div>
                )}

                {jornSubView === 'fmt' && (
                  <div className="j-pres-stage">
                    <div className="card stack-md" style={{ maxWidth: 680 }}>
                      <div className="form-3">
                        <div className="field">
                          <label>Modelo de jornada</label>
                          <select
                            value={jornPlantillaId}
                            onChange={(e) => {
                              setJornPlantillaId(e.target.value);
                              setJornFmt({});
                            }}
                          >
                            <option value="">Certificado PNFP oficial</option>
                            {props.plantillas
                              .filter((p) => p.uso === 'jornada')
                              .map((p) => (
                                <option key={p.id} value={p.id}>
                                  {p.nombre}
                                </option>
                              ))}
                          </select>
                        </div>
                        <div className="field">
                          <label>Sello</label>
                          <select value={jornSello} onChange={(e) => setJornSello(e.target.value)}>
                            <option value="">Sin sello</option>
                            {sellos.map((s) => (
                              <option key={s.id} value={s.id}>
                                {s.nombre}
                              </option>
                            ))}
                          </select>
                        </div>
                        <div className="field">
                          <label>Firma</label>
                          <select value={jornFirma} onChange={(e) => setJornFirma(e.target.value)}>
                            <option value="">Sin firma</option>
                            {firmas.map((f) => (
                              <option key={f.id} value={f.id}>
                                {f.nombre}
                              </option>
                            ))}
                          </select>
                        </div>
                      </div>

                      <div className="field">
                        <label>Tratamiento común (opcional — dejalo vacío para usar el de cada docente)</label>
                        <CampoTratamiento
                          value={jornTrat}
                          onChange={setJornTrat}
                          opciones={tratamientosOpciones}
                          onGuardarOpcion={(v) => handleAgregarTratamiento(v)}
                          onQuitarOpcion={handleQuitarTratamiento}
                          placeholder="Según ficha de cada docente (o elegí/escribí uno para todos)…"
                        />
                      </div>

                      <PanelAjusteFormato
                        fmt={jornFmt}
                        metaBase={metaJornBase}
                        onChange={setJornFmt}
                        onReset={() => setJornFmt({})}
                        onIrModelos={props.onIrModelos}
                      />
                    </div>
                  </div>
                )}

                {jornSubView === 'prev' && (
                  <div style={{ flex: 1, minHeight: 0, display: 'flex', flexDirection: 'column' }}>
                    <HojaA4Preview
                      studioMode
                      meta={metaJorn}
                      ctx={ctxJornPreview}
                      {...imgsJorn}
                      etiqueta="Vista previa del certificado de jornada"
                      onAjustarFormato={(patch) => setJornFmt((prev) => ({ ...prev, ...patch }))}
                    />
                  </div>
                )}

                <div className="j-detail-foot">
                  <button
                    type="button"
                    className="btn btn-sm"
                    disabled={pendientesEvCount === 0}
                    onClick={() => {
                      const pendIds = asistDelEv.filter((a) => !a.emitida).map((a) => a.docente_id);
                      setJornSelEmit(new Set(pendIds));
                      setJornSubView('asist');
                    }}
                  >
                    Seleccionar pendientes ({pendientesEvCount})
                  </button>
                  <div className="row" style={{ gap: 8 }}>
                    <button
                      type="button"
                      className="btn btn-primary"
                      disabled={!jornSelEmit.size || emitiendo}
                      onClick={() => handleEmitirLoteJornada('pdf')}
                    >
                      {accionEnCurso === 'pdf' ? <Loader2 size={14} className="spin" /> : <Download size={14} />}{' '}
                      {accionEnCurso === 'pdf' ? 'Generando PDF…' : `Descargar PDF (${jornSelEmit.size})`}
                    </button>
                    <button
                      type="button"
                      className="btn"
                      disabled={!jornSelEmit.size || emitiendo}
                      onClick={() => handleEmitirLoteJornada('drive')}
                      title="Guardar el PDF del lote en Google Drive"
                    >
                      {accionEnCurso === 'drive' ? <Loader2 size={14} className="spin" /> : <CloudUpload size={14} />}{' '}
                      {accionEnCurso === 'drive' ? 'Guardando en Drive…' : 'Guardar en Drive'}
                    </button>
                    <button
                      type="button"
                      className="btn"
                      disabled={!jornSelEmit.size || emitiendo}
                      onClick={() => handleEmitirLoteJornada('imprimir')}
                    >
                      {accionEnCurso === 'imprimir' ? <Loader2 size={14} className="spin" /> : <Printer size={14} />}{' '}
                      {accionEnCurso === 'imprimir' ? 'Preparando…' : `Imprimir (${jornSelEmit.size})`}
                    </button>
                  </div>
                </div>
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
