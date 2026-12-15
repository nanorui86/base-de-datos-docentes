import { useEffect, useMemo, useState } from 'react';
import { Calendar, Download, Plus, RefreshCw } from 'lucide-react';
import { consultarFeriadosArgentina } from '../lib/api';
import {
  descargarBlob,
  generarLibrosAsistenciaDocx,
  generarListaAnioDocx,
  generarListaAnioXlsx,
} from '../lib/documentos';
import { ESTADOS_INFO, activosEn, formatearDni, sinTildes } from '../lib/historial';
import type { DocenteRow, FeriadoItem, InstitucionRow, PeriodoRow } from '../types';

interface AnioLibrosViewProps {
  docentes: DocenteRow[];
  periodos: PeriodoRow[];
  instituciones: InstitucionRow[];
  preselectDocenteId?: number | null;
  onClearPreselect?: () => void;
  onAbrirDocente: (id: number) => void;
  onToast: (msg: string, isError?: boolean) => void;
}

export function AnioLibrosView(props: AnioLibrosViewProps) {
  const [anio, setAnio] = useState(new Date().getFullYear());
  const [incJub, setIncJub] = useState(true);
  const [incLic, setIncLic] = useState(true);
  const [filtro, setFiltro] = useState('');
  const [seleccionados, setSeleccionados] = useState<Set<number>>(new Set());

  // Libros y feriados (ArgentinaDatos API)
  const [combinado, setCombinado] = useState(true);
  const [tacharEnero, setTacharEnero] = useState(true);
  const [incEscolares, setIncEscolares] = useState(true);
  const [instForzadaId, setInstForzadaId] = useState('');
  const [feriados, setFeriados] = useState<FeriadoItem[]>([]);
  const [cargandoFer, setCargandoFer] = useState(false);
  const [generando, setGenerando] = useState(false);

  const todasVig = useMemo(
    () => activosEn(props.docentes, props.periodos, anio, { excluirBajas: anio >= new Date().getFullYear() }),
    [props.docentes, props.periodos, anio]
  );

  const filas = useMemo(
    () =>
      activosEn(props.docentes, props.periodos, anio, {
        excluirBajas: anio >= new Date().getFullYear(),
        incluirJubilados: incJub,
        incluirLicencias: incLic,
      }),
    [props.docentes, props.periodos, anio, incJub, incLic]
  );

  const visibles = useMemo(() => {
    const q = sinTildes(filtro).trim();
    if (!q) return filas;
    return filas.filter((d) => sinTildes(`${d.apellido} ${d.nombre} ${d.dni || ''}`).includes(q));
  }, [filas, filtro]);

  useEffect(() => {
    if (props.preselectDocenteId) {
      setSeleccionados(new Set([props.preselectDocenteId]));
      props.onClearPreselect?.();
    }
  }, [props.preselectDocenteId]);

  // Traer feriados automáticamente desde ArgentinaDatos al cambiar de año
  async function cargarFeriados(silencioso = false) {
    setCargandoFer(true);
    try {
      const lista = await consultarFeriadosArgentina(anio, incEscolares);
      setFeriados(lista);
      if (!silencioso) {
        props.onToast(`Se cargaron ${lista.length} feriados de ${anio} desde ArgentinaDatos`);
      }
    } catch (err) {
      if (!silencioso) {
        props.onToast(err instanceof Error ? err.message : 'No se pudieron traer los feriados', true);
      }
    } finally {
      setCargandoFer(false);
    }
  }

  useEffect(() => {
    cargarFeriados(true);
  }, [anio, incEscolares]);

  const feriadosVisibles = useMemo(() => {
    return feriados.filter((f) => !(tacharEnero && f.fecha.slice(5, 7) === '01'));
  }, [feriados, tacharEnero]);

  function toggleOne(id: number) {
    setSeleccionados((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  function agregarFeriadoManual() {
    const raw = window.prompt(`Agregar feriado o asueto en ${anio} (formato DD/MM, ej: 10/07):`, '');
    if (!raw) return;
    const m = raw.trim().match(/^(\d{1,2})\/(\d{1,2})$/);
    if (!m) {
      props.onToast('Usá el formato DD/MM (por ejemplo 10/07).', true);
      return;
    }
    const iso = `${anio}-${m[2].padStart(2, '0')}-${m[1].padStart(2, '0')}`;
    if (feriados.some((x) => x.fecha === iso)) return;
    setFeriados((prev) =>
      [...prev, { fecha: iso, nombre: 'Asueto / fecha escolar', tipo: 'manual' }].sort((a, b) =>
        a.fecha.localeCompare(b.fecha)
      )
    );
  }

  async function handleGenerarLibros() {
    const elegidos = filas.filter((d) => seleccionados.has(d.id));
    if (!elegidos.length) {
      props.onToast('Elegí al menos un docente de la lista.', true);
      return;
    }
    setGenerando(true);
    try {
      const instMap = new Map(props.instituciones.map((i) => [i.id, i]));
      const instForzada = instForzadaId ? instMap.get(Number(instForzadaId)) || null : null;
      const ferMmDd = feriadosVisibles.map((f) => f.fecha.slice(5, 10));
      const { blob, nombre } = await generarLibrosAsistenciaDocx({
        docentes: elegidos,
        institucionesById: instMap,
        institucionForzada: instForzada,
        anio,
        tacharEnero,
        feriadosMmDd: ferMmDd,
        combinado,
      });
      descargarBlob(blob, nombre);
      props.onToast(`Listo: ${nombre}`);
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'Error generando libros', true);
    } finally {
      setGenerando(false);
    }
  }

  const nJub = todasVig.filter((d) => d.estado === 'jubilado').length;
  const nLic = todasVig.filter((d) => d.estado === 'licencia').length;

  return (
    <div className="page-stack">
      <div className="page-head">
        <div>
          <h1 className="page-title">Lista de personal {anio} y Libros de asistencia</h1>
          <p className="page-sub">
            Calculada automáticamente desde los períodos ({filas.length} docente(s)). Feriados traídos en vivo desde <strong>ArgentinaDatos API</strong>.
          </p>
        </div>
        <div className="row" style={{ gap: 6 }}>
          <button className="btn btn-sm" onClick={() => setAnio((a) => a - 1)}>‹ {anio - 1}</button>
          <span className="badge b-pri tabular" style={{ fontSize: 13, padding: '5px 12px' }}>{anio}</span>
          <button className="btn btn-sm" onClick={() => setAnio((a) => a + 1)}>{anio + 1} ›</button>
        </div>
      </div>

      {/* Descargas de la lista completa */}
      <div className="card p-sm row" style={{ justifyContent: 'space-between' }}>
        <div className="row" style={{ gap: 14 }}>
          <strong className="sub">Incluir en lista y descargas:</strong>
          <label className="check-inline">
            <input type="checkbox" checked={incJub} onChange={(e) => setIncJub(e.target.checked)} />
            Jubilados ({nJub})
          </label>
          <label className="check-inline">
            <input type="checkbox" checked={incLic} onChange={(e) => setIncLic(e.target.checked)} />
            En licencia ({nLic})
          </label>
        </div>
        <div className="row">
          <button
            className="btn btn-sm"
            onClick={async () => {
              const b = await generarListaAnioDocx(filas, anio, false);
              descargarBlob(b, `Lista de personal ${anio}.docx`);
            }}
          >
            <Download size={13} /> Lista oficial (.docx)
          </button>
          <button
            className="btn btn-sm"
            onClick={async () => {
              const b = await generarListaAnioDocx(filas, anio, true);
              descargarBlob(b, `Lista con DNI ${anio}.docx`);
            }}
          >
            Tabla con DNI (.docx)
          </button>
          <button
            className="btn btn-sm btn-primary"
            onClick={async () => {
              const b = await generarListaAnioXlsx(filas, anio);
              descargarBlob(b, `Lista de personal ${anio}.xlsx`);
            }}
          >
            Excel (.xlsx)
          </button>
        </div>
      </div>

      <div className="split-main-side">
        {/* Paso 1: Elegir docentes */}
        <div className="card p-0">
          <div style={{ padding: '12px 16px', borderBottom: '1px solid var(--border)' }} className="stack-sm">
            <div className="row" style={{ justifyContent: 'space-between' }}>
              <div className="row">
                <span className="step-num">1</span>
                <h2 className="sec-title">Elegí los docentes para los libros</h2>
              </div>
              <span className="badge b-pri tabular">{seleccionados.size} elegido(s)</span>
            </div>
            <div className="row">
              <input
                type="search"
                placeholder="Filtrar por apellido, nombre o DNI…"
                value={filtro}
                onChange={(e) => setFiltro(e.target.value)}
                style={{ flex: 1 }}
              />
              <button
                className="btn btn-sm"
                onClick={() => setSeleccionados(new Set(visibles.map((d) => d.id)))}
              >
                Todos ({visibles.length})
              </button>
              <button
                className="btn btn-sm"
                disabled={!seleccionados.size}
                onClick={() => setSeleccionados(new Set())}
              >
                Limpiar
              </button>
            </div>
          </div>

          <div className="table-wrap" style={{ maxHeight: 480, overflowY: 'auto' }}>
            <table className="data-table">
              <thead>
                <tr>
                  <th style={{ width: 38 }} />
                  <th>Apellido y nombre</th>
                  <th>DNI</th>
                  <th>Cohorte</th>
                </tr>
              </thead>
              <tbody>
                {visibles.map((d) => (
                  <tr key={d.id} className="clickable" onClick={() => toggleOne(d.id)}>
                    <td style={{ textAlign: 'center' }} onClick={(e) => e.stopPropagation()}>
                      <input
                        type="checkbox"
                        checked={seleccionados.has(d.id)}
                        onChange={() => toggleOne(d.id)}
                      />
                    </td>
                    <td>
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          props.onAbrirDocente(d.id);
                        }}
                        style={{
                          border: 0, background: 'transparent', padding: 0, font: 'inherit',
                          fontWeight: 600, color: 'var(--fg)', cursor: 'pointer',
                        }}
                      >
                        {d.apellido}, {d.nombre}
                      </button>{' '}
                      {d.estado !== 'activo' && (
                        <span className={`badge ${ESTADOS_INFO[d.estado].badge}`}>
                          {ESTADOS_INFO[d.estado].label}
                        </span>
                      )}
                    </td>
                    <td className="tabular">
                      {d.dni ? formatearDni(d.dni) : <span className="badge b-warn">Sin DNI</span>}
                    </td>
                    <td className="sub">{d.cohorte || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {/* Paso 2: Calendario y feriados de ArgentinaDatos */}
        <div className="card stack-md">
          <div className="row">
            <span className="step-num">2</span>
            <h2 className="sec-title">Libros de asistencia {anio}</h2>
          </div>
          <p className="sub" style={{ margin: 0 }}>
            Tacha automáticamente sábados, domingos, días inexistentes del mes (bisiestos incluidos), enero y todos los feriados abajo con diagonal nativa de Word (<code>/</code>).
          </p>

          <div>
            <label>Modo de descarga</label>
            <select
              value={combinado ? 'comb' : 'zip'}
              onChange={(e) => setCombinado(e.target.value === 'comb')}
            >
              <option value="comb">Un solo Word combinado (.docx) — imprimir todo junto</option>
              <option value="zip">Un Word por docente (.zip)</option>
            </select>
          </div>

          <div>
            <label>Escuela del encabezado</label>
            <select value={instForzadaId} onChange={(e) => setInstForzadaId(e.target.value)}>
              <option value="">La escuela asignada en la ficha de cada docente</option>
              {props.instituciones.map((s) => (
                <option key={s.id} value={s.id}>
                  Forzar: {s.escuela} {s.diegep ? `(DIEGEP ${s.diegep})` : ''}
                </option>
              ))}
            </select>
          </div>

          <div className="stack-sm">
            <label className="check-inline">
              <input
                type="checkbox"
                checked={tacharEnero}
                onChange={(e) => setTacharEnero(e.target.checked)}
              />
              Tachar enero completo (receso)
            </label>
            <label className="check-inline">
              <input
                type="checkbox"
                checked={incEscolares}
                onChange={(e) => setIncEscolares(e.target.checked)}
              />
              Incluir Día del Maestro (11/09) y del Estudiante (21/09)
            </label>
          </div>

          <div>
            <div className="row" style={{ justifyContent: 'space-between', marginBottom: 6 }}>
              <label style={{ margin: 0 }}>
                <Calendar size={13} style={{ verticalAlign: 'middle', marginRight: 4 }} />
                Feriados {anio} ({feriadosVisibles.length})
              </label>
              <button
                type="button"
                className="btn btn-sm"
                disabled={cargandoFer}
                onClick={() => cargarFeriados(false)}
              >
                <RefreshCw size={12} className={cargandoFer ? 'spin' : ''} /> Traer de ArgentinaDatos
              </button>
            </div>
            <div className="row" style={{ gap: 5 }}>
              {feriadosVisibles.map((f) => {
                const ddmm = `${f.fecha.slice(8, 10)}/${f.fecha.slice(5, 7)}`;
                return (
                  <span key={f.fecha} className="fer-chip tabular" title={`${f.nombre} (${f.tipo})`}>
                    {ddmm}
                    <button
                      type="button"
                      onClick={() => setFeriados((prev) => prev.filter((x) => x.fecha !== f.fecha))}
                      title={`Quitar ${ddmm} (${f.nombre})`}
                    >
                      ×
                    </button>
                  </span>
                );
              })}
              <button
                type="button"
                className="chip"
                style={{ padding: '2px 9px', fontSize: 11.5 }}
                onClick={agregarFeriadoManual}
              >
                <Plus size={12} /> Agregar fecha
              </button>
            </div>
          </div>

          <button
            className="btn btn-primary"
            style={{ width: '100%' }}
            disabled={generando || seleccionados.size === 0}
            onClick={handleGenerarLibros}
          >
            {generando
              ? 'Generando libros (.docx)…'
              : `Generar y descargar ${seleccionados.size || ''} libro(s) (.docx)`}
          </button>
        </div>
      </div>
    </div>
  );
}
