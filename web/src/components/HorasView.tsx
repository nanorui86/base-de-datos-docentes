import { useEffect, useMemo, useRef, useState } from 'react';
import { AlertTriangle, Download, Eraser, FileText, Maximize2, Plus, Search, Trash2, Upload, UserPlus } from 'lucide-react';
import {
  agregarDocenteAPlanilla,
  crearDocente,
  crearPlanillaHorasAnio,
  eliminarPlanillaHorasAnio,
  guardarFilaHoras,
  guardarMetadatosHorasAnio,
  quitarFilaHoras,
  reemplazarHorasDesdeImport,
  vaciarHorasAnio,
  vincularFilaHoras,
} from '../lib/api';
import {
  descargarBlob,
  exportarHorasPlantaXlsx,
  parsearHorasDesdeXlsx,
} from '../lib/documentos';
import { sinTildes } from '../lib/historial';
import {
  HS_COLUMNAS,
  computarFilasAnio,
  formatearHoras,
  leerCeldaHoras,
  type FilaHorasComputada,
} from '../lib/horas';
import type { DocenteRow, HsAnioRow, HsFilaRow } from '../types';

interface HorasViewProps {
  docentes: DocenteRow[];
  hsAnios: HsAnioRow[];
  hsFilas: HsFilaRow[];
  userEmail: string;
  onToggleWide: () => void;
  onAbrirDocente: (id: number) => void;
  onRefresh: () => Promise<void>;
  onToast: (msg: string, isError?: boolean) => void;
}

const GRUPO_CLS: Record<string, string> = {
  sub_1: 'g-sub sep',
  sub_2: 'g-sub',
  nosub_1: 'g-nosub sep',
  nosub_2: 'g-nosub',
  fuera: 'g-fuera sep',
};

export function HorasView(props: HorasViewProps) {
  const aniosExistentes = useMemo(
    () => props.hsAnios.map((a) => a.anio).sort((a, b) => a - b),
    [props.hsAnios]
  );
  const anioDefault = aniosExistentes.length
    ? aniosExistentes[aniosExistentes.length - 1]
    : new Date().getFullYear();

  const [anioSel, setAnioSel] = useState<number>(anioDefault);
  const [busqueda, setBusqueda] = useState('');
  const [filtroAud, setFiltroAud] = useState<'' | 'cambios' | 'revisar'>('');
  const [editsLocales, setEditsLocales] = useState<Record<number, Partial<HsFilaRow>>>({});
  const [guardandoFila, setGuardandoFila] = useState<Record<number, 'saving' | 'saved'>>({});
  const timersRef = useRef<Record<number, number>>({});

  // Metadatos del año
  const anioObj = useMemo(
    () => props.hsAnios.find((a) => a.anio === anioSel) || null,
    [props.hsAnios, anioSel]
  );
  const [corte, setCorte] = useState('');
  const [esc1, setEsc1] = useState('4258');
  const [esc2, setEsc2] = useState('4991');
  const [anotaciones, setAnotaciones] = useState('');

  // Agregar docente / importar / vincular
  const [docAgregarId, setDocAgregarId] = useState('');
  const [vincularSel, setVincularSel] = useState<Record<number, string>>({});
  const [reemplazarCheck, setReemplazarCheck] = useState(false);
  const [eliminarCheck, setEliminarCheck] = useState(false);
  const [importando, setImportando] = useState(false);

  useEffect(() => {
    setEditsLocales({});
    setGuardandoFila({});
    setEliminarCheck(false);
    setCorte(anioObj?.corte || `AL 31/03/${anioSel}`);
    setEsc1(anioObj?.escuela_1 || '4258');
    setEsc2(anioObj?.escuela_2 || '4991');
    setAnotaciones(anioObj?.anotaciones || '');
  }, [anioSel, anioObj]);

  // Filas con ediciones locales aplicadas para cálculo EN VIVO instantáneo
  const filasConEdits = useMemo(() => {
    const merged = props.hsFilas.map((f) =>
      editsLocales[f.id] ? { ...f, ...editsLocales[f.id] } : f
    );
    return computarFilasAnio(merged, anioSel);
  }, [props.hsFilas, editsLocales, anioSel]);

  const stats = useMemo(() => {
    let tAnt = 0, tS1 = 0, tS2 = 0, tN1 = 0, tN2 = 0, tFu = 0, tTot = 0;
    let nCambios = 0, nDud = 0, nSinFicha = 0;
    for (const f of filasConEdits) {
      tAnt += leerCeldaHoras(f.anteriorCalc).unidades;
      tS1 += leerCeldaHoras(f.sub_1).unidades;
      tS2 += leerCeldaHoras(f.sub_2).unidades;
      tN1 += leerCeldaHoras(f.nosub_1).unidades;
      tN2 += leerCeldaHoras(f.nosub_2).unidades;
      tFu += leerCeldaHoras(f.fuera).unidades;
      tTot += f.totalUnidades;
      if (f.tieneCambio) nCambios++;
      if (f.dudosas.length) nDud++;
      if (!f.vinculada) nSinFicha++;
    }
    return { tAnt, tS1, tS2, tN1, tN2, tFu, tTot, dif: tTot - tAnt, nCambios, nDud, nSinFicha };
  }, [filasConEdits]);

  const visibles = useMemo(() => {
    const q = sinTildes(busqueda).trim();
    return filasConEdits.filter((f) => {
      if (q && !sinTildes(f.nombre).includes(q)) return false;
      if (filtroAud === 'cambios' && !f.tieneCambio) return false;
      if (filtroAud === 'revisar' && !f.dudosas.length && f.vinculada) return false;
      return true;
    });
  }, [filasConEdits, busqueda, filtroAud]);

  const sinFichaLista = useMemo(() => filasConEdits.filter((f) => !f.vinculada), [filasConEdits]);

  const docentesDisponibles = useMemo(() => {
    const enPlanilla = new Set(filasConEdits.map((f) => f.docente_id).filter(Boolean));
    return props.docentes
      .filter((d) => !enPlanilla.has(d.id))
      .sort((a, b) => sinTildes(`${a.apellido} ${a.nombre}`).localeCompare(sinTildes(`${b.apellido} ${b.nombre}`)));
  }, [props.docentes, filasConEdits]);

  function onEditarCelda(fila: FilaHorasComputada, campo: keyof HsFilaRow, valor: string) {
    const id = fila.id;
    const nextLocal = { ...(editsLocales[id] || {}), [campo]: valor };
    setEditsLocales((prev) => ({ ...prev, [id]: nextLocal }));
    setGuardandoFila((prev) => ({ ...prev, [id]: 'saving' }));

    if (timersRef.current[id]) window.clearTimeout(timersRef.current[id]);
    timersRef.current[id] = window.setTimeout(async () => {
      try {
        await guardarFilaHoras(id, { [campo]: valor.trim() }, props.userEmail);
        setGuardandoFila((prev) => ({ ...prev, [id]: 'saved' }));
      } catch (err) {
        props.onToast(err instanceof Error ? err.message : 'Error guardando celda', true);
      }
    }, 550);
  }

  function handleKeyDownCelda(e: React.KeyboardEvent<HTMLInputElement>, col: string) {
    if (e.key === 'Enter') {
      e.preventDefault();
      const tr = (e.currentTarget as HTMLElement).closest('tr');
      const nextTr = tr?.nextElementSibling;
      const nextInp = nextTr?.querySelector<HTMLInputElement>(`input[data-col="${col}"]`);
      if (nextInp) {
        nextInp.focus();
        nextInp.select();
      }
    }
  }

  async function handleGuardarMetadatos() {
    try {
      await guardarMetadatosHorasAnio(
        anioSel,
        { corte: corte.trim(), escuela_1: esc1.trim(), escuela_2: esc2.trim(), anotaciones },
        props.userEmail
      );
      props.onToast(`Metadatos y leyendas de ${anioSel} guardados`);
      await props.onRefresh();
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'Error guardando metadatos', true);
    }
  }

  async function handleCrearAnio(nuevoAnio: number) {
    const base = props.hsAnios.find((a) => a.anio === nuevoAnio - 1) || null;
    if (
      !window.confirm(
        base
          ? `¿Crear la planilla ${nuevoAnio}? Se mantienen los docentes de ${nuevoAnio - 1} con sus totales en la columna ${nuevoAnio - 1}, y todas las columnas de ${nuevoAnio} quedan vacías para cargar.`
          : `¿Crear planilla ${nuevoAnio} vacía?`
      )
    ) {
      return;
    }
    try {
      const filasBase = base ? props.hsFilas.filter((f) => f.anio === base.anio) : [];
      await crearPlanillaHorasAnio(nuevoAnio, base, filasBase, props.userEmail);
      props.onToast(`Planilla ${nuevoAnio} creada (con totales de ${nuevoAnio - 1} y horas vacías)`);
      await props.onRefresh();
      setAnioSel(nuevoAnio);
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'Error creando planilla', true);
    }
  }

  async function handleVaciarHorasAnio() {
    if (
      !window.confirm(
        `¿Vaciar todas las horas cargadas y notas de ${anioSel}? Se conservan los docentes y la columna de referencia ${anioSel - 1}.`
      )
    ) {
      return;
    }
    try {
      await vaciarHorasAnio(anioSel, props.userEmail);
      setEditsLocales({});
      props.onToast(`Horas y notas de ${anioSel} vaciadas`);
      await props.onRefresh();
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'Error vaciando horas', true);
    }
  }

  async function handleEliminarPlanillaAnio() {
    if (!eliminarCheck) {
      props.onToast('Marcá la casilla de confirmación antes de eliminar la planilla.', true);
      return;
    }
    if (
      !window.confirm(
        `¿Eliminar por completo la planilla de Horas Planta ${anioSel} (${filasConEdits.length} filas)? Los docentes y los demás años no se modifican.`
      )
    ) {
      return;
    }
    try {
      await eliminarPlanillaHorasAnio(anioSel);
      setEditsLocales({});
      setEliminarCheck(false);
      props.onToast(`Planilla ${anioSel} eliminada`);
      await props.onRefresh();
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'Error eliminando planilla', true);
    }
  }

  async function handleExportarXlsx() {
    if (!anioObj) return;
    try {
      const blob = await exportarHorasPlantaXlsx(
        { ...anioObj, corte, escuela_1: esc1, escuela_2: esc2, anotaciones },
        filasConEdits
      );
      descargarBlob(blob, `Horas Planta ${anioSel}.xlsx`);
      props.onToast(`Descargado Horas Planta ${anioSel}.xlsx`);
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'Error exportando Excel', true);
    }
  }

  async function handleImportarExcel(file: File | undefined, exigeConfirm: boolean) {
    if (!file) return;
    if (exigeConfirm && !reemplazarCheck) {
      props.onToast('Marcá la casilla de confirmación antes de reemplazar el año.', true);
      return;
    }
    setImportando(true);
    try {
      const prev = await parsearHorasDesdeXlsx(file, anioSel);
      // Matchear por apellido, nombre normalizado
      const docByNorm = new Map<string, number>();
      for (const d of props.docentes) {
        docByNorm.set(sinTildes(`${d.apellido}, ${d.nombre}`).trim(), d.id);
      }
      const filasMapeadas = prev.filas.map((f) => ({
        ...f,
        docente_id: docByNorm.get(sinTildes(f.nombre).trim()) ?? null,
      }));
      await reemplazarHorasDesdeImport(
        anioSel,
        { corte: prev.corte, escuela_1: prev.escuela_1, escuela_2: prev.escuela_2, anotaciones: prev.anotaciones },
        filasMapeadas,
        props.userEmail
      );
      setReemplazarCheck(false);
      props.onToast(`Importadas ${filasMapeadas.length} filas en ${anioSel}`);
      await props.onRefresh();
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'Error importando Excel', true);
    } finally {
      setImportando(false);
    }
  }

  async function handleAgregarDoc() {
    const d = props.docentes.find((x) => x.id === Number(docAgregarId));
    if (!d) return;
    try {
      await agregarDocenteAPlanilla(anioSel, d, filasConEdits.length + 1, props.userEmail);
      setDocAgregarId('');
      props.onToast(`${d.apellido}, ${d.nombre} agregado a ${anioSel}`);
      await props.onRefresh();
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'Error agregando docente', true);
    }
  }

  async function handleQuitarFila(f: FilaHorasComputada) {
    if (!window.confirm(`¿Quitar a ${f.nombre} de la planilla ${anioSel}? El docente no se borra.`)) return;
    try {
      await quitarFilaHoras(f.id);
      props.onToast(`Quitado de ${anioSel}`);
      await props.onRefresh();
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'Error quitando fila', true);
    }
  }

  async function handleVincular(filaId: number) {
    const docId = Number(vincularSel[filaId]);
    if (!docId) return;
    try {
      await vincularFilaHoras(filaId, docId, props.userEmail);
      props.onToast('Fila vinculada al docente');
      await props.onRefresh();
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'Error vinculando', true);
    }
  }

  async function handleCrearFichaDesdeFila(f: FilaHorasComputada) {
    if (!f.nombre.includes(',')) {
      props.onToast('El nombre debe tener formato «APELLIDO, Nombre». Vinculala manualmente.', true);
      return;
    }
    const [ap, nom] = f.nombre.split(',', 2).map((s) => s.trim());
    try {
      const nuevo = await crearDocente({ apellido: ap, nombre: nom, dni: null }, props.userEmail);
      await vincularFilaHoras(f.id, nuevo.id, props.userEmail);
      props.onToast(`Ficha creada y vinculada para ${nuevo.apellido}, ${nuevo.nombre}`);
      await props.onRefresh();
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'Error creando ficha', true);
    }
  }

  const aniosNav = useMemo(() => {
    const set = new Set<number>([...aniosExistentes, anioSel]);
    return [...set].sort((a, b) => a - b);
  }, [aniosExistentes, anioSel]);

  const algunaGuardando = Object.values(guardandoFila).some((v) => v === 'saving');

  return (
    <div className="page-stack">
      <div className="page-head">
        <div>
          <h1 className="page-title">Horas planta {anioSel}</h1>
          <p className="page-sub">
            Escribí igual que en Excel (<code>6</code>, <code>3+6+1</code>, <code>C+9</code>, <code>12+3*</code>, <code>4,5</code>). Recálculo en vivo, <code>Enter</code> baja de fila y cada fila guarda individualmente.
          </p>
        </div>
        <div className="row" style={{ gap: 6 }}>
          <button className="btn btn-sm" onClick={props.onToggleWide} title="Achicar/expandir menú lateral">
            <Maximize2 size={13} /> Ampliar ancho
          </button>
          <button className="btn btn-sm" onClick={() => setAnioSel(aniosNav[0] - 1)}>
            ‹ {aniosNav[0] - 1}
          </button>
          {aniosNav.map((a) => (
            <button
              key={a}
              className={`btn btn-sm ${a === anioSel ? 'btn-primary' : ''}`}
              onClick={() => setAnioSel(a)}
            >
              {a}
            </button>
          ))}
          {anioObj && !aniosExistentes.includes(anioSel + 1) ? (
            <button className="btn btn-sm" onClick={() => handleCrearAnio(anioSel + 1)}>
              + Crear {anioSel + 1}
            </button>
          ) : (
            <button className="btn btn-sm" onClick={() => setAnioSel(anioSel + 1)}>
              {anioSel + 1} ›
            </button>
          )}
        </div>
      </div>

      {!anioObj ? (
        <div className="card stack-md" style={{ maxWidth: 680 }}>
          <h2 className="sec-title">Todavía no hay planilla {anioSel}</h2>
          {aniosExistentes.includes(anioSel - 1) && (
            <div className="stack-sm">
              <p className="sub" style={{ margin: 0 }}>
                Podés crearla desde {anioSel - 1}: trae los docentes con su total anterior en la columna {anioSel - 1} y deja todas las columnas de {anioSel} vacías para cargar.
              </p>
              <div>
                <button className="btn btn-primary" onClick={() => handleCrearAnio(anioSel)}>
                  Crear {anioSel} desde {anioSel - 1}
                </button>
              </div>
            </div>
          )}
          <div className="stack-sm" style={{ paddingTop: 10, borderTop: '1px solid var(--border-soft)' }}>
            <strong>Cargar {anioSel} desde Excel (.xlsx)</strong>
            <input
              type="file"
              accept=".xlsx"
              disabled={importando}
              onChange={(e) => handleImportarExcel(e.target.files?.[0], false)}
            />
          </div>
          {!aniosExistentes.includes(anioSel - 1) && (
            <div>
              <button className="btn btn-sm" onClick={() => handleCrearAnio(anioSel)}>
                O crear planilla {anioSel} vacía
              </button>
            </div>
          )}
        </div>
      ) : (
        <>
          {/* Tira ejecutiva de auditoría */}
          <div className="hs-kpi-strip">
            <div className="hs-stat">
              <span className="hs-stat-lbl">Total planta {anioSel}</span>
              <span className="hs-stat-val tabular">{formatearHoras(stats.tTot)} hs</span>
              <span className="hs-stat-sub">
                vs {formatearHoras(stats.tAnt)} hs en {anioSel - 1} (
                <strong style={{ color: stats.dif >= 0 ? 'var(--success)' : 'var(--error)' }}>
                  {stats.dif >= 0 ? '+' : ''}
                  {formatearHoras(stats.dif)} hs
                </strong>
                )
              </span>
            </div>
            <div className="hs-stat">
              <span className="hs-stat-lbl">Subv. {esc1} / {esc2}</span>
              <span className="hs-stat-val tabular">
                {formatearHoras(stats.tS1)} / {formatearHoras(stats.tS2)}
              </span>
              <span className="hs-stat-sub">Total subv.: {formatearHoras(stats.tS1 + stats.tS2)} hs</span>
            </div>
            <div className="hs-stat">
              <span className="hs-stat-lbl">No subv. + Fuera</span>
              <span className="hs-stat-val tabular">{formatearHoras(stats.tN1 + stats.tN2 + stats.tFu)} hs</span>
              <span className="hs-stat-sub">
                {esc1}: {formatearHoras(stats.tN1)} · {esc2}: {formatearHoras(stats.tN2)} · FP: {formatearHoras(stats.tFu)}
              </span>
            </div>
            <button
              className={`hs-stat click ${filtroAud === 'cambios' ? 'on' : ''}`}
              onClick={() => setFiltroAud((v) => (v === 'cambios' ? '' : 'cambios'))}
            >
              <span className="hs-stat-lbl">Con cambios vs {anioSel - 1}</span>
              <span className="hs-stat-val tabular" style={{ color: 'var(--primary)' }}>
                {stats.nCambios}
              </span>
              <span className="hs-stat-sub">Clic para auditar solo cambios</span>
            </button>
            <button
              className={`hs-stat click ${filtroAud === 'revisar' ? 'on' : ''}`}
              onClick={() => setFiltroAud((v) => (v === 'revisar' ? '' : 'revisar'))}
            >
              <span className="hs-stat-lbl">Revisar / sin ficha</span>
              <span
                className="hs-stat-val tabular"
                style={{ color: stats.nDud + stats.nSinFicha ? 'var(--warning)' : 'var(--success)' }}
              >
                {stats.nDud + stats.nSinFicha}
              </span>
              <span className="hs-stat-sub">
                {stats.nDud} celda(s) · {stats.nSinFicha} sin ficha
              </span>
            </button>
          </div>

          {stats.nDud > 0 && (
            <div className="banner banner-err">
              <strong>Hay {stats.nDud} fila(s) con celdas para revisar.</strong> Lo que no se entiende no suma horas hasta que lo corrijas, pero nunca se descarta.
            </div>
          )}

          {/* Barra superior de 2 niveles */}
          <div className="card p-sm stack-sm">
            <div className="row">
              <span className={`badge ${algunaGuardando ? 'b-warn' : 'b-ok'}`}>
                {algunaGuardando ? 'Guardando celda…' : '✓ Guardado automático por fila'}
              </span>
              <button className="btn btn-sm btn-primary" onClick={handleExportarXlsx}>
                <Download size={14} /> Bajar Excel (.xlsx)
              </button>
              <div className="search-wrap" style={{ maxWidth: 230 }}>
                <span className="s-ico"><Search size={14} /></span>
                <input
                  type="search"
                  placeholder="Filtrar docente…"
                  value={busqueda}
                  onChange={(e) => setBusqueda(e.target.value)}
                />
              </div>
              <div className="row" style={{ gap: 5 }}>
                <button className={`chip ${filtroAud === '' ? 'on' : ''}`} onClick={() => setFiltroAud('')}>
                  Todas ({filasConEdits.length})
                </button>
                <button className={`chip ${filtroAud === 'cambios' ? 'on' : ''}`} onClick={() => setFiltroAud('cambios')}>
                  Solo cambios ({stats.nCambios})
                </button>
                <button className={`chip ${filtroAud === 'revisar' ? 'on' : ''}`} onClick={() => setFiltroAud('revisar')}>
                  Revisar ({stats.nDud + stats.nSinFicha})
                </button>
              </div>
              <span className="sub tabular ml-auto">
                Mostrando {visibles.length} de {filasConEdits.length}
              </span>
            </div>

            <div className="row text-11" style={{ paddingTop: 8, borderTop: '1px solid var(--border-soft)', gap: 14 }}>
              <div className="row" style={{ gap: 6 }}>
                <label style={{ margin: 0 }}>Fecha de corte</label>
                <input
                  type="text"
                  value={corte}
                  onChange={(e) => setCorte(e.target.value)}
                  onBlur={handleGuardarMetadatos}
                  style={{ width: 155, padding: '4px 8px', fontSize: 12 }}
                />
              </div>
              <div className="row" style={{ gap: 6 }}>
                <label style={{ margin: 0 }}>DIEGEP 1</label>
                <input
                  type="text"
                  value={esc1}
                  onChange={(e) => setEsc1(e.target.value)}
                  onBlur={handleGuardarMetadatos}
                  style={{ width: 72, padding: '4px 6px', fontSize: 12, textAlign: 'center' }}
                />
              </div>
              <div className="row" style={{ gap: 6 }}>
                <label style={{ margin: 0 }}>DIEGEP 2</label>
                <input
                  type="text"
                  value={esc2}
                  onChange={(e) => setEsc2(e.target.value)}
                  onBlur={handleGuardarMetadatos}
                  style={{ width: 72, padding: '4px 6px', fontSize: 12, textAlign: 'center' }}
                />
              </div>
              <span className="sub ml-auto">
                Tip: apretá <code>Enter</code> para bajar a la fila siguiente.
              </span>
            </div>
          </div>

          {/* Tabla #tabla-horas exacta de 11 columnas */}
          <div className="card p-0 horas-scroll">
            <table className="horas-table" id="tabla-horas">
              <colgroup>
                <col style={{ width: '20.5%' }} />
                <col style={{ width: '6.5%' }} />
                <col style={{ width: '7.5%' }} />
                <col style={{ width: '7.5%' }} />
                <col style={{ width: '7.5%' }} />
                <col style={{ width: '7.5%' }} />
                <col style={{ width: '7.5%' }} />
                <col style={{ width: '7.5%' }} />
                <col style={{ width: '12%' }} />
                <col style={{ width: '13%' }} />
                <col style={{ width: '3%' }} />
              </colgroup>
              <thead>
                <tr>
                  <th className="left">Nombre y apellido</th>
                  <th className="g-ant sep">{anioSel - 1}</th>
                  <th className="g-sub sep">Subv.<small>{esc1}</small></th>
                  <th className="g-sub">Subv.<small>{esc2}</small></th>
                  <th className="g-nosub sep">No subv.<small>{esc1}</small></th>
                  <th className="g-nosub">No subv.<small>{esc2}</small></th>
                  <th className="g-fuera sep">Fuera planta</th>
                  <th className="g-total sep">Total {anioSel}</th>
                  <th className="left sep">Observaciones</th>
                  <th className="left">Nota</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {visibles.map((f) => {
                  const obsCls = f.comparacion.startsWith('BAJA')
                    ? 'obs-baja'
                    : f.comparacion.startsWith('En licencia')
                      ? 'obs-lic'
                      : f.comparacion.startsWith('Sube')
                        ? 'obs-sube'
                        : f.comparacion.includes('Cambia')
                          ? 'obs-cambia'
                          : 'sub';
                  return (
                    <tr key={f.id} className={guardandoFila[f.id] ? 'editada' : ''}>
                      <td style={{ paddingLeft: 10, paddingRight: 4 }}>
                        {f.vinculada ? (
                          <button
                            type="button"
                            onClick={() => props.onAbrirDocente(f.docente_id!)}
                            style={{
                              border: 0,
                              background: 'transparent',
                              padding: 0,
                              font: 'inherit',
                              fontWeight: 600,
                              color: 'var(--fg)',
                              cursor: 'pointer',
                              textAlign: 'left',
                            }}
                          >
                            {f.nombre}
                          </button>
                        ) : (
                          <>
                            <strong>{f.nombre}</strong>{' '}
                            <span className="badge b-warn" style={{ fontSize: 10 }}>sin ficha</span>
                          </>
                        )}
                      </td>
                      <td className="g-ant sep tabular" style={{ textAlign: 'center' }}>
                        {f.anteriorFijo ? (
                          <input
                            type="text"
                            className="horas-input"
                            data-col="anterior"
                            value={f.anteriorCalc}
                            onChange={(e) => onEditarCelda(f, 'anterior', e.target.value)}
                            onKeyDown={(e) => handleKeyDownCelda(e, 'anterior')}
                          />
                        ) : (
                          <span className="sub">{f.anteriorCalc || '—'}</span>
                        )}
                      </td>
                      {HS_COLUMNAS.map((col) => (
                        <td key={col} className={GRUPO_CLS[col]}>
                          <input
                            type="text"
                            className="horas-input"
                            data-col={col}
                            value={f[col]}
                            onChange={(e) => onEditarCelda(f, col, e.target.value)}
                            onKeyDown={(e) => handleKeyDownCelda(e, col)}
                          />
                        </td>
                      ))}
                      <td className="g-total sep tabular">{f.total}</td>
                      <td className={`sep ${obsCls}`} style={{ paddingLeft: 8, fontSize: 12 }}>
                        {f.comparacion}
                        {f.dudosas.length > 0 && (
                          <span className="badge b-warn" style={{ marginLeft: 4, fontSize: 10 }}>
                            Revisar: {f.dudosas.join(', ')}
                          </span>
                        )}
                      </td>
                      <td>
                        <input
                          type="text"
                          className="horas-input nota"
                          data-col="nota"
                          value={f.nota}
                          placeholder="LIC, *1…"
                          onChange={(e) => onEditarCelda(f, 'nota', e.target.value)}
                          onKeyDown={(e) => handleKeyDownCelda(e, 'nota')}
                        />
                      </td>
                      <td style={{ textAlign: 'center' }}>
                        <button
                          type="button"
                          className="btn-x"
                          title={`Quitar de ${anioSel}`}
                          onClick={() => handleQuitarFila(f)}
                        >
                          ×
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
              <tfoot>
                <tr>
                  <td style={{ paddingLeft: 10 }} className="sub">Totales (hs numéricas)</td>
                  <td className="g-ant sep tabular" style={{ textAlign: 'center' }}>{formatearHoras(stats.tAnt)}</td>
                  <td className="g-sub sep tabular" style={{ textAlign: 'center' }}>{formatearHoras(stats.tS1)}</td>
                  <td className="g-sub tabular" style={{ textAlign: 'center' }}>{formatearHoras(stats.tS2)}</td>
                  <td className="g-nosub sep tabular" style={{ textAlign: 'center' }}>{formatearHoras(stats.tN1)}</td>
                  <td className="g-nosub tabular" style={{ textAlign: 'center' }}>{formatearHoras(stats.tN2)}</td>
                  <td className="g-fuera sep tabular" style={{ textAlign: 'center' }}>{formatearHoras(stats.tFu)}</td>
                  <td className="g-total sep tabular" style={{ textAlign: 'center' }}>{formatearHoras(stats.tTot)}</td>
                  <td colSpan={3} className="sep" />
                </tr>
              </tfoot>
            </table>
          </div>

          {/* Notas y gestión inferior */}
          <div className="sec-divider"><span>Notas y gestión de la planilla {anioSel}</span></div>

          <div className="hs-bottom">
            <div className="card stack-sm" style={{ display: 'flex', flexDirection: 'column' }}>
              <div className="row" style={{ alignItems: 'flex-start', gap: 10 }}>
                <div className="ico-sq"><FileText size={16} /></div>
                <div style={{ flex: 1 }}>
                  <h2 className="sec-title">Leyendas y notas al pie</h2>
                  <p className="sec-sub">
                    Salen al pie del Excel de {anioSel}. Las líneas con <code>*</code> no se copian a {anioSel + 1}.
                  </p>
                </div>
                <span className="badge b-mut">{anioSel}</span>
              </div>
              <textarea
                rows={5}
                value={anotaciones}
                onChange={(e) => setAnotaciones(e.target.value)}
                style={{ flex: 1, fontFamily: 'ui-monospace, Consolas, monospace', fontSize: 12 }}
                placeholder={`C= CARGO\nP= PRECEPTOR\n* Observación de ${anioSel}…`}
              />
              <div className="row" style={{ paddingTop: 8, borderTop: '1px solid var(--border-soft)' }}>
                <button className="btn btn-primary btn-sm" onClick={handleGuardarMetadatos}>
                  Guardar leyendas
                </button>
                <span className="text-11">Las celdas de la tabla ya se guardan solas al editar.</span>
              </div>
            </div>

            <div className="stack-md">
              <div className="card stack-sm">
                <div className="row" style={{ alignItems: 'flex-start', gap: 10 }}>
                  <div className="ico-sq"><UserPlus size={16} /></div>
                  <div style={{ flex: 1 }}>
                    <h2 className="sec-title">Agregar docente a {anioSel}</h2>
                    <p className="sec-sub">Sumá a alguien de la base que todavía no figura este año.</p>
                  </div>
                  <span className="badge b-mut">{docentesDisponibles.length} disp.</span>
                </div>
                <div className="row">
                  <select
                    value={docAgregarId}
                    onChange={(e) => setDocAgregarId(e.target.value)}
                    style={{ flex: 1 }}
                  >
                    <option value="">Elegí un docente…</option>
                    {docentesDisponibles.map((d) => (
                      <option key={d.id} value={d.id}>
                        {d.apellido}, {d.nombre}
                      </option>
                    ))}
                  </select>
                  <button className="btn btn-primary btn-sm" disabled={!docAgregarId} onClick={handleAgregarDoc}>
                    <Plus size={14} /> Agregar
                  </button>
                </div>
              </div>

              <details className="collap">
                <summary>
                  <div className="row" style={{ gap: 10 }}>
                    <div className="ico-sq warn"><Eraser size={16} /></div>
                    <div>
                      <strong style={{ display: 'block', fontSize: 13.5 }}>Vaciar o eliminar planilla {anioSel}</strong>
                      <span className="sub">Limpiar horas cargadas o borrar por completo el año {anioSel}</span>
                    </div>
                  </div>
                  <span className="sub">▾</span>
                </summary>
                <div className="cbody stack-md">
                  <div className="stack-sm">
                    <div className="banner banner-warn">
                      <strong>Vaciar horas:</strong> borra las horas y notas de <strong>{anioSel}</strong> conservando la lista de docentes y los totales de {anioSel - 1}.
                    </div>
                    <div>
                      <button type="button" className="btn btn-sm" onClick={handleVaciarHorasAnio}>
                        <Eraser size={14} /> Vaciar horas y notas de {anioSel}
                      </button>
                    </div>
                  </div>

                  <div className="stack-sm" style={{ paddingTop: 10, borderTop: '1px solid var(--border-soft)' }}>
                    <div className="banner banner-err">
                      <strong>Eliminar planilla {anioSel}:</strong> borra por completo el año {anioSel} y todas sus filas (los docentes y los demás años quedan intactos). Luego podés volver a crear {anioSel} desde cero.
                    </div>
                    <label className="check-inline">
                      <input
                        type="checkbox"
                        checked={eliminarCheck}
                        onChange={(e) => setEliminarCheck(e.target.checked)}
                      />
                      Confirmo que quiero eliminar la planilla de Horas Planta {anioSel}
                    </label>
                    <div>
                      <button
                        type="button"
                        className="btn btn-sm btn-danger"
                        disabled={!eliminarCheck}
                        onClick={handleEliminarPlanillaAnio}
                      >
                        <Trash2 size={14} /> Eliminar planilla {anioSel}
                      </button>
                    </div>
                  </div>
                </div>
              </details>

              <details className="collap">
                <summary>
                  <div className="row" style={{ gap: 10 }}>
                    <div className="ico-sq"><Upload size={16} /></div>
                    <div>
                      <strong style={{ display: 'block', fontSize: 13.5 }}>Volver a cargar {anioSel} desde Excel</strong>
                      <span className="sub">Reemplazar filas importando un .xlsx</span>
                    </div>
                  </div>
                  <span className="sub">▾</span>
                </summary>
                <div className="cbody stack-sm">
                  <div className="banner banner-warn">
                    Reemplaza todas las filas y totales de <strong>{anioSel}</strong> por la hoja del Excel subido.
                  </div>
                  <label className="check-inline">
                    <input
                      type="checkbox"
                      checked={reemplazarCheck}
                      onChange={(e) => setReemplazarCheck(e.target.checked)}
                    />
                    Entiendo que se reemplaza lo cargado en {anioSel}
                  </label>
                  <input
                    type="file"
                    accept=".xlsx"
                    disabled={importando || !reemplazarCheck}
                    onChange={(e) => handleImportarExcel(e.target.files?.[0], true)}
                  />
                </div>
              </details>
            </div>
          </div>

          {sinFichaLista.length > 0 && (
            <div className="card p-0 sin-ficha-card">
              <div className="sin-ficha-head">
                <div className="row" style={{ gap: 10 }}>
                  <div className="ico-sq warn"><AlertTriangle size={16} /></div>
                  <div>
                    <h2 className="sec-title">Filas sin ficha vinculada ({sinFichaLista.length})</h2>
                    <p className="sec-sub">
                      Nunca se descartan filas de liquidación. Vinculala a un docente existente o creá su ficha en 1 clic.
                    </p>
                  </div>
                </div>
                <span className="badge b-warn">{sinFichaLista.length} pendiente(s)</span>
              </div>
              <div className="stack-sm" style={{ padding: '12px 18px' }}>
                {sinFichaLista.map((f) => (
                  <div key={f.id} className="sin-ficha-row">
                    <div>
                      <strong>{f.nombre}</strong>{' '}
                      <span className="sub">· Total: {f.total || '0'} hs</span>
                    </div>
                    <div className="row" style={{ gap: 6 }}>
                      <select
                        value={vincularSel[f.id] || ''}
                        onChange={(e) => setVincularSel((p) => ({ ...p, [f.id]: e.target.value }))}
                        style={{ width: 220, padding: '5px 8px', fontSize: 12 }}
                      >
                        <option value="">Vincular con…</option>
                        {docentesDisponibles.map((d) => (
                          <option key={d.id} value={d.id}>
                            {d.apellido}, {d.nombre}
                          </option>
                        ))}
                      </select>
                      <button
                        className="btn btn-sm"
                        disabled={!vincularSel[f.id]}
                        onClick={() => handleVincular(f.id)}
                      >
                        Vincular
                      </button>
                    </div>
                    <button className="btn btn-sm btn-primary" onClick={() => handleCrearFichaDesdeFila(f)}>
                      + Crear ficha
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}
