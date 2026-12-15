import { useMemo, useState } from 'react';
import { Download, FileText, Plus, Search } from 'lucide-react';
import { descargarBlob, generarListaAnioXlsx } from '../lib/documentos';
import { ESTADOS_INFO, conFechaPendiente, formatearDni, sinTildes } from '../lib/historial';
import type { DocenteRow, InstitucionRow, PeriodoRow } from '../types';

interface DocentesViewProps {
  docentes: DocenteRow[];
  periodos: PeriodoRow[];
  instituciones: InstitucionRow[];
  onAbrirFicha: (id: number, visiblesIds: number[]) => void;
  onNuevoDocente: () => void;
  onIrConstancia: (docenteId: number) => void;
  onToast: (msg: string, isError?: boolean) => void;
}

export function DocentesView(props: DocentesViewProps) {
  const [busqueda, setBusqueda] = useState('');
  const [estadoFiltro, setEstadoFiltro] = useState('');
  const [alertaFiltro, setAlertaFiltro] = useState('');

  const instMap = useMemo(
    () => new Map(props.instituciones.map((i) => [i.id, i.escuela || `Escuela ${i.diegep}`])),
    [props.instituciones]
  );

  const pendientesSet = useMemo(() => conFechaPendiente(props.periodos), [props.periodos]);

  const kpi = useMemo(() => {
    let activos = 0, jubilados = 0, licencias = 0, bajas = 0, fallecidos = 0;
    let sinDni = 0, sinEscuela = 0;
    for (const d of props.docentes) {
      if (d.estado === 'activo') activos++;
      else if (d.estado === 'jubilado') jubilados++;
      else if (d.estado === 'licencia') licencias++;
      else if (d.estado === 'baja') bajas++;
      else if (d.estado === 'fallecido') fallecidos++;

      if (d.estado !== 'baja' && d.estado !== 'fallecido') {
        if (!d.dni) sinDni++;
        if (!d.institucion_id) sinEscuela++;
      }
    }
    return {
      total: props.docentes.length,
      enActividad: activos + jubilados + licencias,
      activos,
      jubilados,
      licencias,
      bajas,
      fallecidos,
      sinDni,
      sinEscuela,
      pendientes: pendientesSet.size,
    };
  }, [props.docentes, pendientesSet]);

  const filtrados = useMemo(() => {
    const q = sinTildes(busqueda).trim();
    return props.docentes
      .filter((d) => {
        if (alertaFiltro === 'sin_dni') {
          if (d.dni || d.estado === 'baja' || d.estado === 'fallecido') return false;
        } else if (alertaFiltro === 'pendiente') {
          if (!pendientesSet.has(d.id)) return false;
        } else if (alertaFiltro === 'sin_escuela') {
          if (d.institucion_id || d.estado === 'baja' || d.estado === 'fallecido') return false;
        } else {
          if (!estadoFiltro && (d.estado === 'baja' || d.estado === 'fallecido')) return false;
          if (estadoFiltro && estadoFiltro !== 'todos' && d.estado !== estadoFiltro) return false;
        }
        if (q) {
          const hay = sinTildes(`${d.apellido} ${d.nombre} ${d.dni || ''} ${d.cohorte} ${d.cargo}`);
          if (!q.split(/\s+/).every((p) => hay.includes(p))) return false;
        }
        return true;
      })
      .sort((a, b) =>
        sinTildes(`${a.apellido} ${a.nombre}`).localeCompare(sinTildes(`${b.apellido} ${b.nombre}`))
      );
  }, [props.docentes, busqueda, estadoFiltro, alertaFiltro, pendientesSet]);

  const visiblesIds = useMemo(() => filtrados.map((d) => d.id), [filtrados]);

  async function handleExportar() {
    try {
      const blob = await generarListaAnioXlsx(filtrados, new Date().getFullYear());
      descargarBlob(blob, `Docentes_${new Date().toISOString().slice(0, 10)}.xlsx`);
      props.onToast(`Exportados ${filtrados.length} docentes a Excel`);
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'Error exportando', true);
    }
  }

  return (
    <div className="page-stack">
      <div className="page-head">
        <div>
          <h1 className="page-title">Docentes</h1>
          <p className="page-sub">
            Registro histórico único. Hacé clic en cualquier docente para abrir su <strong>Ficha 360°</strong> con navegación <code>‹ X de Y ›</code> sin perder tus filtros.
          </p>
        </div>
        <div className="row">
          <button className="btn" onClick={handleExportar}>
            <Download size={15} /> Exportar Excel
          </button>
          <button className="btn btn-primary" onClick={props.onNuevoDocente}>
            <Plus size={15} /> Nuevo docente
          </button>
        </div>
      </div>

      <div className="kpi-grid">
        <button
          className={`kpi-card k-ok ${!estadoFiltro && !alertaFiltro ? 'active' : ''}`}
          onClick={() => { setEstadoFiltro(''); setAlertaFiltro(''); }}
        >
          <div className="kpi-lbl">En actividad hoy</div>
          <div className="kpi-val tabular">{kpi.enActividad}</div>
          <div className="kpi-sub">
            {kpi.activos} activos{kpi.jubilados ? ` · ${kpi.jubilados} jub.` : ''}{kpi.licencias ? ` · ${kpi.licencias} lic.` : ''}
          </div>
        </button>

        <button
          className={`kpi-card k-pri ${estadoFiltro === 'baja' ? 'active' : ''}`}
          onClick={() => { setEstadoFiltro((v) => (v === 'baja' ? '' : 'baja')); setAlertaFiltro(''); }}
        >
          <div className="kpi-lbl">Histórico total · Ver bajas</div>
          <div className="kpi-val tabular">{kpi.total}</div>
          <div className="kpi-sub">
            {kpi.bajas} baja(s){kpi.fallecidos ? ` · ${kpi.fallecidos} fallec.` : ''} (clic para filtrar)
          </div>
        </button>

        <button
          className={`kpi-card ${kpi.sinDni ? 'k-warn' : 'k-ok'} ${alertaFiltro === 'sin_dni' ? 'active' : ''}`}
          onClick={() => { setAlertaFiltro((v) => (v === 'sin_dni' ? '' : 'sin_dni')); setEstadoFiltro(''); }}
        >
          <div className="kpi-lbl">Sin DNI cargado</div>
          <div className="kpi-val tabular" style={{ color: kpi.sinDni ? 'var(--warning)' : 'var(--success)' }}>
            {kpi.sinDni}
          </div>
          <div className="kpi-sub">{kpi.sinDni ? 'Completalos seguidos con ‹ ›' : 'Todos con DNI'}</div>
        </button>

        <button
          className={`kpi-card ${kpi.pendientes ? 'k-err' : 'k-ok'} ${alertaFiltro === 'pendiente' ? 'active' : ''}`}
          onClick={() => { setAlertaFiltro((v) => (v === 'pendiente' ? '' : 'pendiente')); setEstadoFiltro(''); }}
        >
          <div className="kpi-lbl">Fechas pendientes</div>
          <div className="kpi-val tabular" style={{ color: kpi.pendientes ? 'var(--error)' : 'var(--success)' }}>
            {kpi.pendientes}
          </div>
          <div className="kpi-sub">{kpi.pendientes ? 'Cambios de estado sin fecha' : 'Historial completo'}</div>
        </button>
      </div>

      <div className="card stack-md">
        <div className="row">
          <div className="search-wrap">
            <span className="s-ico"><Search size={15} /></span>
            <input
              type="search"
              placeholder="Buscá por apellido, nombre, DNI, cargo o cohorte…"
              value={busqueda}
              onChange={(e) => setBusqueda(e.target.value)}
            />
          </div>
          <span className="sub tabular">Mostrando {filtrados.length} de {props.docentes.length}</span>
        </div>

        <div className="row" style={{ gap: 6 }}>
          <button className={`chip ${!estadoFiltro && !alertaFiltro ? 'on' : ''}`} onClick={() => { setEstadoFiltro(''); setAlertaFiltro(''); }}>
            En actividad ({kpi.enActividad})
          </button>
          <button className={`chip ${estadoFiltro === 'activo' ? 'on' : ''}`} onClick={() => { setEstadoFiltro('activo'); setAlertaFiltro(''); }}>
            Activos ({kpi.activos})
          </button>
          <button className={`chip ${estadoFiltro === 'jubilado' ? 'on' : ''}`} onClick={() => { setEstadoFiltro('jubilado'); setAlertaFiltro(''); }}>
            Jubilados ({kpi.jubilados})
          </button>
          <button className={`chip ${estadoFiltro === 'licencia' ? 'on' : ''}`} onClick={() => { setEstadoFiltro('licencia'); setAlertaFiltro(''); }}>
            En licencia ({kpi.licencias})
          </button>
          <button className={`chip ${estadoFiltro === 'baja' ? 'on' : ''}`} onClick={() => { setEstadoFiltro('baja'); setAlertaFiltro(''); }}>
            Bajas ({kpi.bajas})
          </button>
          <button className={`chip ${estadoFiltro === 'todos' ? 'on' : ''}`} onClick={() => { setEstadoFiltro('todos'); setAlertaFiltro(''); }}>
            Todos ({kpi.total})
          </button>
          {kpi.sinDni > 0 && (
            <button className={`chip ${alertaFiltro === 'sin_dni' ? 'on' : ''}`} onClick={() => { setAlertaFiltro(alertaFiltro === 'sin_dni' ? '' : 'sin_dni'); setEstadoFiltro(''); }}>
              Sin DNI ({kpi.sinDni})
            </button>
          )}
          {kpi.sinEscuela > 0 && (
            <button className={`chip ${alertaFiltro === 'sin_escuela' ? 'on' : ''}`} onClick={() => { setAlertaFiltro(alertaFiltro === 'sin_escuela' ? '' : 'sin_escuela'); setEstadoFiltro(''); }}>
              Sin escuela ({kpi.sinEscuela})
            </button>
          )}
          {(busqueda || estadoFiltro || alertaFiltro) && (
            <button className="chip clear" onClick={() => { setBusqueda(''); setEstadoFiltro(''); setAlertaFiltro(''); }}>
              ✕ Quitar filtro
            </button>
          )}
        </div>

        <div className="table-wrap">
          {filtrados.length === 0 ? (
            <div style={{ textAlign: 'center', padding: 34 }} className="sub">
              {props.docentes.length === 0
                ? 'Todavía no hay docentes cargados. Agregá el primero con «Nuevo docente» o corré el migrador desde docentes.db.'
                : 'Ningún docente coincide con ese filtro.'}
            </div>
          ) : (
            <table className="data-table">
              <thead>
                <tr>
                  <th>Docente</th>
                  <th>DNI</th>
                  <th>Escuela</th>
                  <th>Cohorte / Cargo</th>
                  <th>Estado</th>
                  <th style={{ textAlign: 'right' }}>Acciones</th>
                </tr>
              </thead>
              <tbody>
                {filtrados.map((d) => {
                  const ini = ((d.apellido[0] || '') + (d.nombre[0] || '')).toUpperCase();
                  const esc = d.institucion_id ? instMap.get(d.institucion_id) : '';
                  const est = ESTADOS_INFO[d.estado];
                  return (
                    <tr
                      key={d.id}
                      className="clickable"
                      onClick={() => props.onAbrirFicha(d.id, visiblesIds)}
                    >
                      <td>
                        <div className="row" style={{ gap: 9 }}>
                          <div className="doc-avatar">{ini}</div>
                          <div>
                            <strong>{d.apellido}, {d.nombre}</strong>
                            {d.email && <div className="text-11">{d.email}</div>}
                          </div>
                        </div>
                      </td>
                      <td className="tabular" style={{ whiteSpace: 'nowrap' }}>
                        {d.dni ? formatearDni(d.dni) : <span className="badge b-warn">Sin DNI</span>}
                      </td>
                      <td className="sub">{esc || <em>Sin asignar</em>}</td>
                      <td>
                        <div style={{ fontSize: 12.5 }}>{d.cargo || '—'}</div>
                        <div className="text-11">{[d.cohorte, d.turno].filter(Boolean).join(' · ')}</div>
                      </td>
                      <td>
                        <span className={`badge ${est.badge}`}>{est.label}</span>
                        {pendientesSet.has(d.id) && (
                          <span className="badge b-warn" style={{ marginLeft: 5 }}>Fecha pend.</span>
                        )}
                      </td>
                      <td style={{ textAlign: 'right' }} onClick={(e) => e.stopPropagation()}>
                        <div className="row row-quick" style={{ justifyContent: 'flex-end', gap: 5 }}>
                          <button
                            className="btn btn-sm"
                            onClick={() => props.onAbrirFicha(d.id, visiblesIds)}
                          >
                            Ficha
                          </button>
                          <button
                            className="btn btn-sm"
                            onClick={() => props.onIrConstancia(d.id)}
                          >
                            <FileText size={13} /> Constancia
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
      </div>
    </div>
  );
}
