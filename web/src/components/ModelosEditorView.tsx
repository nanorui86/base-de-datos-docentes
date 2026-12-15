import { useMemo, useRef, useState, type DragEvent } from 'react';
import {
  Check,
  Copy,
  FileImage,
  FileText,
  ImagePlus,
  Plus,
  RotateCcw,
  Sparkles,
  Stamp,
  Star,
  Trash2,
  Upload,
} from 'lucide-react';
import {
  eliminarAsset,
  eliminarPlantilla,
  guardarPlantilla,
  predeterminarPlantilla,
  subirAssetImagen,
} from '../lib/api';
import {
  CAMPOS_POR_USO,
  PRESETS_OFICIALES,
  armarContextoDocente,
  armarContextoGeneral,
  resolverMeta,
} from '../lib/constancias';
import { extraerMembreteDeDocx } from '../lib/documentos';
import type {
  AssetRow,
  DocenteRow,
  InstitucionRow,
  PlantillaMeta,
  PlantillaRow,
  TipoAsset,
  UsoPlantilla,
} from '../types';
import { HojaA4Preview } from './HojaA4Preview';

interface ModelosEditorViewProps {
  plantillas: PlantillaRow[];
  assets: AssetRow[];
  assetUrls: Record<string, string>;
  instituciones: InstitucionRow[];
  userEmail: string;
  onRefresh: () => Promise<void>;
  onToast: (msg: string, isError?: boolean) => void;
}

const USO_LABELS: Record<UsoPlantilla, { titulo: string; desc: string }> = {
  laboral: { titulo: 'De un docente', desc: 'Constancias laborales, horarios y antigüedad' },
  jornada: { titulo: 'De jornadas', desc: 'Certificados de asistencia a jornadas y capacitaciones' },
  general: { titulo: 'Generales', desc: 'Familias, alumnos, tutores y visitas' },
};

const DOCENTE_EJEMPLO: DocenteRow = {
  id: 0,
  apellido: 'GARCÍA',
  nombre: 'Laura Beatriz',
  tratamiento: 'Prof.',
  dni: '28451902',
  cohorte: '2018',
  email: 'ejemplo@hoelters.edu.ar',
  telefono: '',
  telefono2: '',
  fecha_nacimiento: null,
  cargo: 'Profesora de Matemática',
  turno: 'MAÑANA',
  estado: 'activo',
  fecha_ingreso: '2018-03-01',
  fecha_baja: null,
  observaciones: '',
  busqueda: '',
  institucion_id: null,
  en_listas: true,
};

interface DraftModelo {
  id?: number;
  nombre: string;
  uso: UsoPlantilla;
  predeterminada: boolean;
  meta: Required<PlantillaMeta>;
}

interface PendingMembrete {
  nombre: string;
  headerBlob: Blob;
  headerExt: string;
  headerMime: string;
  headerPreviewUrl: string;
  footerBlob?: Blob;
  footerExt?: string;
  footerMime?: string;
  footerPreviewUrl?: string;
  origen: 'docx' | 'imagen';
}

export function ModelosEditorView(props: ModelosEditorViewProps) {
  const [tab, setTab] = useState<'modelos' | 'membretes' | 'sellos'>('modelos');
  const [usoFiltro, setUsoFiltro] = useState<UsoPlantilla | 'todos'>('todos');
  const [draft, setDraft] = useState<DraftModelo | null>(null);
  const [guardando, setGuardando] = useState(false);

  // Vista previa con sello/firma de ejemplo opcional
  const [previewSelloId, setPreviewSelloId] = useState('');
  const [previewFirmaId, setPreviewFirmaId] = useState('');

  // Subida de membretes
  const [modoSubidaMem, setModoSubidaMem] = useState<'docx' | 'imagen'>('docx');
  const [dragMem, setDragMem] = useState(false);
  const [pendingMem, setPendingMem] = useState<PendingMembrete | null>(null);
  const [subiendoMem, setSubiendoMem] = useState(false);

  // Subida de sellos / firmas
  const [nombreSello, setNombreSello] = useState('');
  const [nombreFirma, setNombreFirma] = useState('');
  const [subiendoTipo, setSubiendoTipo] = useState<TipoAsset | null>(null);

  const cuerpoRef = useRef<HTMLTextAreaElement | null>(null);

  const membretesPropios = useMemo(
    () => props.assets.filter((a) => a.tipo === 'membrete'),
    [props.assets]
  );
  const sellos = useMemo(() => props.assets.filter((a) => a.tipo === 'sello'), [props.assets]);
  const firmas = useMemo(() => props.assets.filter((a) => a.tipo === 'firma'), [props.assets]);
  const instEjemplo = props.instituciones[0] || null;

  // Contexto de vista previa realista (100% ficticio)
  const ctxPreview = useMemo(() => {
    const uso = draft?.uso || 'laboral';
    const hoy = new Date().toISOString().slice(0, 10);
    if (uso === 'general') {
      return armarContextoGeneral({
        tratamiento: 'Sra.',
        nombreCompleto: 'PÉREZ, ANA MARÍA',
        dni: '30112233',
        vinculo: 'madre del alumno',
        alumno: 'PÉREZ, Tomás',
        curso: '3° Año B',
        motivo: 'asistió a la reunión informativa de padres convocada por Dirección en el horario de 08:30 a 09:45 hs',
        fecha: hoy,
        localidad: 'Villa Ballester',
        destinatario: 'quien corresponda',
        pieFirma: 'Dirección de Educación Secundaria',
        institucion: instEjemplo,
      });
    }
    return armarContextoDocente({
      docente: DOCENTE_EJEMPLO,
      institucion: instEjemplo,
      evento:
        uso === 'jornada'
          ? { id: 0, titulo: 'PRIMERA JORNADA INSTITUCIONAL', fecha: hoy, horas: 4 }
          : null,
      fecha: hoy,
      turno: 'MAÑANA',
      textoLaboral:
        'se desempeña como docente titular en esta Institución los días lunes y miércoles de 07:45 a 12:15 hs',
      localidad: 'Villa Ballester',
      destinatario: 'quien corresponda',
      pieFirma: 'Dirección de Educación Secundaria',
    });
  }, [draft?.uso, instEjemplo]);

  function resolverImagenesMembrete(memId: string | undefined): { header?: string; footer?: string } {
    const id = memId || 'holters';
    if (id === 'holters') {
      return { header: '/membretes/holters_header.png', footer: '/membretes/holters_footer.png' };
    }
    if (id === 'pnfp') {
      return { header: '/membretes/pnfp_header.jpeg' };
    }
    if (id === 'texto' || id === 'ninguno') {
      return {};
    }
    const asset = membretesPropios.find((a) => a.id === id);
    if (!asset) return {};
    return {
      header: props.assetUrls[asset.storage_path] || '',
      footer: asset.footer_storage_path ? props.assetUrls[asset.footer_storage_path] || '' : undefined,
    };
  }

  function abrirNuevoModelo(uso: UsoPlantilla = 'laboral') {
    const base = { ...PRESETS_OFICIALES[uso] };
    setDraft({
      nombre: `Modelo ${USO_LABELS[uso].titulo.toLowerCase()} personalizado`,
      uso,
      predeterminada: false,
      meta: base,
    });
  }

  function abrirEditarModelo(p: PlantillaRow) {
    setDraft({
      id: p.id,
      nombre: p.nombre,
      uso: p.uso,
      predeterminada: p.predeterminada_para === p.uso,
      meta: resolverMeta(p.uso, p.meta),
    });
  }

  function abrirDuplicarModelo(p: PlantillaRow) {
    setDraft({
      nombre: `${p.nombre} (copia)`,
      uso: p.uso,
      predeterminada: false,
      meta: resolverMeta(p.uso, p.meta),
    });
  }

  function actualizarMeta<K extends keyof Required<PlantillaMeta>>(
    campo: K,
    valor: Required<PlantillaMeta>[K]
  ) {
    setDraft((prev) => (prev ? { ...prev, meta: { ...prev.meta, [campo]: valor } } : prev));
  }

  function cambiarUsoDraft(nuevoUso: UsoPlantilla) {
    setDraft((prev) => {
      if (!prev) return prev;
      // Si es nuevo y el cuerpo sigue siendo igual al preset anterior, adaptarlo al nuevo preset
      const presetViejo = PRESETS_OFICIALES[prev.uso];
      const presetNuevo = PRESETS_OFICIALES[nuevoUso];
      const cuerpoSinTocar = prev.meta.cuerpo.trim() === presetViejo.cuerpo.trim();
      const tituloSinTocar = prev.meta.titulo.trim() === presetViejo.titulo.trim();
      return {
        ...prev,
        uso: nuevoUso,
        meta: {
          ...prev.meta,
          uso: nuevoUso,
          cuerpo: cuerpoSinTocar ? presetNuevo.cuerpo : prev.meta.cuerpo,
          titulo: tituloSinTocar ? presetNuevo.titulo : prev.meta.titulo,
        },
      };
    });
  }

  function insertarCampoEnCursor(clave: string) {
    if (!draft) return;
    const token = `{{ ${clave} }}`;
    const el = cuerpoRef.current;
    if (!el) {
      actualizarMeta('cuerpo', `${draft.meta.cuerpo}${draft.meta.cuerpo.endsWith(' ') ? '' : ' '}${token}`);
      return;
    }
    const start = el.selectionStart ?? draft.meta.cuerpo.length;
    const end = el.selectionEnd ?? start;
    const before = draft.meta.cuerpo.slice(0, start);
    const after = draft.meta.cuerpo.slice(end);
    const nextText = `${before}${token}${after}`;
    actualizarMeta('cuerpo', nextText);
    requestAnimationFrame(() => {
      el.focus();
      const pos = start + token.length;
      el.setSelectionRange(pos, pos);
    });
  }

  function envolverSeleccion(marca: '**' | '*' | '__', etiquetaEjemplo: string) {
    if (!draft) return;
    const el = cuerpoRef.current;
    if (!el) return;
    const start = el.selectionStart ?? 0;
    const end = el.selectionEnd ?? start;
    const texto = draft.meta.cuerpo;
    const sel = texto.slice(start, end) || etiquetaEjemplo;
    // Si ya estaba envuelto exactamente con la marca, quitarla (toggle)
    let reemplazo = `${marca}${sel}${marca}`;
    if (sel.startsWith(marca) && sel.endsWith(marca) && sel.length > marca.length * 2) {
      reemplazo = sel.slice(marca.length, sel.length - marca.length);
    }
    const nextText = texto.slice(0, start) + reemplazo + texto.slice(end);
    actualizarMeta('cuerpo', nextText);
    requestAnimationFrame(() => {
      el.focus();
      el.setSelectionRange(start, start + reemplazo.length);
    });
  }

  async function handleGuardarDraft() {
    if (!draft) return;
    if (!draft.nombre.trim()) {
      props.onToast('Ponele un nombre al modelo para identificarlo.', true);
      return;
    }
    setGuardando(true);
    try {
      await guardarPlantilla({
        id: draft.id,
        nombre: draft.nombre.trim(),
        uso: draft.uso,
        meta: { ...draft.meta, uso: draft.uso },
        predeterminada: draft.predeterminada,
        userEmail: props.userEmail,
      });
      await props.onRefresh();
      props.onToast(`Modelo "${draft.nombre.trim()}" guardado`);
      setDraft(null);
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'No se pudo guardar el modelo', true);
    } finally {
      setGuardando(false);
    }
  }

  async function handlePredeterminar(uso: UsoPlantilla, id: number | null) {
    try {
      await predeterminarPlantilla(uso, id);
      await props.onRefresh();
      props.onToast(id ? 'Modelo marcado como predeterminado' : 'Restaurado el modelo oficial por defecto');
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'Error actualizando predeterminado', true);
    }
  }

  async function handleEliminarPlantilla(p: PlantillaRow) {
    if (!window.confirm(`¿Eliminar el modelo "${p.nombre}"? Las constancias ya emitidas no se pierden.`)) return;
    try {
      await eliminarPlantilla(p.id);
      await props.onRefresh();
      props.onToast('Modelo eliminado');
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'Error eliminando modelo', true);
    }
  }

  // ── MANEJO DE MEMBRETES (.docx o PNG/JPG) ─────────────────────────────────

  function limpiarPendingMem() {
    if (pendingMem?.headerPreviewUrl) URL.revokeObjectURL(pendingMem.headerPreviewUrl);
    if (pendingMem?.footerPreviewUrl) URL.revokeObjectURL(pendingMem.footerPreviewUrl);
    setPendingMem(null);
  }

  async function procesarArchivoMembrete(file: File) {
    const ext = (file.name.split('.').pop() || '').toLowerCase();
    const baseName = file.name.replace(/\.[^.]+$/, '').replace(/[_-]+/g, ' ').trim() || 'Membrete nuevo';
    try {
      if (ext === 'docx') {
        const res = await extraerMembreteDeDocx(file);
        if (!res.header) throw new Error('No se encontró imagen de encabezado en ese Word.');
        limpiarPendingMem();
        setPendingMem({
          nombre: baseName,
          headerBlob: res.header.blob,
          headerExt: res.header.ext,
          headerMime: res.header.mime,
          headerPreviewUrl: URL.createObjectURL(res.header.blob),
          footerBlob: res.footer?.blob,
          footerExt: res.footer?.ext,
          footerMime: res.footer?.mime,
          footerPreviewUrl: res.footer ? URL.createObjectURL(res.footer.blob) : undefined,
          origen: 'docx',
        });
        props.onToast(
          res.footer
            ? 'Se extrajeron el encabezado y el pie de página del Word'
            : 'Se extrajo el encabezado del Word'
        );
      } else if (['png', 'jpg', 'jpeg', 'webp'].includes(ext)) {
        limpiarPendingMem();
        const mime = file.type || (ext === 'png' ? 'image/png' : 'image/jpeg');
        setPendingMem({
          nombre: baseName,
          headerBlob: file,
          headerExt: ext === 'jpeg' ? 'jpg' : ext,
          headerMime: mime,
          headerPreviewUrl: URL.createObjectURL(file),
          origen: 'imagen',
        });
      } else {
        props.onToast('Subí un Word (.docx) o una imagen PNG / JPG.', true);
      }
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'No se pudo leer el archivo', true);
    }
  }

  function adjuntarPieImagen(file: File) {
    const ext = (file.name.split('.').pop() || 'png').toLowerCase();
    if (!['png', 'jpg', 'jpeg', 'webp'].includes(ext)) {
      props.onToast('El pie de página debe ser PNG o JPG.', true);
      return;
    }
    setPendingMem((prev) => {
      if (!prev) return prev;
      if (prev.footerPreviewUrl) URL.revokeObjectURL(prev.footerPreviewUrl);
      return {
        ...prev,
        footerBlob: file,
        footerExt: ext === 'jpeg' ? 'jpg' : ext,
        footerMime: file.type || (ext === 'png' ? 'image/png' : 'image/jpeg'),
        footerPreviewUrl: URL.createObjectURL(file),
      };
    });
  }

  async function handleGuardarMembrete() {
    if (!pendingMem) return;
    if (!pendingMem.nombre.trim()) {
      props.onToast('Escribí un nombre para este membrete.', true);
      return;
    }
    setSubiendoMem(true);
    try {
      const creado = await subirAssetImagen({
        tipo: 'membrete',
        nombre: pendingMem.nombre.trim(),
        file: pendingMem.headerBlob,
        ext: pendingMem.headerExt,
        mime: pendingMem.headerMime,
        footerBlob: pendingMem.footerBlob,
        footerExt: pendingMem.footerExt,
        footerMime: pendingMem.footerMime,
        userEmail: props.userEmail,
      });
      await props.onRefresh();
      limpiarPendingMem();
      props.onToast(`Membrete "${creado.nombre}" guardado y listo para usar`);
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'Error subiendo membrete', true);
    } finally {
      setSubiendoMem(false);
    }
  }

  async function handleSubirSelloOFirma(tipo: 'sello' | 'firma', file: File, nombreCustom: string) {
    const ext = (file.name.split('.').pop() || '').toLowerCase();
    if (!['png', 'jpg', 'jpeg', 'webp'].includes(ext)) {
      props.onToast('Subí una imagen PNG o JPG (se recomienda PNG sin fondo).', true);
      return;
    }
    const nombre =
      nombreCustom.trim() || file.name.replace(/\.[^.]+$/, '').replace(/[_-]+/g, ' ').trim();
    setSubiendoTipo(tipo);
    try {
      await subirAssetImagen({
        tipo,
        nombre,
        file,
        ext: ext === 'jpeg' ? 'jpg' : ext,
        mime: file.type || (ext === 'png' ? 'image/png' : 'image/jpeg'),
        userEmail: props.userEmail,
      });
      await props.onRefresh();
      if (tipo === 'sello') setNombreSello('');
      else setNombreFirma('');
      props.onToast(`${tipo === 'sello' ? 'Sello' : 'Firma'} "${nombre}" guardado`);
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'Error subiendo imagen', true);
    } finally {
      setSubiendoTipo(null);
    }
  }

  async function handleEliminarAsset(asset: AssetRow) {
    if (!window.confirm(`¿Eliminar "${asset.nombre}"?`)) return;
    try {
      await eliminarAsset(asset);
      await props.onRefresh();
      props.onToast('Imagen eliminada');
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'No se pudo eliminar', true);
    }
  }

  function onDropMem(e: DragEvent<HTMLDivElement>) {
    e.preventDefault();
    setDragMem(false);
    const f = e.dataTransfer.files?.[0];
    if (f) void procesarArchivoMembrete(f);
  }

  const usosVisibles: UsoPlantilla[] =
    usoFiltro === 'todos' ? ['laboral', 'jornada', 'general'] : [usoFiltro];

  // Imágenes activas en el editor de modelo
  const draftMemImgs = draft ? resolverImagenesMembrete(draft.meta.membrete) : {};
  const previewSelloAsset = sellos.find((s) => s.id === previewSelloId);
  const previewFirmaAsset = firmas.find((f) => f.id === previewFirmaId);

  return (
    <div className="stack">
      <div className="row" style={{ justifyContent: 'space-between', alignItems: 'flex-start' }}>
        <div>
          <h2 className="page-title">Modelos, membretes y sellos</h2>
          <p className="page-sub">
            Personalizá tus constancias con vista previa A4 en vivo, sin tocar código ni archivos Word complicados.
          </p>
        </div>
        {tab === 'modelos' && !draft && (
          <button className="btn btn-primary" type="button" onClick={() => abrirNuevoModelo('laboral')}>
            <Plus size={15} /> Nuevo modelo
          </button>
        )}
      </div>

      {/* 3 pestañas grandes */}
      <div className="c-tabs">
        <button
          type="button"
          className={`c-tab ${tab === 'modelos' ? 'active' : ''}`}
          onClick={() => setTab('modelos')}
        >
          <span className="ico-sq"><FileText size={16} /></span>
          <span>
            <span className="t-title">Modelos de constancias</span>
            <span className="t-sub">{props.plantillas.length} propios · 3 oficiales</span>
          </span>
        </button>

        <button
          type="button"
          className={`c-tab ${tab === 'membretes' ? 'active' : ''}`}
          onClick={() => {
            setDraft(null);
            setTab('membretes');
          }}
        >
          <span className="ico-sq"><FileImage size={16} /></span>
          <span>
            <span className="t-title">Membretes y encabezados</span>
            <span className="t-sub">Hölters, PNFP y {membretesPropios.length} propios</span>
          </span>
        </button>

        <button
          type="button"
          className={`c-tab ${tab === 'sellos' ? 'active' : ''}`}
          onClick={() => {
            setDraft(null);
            setTab('sellos');
          }}
        >
          <span className="ico-sq"><Stamp size={16} /></span>
          <span>
            <span className="t-title">Sellos y firmas</span>
            <span className="t-sub">{sellos.length} sellos · {firmas.length} firmas</span>
          </span>
        </button>
      </div>

      {/* ══ TAB 1: MODELOS DE CONSTANCIAS ══════════════════════════════════ */}
      {tab === 'modelos' && !draft && (
        <div className="stack">
          <div className="toolbar">
            <span className="sub"><strong>Filtrar por uso:</strong></span>
            {(['todos', 'laboral', 'jornada', 'general'] as const).map((u) => (
              <button
                key={u}
                type="button"
                className={`chip ${usoFiltro === u ? 'active' : ''}`}
                onClick={() => setUsoFiltro(u)}
              >
                {u === 'todos' ? 'Todos' : USO_LABELS[u].titulo}
              </button>
            ))}
          </div>

          {usosVisibles.map((uso) => {
            const lista = props.plantillas.filter((p) => p.uso === uso);
            const hayPredetCustom = lista.some((p) => p.predeterminada_para === uso);
            const oficial = PRESETS_OFICIALES[uso];
            const oficialImgs = resolverImagenesMembrete(oficial.membrete);

            return (
              <div key={uso} className="card">
                <div className="card-head">
                  <div>
                    <h3>{USO_LABELS[uso].titulo}</h3>
                    <div className="sub">{USO_LABELS[uso].desc}</div>
                  </div>
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => abrirNuevoModelo(uso)}
                  >
                    <Plus size={14} /> Crear modelo de {USO_LABELS[uso].titulo.toLowerCase()}
                  </button>
                </div>

                <div className="card-body">
                  <div className="asset-grid">
                    {/* Tarjeta del modelo oficial base */}
                    <div className={`asset-card ${!hayPredetCustom ? 'selected' : ''}`}>
                      <div className="asset-thumb">
                        {oficialImgs.header ? (
                          <img src={oficialImgs.header} alt="Membrete oficial" />
                        ) : (
                          <span className="sub">Sin imagen</span>
                        )}
                      </div>
                      <div className="row" style={{ justifyContent: 'space-between', alignItems: 'flex-start' }}>
                        <div>
                          <div style={{ fontWeight: 700, fontSize: 13 }}>Modelo oficial Hölters</div>
                          <div className="sub">{oficial.fuente} {oficial.tamano_cuerpo} pt · Base incluida</div>
                        </div>
                        {!hayPredetCustom && <span className="badge b-ok">Por defecto</span>}
                      </div>
                      <div className="row" style={{ marginTop: 'auto', paddingTop: 4 }}>
                        <button
                          type="button"
                          className="btn btn-sm"
                          onClick={() => abrirNuevoModelo(uso)}
                          title="Crear una copia editable a partir del oficial"
                        >
                          <Sparkles size={13} /> Personalizar copia
                        </button>
                        {hayPredetCustom && (
                          <button
                            type="button"
                            className="btn btn-sm btn-ghost"
                            onClick={() => handlePredeterminar(uso, null)}
                          >
                            Usar por defecto
                          </button>
                        )}
                      </div>
                    </div>

                    {/* Modelos personalizados guardados */}
                    {lista.map((p) => {
                      const m = resolverMeta(p.uso, p.meta);
                      const imgs = resolverImagenesMembrete(m.membrete);
                      const esPredet = p.predeterminada_para === uso;
                      return (
                        <div key={p.id} className={`asset-card ${esPredet ? 'selected' : ''}`}>
                          <div className="asset-thumb">
                            {imgs.header ? (
                              <img src={imgs.header} alt={p.nombre} />
                            ) : m.membrete === 'texto' ? (
                              <span className="sub" style={{ fontWeight: 700 }}>Encabezado de texto</span>
                            ) : (
                              <span className="sub">Hoja limpia sin membrete</span>
                            )}
                          </div>
                          <div className="row" style={{ justifyContent: 'space-between', alignItems: 'flex-start' }}>
                            <div>
                              <div style={{ fontWeight: 700, fontSize: 13 }}>{p.nombre}</div>
                              <div className="sub">{m.fuente} {m.tamano_cuerpo} pt · {m.alineacion}</div>
                            </div>
                            {esPredet && <span className="badge b-ok">Por defecto</span>}
                          </div>
                          <div className="row" style={{ marginTop: 'auto', paddingTop: 4 }}>
                            <button
                              type="button"
                              className="btn btn-sm btn-primary"
                              onClick={() => abrirEditarModelo(p)}
                            >
                              Editar
                            </button>
                            {!esPredet && (
                              <button
                                type="button"
                                className="btn btn-sm"
                                title="Usar este modelo por defecto al emitir constancias"
                                onClick={() => handlePredeterminar(uso, p.id)}
                              >
                                <Star size={13} /> Por defecto
                              </button>
                            )}
                            <button
                              type="button"
                              className="btn btn-sm btn-ghost"
                              title="Duplicar modelo"
                              onClick={() => abrirDuplicarModelo(p)}
                            >
                              <Copy size={13} />
                            </button>
                            <button
                              type="button"
                              className="btn btn-sm btn-ghost"
                              title="Eliminar modelo"
                              onClick={() => handleEliminarPlantilla(p)}
                            >
                              <Trash2 size={13} />
                            </button>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* ══ EDITOR VISUAL DE MODELO (2 COLUMNAS + A4 EN VIVO) ═════════════ */}
      {tab === 'modelos' && draft && (
        <div className="split-2">
          <div className="stack">
            {/* Paso 1 */}
            <div className="card">
              <div className="card-head">
                <div className="row">
                  <span className="step-num">1</span>
                  <h3>Nombre y dónde se usa</h3>
                </div>
                <button type="button" className="btn btn-sm" onClick={() => setDraft(null)}>
                  Volver a la lista
                </button>
              </div>
              <div className="card-body stack-sm">
                <div className="form-2">
                  <div className="field">
                    <label>Nombre del modelo</label>
                    <input
                      value={draft.nombre}
                      onChange={(e) => setDraft({ ...draft, nombre: e.target.value })}
                      placeholder="Ej. Constancia laboral con membrete Hölters"
                    />
                  </div>
                  <div className="field">
                    <label>¿Para qué constancias es?</label>
                    <select
                      value={draft.uso}
                      onChange={(e) => cambiarUsoDraft(e.target.value as UsoPlantilla)}
                    >
                      <option value="laboral">De un docente (laboral / horario)</option>
                      <option value="jornada">De jornadas / capacitaciones</option>
                      <option value="general">Generales (familias, alumnos, terceros)</option>
                    </select>
                  </div>
                </div>
                <label className="row" style={{ cursor: 'pointer', fontSize: 13 }}>
                  <input
                    type="checkbox"
                    checked={draft.predeterminada}
                    onChange={(e) => setDraft({ ...draft, predeterminada: e.target.checked })}
                  />
                  <span>
                    <strong>Usar este modelo por defecto</strong> cada vez que se emita una constancia de este tipo
                  </span>
                </label>
              </div>
            </div>

            {/* Paso 2: Selector visual de membrete con miniaturas */}
            <div className="card">
              <div className="card-head">
                <div className="row">
                  <span className="step-num">2</span>
                  <h3>Elegí el membrete</h3>
                </div>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => {
                    setDraft(null);
                    setTab('membretes');
                  }}
                >
                  <Upload size={13} /> Subir otro membrete
                </button>
              </div>
              <div className="card-body stack-sm">
                <div className="asset-grid">
                  {/* Hölters oficial */}
                  <div
                    className={`asset-card selectable ${draft.meta.membrete === 'holters' ? 'selected' : ''}`}
                    onClick={() => actualizarMeta('membrete', 'holters')}
                  >
                    <div className="asset-thumb">
                      <img src="/membretes/holters_header.png" alt="Hölters" />
                    </div>
                    <div className="row" style={{ justifyContent: 'space-between' }}>
                      <strong style={{ fontSize: 12.5 }}>Hölters oficial</strong>
                      {draft.meta.membrete === 'holters' && <Check size={14} />}
                    </div>
                    <div className="sub">Encabezado + pie institucional</div>
                  </div>

                  {/* PNFP oficial */}
                  <div
                    className={`asset-card selectable ${draft.meta.membrete === 'pnfp' ? 'selected' : ''}`}
                    onClick={() => actualizarMeta('membrete', 'pnfp')}
                  >
                    <div className="asset-thumb">
                      <img src="/membretes/pnfp_header.jpeg" alt="PNFP" />
                    </div>
                    <div className="row" style={{ justifyContent: 'space-between' }}>
                      <strong style={{ fontSize: 12.5 }}>PNFP oficial</strong>
                      {draft.meta.membrete === 'pnfp' && <Check size={14} />}
                    </div>
                    <div className="sub">Jornadas institucionales</div>
                  </div>

                  {/* Membretes propios subidos */}
                  {membretesPropios.map((m) => (
                    <div
                      key={m.id}
                      className={`asset-card selectable ${draft.meta.membrete === m.id ? 'selected' : ''}`}
                      onClick={() => actualizarMeta('membrete', m.id)}
                    >
                      <div className="asset-thumb">
                        {props.assetUrls[m.storage_path] ? (
                          <img src={props.assetUrls[m.storage_path]} alt={m.nombre} />
                        ) : (
                          <span className="sub">Cargando…</span>
                        )}
                      </div>
                      <div className="row" style={{ justifyContent: 'space-between' }}>
                        <strong style={{ fontSize: 12.5 }}>{m.nombre}</strong>
                        {draft.meta.membrete === m.id && <Check size={14} />}
                      </div>
                      <div className="sub">{m.footer_storage_path ? 'Encabezado + pie' : 'Solo encabezado'}</div>
                    </div>
                  ))}

                  {/* Encabezado de texto 3 líneas */}
                  <div
                    className={`asset-card selectable ${draft.meta.membrete === 'texto' ? 'selected' : ''}`}
                    onClick={() => actualizarMeta('membrete', 'texto')}
                  >
                    <div className="asset-thumb" style={{ textAlign: 'center', fontSize: 11, color: '#334155' }}>
                      <strong>Escuela Secundaria Hölters</strong>
                      <span>DIEGEP 4258 · Villa Ballester</span>
                    </div>
                    <div className="row" style={{ justifyContent: 'space-between' }}>
                      <strong style={{ fontSize: 12.5 }}>Texto en 3 líneas</strong>
                      {draft.meta.membrete === 'texto' && <Check size={14} />}
                    </div>
                    <div className="sub">Sin imagen, texto editable</div>
                  </div>

                  {/* Sin membrete */}
                  <div
                    className={`asset-card selectable ${draft.meta.membrete === 'ninguno' ? 'selected' : ''}`}
                    onClick={() => actualizarMeta('membrete', 'ninguno')}
                  >
                    <div className="asset-thumb">
                      <span className="sub">Hoja en blanco</span>
                    </div>
                    <div className="row" style={{ justifyContent: 'space-between' }}>
                      <strong style={{ fontSize: 12.5 }}>Sin membrete</strong>
                      {draft.meta.membrete === 'ninguno' && <Check size={14} />}
                    </div>
                    <div className="sub">Para imprimir en papel preimpreso</div>
                  </div>
                </div>

                {draft.meta.membrete === 'texto' && (
                  <div className="card-body stack-sm" style={{ background: 'var(--card-2)', borderRadius: 10 }}>
                    <div className="field">
                      <label>Línea 1 (principal, en negrita)</label>
                      <input
                        value={draft.meta.membrete_l1}
                        onChange={(e) => actualizarMeta('membrete_l1', e.target.value)}
                      />
                    </div>
                    <div className="form-2">
                      <div className="field">
                        <label>Línea 2</label>
                        <input
                          value={draft.meta.membrete_l2}
                          onChange={(e) => actualizarMeta('membrete_l2', e.target.value)}
                        />
                      </div>
                      <div className="field">
                        <label>Línea 3</label>
                        <input
                          value={draft.meta.membrete_l3}
                          onChange={(e) => actualizarMeta('membrete_l3', e.target.value)}
                        />
                      </div>
                    </div>
                  </div>
                )}
              </div>
            </div>

            {/* Paso 3: Texto con botones en español y aspecto */}
            <div className="card">
              <div className="card-head">
                <div className="row">
                  <span className="step-num">3</span>
                  <h3>Texto y estilo de la hoja</h3>
                </div>
                <button
                  type="button"
                  className="btn btn-sm btn-ghost"
                  onClick={() => {
                    const p = PRESETS_OFICIALES[draft.uso];
                    setDraft({
                      ...draft,
                      meta: { ...draft.meta, titulo: p.titulo, cuerpo: p.cuerpo, pie_firma: p.pie_firma },
                    });
                    props.onToast('Texto restaurado al modelo oficial');
                  }}
                >
                  <RotateCcw size={13} /> Restaurar texto base
                </button>
              </div>
              <div className="card-body stack-sm">
                {/* Título + N/K/S */}
                <div className="field">
                  <label>Título centrado arriba del texto</label>
                  <div className="row">
                    <input
                      style={{ flex: 1 }}
                      value={draft.meta.titulo}
                      onChange={(e) => actualizarMeta('titulo', e.target.value)}
                      placeholder="Ej. CONSTANCIA o CERTIFICADO (dejá vacío si no querés título)"
                    />
                    <div className="fmt-bar" title="Estilo del título">
                      <button
                        type="button"
                        className={`fmt-btn ${draft.meta.titulo_negrita ? 'on' : ''}`}
                        onClick={() => actualizarMeta('titulo_negrita', !draft.meta.titulo_negrita)}
                        title="Título en negrita"
                      >
                        <strong>N</strong>
                      </button>
                      <button
                        type="button"
                        className={`fmt-btn ${draft.meta.titulo_cursiva ? 'on' : ''}`}
                        onClick={() => actualizarMeta('titulo_cursiva', !draft.meta.titulo_cursiva)}
                        title="Título en cursiva"
                      >
                        <em>K</em>
                      </button>
                      <button
                        type="button"
                        className={`fmt-btn ${draft.meta.titulo_subrayado ? 'on' : ''}`}
                        onClick={() => actualizarMeta('titulo_subrayado', !draft.meta.titulo_subrayado)}
                        title="Título subrayado"
                      >
                        <u>S</u>
                      </button>
                    </div>
                  </div>
                </div>

                {/* Chips en español para insertar datos sin memorizar código */}
                <div className="field">
                  <label>Insertar dato automático en el texto (clic para agregar donde está el cursor)</label>
                  <div className="row" style={{ gap: 6 }}>
                    {CAMPOS_POR_USO[draft.uso].map((c) => (
                      <button
                        key={c.clave}
                        type="button"
                        className="chip"
                        title={`Inserta el dato real. Ejemplo: "${c.ejemplo}"`}
                        onClick={() => insertarCampoEnCursor(c.clave)}
                      >
                        + {c.etiqueta}
                      </button>
                    ))}
                  </div>
                </div>

                {/* Cuerpo + barra N / K / S */}
                <div className="field">
                  <div className="row" style={{ justifyContent: 'space-between' }}>
                    <label>Cuerpo de la constancia</label>
                    <div className="fmt-bar" title="Seleccioná texto abajo y tocá un botón para darle estilo">
                      <button
                        type="button"
                        className="fmt-btn"
                        onClick={() => envolverSeleccion('**', 'texto en negrita')}
                        title="Poner en negrita la selección"
                      >
                        <strong>N</strong>
                      </button>
                      <button
                        type="button"
                        className="fmt-btn"
                        onClick={() => envolverSeleccion('*', 'texto en cursiva')}
                        title="Poner en cursiva la selección"
                      >
                        <em>K</em>
                      </button>
                      <button
                        type="button"
                        className="fmt-btn"
                        onClick={() => envolverSeleccion('__', 'texto subrayado')}
                        title="Subrayar la selección"
                      >
                        <u>S</u>
                      </button>
                    </div>
                  </div>
                  <textarea
                    ref={cuerpoRef}
                    rows={7}
                    value={draft.meta.cuerpo}
                    onChange={(e) => actualizarMeta('cuerpo', e.target.value)}
                  />
                  <span className="sub">
                    Tip: dejá una línea en blanco entre párrafos. Para resaltar una palabra, seleccionala y tocá <strong>N</strong>, <em>K</em> o <u>S</u>.
                  </span>
                </div>

                {/* Pie de firma */}
                <div className="field">
                  <div className="row" style={{ justifyContent: 'space-between' }}>
                    <label>Texto debajo de la firma</label>
                    <button
                      type="button"
                      className="btn btn-sm btn-ghost"
                      onClick={() => actualizarMeta('pie_firma', '{{ pie_firma }}')}
                    >
                      Usar el elegido al emitir
                    </button>
                  </div>
                  <input
                    value={draft.meta.pie_firma}
                    onChange={(e) => actualizarMeta('pie_firma', e.target.value)}
                    placeholder="Ej. Dirección de Educación Secundaria o {{ pie_firma }}"
                  />
                </div>

                {/* Aspecto tipográfico */}
                <details className="collap" open>
                  <summary>
                    <strong>Aspecto de la hoja (letra, tamaños y ubicación)</strong>
                    <span className="sub">
                      {draft.meta.fuente} {draft.meta.tamano_cuerpo} pt · {draft.meta.alineacion}
                    </span>
                  </summary>
                  <div className="cbody stack-sm">
                    <div className="form-3">
                      <div className="field">
                        <label>Tipografía</label>
                        <select
                          value={draft.meta.fuente}
                          onChange={(e) =>
                            actualizarMeta('fuente', e.target.value as Required<PlantillaMeta>['fuente'])
                          }
                        >
                          <option value="Calibri">Calibri</option>
                          <option value="Arial">Arial</option>
                          <option value="Times New Roman">Times New Roman</option>
                          <option value="Georgia">Georgia</option>
                        </select>
                      </div>
                      <div className="field">
                        <label>Tamaño texto ({draft.meta.tamano_cuerpo} pt)</label>
                        <input
                          type="number"
                          min={9}
                          max={16}
                          value={draft.meta.tamano_cuerpo}
                          onChange={(e) => actualizarMeta('tamano_cuerpo', Number(e.target.value) || 12)}
                        />
                      </div>
                      <div className="field">
                        <label>Tamaño título ({draft.meta.tamano_titulo} pt)</label>
                        <input
                          type="number"
                          min={11}
                          max={24}
                          value={draft.meta.tamano_titulo}
                          onChange={(e) => actualizarMeta('tamano_titulo', Number(e.target.value) || 16)}
                        />
                      </div>
                    </div>

                    <div className="form-3">
                      <div className="field">
                        <label>Alineación</label>
                        <select
                          value={draft.meta.alineacion}
                          onChange={(e) =>
                            actualizarMeta('alineacion', e.target.value as Required<PlantillaMeta>['alineacion'])
                          }
                        >
                          <option value="justificado">Justificado</option>
                          <option value="izquierda">Izquierda</option>
                          <option value="centrado">Centrado</option>
                        </select>
                      </div>
                      <div className="field">
                        <label>Interlineado</label>
                        <select
                          value={draft.meta.interlineado}
                          onChange={(e) => actualizarMeta('interlineado', Number(e.target.value))}
                        >
                          <option value={1.15}>Compacto (1.15)</option>
                          <option value={1.35}>Normal (1.35)</option>
                          <option value={1.5}>Holgado (1.5)</option>
                          <option value={1.75}>Amplio (1.75)</option>
                        </select>
                      </div>
                      <div className="field">
                        <label>Bajar texto bajo membrete</label>
                        <select
                          value={draft.meta.posicion_vertical}
                          onChange={(e) =>
                            actualizarMeta(
                              'posicion_vertical',
                              e.target.value as Required<PlantillaMeta>['posicion_vertical']
                            )
                          }
                        >
                          <option value="pegado">Pegado arriba</option>
                          <option value="normal">Normal</option>
                          <option value="medio">Más centrado</option>
                          <option value="centrado">Bien al medio</option>
                        </select>
                      </div>
                    </div>

                    <div className="field">
                      <label>Espacio antes de la firma</label>
                      <select
                        value={draft.meta.espacio_firma}
                        onChange={(e) =>
                          actualizarMeta(
                            'espacio_firma',
                            e.target.value as Required<PlantillaMeta>['espacio_firma']
                          )
                        }
                      >
                        <option value="compacto">Compacto</option>
                        <option value="normal">Normal</option>
                        <option value="amplio">Amplio</option>
                      </select>
                    </div>
                  </div>
                </details>

                <div className="row" style={{ justifyContent: 'flex-end', paddingTop: 6 }}>
                  <button type="button" className="btn" onClick={() => setDraft(null)}>
                    Cancelar
                  </button>
                  <button
                    type="button"
                    className="btn btn-primary"
                    disabled={guardando}
                    onClick={handleGuardarDraft}
                  >
                    <Check size={15} /> {guardando ? 'Guardando…' : 'Guardar modelo'}
                  </button>
                </div>
              </div>
            </div>
          </div>

          {/* Columna derecha: Vista previa A4 en vivo con selector opcional de sello/firma */}
          <div className="stack-sm">
            {(sellos.length > 0 || firmas.length > 0) && (
              <div className="card">
                <div className="card-body form-2" style={{ padding: '10px 14px' }}>
                  <div className="field">
                    <label>Probar vista previa con sello</label>
                    <select value={previewSelloId} onChange={(e) => setPreviewSelloId(e.target.value)}>
                      <option value="">Sin sello</option>
                      {sellos.map((s) => (
                        <option key={s.id} value={s.id}>{s.nombre}</option>
                      ))}
                    </select>
                  </div>
                  <div className="field">
                    <label>Probar vista previa con firma</label>
                    <select value={previewFirmaId} onChange={(e) => setPreviewFirmaId(e.target.value)}>
                      <option value="">Sin firma</option>
                      {firmas.map((f) => (
                        <option key={f.id} value={f.id}>{f.nombre}</option>
                      ))}
                    </select>
                  </div>
                </div>
              </div>
            )}

            <HojaA4Preview
              meta={draft.meta}
              ctx={ctxPreview}
              headerImgUrl={draftMemImgs.header}
              footerImgUrl={draftMemImgs.footer}
              selloImgUrl={previewSelloAsset ? props.assetUrls[previewSelloAsset.storage_path] : undefined}
              firmaImgUrl={previewFirmaAsset ? props.assetUrls[previewFirmaAsset.storage_path] : undefined}
              etiqueta={`Vista previa en vivo · ${USO_LABELS[draft.uso].titulo} (datos de ejemplo)`}
            />
          </div>
        </div>
      )}

      {/* ══ TAB 2: MEMBRETES Y ENCABEZADOS ═════════════════════════════════ */}
      {tab === 'membretes' && (
        <div className="stack">
          <div className="card">
            <div className="card-head">
              <div>
                <h3>Agregar un membrete nuevo</h3>
                <div className="sub">
                  La forma más fácil: arrastrá una hoja Word (.docx) que ya tenga el encabezado y pie del colegio, o subí imágenes PNG/JPG.
                </div>
              </div>
              <div className="row">
                <button
                  type="button"
                  className={`chip ${modoSubidaMem === 'docx' ? 'active' : ''}`}
                  onClick={() => setModoSubidaMem('docx')}
                >
                  Desde Word (.docx)
                </button>
                <button
                  type="button"
                  className={`chip ${modoSubidaMem === 'imagen' ? 'active' : ''}`}
                  onClick={() => setModoSubidaMem('imagen')}
                >
                  Desde imagen (PNG / JPG)
                </button>
              </div>
            </div>

            <div className="card-body stack-sm">
              {!pendingMem ? (
                <div
                  className={`dropzone ${dragMem ? 'over' : ''}`}
                  onDragOver={(e) => {
                    e.preventDefault();
                    setDragMem(true);
                  }}
                  onDragLeave={() => setDragMem(false)}
                  onDrop={onDropMem}
                >
                  <ImagePlus size={26} style={{ margin: '0 auto 8px', color: 'var(--primary)' }} />
                  <div style={{ fontWeight: 700, fontSize: 14 }}>
                    {modoSubidaMem === 'docx'
                      ? 'Arrastrá aquí una hoja Word (.docx) con tu membrete'
                      : 'Arrastrá aquí la imagen del encabezado (PNG o JPG)'}
                  </div>
                  <div className="sub" style={{ margin: '4px 0 12px' }}>
                    {modoSubidaMem === 'docx'
                      ? 'Extraemos automáticamente la imagen del encabezado y del pie de página en tu navegador.'
                      : 'Después, si querés, podés sumar también una imagen opcional para el pie de página.'}
                  </div>
                  <label className="btn btn-primary" style={{ cursor: 'pointer' }}>
                    <Upload size={14} /> Elegir archivo
                    <input
                      type="file"
                      accept={modoSubidaMem === 'docx' ? '.docx' : '.png,.jpg,.jpeg,.webp'}
                      style={{ display: 'none' }}
                      onChange={(e) => {
                        const f = e.target.files?.[0];
                        if (f) void procesarArchivoMembrete(f);
                        e.target.value = '';
                      }}
                    />
                  </label>
                </div>
              ) : (
                <div className="stack-sm" style={{ background: 'var(--card-2)', padding: 14, borderRadius: 11 }}>
                  <div className="form-2">
                    <div className="field">
                      <label>Nombre para reconocer este membrete</label>
                      <input
                        value={pendingMem.nombre}
                        onChange={(e) => setPendingMem({ ...pendingMem, nombre: e.target.value })}
                        placeholder="Ej. Membrete Técnica 4991"
                      />
                    </div>
                    <div className="field">
                      <label>Pie de página (opcional)</label>
                      <label className="btn" style={{ cursor: 'pointer', width: 'fit-content' }}>
                        <Upload size={13} /> {pendingMem.footerPreviewUrl ? 'Cambiar imagen de pie' : 'Sumar imagen de pie'}
                        <input
                          type="file"
                          accept=".png,.jpg,.jpeg,.webp"
                          style={{ display: 'none' }}
                          onChange={(e) => {
                            const f = e.target.files?.[0];
                            if (f) adjuntarPieImagen(f);
                            e.target.value = '';
                          }}
                        />
                      </label>
                    </div>
                  </div>

                  <div className="form-2">
                    <div>
                      <div className="sub" style={{ marginBottom: 4 }}><strong>Vista previa encabezado:</strong></div>
                      <div className="asset-thumb" style={{ minHeight: 84 }}>
                        <img src={pendingMem.headerPreviewUrl} alt="Encabezado extraído" style={{ maxHeight: 70 }} />
                      </div>
                    </div>
                    <div>
                      <div className="sub" style={{ marginBottom: 4 }}><strong>Vista previa pie de página:</strong></div>
                      <div className="asset-thumb" style={{ minHeight: 84 }}>
                        {pendingMem.footerPreviewUrl ? (
                          <img src={pendingMem.footerPreviewUrl} alt="Pie extraído" style={{ maxHeight: 54 }} />
                        ) : (
                          <span className="sub">Sin pie de página</span>
                        )}
                      </div>
                    </div>
                  </div>

                  <div className="row" style={{ justifyContent: 'flex-end' }}>
                    <button type="button" className="btn" onClick={limpiarPendingMem}>
                      Cancelar
                    </button>
                    <button
                      type="button"
                      className="btn btn-primary"
                      disabled={subiendoMem}
                      onClick={handleGuardarMembrete}
                    >
                      <Check size={14} /> {subiendoMem ? 'Guardando…' : 'Guardar membrete'}
                    </button>
                  </div>
                </div>
              )}
            </div>
          </div>

          <div className="card">
            <div className="card-head">
              <h3>Membretes guardados</h3>
              <span className="sub">Disponibles al editar cualquier modelo de constancia</span>
            </div>
            <div className="card-body">
              <div className="asset-grid">
                <div className="asset-card">
                  <div className="asset-thumb">
                    <img src="/membretes/holters_header.png" alt="Hölters oficial" />
                  </div>
                  <div className="row" style={{ justifyContent: 'space-between' }}>
                    <strong style={{ fontSize: 13 }}>Hölters oficial</strong>
                    <span className="badge b-info">Oficial</span>
                  </div>
                  <div className="sub">Encabezado + pie institucional incluidos</div>
                </div>

                <div className="asset-card">
                  <div className="asset-thumb">
                    <img src="/membretes/pnfp_header.jpeg" alt="PNFP oficial" />
                  </div>
                  <div className="row" style={{ justifyContent: 'space-between' }}>
                    <strong style={{ fontSize: 13 }}>PNFP oficial</strong>
                    <span className="badge b-info">Oficial</span>
                  </div>
                  <div className="sub">Encabezado para jornadas institucionales</div>
                </div>

                {membretesPropios.map((m) => (
                  <div key={m.id} className="asset-card">
                    <div className="asset-thumb">
                      {props.assetUrls[m.storage_path] ? (
                        <img src={props.assetUrls[m.storage_path]} alt={m.nombre} />
                      ) : (
                        <span className="sub">Cargando imagen…</span>
                      )}
                      {m.footer_storage_path && props.assetUrls[m.footer_storage_path] && (
                        <img
                          src={props.assetUrls[m.footer_storage_path]}
                          alt="Pie"
                          style={{ maxHeight: 24, opacity: 0.85, borderTop: '1px dashed #cbd5e1', paddingTop: 4 }}
                        />
                      )}
                    </div>
                    <div className="row" style={{ justifyContent: 'space-between' }}>
                      <strong style={{ fontSize: 13 }}>{m.nombre}</strong>
                      <button
                        type="button"
                        className="btn btn-sm btn-ghost"
                        title="Eliminar membrete"
                        onClick={() => handleEliminarAsset(m)}
                      >
                        <Trash2 size={13} />
                      </button>
                    </div>
                    <div className="sub">{m.footer_storage_path ? 'Con encabezado y pie' : 'Solo encabezado'}</div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* ══ TAB 3: SELLOS Y FIRMAS ═════════════════════════════════════════ */}
      {tab === 'sellos' && (
        <div className="split-2">
          {/* Sellos de la escuela */}
          <div className="card">
            <div className="card-head">
              <div>
                <h3>Sellos de la escuela</h3>
                <div className="sub">Van a la izquierda en las constancias (se recomienda PNG sin fondo)</div>
              </div>
            </div>
            <div className="card-body stack-sm">
              <div className="row">
                <input
                  style={{ flex: 1 }}
                  value={nombreSello}
                  onChange={(e) => setNombreSello(e.target.value)}
                  placeholder="Nombre del sello (ej. Sello Secundaria 4258)"
                />
                <label className="btn btn-primary" style={{ cursor: 'pointer' }}>
                  <Upload size={14} /> {subiendoTipo === 'sello' ? 'Subiendo…' : 'Subir PNG/JPG'}
                  <input
                    type="file"
                    accept=".png,.jpg,.jpeg,.webp"
                    disabled={subiendoTipo === 'sello'}
                    style={{ display: 'none' }}
                    onChange={(e) => {
                      const f = e.target.files?.[0];
                      if (f) void handleSubirSelloOFirma('sello', f, nombreSello);
                      e.target.value = '';
                    }}
                  />
                </label>
              </div>

              <div className="banner banner-info">
                Podés asignar un sello predeterminado a cada escuela en <strong>Configuración → Escuelas</strong> para que se seleccione solo al emitir.
              </div>

              {sellos.length === 0 ? (
                <div className="sub" style={{ padding: '12px 0' }}>
                  Todavía no subiste sellos. Subí una imagen PNG o JPG arriba.
                </div>
              ) : (
                <div className="asset-grid">
                  {sellos.map((s) => (
                    <div key={s.id} className="asset-card">
                      <div className="asset-thumb">
                        {props.assetUrls[s.storage_path] ? (
                          <img src={props.assetUrls[s.storage_path]} alt={s.nombre} />
                        ) : (
                          <span className="sub">Cargando…</span>
                        )}
                      </div>
                      <div className="row" style={{ justifyContent: 'space-between' }}>
                        <strong style={{ fontSize: 12.5 }}>{s.nombre}</strong>
                        <button
                          type="button"
                          className="btn btn-sm btn-ghost"
                          onClick={() => handleEliminarAsset(s)}
                        >
                          <Trash2 size={13} />
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>

          {/* Firmas escaneadas */}
          <div className="card">
            <div className="card-head">
              <div>
                <h3>Firmas escaneadas</h3>
                <div className="sub">Van a la derecha, arriba de la aclaración (se recomienda PNG sin fondo)</div>
              </div>
            </div>
            <div className="card-body stack-sm">
              <div className="row">
                <input
                  style={{ flex: 1 }}
                  value={nombreFirma}
                  onChange={(e) => setNombreFirma(e.target.value)}
                  placeholder="Nombre (ej. Firma Dirección)"
                />
                <label className="btn btn-primary" style={{ cursor: 'pointer' }}>
                  <Upload size={14} /> {subiendoTipo === 'firma' ? 'Subiendo…' : 'Subir PNG/JPG'}
                  <input
                    type="file"
                    accept=".png,.jpg,.jpeg,.webp"
                    disabled={subiendoTipo === 'firma'}
                    style={{ display: 'none' }}
                    onChange={(e) => {
                      const f = e.target.files?.[0];
                      if (f) void handleSubirSelloOFirma('firma', f, nombreFirma);
                      e.target.value = '';
                    }}
                  />
                </label>
              </div>

              {firmas.length === 0 ? (
                <div className="sub" style={{ padding: '12px 0' }}>
                  Todavía no subiste firmas. También podés emitir sin imagen de firma para firmar a mano.
                </div>
              ) : (
                <div className="asset-grid">
                  {firmas.map((f) => (
                    <div key={f.id} className="asset-card">
                      <div className="asset-thumb">
                        {props.assetUrls[f.storage_path] ? (
                          <img src={props.assetUrls[f.storage_path]} alt={f.nombre} />
                        ) : (
                          <span className="sub">Cargando…</span>
                        )}
                      </div>
                      <div className="row" style={{ justifyContent: 'space-between' }}>
                        <strong style={{ fontSize: 12.5 }}>{f.nombre}</strong>
                        <button
                          type="button"
                          className="btn btn-sm btn-ghost"
                          onClick={() => handleEliminarAsset(f)}
                        >
                          <Trash2 size={13} />
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
