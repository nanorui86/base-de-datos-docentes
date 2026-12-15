import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { Download, FileText, Plus, Printer, RotateCcw, Settings, Trash2, Users } from 'lucide-react';
import {
  crearEvento,
  eliminarConstanciaGeneral,
  eliminarConstanciaLaboral,
  eliminarEvento,
  guardarAsistentesEvento,
  marcarConstanciasJornadaEmitidas,
  registrarConstanciaGeneral,
  registrarConstanciaLaboral,
} from '../lib/api';
import {
  armarContextoDocente,
  armarContextoGeneral,
  resolverMeta,
} from '../lib/constancias';
import {
  descargarBlob,
  generarConstanciaDocx,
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
  preselectDocenteId?: number | null;
  onClearPreselect?: () => void;
  userEmail: string;
  onIrModelos: () => void;
  onRefresh: () => Promise<void>;
  onToast: (msg: string, isError?: boolean) => void;
}

const MOTIVOS_LAB = [
  { label: 'Trabajo actual', txt: 'trabaja en la Institución sito en la calle Independencia 5886 de la localidad de Villa Ballester, partido de General San Martín' },
  { label: 'Días y horarios', txt: 'cumple funciones docentes en esta Institución los días lunes y miércoles de 07:45 a 12:15 hs' },
  { label: 'Servicios', txt: 'prestó servicios docentes en esta Institución desempeñándose con responsabilidad y compromiso' },
  { label: 'Reunión / acto', txt: 'asistió a la reunión institucional convocada por la Dirección del establecimiento' },
];

const MOTIVOS_GEN = [
  { label: 'Reunión escolar', txt: 'asistió a la reunión informativa convocada por la Dirección de Educación Secundaria' },
  { label: 'Entrevista', txt: 'concurrió a una entrevista pedagógica con el Equipo Directivo del establecimiento' },
  { label: 'Trámite / retiro', txt: 'concurrió al establecimiento educativo para realizar trámites administrativos escolares' },
  { label: 'Acto escolar', txt: 'participó del acto escolar realizado en las instalaciones del colegio' },
];

export function ConstanciasView(props: ConstanciasViewProps) {
  const [tab, setTab] = useState<'laboral' | 'jornadas' | 'generales'>('laboral');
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

  // ── ESTADO TAB LABORAL ───────────────────────────────────────────────────
  const docsOrdenados = useMemo(
    () =>
      [...props.docentes].sort((a, b) =>
        sinTildes(`${a.apellido} ${a.nombre}`).localeCompare(sinTildes(`${b.apellido} ${b.nombre}`))
      ),
    [props.docentes]
  );

  const [labBuscar, setLabBuscar] = useState('');
  const [labDocId, setLabDocId] = useState<number>(docsOrdenados[0]?.id || 0);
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
      setLabDocId(props.preselectDocenteId);
      props.onClearPreselect?.();
    } else if (!labDocId && docsOrdenados[0]) {
      setLabDocId(docsOrdenados[0].id);
    }
  }, [props.preselectDocenteId, docsOrdenados]);

  // Predeterminados al iniciar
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

  const instLab = useMemo(() => {
    if (!docLabSel) return props.instituciones[0] || null;
    return props.instituciones.find((i) => i.id === docLabSel.institucion_id) || props.instituciones[0] || null;
  }, [docLabSel, props.instituciones]);

  useEffect(() => {
    if (instLab?.sello && !labSello) setLabSello(instLab.sello);
  }, [instLab]);

  const metaLab = useMemo(() => {
    const pl = props.plantillas.find((p) => String(p.id) === labPlantillaId);
    return { ...resolverMeta('laboral', pl?.meta), ...labFmt };
  }, [props.plantillas, labPlantillaId, labFmt]);

  const ctxLab = useMemo(() => {
    if (!docLabSel) return {};
    return armarContextoDocente({
      docente: docLabSel,
      institucion: instLab,
      fecha: labFecha,
      textoLaboral: labTexto,
      localidad: labLoc,
      destinatario: labDest,
      pieFirma: labPie,
    });
  }, [docLabSel, instLab, labFecha, labTexto, labLoc, labDest, labPie]);

  const imgsLab = resolverImagenes(metaLab.membrete, labSello, labFirma);

  function pushUndoLab() {
    setUndoLab((prev) => [...prev.slice(-30), labTexto]);
  }

  async function emitirLaboral(formato: 'pdf' | 'docx') {
    if (!docLabSel) return;
    try {
      const nombre = `Constancia - ${nombreArchivoSeguro(`${docLabSel.apellido}, ${docLabSel.nombre}`)}`;
      if (formato === 'pdf') {
        imprimirConstanciasA4([{ meta: metaLab, ctx: ctxLab, ...imgsLab }], nombre);
      } else {
        const blob = await generarConstanciaDocx({
          meta: metaLab,
          ctx: ctxLab,
          ...imgsLab,
          nombreArchivo: `${nombre}.docx`,
        });
        descargarBlob(blob, `${nombre}.docx`);
      }
      await registrarConstanciaLaboral({
        docente_id: docLabSel.id,
        docente_nombre: `${docLabSel.apellido}, ${docLabSel.nombre}`,
        docente_dni: docLabSel.dni || '',
        fecha: labFecha,
        texto_laboral: labTexto,
        localidad: labLoc,
        destinatario: labDest,
        formato,
        firma: labFirma,
        sello: labSello,
        pie_firma: labPie,
        plantilla_id: labPlantillaId ? Number(labPlantillaId) : null,
        emitida_por: props.userEmail,
      });
      props.onToast(`Constancia ${formato.toUpperCase()} generada y guardada en historial`);
      await props.onRefresh();
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'Error generando constancia', true);
    }
  }

  // ── ESTADO TAB GENERALES ─────────────────────────────────────────────────
  const [genTrat, setGenTrat] = useState('Sra.');
  const [genNombre, setGenNombre] = useState('');
  const [genDni, setGenDni] = useState('');
  const [genVinc, setGenVinc] = useState('');
  const [genAlum, setGenAlum] = useState('');
  const [genCurso, setGenCurso] = useState('');
  const [genMotivo, setGenMotivo] = useState(MOTIVOS_GEN[0].txt);
  const [genFecha, setGenFecha] = useState(hoy);
  const [genLoc, setGenLoc] = useState('Villa Ballester');
  const [genDest, setGenDest] = useState('quien corresponda');
  const [genPlantillaId, setGenPlantillaId] = useState('');
  const [genSello, setGenSello] = useState(props.instituciones[0]?.sello || '');
  const [genFirma, setGenFirma] = useState('');
  const [genPie, setGenPie] = useState('Dirección de Educación Secundaria');

  useEffect(() => {
    if (predGen && !genPlantillaId) setGenPlantillaId(String(predGen.id));
  }, [predGen]);

  const metaGen = useMemo(() => {
    const pl = props.plantillas.find((p) => String(p.id) === genPlantillaId);
    return resolverMeta('general', pl?.meta);
  }, [props.plantillas, genPlantillaId]);

  const ctxGen = useMemo(
    () =>
      armarContextoGeneral({
        tratamiento: genTrat,
        nombreCompleto: genNombre || 'APELLIDO, Nombre',
        dni: genDni,
        vinculo: genVinc,
        alumno: genAlum,
        curso: genCurso,
        motivo: genMotivo,
        fecha: genFecha,
        localidad: genLoc,
        destinatario: genDest,
        pieFirma: genPie,
        institucion: props.instituciones[0] || null,
      }),
    [genTrat, genNombre, genDni, genVinc, genAlum, genCurso, genMotivo, genFecha, genLoc, genDest, genPie, props.instituciones]
  );

  const imgsGen = resolverImagenes(metaGen.membrete, genSello, genFirma);

  async function emitirGeneral(formato: 'pdf' | 'docx') {
    if (!genNombre.trim()) {
      props.onToast('Escribí el nombre y apellido de la persona.', true);
      return;
    }
    try {
      const nombre = `Constancia - ${nombreArchivoSeguro(genNombre)}`;
      if (formato === 'pdf') {
        imprimirConstanciasA4([{ meta: metaGen, ctx: ctxGen, ...imgsGen }], nombre);
      } else {
        const blob = await generarConstanciaDocx({
          meta: metaGen,
          ctx: ctxGen,
          ...imgsGen,
          nombreArchivo: `${nombre}.docx`,
        });
        descargarBlob(blob, `${nombre}.docx`);
      }
      await registrarConstanciaGeneral({
        fecha: genFecha,
        tratamiento: genTrat,
        nombre_completo: genNombre.trim(),
        dni: genDni.trim(),
        vinculo: genVinc.trim(),
        alumno: genAlum.trim(),
        curso: genCurso.trim(),
        motivo: genMotivo.trim(),
        localidad: genLoc.trim(),
        destinatario: genDest.trim(),
        formato,
        firma: genFirma,
        sello: genSello,
        pie_firma: genPie.trim(),
        plantilla_id: genPlantillaId ? Number(genPlantillaId) : null,
        emitida_por: props.userEmail,
      });
      props.onToast(`Constancia general ${formato.toUpperCase()} generada`);
      await props.onRefresh();
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'Error generando constancia', true);
    }
  }

  // ── ESTADO TAB JORNADAS ──────────────────────────────────────────────────
  const [evTitulo, setEvTitulo] = useState('');
  const [evFecha, setEvFecha] = useState(hoy);
  const [evHoras, setEvHoras] = useState(4);
  const [evAbiertoId, setEvAbiertoId] = useState<number | null>(null);
  const [ocultarEmitidas, setOcultarEmitidas] = useState(true);
  const [jornSelEmit, setJornSelEmit] = useState<Set<number>>(new Set());
  const [jornPlantillaId, setJornPlantillaId] = useState('');
  const [jornSello, setJornSello] = useState(props.instituciones[0]?.sello || '');
  const [jornFirma, setJornFirma] = useState('');

  useEffect(() => {
    if (predJorn && !jornPlantillaId) setJornPlantillaId(String(predJorn.id));
  }, [predJorn]);

  const evAbierto = props.eventos.find((e) => e.id === evAbiertoId) || null;
  const asistDelEv = useMemo(
    () => (evAbierto ? props.asistencias.filter((a) => a.evento_id === evAbierto.id) : []),
    [evAbierto, props.asistencias]
  );
  const docActivosEv = useMemo(() => {
    if (!evAbierto) return [];
    const y = Number(evAbierto.fecha.slice(0, 4)) || new Date().getFullYear();
    return activosEn(props.docentes, props.periodos, y, { excluirBajas: y >= new Date().getFullYear() });
  }, [evAbierto, props.docentes, props.periodos]);

  async function handleCrearEvento(e: FormEvent) {
    e.preventDefault();
    if (!evTitulo.trim()) return;
    try {
      const nuevo = await crearEvento(evTitulo, evFecha, evHoras, props.userEmail);
      setEvTitulo('');
      props.onToast('Jornada creada');
      await props.onRefresh();
      setEvAbiertoId(nuevo.id);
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

  async function handleEmitirLoteJornada() {
    if (!evAbierto || !jornSelEmit.size) {
      props.onToast('Seleccioná al menos un docente presente pendiente.', true);
      return;
    }
    const pl = props.plantillas.find((p) => String(p.id) === jornPlantillaId);
    const meta = resolverMeta('jornada', pl?.meta);
    const imgs = resolverImagenes(meta.membrete, jornSello, jornFirma);
    const elegidos = props.docentes.filter((d) => jornSelEmit.has(d.id));

    const paginas = elegidos.map((d) => {
      const inst =
        props.instituciones.find((i) => i.id === d.institucion_id) || props.instituciones[0] || null;
      return {
        meta,
        ctx: armarContextoDocente({ docente: d, institucion: inst, evento: evAbierto, fecha: evAbierto.fecha }),
        ...imgs,
      };
    });

    imprimirConstanciasA4(paginas, `Constancias ${evAbierto.titulo} (${elegidos.length})`);
    await marcarConstanciasJornadaEmitidas(evAbierto.id, elegidos.map((d) => d.id));
    setJornSelEmit(new Set());
    props.onToast(`${elegidos.length} constancia(s) de jornada listas y marcadas como emitidas`);
    await props.onRefresh();
  }

  const docsFiltradosLab = useMemo(() => {
    const q = sinTildes(labBuscar).trim();
    if (!q) return docsOrdenados;
    return docsOrdenados.filter((d) => sinTildes(`${d.apellido} ${d.nombre} ${d.dni || ''}`).includes(q));
  }, [docsOrdenados, labBuscar]);

  return (
    <div className="page-stack">
      <div className="page-head">
        <div>
          <h1 className="page-title">Centro de Constancias</h1>
          <p className="page-sub">
            Emisión instantánea en PDF y Word (.docx) directo desde el navegador, con vista previa A4 en vivo e historial guardado.
          </p>
        </div>
        <button className="btn btn-sm" onClick={props.onIrModelos}>
          <Settings size={14} /> Configurar modelos, membretes y sellos
        </button>
      </div>

      <nav className="c-tabs">
        <button className={`c-tab ${tab === 'jornadas' ? 'active' : ''}`} onClick={() => setTab('jornadas')}>
          <div className="ico-sq"><Users size={16} /></div>
          <div>
            <span className="t-title">De jornadas (masivas)</span>
            <span className="t-sub">Presentes y emisión sin duplicar</span>
          </div>
        </button>
        <button className={`c-tab ${tab === 'laboral' ? 'active' : ''}`} onClick={() => setTab('laboral')}>
          <div className="ico-sq"><FileText size={16} /></div>
          <div>
            <span className="t-title">De un docente (laboral)</span>
            <span className="t-sub">Individual + historial reutilizable</span>
          </div>
        </button>
        <button className={`c-tab ${tab === 'generales' ? 'active' : ''}`} onClick={() => setTab('generales')}>
          <div className="ico-sq"><FileText size={16} /></div>
          <div>
            <span className="t-title">Generales / Familias</span>
            <span className="t-sub">Padres, visitas o reuniones</span>
          </div>
        </button>
      </nav>

      {/* ── PESTAÑA LABORAL ── */}
      {tab === 'laboral' && (
        <div className="split-2">
          <div className="stack-md">
            <div className="card stack-md">
              <div className="row" style={{ justifyContent: 'space-between' }}>
                <div className="row">
                  <span className="step-num">1</span>
                  <h2 className="sec-title">Docente y contenido</h2>
                </div>
                <button
                  type="button"
                  className="btn btn-sm"
                  disabled={!undoLab.length}
                  onClick={() => {
                    const prev = undoLab[undoLab.length - 1];
                    setUndoLab((s) => s.slice(0, -1));
                    setLabTexto(prev);
                  }}
                >
                  <RotateCcw size={13} /> Deshacer
                </button>
              </div>

              <div className="stack-sm">
                <input
                  type="search"
                  placeholder="Filtrar docente por apellido o DNI…"
                  value={labBuscar}
                  onChange={(e) => setLabBuscar(e.target.value)}
                />
                <select value={labDocId} onChange={(e) => setLabDocId(Number(e.target.value))}>
                  {docsFiltradosLab.map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.apellido}, {d.nombre} · {d.dni ? `DNI ${formatearDni(d.dni)}` : 'Sin DNI'}
                    </option>
                  ))}
                </select>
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
              </div>

              <div className="stack-sm">
                <label style={{ margin: 0 }}>Motivos rápidos (1 clic) y texto editable</label>
                <div className="row" style={{ gap: 6 }}>
                  {MOTIVOS_LAB.map((m) => (
                    <button
                      key={m.label}
                      type="button"
                      className="chip"
                      onClick={() => { pushUndoLab(); setLabTexto(m.txt); }}
                    >
                      {m.label}
                    </button>
                  ))}
                </div>
                <textarea
                  rows={3}
                  value={labTexto}
                  onChange={(e) => { pushUndoLab(); setLabTexto(e.target.value); }}
                />
              </div>

              <div className="form-3">
                <div><label>Fecha</label><input type="date" value={labFecha} onChange={(e) => setLabFecha(e.target.value)} /></div>
                <div><label>Localidad</label><input type="text" value={labLoc} onChange={(e) => setLabLoc(e.target.value)} /></div>
                <div><label>Ante quién</label><input type="text" value={labDest} onChange={(e) => setLabDest(e.target.value)} /></div>
              </div>

              <div className="row" style={{ paddingTop: 10, borderTop: '1px solid var(--border-soft)' }}>
                <span className="step-num">2</span>
                <h2 className="sec-title">Modelo, sello y firma</h2>
              </div>

              <div className="form-2">
                <div>
                  <label>Modelo</label>
                  <select value={labPlantillaId} onChange={(e) => setLabPlantillaId(e.target.value)}>
                    <option value="">Constancia laboral oficial (Hölters)</option>
                    {props.plantillas.filter((p) => p.uso === 'laboral').map((p) => (
                      <option key={p.id} value={p.id}>{p.nombre}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label>Sello de la escuela (izquierda)</label>
                  <select value={labSello} onChange={(e) => setLabSello(e.target.value)}>
                    <option value="">Sin sello</option>
                    {sellos.map((s) => <option key={s.id} value={s.id}>{s.nombre}</option>)}
                  </select>
                </div>
                <div>
                  <label>Firma (derecha, opcional)</label>
                  <select value={labFirma} onChange={(e) => setLabFirma(e.target.value)}>
                    <option value="">Sin firma</option>
                    {firmas.map((f) => <option key={f.id} value={f.id}>{f.nombre}</option>)}
                  </select>
                </div>
                <div>
                  <label>Pie de firma</label>
                  <input type="text" value={labPie} onChange={(e) => setLabPie(e.target.value)} />
                </div>
              </div>

              <details className="collap">
                <summary>
                  <strong style={{ fontSize: 12.5 }}>Ajustar formato y posición (opcional)</strong>
                  <span className="sub">▾</span>
                </summary>
                <div className="cbody form-2">
                  <div>
                    <label>Tipografía</label>
                    <select
                      value={labFmt.fuente || ''}
                      onChange={(e) => setLabFmt((p) => ({ ...p, fuente: (e.target.value || undefined) as FormatoConstancia['fuente'] }))}
                    >
                      <option value="">Según el modelo</option>
                      <option value="Calibri">Calibri</option>
                      <option value="Arial">Arial</option>
                      <option value="Times New Roman">Times New Roman</option>
                      <option value="Georgia">Georgia</option>
                    </select>
                  </div>
                  <div>
                    <label>Tamaño de letra</label>
                    <select
                      value={labFmt.tamano_cuerpo || ''}
                      onChange={(e) => setLabFmt((p) => ({ ...p, tamano_cuerpo: e.target.value ? Number(e.target.value) : undefined }))}
                    >
                      <option value="">Según el modelo</option>
                      <option value="11">11 pt</option>
                      <option value="12">12 pt</option>
                      <option value="13">13 pt</option>
                      <option value="14">14 pt</option>
                    </select>
                  </div>
                </div>
              </details>

              <div className="row">
                <button className="btn btn-primary" disabled={!docLabSel} onClick={() => emitirLaboral('pdf')}>
                  <Printer size={14} /> Imprimir / Guardar PDF
                </button>
                <button className="btn" disabled={!docLabSel} onClick={() => emitirLaboral('docx')}>
                  <Download size={14} /> Descargar Word (.docx)
                </button>
              </div>
            </div>

            <div className="card stack-sm">
              <div className="row" style={{ justifyContent: 'space-between' }}>
                <h2 className="sec-title">Historial de constancias laborales ({props.constanciasLaborales.length})</h2>
                <span className="badge b-ok">Reutilizable</span>
              </div>
              {props.constanciasLaborales.length === 0 ? (
                <p className="sub" style={{ margin: 0 }}>Todavía no se emitieron constancias laborales desde la web.</p>
              ) : (
                props.constanciasLaborales.slice(0, 15).map((h) => (
                  <div key={h.id} className="item-box">
                    <div style={{ minWidth: 0, flex: 1 }}>
                      <strong>{h.docente_nombre}</strong>{' '}
                      <span className="text-11">· {formatearFecha(h.fecha)} · {h.formato.toUpperCase()}</span>
                      <div className="text-11">{h.texto_laboral.slice(0, 72)}…</div>
                    </div>
                    <div className="row" style={{ gap: 5 }}>
                      <button
                        className="btn btn-sm"
                        onClick={() => {
                          if (h.docente_id) setLabDocId(h.docente_id);
                          setLabTexto(h.texto_laboral);
                          setLabDest(h.destinatario);
                          setLabLoc(h.localidad);
                          if (h.pie_firma) setLabPie(h.pie_firma);
                          props.onToast('Datos cargados en el formulario');
                        }}
                      >
                        Reutilizar
                      </button>
                      <button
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
          </div>

          <HojaA4Preview meta={metaLab} ctx={ctxLab} {...imgsLab} />
        </div>
      )}

      {/* ── PESTAÑA JORNADAS ── */}
      {tab === 'jornadas' && (
        <div className="stack-md">
          <form onSubmit={handleCrearEvento} className="card stack-sm">
            <h2 className="sec-title">Nueva jornada institucional</h2>
            <div className="form-3">
              <div>
                <label>Nombre de la jornada *</label>
                <input
                  type="text"
                  required
                  placeholder="Ej.: Primera jornada de noviembre"
                  value={evTitulo}
                  onChange={(e) => setEvTitulo(e.target.value)}
                />
              </div>
              <div>
                <label>Fecha *</label>
                <input type="date" required value={evFecha} onChange={(e) => setEvFecha(e.target.value)} />
              </div>
              <div>
                <label>Horas</label>
                <input type="number" min={1} max={24} value={evHoras} onChange={(e) => setEvHoras(Number(e.target.value))} />
              </div>
            </div>
            <div>
              <button type="submit" className="btn btn-primary btn-sm"><Plus size={14} /> Crear jornada</button>
            </div>
          </form>

          <div className="card stack-sm">
            <h2 className="sec-title">Jornadas registradas ({props.eventos.length})</h2>
            {props.eventos.length === 0 ? (
              <p className="sub">Sin jornadas registradas todavía.</p>
            ) : (
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Jornada</th>
                    <th>Fecha</th>
                    <th>Horas</th>
                    <th>Presentes</th>
                    <th>Constancias</th>
                    <th style={{ textAlign: 'right' }}>Acciones</th>
                  </tr>
                </thead>
                <tbody>
                  {props.eventos.map((ev) => {
                    const asis = props.asistencias.filter((a) => a.evento_id === ev.id);
                    const emit = asis.filter((a) => a.emitida).length;
                    const pend = asis.length - emit;
                    return (
                      <tr key={ev.id}>
                        <td><strong>{ev.titulo}</strong></td>
                        <td className="tabular">{formatearFecha(ev.fecha)}</td>
                        <td>{ev.horas} hs</td>
                        <td className="tabular">{asis.length}</td>
                        <td>
                          {emit > 0 && <span className="badge b-ok">{emit} emitida(s)</span>}{' '}
                          {pend > 0 && <span className="badge b-warn">{pend} pendiente(s)</span>}
                          {!asis.length && <span className="badge b-mut">Sin presentes</span>}
                        </td>
                        <td style={{ textAlign: 'right' }}>
                          <div className="row" style={{ justifyContent: 'flex-end', gap: 6 }}>
                            <button className="btn btn-sm btn-primary" onClick={() => { setEvAbiertoId(ev.id); setJornSelEmit(new Set()); }}>
                              Abrir
                            </button>
                            <button
                              className="btn btn-danger btn-sm"
                              onClick={async () => {
                                if (!window.confirm(`¿Eliminar la jornada "${ev.titulo}"?`)) return;
                                await eliminarEvento(ev.id);
                                if (evAbiertoId === ev.id) setEvAbiertoId(null);
                                await props.onRefresh();
                              }}
                            >
                              <Trash2 size={12} />
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )}
          </div>

          {evAbierto && (
            <div className="card stack-md">
              <div className="row" style={{ justifyContent: 'space-between' }}>
                <div>
                  <h2 className="sec-title">{evAbierto.titulo} · {formatearFecha(evAbierto.fecha)}</h2>
                  <p className="sec-sub">Marcá presentes y elegí a quién emitir constancia (ya emitidas se ocultan por defecto).</p>
                </div>
                <label className="check-inline">
                  <input type="checkbox" checked={ocultarEmitidas} onChange={(e) => setOcultarEmitidas(e.target.checked)} />
                  Ocultar ya emitidas
                </label>
              </div>

              <div className="form-3">
                <div>
                  <label>Modelo de jornada</label>
                  <select value={jornPlantillaId} onChange={(e) => setJornPlantillaId(e.target.value)}>
                    <option value="">Certificado PNFP oficial</option>
                    {props.plantillas.filter((p) => p.uso === 'jornada').map((p) => (
                      <option key={p.id} value={p.id}>{p.nombre}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label>Sello</label>
                  <select value={jornSello} onChange={(e) => setJornSello(e.target.value)}>
                    <option value="">Sin sello</option>
                    {sellos.map((s) => <option key={s.id} value={s.id}>{s.nombre}</option>)}
                  </select>
                </div>
                <div>
                  <label>Firma</label>
                  <select value={jornFirma} onChange={(e) => setJornFirma(e.target.value)}>
                    <option value="">Sin firma</option>
                    {firmas.map((f) => <option key={f.id} value={f.id}>{f.nombre}</option>)}
                  </select>
                </div>
              </div>

              <div className="pres-grid">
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
                        <span><strong>{d.apellido}, {d.nombre}</strong></span>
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

              <div className="row">
                <button
                  className="btn btn-sm"
                  onClick={() => {
                    const pendIds = asistDelEv.filter((a) => !a.emitida).map((a) => a.docente_id);
                    setJornSelEmit(new Set(pendIds));
                  }}
                >
                  Seleccionar todos los pendientes
                </button>
                <button
                  className="btn btn-primary"
                  disabled={!jornSelEmit.size}
                  onClick={handleEmitirLoteJornada}
                >
                  <Printer size={14} /> Emitir {jornSelEmit.size} constancia(s) (PDF / Imprimir)
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      {/* ── PESTAÑA GENERALES ── */}
      {tab === 'generales' && (
        <div className="split-2">
          <div className="stack-md">
            <div className="card stack-md">
              <h2 className="sec-title">Constancia general (familias, visitas, reuniones)</h2>
              <div className="form-3">
                <div><label>Tratamiento</label><input type="text" value={genTrat} onChange={(e) => setGenTrat(e.target.value)} /></div>
                <div style={{ gridColumn: 'span 2' }}>
                  <label>Nombre y apellido *</label>
                  <input type="text" placeholder="Ej.: PÉREZ, Ana María" value={genNombre} onChange={(e) => setGenNombre(e.target.value)} />
                </div>
              </div>
              <div className="form-3">
                <div><label>DNI (opcional)</label><input type="text" value={genDni} onChange={(e) => setGenDni(e.target.value)} /></div>
                <div><label>Vínculo (opcional)</label><input type="text" placeholder="madre del alumno" value={genVinc} onChange={(e) => setGenVinc(e.target.value)} /></div>
                <div><label>Alumno/a (opcional)</label><input type="text" value={genAlum} onChange={(e) => setGenAlum(e.target.value)} /></div>
              </div>
              <div className="form-2">
                <div><label>Curso (opcional)</label><input type="text" placeholder="4º Cs. Sociales" value={genCurso} onChange={(e) => setGenCurso(e.target.value)} /></div>
                <div><label>Fecha</label><input type="date" value={genFecha} onChange={(e) => setGenFecha(e.target.value)} /></div>
              </div>
              <div className="stack-sm">
                <label style={{ margin: 0 }}>Motivos rápidos y detalle *</label>
                <div className="row" style={{ gap: 6 }}>
                  {MOTIVOS_GEN.map((m) => (
                    <button key={m.label} type="button" className="chip" onClick={() => setGenMotivo(m.txt)}>
                      {m.label}
                    </button>
                  ))}
                </div>
                <textarea rows={3} value={genMotivo} onChange={(e) => setGenMotivo(e.target.value)} />
              </div>
              <div className="form-2">
                <div><label>Localidad</label><input type="text" value={genLoc} onChange={(e) => setGenLoc(e.target.value)} /></div>
                <div><label>Ante quién</label><input type="text" value={genDest} onChange={(e) => setGenDest(e.target.value)} /></div>
                <div>
                  <label>Modelo</label>
                  <select value={genPlantillaId} onChange={(e) => setGenPlantillaId(e.target.value)}>
                    <option value="">Constancia general oficial (Hölters)</option>
                    {props.plantillas.filter((p) => p.uso === 'general').map((p) => (
                      <option key={p.id} value={p.id}>{p.nombre}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label>Sello (izquierda)</label>
                  <select value={genSello} onChange={(e) => setGenSello(e.target.value)}>
                    <option value="">Sin sello</option>
                    {sellos.map((s) => <option key={s.id} value={s.id}>{s.nombre}</option>)}
                  </select>
                </div>
                <div>
                  <label>Firma (derecha)</label>
                  <select value={genFirma} onChange={(e) => setGenFirma(e.target.value)}>
                    <option value="">Sin firma</option>
                    {firmas.map((f) => <option key={f.id} value={f.id}>{f.nombre}</option>)}
                  </select>
                </div>
                <div><label>Pie de firma</label><input type="text" value={genPie} onChange={(e) => setGenPie(e.target.value)} /></div>
              </div>

              <div className="row">
                <button className="btn btn-primary" onClick={() => emitirGeneral('pdf')}>
                  <Printer size={14} /> Imprimir / Guardar PDF
                </button>
                <button className="btn" onClick={() => emitirGeneral('docx')}>
                  <Download size={14} /> Descargar Word (.docx)
                </button>
              </div>
            </div>

            <div className="card stack-sm">
              <h2 className="sec-title">Historial de constancias generales ({props.constanciasGenerales.length})</h2>
              {props.constanciasGenerales.slice(0, 15).map((h) => (
                <div key={h.id} className="item-box">
                  <div style={{ minWidth: 0, flex: 1 }}>
                    <strong>{h.nombre_completo}</strong>{' '}
                    <span className="text-11">· {formatearFecha(h.fecha)}</span>
                    <div className="text-11">{h.motivo.slice(0, 72)}…</div>
                  </div>
                  <div className="row" style={{ gap: 5 }}>
                    <button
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
                        props.onToast('Datos cargados para reutilizar');
                      }}
                    >
                      Reutilizar
                    </button>
                    <button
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
              ))}
            </div>
          </div>

          <HojaA4Preview meta={metaGen} ctx={ctxGen} {...imgsGen} />
        </div>
      )}
    </div>
  );
}
