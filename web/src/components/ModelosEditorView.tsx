import { useLayoutEffect, useMemo, useRef, useState, type DragEvent } from 'react';
import {
  ArrowLeft,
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
import { extraerMembreteDeDocx, importarModeloDesdeDocx } from '../lib/documentos';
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
  general: { titulo: 'Alumnos y generales', desc: 'Analítico parcial, pases, alumnos, familias y visitas' },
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
  const [editorTab, setEditorTab] = useState<'texto' | 'membrete' | 'diseno'>('texto');
  const [guardando, setGuardando] = useState(false);
  const [importandoDocx, setImportandoDocx] = useState(false);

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
  const pendingCursorRef = useRef<{
    start: number;
    end: number;
    scrollTop: number;
    paneScrollTop: number;
  } | null>(null);

  useLayoutEffect(() => {
    const pending = pendingCursorRef.current;
    const el = cuerpoRef.current;
    if (!pending || !el) return;
    pendingCursorRef.current = null;
    const pane = el.closest('.ed-studio-pane') as HTMLElement | null;
    el.focus({ preventScroll: true });
    el.setSelectionRange(pending.start, pending.end);
    el.scrollTop = pending.scrollTop;
    if (pane) pane.scrollTop = pending.paneScrollTop;
    requestAnimationFrame(() => {
      if (cuerpoRef.current) cuerpoRef.current.scrollTop = pending.scrollTop;
      if (pane) pane.scrollTop = pending.paneScrollTop;
    });
  }, [draft?.meta.cuerpo]);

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
        curso: '4º año',
        aniosCursados: '4 años completos',
        aniosRestantes: '3º, 4º, 5º, 6º y 7º año',
        modalidad: 'Bachiller en Cs. Sociales',
        promedio: '9.06',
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
    setEditorTab('texto');
    setDraft({
      nombre: '',
      uso,
      predeterminada: false,
      meta: base,
    });
  }

  function abrirEditarModelo(p: PlantillaRow) {
    setEditorTab('texto');
    setDraft({
      id: p.id,
      nombre: p.nombre,
      uso: p.uso,
      predeterminada: p.predeterminada_para === p.uso,
      meta: resolverMeta(p.uso, p.meta),
    });
  }

  function abrirDuplicarModelo(p: PlantillaRow) {
    setEditorTab('texto');
    setDraft({
      nombre: `${p.nombre} (copia)`,
      uso: p.uso,
      predeterminada: false,
      meta: resolverMeta(p.uso, p.meta),
    });
  }

  async function handleImportarModeloDocx(file: File, usoDestino: UsoPlantilla) {
    setImportandoDocx(true);
    try {
      const imp = await importarModeloDesdeDocx(file);
      const base = { ...PRESETS_OFICIALES[usoDestino] };
      let membreteId = base.membrete;

      if (imp.header) {
        try {
          const assetCreado = await subirAssetImagen({
            tipo: 'membrete',
            nombre: `Membrete · ${imp.nombre}`,
            file: imp.header.blob,
            ext: imp.header.ext,
            mime: imp.header.mime,
            footerBlob: imp.footer?.blob,
            footerExt: imp.footer?.ext,
            footerMime: imp.footer?.mime,
            userEmail: props.userEmail,
          });
          membreteId = assetCreado.id;
          await props.onRefresh();
        } catch {
          // Si falla la subida del membrete, usar el oficial sin perder el texto importado
        }
      }

      setEditorTab('texto');
      setDraft({
        nombre: imp.nombre,
        uso: usoDestino,
        predeterminada: false,
        meta: {
          ...base,
          uso: usoDestino,
          membrete: membreteId,
          titulo: imp.titulo,
          titulo_negrita: imp.titulo_negrita,
          titulo_cursiva: imp.titulo_cursiva,
          titulo_subrayado: imp.titulo_subrayado,
          cuerpo: imp.cuerpo,
          pie_firma: imp.pie_firma !== undefined ? imp.pie_firma : base.pie_firma,
          fuente: imp.fuente || base.fuente,
          tamano_cuerpo: imp.tamano_cuerpo || base.tamano_cuerpo,
          interlineado: imp.interlineado || base.interlineado,
          alineacion: imp.alineacion || base.alineacion,
          posicion_vertical: imp.posicion_vertical || base.posicion_vertical,
        },
      });
      props.onToast(
        imp.header
          ? 'Word importado con su membrete. Reemplazá los datos variables con los botones «+» y guardá.'
          : 'Texto importado desde Word. Elegí membrete o reemplazá datos con los botones «+» y guardá.'
      );
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'No se pudo importar ese archivo Word', true);
    } finally {
      setImportandoDocx(false);
    }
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
    const pos = start + token.length;
    const pane = el.closest('.ed-studio-pane') as HTMLElement | null;
    pendingCursorRef.current = {
      start: pos,
      end: pos,
      scrollTop: el.scrollTop,
      paneScrollTop: pane?.scrollTop ?? 0,
    };
    actualizarMeta('cuerpo', nextText);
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
    const pane = el.closest('.ed-studio-pane') as HTMLElement | null;
    pendingCursorRef.current = {
      start,
      end: start + reemplazo.length,
      scrollTop: el.scrollTop,
      paneScrollTop: pane?.scrollTop ?? 0,
    };
    actualizarMeta('cuerpo', nextText);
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

  const enModoEstudio = tab === 'modelos' && Boolean(draft);

  return (
    <div className="stack">
      {!enModoEstudio && (
        <>
          <div className="row" style={{ justifyContent: 'space-between', alignItems: 'flex-start' }}>
            <div>
              <h2 className="page-title">Modelos, membretes y sellos</h2>
              <p className="page-sub">
                Elegí una categoría abajo para importar una constancia desde Word (.docx) o escribir un modelo nuevo con vista previa A4 en vivo.
              </p>
            </div>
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
        </>
      )}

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
                  <div className="row" style={{ gap: 6 }}>
                    <label
                      className="btn btn-sm btn-primary"
                      style={{ cursor: importandoDocx ? 'wait' : 'pointer', opacity: importandoDocx ? 0.65 : 1 }}
                      title={`Subir un archivo Word (.docx) como modelo de ${USO_LABELS[uso].titulo.toLowerCase()}`}
                    >
                      <Upload size={13} /> {importandoDocx ? 'Importando…' : 'Importar desde Word (.docx)'}
                      <input
                        type="file"
                        accept=".docx"
                        disabled={importandoDocx}
                        style={{ display: 'none' }}
                        onChange={(e) => {
                          const f = e.target.files?.[0];
                          if (f) void handleImportarModeloDocx(f, uso);
                          e.target.value = '';
                        }}
                      />
                    </label>
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={() => abrirNuevoModelo(uso)}
                      title="Empezar un modelo nuevo escribiéndolo en el editor visual"
                    >
                      <Plus size={14} /> Escribir modelo nuevo
                    </button>
                  </div>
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

      {/* ══ EDITOR ESTUDIO: 2 PANELES FIJOS + 3 SOLAPAS + HOJA A4 SIEMPRE VISIBLE ══ */}
      {tab === 'modelos' && draft && (
        <div className="ed-studio">
          {/* Barra superior única y fija del editor */}
          <div className="ed-studio-topbar">
            <button type="button" className="btn btn-sm" onClick={() => setDraft(null)}>
              <ArrowLeft size={14} /> Modelos
            </button>

            <input
              type="text"
              className="ed-name-input"
              value={draft.nombre}
              onChange={(e) => setDraft({ ...draft, nombre: e.target.value })}
              placeholder="Nombre del modelo…"
              title="Nombre del modelo"
            />

            <select
              className="ed-uso-select"
              value={draft.uso}
              onChange={(e) => cambiarUsoDraft(e.target.value as UsoPlantilla)}
              title="Tipo de constancia"
            >
              <option value="laboral">De un docente (laboral)</option>
              <option value="jornada">De jornadas</option>
              <option value="general">Alumnos y generales</option>
            </select>

            <button
              type="button"
              className={`star-toggle ${draft.predeterminada ? 'on' : ''}`}
              onClick={() => setDraft({ ...draft, predeterminada: !draft.predeterminada })}
              title="Usar este modelo por defecto al emitir constancias de este tipo"
            >
              <Star size={13} fill={draft.predeterminada ? 'currentColor' : 'none'} />
              {draft.predeterminada ? 'Por defecto' : 'Usar por defecto'}
            </button>

            <div className="row ml-auto" style={{ gap: 6 }}>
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
                title="Restaurar el texto oficial base"
              >
                <RotateCcw size={13} /> Restaurar texto
              </button>
              <button
                type="button"
                className="btn btn-sm btn-primary"
                disabled={guardando}
                onClick={handleGuardarDraft}
              >
                <Check size={14} /> {guardando ? 'Guardando…' : 'Guardar modelo'}
              </button>
            </div>
          </div>

          {/* Cuerpo en 2 paneles fijos */}
          <div className="ed-studio-body">
            {/* Panel izquierdo: 3 solapas limpias */}
            <div className="ed-studio-left">
              <div className="ed-studio-tabs">
                <button
                  type="button"
                  className={`ed-studio-tab ${editorTab === 'texto' ? 'on' : ''}`}
                  onClick={() => setEditorTab('texto')}
                >
                  1. Texto
                </button>
                <button
                  type="button"
                  className={`ed-studio-tab ${editorTab === 'membrete' ? 'on' : ''}`}
                  onClick={() => setEditorTab('membrete')}
                >
                  2. Membrete
                </button>
                <button
                  type="button"
                  className={`ed-studio-tab ${editorTab === 'diseno' ? 'on' : ''}`}
                  onClick={() => setEditorTab('diseno')}
                >
                  3. Diseño y hoja
                </button>
              </div>

              {/* Solapa 1: TEXTO */}
              {editorTab === 'texto' && (
                <div className="ed-studio-pane">
                  <div className="field">
                    <label>Título centrado</label>
                    <div className="row">
                      <input
                        type="text"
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

                  <div className="field">
                    <label>Insertar dato automático donde está el cursor</label>
                    <div className="row" style={{ gap: 5 }}>
                      {CAMPOS_POR_USO[draft.uso].map((c) => (
                        <button
                          key={c.clave}
                          type="button"
                          className="chip"
                          style={{ padding: '3.5px 9px', fontSize: 11.5 }}
                          title={`Inserta el dato real. Ejemplo: "${c.ejemplo}"`}
                          onMouseDown={(e) => e.preventDefault()}
                          onClick={() => insertarCampoEnCursor(c.clave)}
                        >
                          + {c.etiqueta}
                        </button>
                      ))}
                    </div>
                  </div>

                  <div className="field" style={{ flex: 1, display: 'flex', flexDirection: 'column' }}>
                    <div className="row" style={{ justifyContent: 'space-between', marginBottom: 4 }}>
                      <label style={{ margin: 0 }}>Cuerpo de la constancia</label>
                      <div className="fmt-bar" title="Seleccioná texto abajo y tocá un botón para darle estilo">
                        <button
                          type="button"
                          className="fmt-btn"
                          onMouseDown={(e) => e.preventDefault()}
                          onClick={() => envolverSeleccion('**', 'texto en negrita')}
                          title="Poner en negrita la selección"
                        >
                          <strong>N</strong>
                        </button>
                        <button
                          type="button"
                          className="fmt-btn"
                          onMouseDown={(e) => e.preventDefault()}
                          onClick={() => envolverSeleccion('*', 'texto en cursiva')}
                          title="Poner en cursiva la selección"
                        >
                          <em>K</em>
                        </button>
                        <button
                          type="button"
                          className="fmt-btn"
                          onMouseDown={(e) => e.preventDefault()}
                          onClick={() => envolverSeleccion('__', 'texto subrayado')}
                          title="Subrayar la selección"
                        >
                          <u>S</u>
                        </button>
                      </div>
                    </div>
                    <textarea
                      ref={cuerpoRef}
                      rows={8}
                      style={{ flex: 1, minHeight: 165, resize: 'vertical', lineHeight: 1.5 }}
                      value={draft.meta.cuerpo}
                      onChange={(e) => actualizarMeta('cuerpo', e.target.value)}
                    />
                    <span className="text-11" style={{ marginTop: 4 }}>
                      Dejá una línea en blanco entre párrafos. Para resaltar una palabra, seleccionala y tocá <strong>N</strong>, <em>K</em> o <u>S</u>.
                    </span>
                  </div>

                  <div className="field">
                    <div className="row" style={{ justifyContent: 'space-between', marginBottom: 4 }}>
                      <label style={{ margin: 0 }}>Texto debajo de la firma</label>
                      <button
                        type="button"
                        className="btn btn-sm btn-ghost"
                        onClick={() => actualizarMeta('pie_firma', '{{ pie_firma }}')}
                      >
                        Usar el elegido al emitir
                      </button>
                    </div>
                    <textarea
                      rows={3}
                      style={{ lineHeight: 1.38, resize: 'vertical' }}
                      value={draft.meta.pie_firma}
                      onChange={(e) => actualizarMeta('pie_firma', e.target.value)}
                      placeholder={'Ej. Nombre y apellido\nCargo\nNivel (o {{ pie_firma }})'}
                    />
                  </div>
                </div>
              )}

              {/* Solapa 2: MEMBRETE */}
              {editorTab === 'membrete' && (
                <div className="ed-studio-pane">
                  <div className="row" style={{ justifyContent: 'space-between' }}>
                    <span className="sub">Elegí el encabezado y mirá al instante cómo queda en la hoja.</span>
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

                  <div className="mem-grid-2">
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
                    <div className="card p-sm stack-sm" style={{ background: 'var(--card-2)' }}>
                      <div className="field">
                        <label>Línea 1 (principal, en negrita)</label>
                        <input
                          type="text"
                          value={draft.meta.membrete_l1}
                          onChange={(e) => actualizarMeta('membrete_l1', e.target.value)}
                        />
                      </div>
                      <div className="form-2">
                        <div className="field">
                          <label>Línea 2</label>
                          <input
                            type="text"
                            value={draft.meta.membrete_l2}
                            onChange={(e) => actualizarMeta('membrete_l2', e.target.value)}
                          />
                        </div>
                        <div className="field">
                          <label>Línea 3</label>
                          <input
                            type="text"
                            value={draft.meta.membrete_l3}
                            onChange={(e) => actualizarMeta('membrete_l3', e.target.value)}
                          />
                        </div>
                      </div>
                    </div>
                  )}
                </div>
              )}

              {/* Solapa 3: DISEÑO Y HOJA */}
              {editorTab === 'diseno' && (
                <div className="ed-studio-pane">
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
                      <label>Texto ({draft.meta.tamano_cuerpo} pt)</label>
                      <input
                        type="number"
                        min={9}
                        max={16}
                        value={draft.meta.tamano_cuerpo}
                        onChange={(e) => actualizarMeta('tamano_cuerpo', Number(e.target.value) || 12)}
                      />
                    </div>
                    <div className="field">
                      <label>Título ({draft.meta.tamano_titulo} pt)</label>
                      <input
                        type="number"
                        min={11}
                        max={24}
                        value={draft.meta.tamano_titulo}
                        onChange={(e) => actualizarMeta('tamano_titulo', Number(e.target.value) || 16)}
                      />
                    </div>
                  </div>

                  <div className="field">
                    <label>Alineación del texto</label>
                    <div className="seg-ctrl">
                      {([
                        ['justificado', 'Justificado'],
                        ['izquierda', 'Izquierda'],
                        ['centrado', 'Centrado'],
                      ] as const).map(([val, lbl]) => (
                        <button
                          key={val}
                          type="button"
                          className={`seg-btn ${draft.meta.alineacion === val ? 'on' : ''}`}
                          onClick={() => actualizarMeta('alineacion', val)}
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
                          className={`seg-btn ${Number(draft.meta.interlineado) === val ? 'on' : ''}`}
                          onClick={() => actualizarMeta('interlineado', val)}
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
                          className={`seg-btn ${draft.meta.posicion_vertical === val ? 'on' : ''}`}
                          onClick={() => actualizarMeta('posicion_vertical', val)}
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
                          className={`seg-btn ${draft.meta.espacio_firma === val ? 'on' : ''}`}
                          onClick={() => actualizarMeta('espacio_firma', val)}
                        >
                          {lbl}
                        </button>
                      ))}
                    </div>
                  </div>

                  <div className="stack-sm" style={{ paddingTop: 10, borderTop: '1px solid var(--border-soft)' }}>
                    <div className="row" style={{ justifyContent: 'space-between' }}>
                      <strong style={{ fontSize: 12.5 }}>Sello y firma (ubicación con el mouse)</strong>
                      {((draft.meta.sello_desplazamiento ?? 0) !== 0 ||
                        (draft.meta.sello_desplazamiento_y ?? 0) !== 0 ||
                        (draft.meta.firma_desplazamiento_x ?? 0) !== 0 ||
                        (draft.meta.firma_desplazamiento_y ?? 0) !== 0 ||
                        (draft.meta.sello_tamano ?? 125) !== 125 ||
                        (draft.meta.firma_tamano ?? 115) !== 115) && (
                        <button
                          type="button"
                          className="btn btn-sm btn-ghost"
                          style={{ padding: '1px 6px', fontSize: 11 }}
                          onClick={() =>
                            setDraft((prev) =>
                              prev
                                ? {
                                    ...prev,
                                    meta: {
                                      ...prev.meta,
                                      sello_desplazamiento: 0,
                                      sello_desplazamiento_y: 0,
                                      firma_desplazamiento_x: 0,
                                      firma_desplazamiento_y: 0,
                                      sello_tamano: 125,
                                      firma_tamano: 115,
                                    },
                                  }
                                : prev
                            )
                          }
                        >
                          <RotateCcw size={11} /> Restablecer
                        </button>
                      )}
                    </div>
                    <span className="hint" style={{ fontSize: 11.5, lineHeight: 1.35 }}>
                      Elegí un sello o firma arriba en la vista previa y <strong>arrastralos directamente con el mouse</strong> sobre la hoja A4 (desde la esquina azul cambiás el tamaño).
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
                            className={`seg-btn ${(draft.meta.sello_posicion || 'balanceado') === val ? 'on' : ''}`}
                            onClick={() =>
                              setDraft((prev) =>
                                prev
                                  ? {
                                      ...prev,
                                      meta: {
                                        ...prev.meta,
                                        sello_posicion: val,
                                        sello_desplazamiento: 0,
                                        sello_desplazamiento_y: 0,
                                        firma_desplazamiento_x: 0,
                                        firma_desplazamiento_y: 0,
                                      },
                                    }
                                  : prev
                              )
                            }
                          >
                            {lbl}
                          </button>
                        ))}
                      </div>
                    </div>
                  </div>
                </div>
              )}
            </div>

            {/* Panel derecho: Vista previa A4 siempre visible y auto-escalada */}
            <HojaA4Preview
              studioMode
              mostrarResaltadoToggle
              meta={draft.meta}
              ctx={ctxPreview}
              onAjustarFormato={(patch) =>
                setDraft((prev) => (prev ? { ...prev, meta: { ...prev.meta, ...patch } } : prev))
              }
              headerImgUrl={draftMemImgs.header}
              footerImgUrl={draftMemImgs.footer}
              selloImgUrl={previewSelloAsset ? props.assetUrls[previewSelloAsset.storage_path] : undefined}
              firmaImgUrl={previewFirmaAsset ? props.assetUrls[previewFirmaAsset.storage_path] : undefined}
              etiqueta="Vista previa A4 en vivo"
              toolbarExtra={
                (sellos.length > 0 || firmas.length > 0) && (
                  <>
                    {sellos.length > 0 && (
                      <select
                        className="ed-mini-select"
                        value={previewSelloId}
                        onChange={(e) => setPreviewSelloId(e.target.value)}
                        title="Probar vista previa con sello"
                      >
                        <option value="">Sin sello</option>
                        {sellos.map((s) => (
                          <option key={s.id} value={s.id}>{s.nombre}</option>
                        ))}
                      </select>
                    )}
                    {firmas.length > 0 && (
                      <select
                        className="ed-mini-select"
                        value={previewFirmaId}
                        onChange={(e) => setPreviewFirmaId(e.target.value)}
                        title="Probar vista previa con firma"
                      >
                        <option value="">Sin firma</option>
                        {firmas.map((f) => (
                          <option key={f.id} value={f.id}>{f.nombre}</option>
                        ))}
                      </select>
                    )}
                  </>
                )
              }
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
