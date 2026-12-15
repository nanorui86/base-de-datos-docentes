import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { AlertTriangle, ChevronLeft, ChevronRight, FileText, Trash2, X } from 'lucide-react';
import {
  actualizarDocente,
  cambiarEstadoDocente,
  completarFechaPendiente,
  crearDocente,
  eliminarDocenteSeguro,
  eliminarPeriodo,
  unificarDocentesRPC,
} from '../lib/api';
import {
  ESTADOS_INFO,
  candidatosUnificacion,
  detectarDuplicadosPeriodos,
  formatearDni,
  formatearFecha,
} from '../lib/historial';
import { computarFilasAnio } from '../lib/horas';
import type {
  AsistenciaRow,
  CampoExtraRow,
  DocenteRow,
  EstadoDocente,
  HsAnioRow,
  HsFilaRow,
  InstitucionRow,
  PeriodoRow,
  ValorExtraRow,
} from '../types';

interface DocenteDrawerProps {
  docente: DocenteRow | null; // null = alta de nuevo docente
  visiblesIds: number[];
  todosDocentes: DocenteRow[];
  instituciones: InstitucionRow[];
  periodos: PeriodoRow[];
  camposExtra: CampoExtraRow[];
  valoresExtra: ValorExtraRow[];
  asistencias: AsistenciaRow[];
  hsAnios: HsAnioRow[];
  hsFilas: HsFilaRow[];
  userEmail: string;
  onSelectDocente: (id: number) => void;
  onIrConstancia: (docenteId: number) => void;
  onIrLibro: (docenteId: number) => void;
  onClose: () => void;
  onRefresh: () => Promise<void>;
  onToast: (msg: string, isError?: boolean) => void;
}

export function DocenteDrawer(props: DocenteDrawerProps) {
  const esNuevo = !props.docente;
  const [tab, setTab] = useState<'datos' | 'periodos' | 'horas' | 'dup'>('datos');
  const [saving, setSaving] = useState(false);

  // Campos del formulario
  const [apellido, setApellido] = useState('');
  const [nombre, setNombre] = useState('');
  const [tratamiento, setTratamiento] = useState('');
  const [dni, setDni] = useState('');
  const [instId, setInstId] = useState('');
  const [cohorte, setCohorte] = useState('');
  const [cargo, setCargo] = useState('');
  const [turno, setTurno] = useState('');
  const [email, setEmail] = useState('');
  const [telefono, setTelefono] = useState('');
  const [telefono2, setTelefono2] = useState('');
  const [fechaNac, setFechaNac] = useState('');
  const [fechaIng, setFechaIng] = useState('');
  const [obs, setObs] = useState('');
  const [extras, setExtras] = useState<Record<number, string>>({});

  // Cambio de estado
  const [nuevoEstado, setNuevoEstado] = useState<EstadoDocente>('activo');
  const [fechaEstado, setFechaEstado] = useState('');
  const [motivoEstado, setMotivoEstado] = useState('');
  const [enListasNuevo, setEnListasNuevo] = useState(true);
  const [fechaPendVal, setFechaPendVal] = useState('');

  // Unificar duplicado
  const [dupSelId, setDupSelId] = useState('');

  useEffect(() => {
    const d = props.docente;
    if (!d) {
      setTab('datos');
      setApellido(''); setNombre(''); setTratamiento(''); setDni('');
      setInstId(props.instituciones[0] ? String(props.instituciones[0].id) : '');
      setCohorte(''); setCargo(''); setTurno(''); setEmail('');
      setTelefono(''); setTelefono2(''); setFechaNac(''); setFechaIng(''); setObs('');
      setExtras({});
      return;
    }
    setApellido(d.apellido);
    setNombre(d.nombre);
    setTratamiento(d.tratamiento || '');
    setDni(d.dni ? formatearDni(d.dni) : '');
    setInstId(d.institucion_id ? String(d.institucion_id) : '');
    setCohorte(d.cohorte || '');
    setCargo(d.cargo || '');
    setTurno(d.turno || '');
    setEmail(d.email || '');
    setTelefono(d.telefono || '');
    setTelefono2(d.telefono2 || '');
    setFechaNac(d.fecha_nacimiento || '');
    setFechaIng(d.fecha_ingreso || '');
    setObs(d.observaciones || '');
    setNuevoEstado(d.estado);
    setEnListasNuevo(d.en_listas);
    setFechaEstado('');
    setMotivoEstado('');
    setFechaPendVal('');
    setDupSelId('');

    const mapEx: Record<number, string> = {};
    for (const v of props.valoresExtra) {
      if (v.docente_id === d.id) mapEx[v.campo_id] = v.valor;
    }
    setExtras(mapEx);
  }, [props.docente, props.valoresExtra, props.instituciones]);

  const idxActual = props.docente ? props.visiblesIds.indexOf(props.docente.id) : -1;

  const periodosDoc = useMemo(() => {
    if (!props.docente) return [];
    return props.periodos
      .filter((p) => p.docente_id === props.docente!.id)
      .sort((a, b) => b.id - a.id);
  }, [props.docente, props.periodos]);

  const dupsPer = useMemo(() => detectarDuplicadosPeriodos(periodosDoc), [periodosDoc]);
  const tieneFechaPendiente = periodosDoc.some((p) => p.hasta_desconocida);

  const candidatosDup = useMemo(() => {
    if (!props.docente) return { coincidenciasFuertes: [], resto: [] };
    return candidatosUnificacion(props.docente, props.todosDocentes);
  }, [props.docente, props.todosDocentes]);

  const horasDocente = useMemo(() => {
    if (!props.docente) return [];
    return [...props.hsAnios]
      .sort((a, b) => b.anio - a.anio)
      .map((a) => {
        const fila = computarFilasAnio(props.hsFilas, a.anio).find(
          (f) => f.docente_id === props.docente!.id
        );
        return fila ? { anio: a.anio, total: fila.total, obs: fila.comparacion } : null;
      })
      .filter((x): x is { anio: number; total: string; obs: string } => Boolean(x));
  }, [props.docente, props.hsAnios, props.hsFilas]);

  const cantAsist = props.docente
    ? props.asistencias.filter((a) => a.docente_id === props.docente!.id).length
    : 0;

  async function guardarDatos(e: FormEvent, irSiguiente = false) {
    e.preventDefault();
    setSaving(true);
    try {
      const payload = {
        apellido: apellido.trim(),
        nombre: nombre.trim(),
        tratamiento: tratamiento.trim(),
        dni: dni.trim() || null,
        institucion_id: instId ? Number(instId) : null,
        cohorte: cohorte.trim(),
        cargo: cargo.trim(),
        turno: turno.trim(),
        email: email.trim(),
        telefono: telefono.trim(),
        telefono2: telefono2.trim(),
        fecha_nacimiento: fechaNac || null,
        fecha_ingreso: fechaIng || null,
        observaciones: obs.trim(),
      };
      if (esNuevo) {
        const creado = await crearDocente(payload, props.userEmail);
        props.onToast(`Docente ${creado.apellido}, ${creado.nombre} creado`);
        await props.onRefresh();
        props.onSelectDocente(creado.id);
      } else {
        await actualizarDocente(props.docente!.id, payload, extras, props.userEmail);
        props.onToast('Ficha guardada en Supabase');
        await props.onRefresh();
        if (irSiguiente && idxActual >= 0 && idxActual < props.visiblesIds.length - 1) {
          props.onSelectDocente(props.visiblesIds[idxActual + 1]);
        }
      }
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'Error guardando ficha', true);
    } finally {
      setSaving(false);
    }
  }

  async function handleCambiarEstado(e: FormEvent) {
    e.preventDefault();
    if (!props.docente) return;
    setSaving(true);
    try {
      await cambiarEstadoDocente({
        docenteId: props.docente.id,
        periodosActuales: periodosDoc,
        estado: nuevoEstado,
        fecha: fechaEstado || null,
        motivo: motivoEstado,
        enListas: enListasNuevo,
        userEmail: props.userEmail,
      });
      props.onToast('Estado actualizado en el historial');
      setFechaEstado('');
      setMotivoEstado('');
      await props.onRefresh();
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'Error cambiando estado', true);
    } finally {
      setSaving(false);
    }
  }

  async function handleCompletarFecha(e: FormEvent) {
    e.preventDefault();
    if (!props.docente || !fechaPendVal) return;
    setSaving(true);
    try {
      await completarFechaPendiente(props.docente.id, periodosDoc, fechaPendVal, props.userEmail);
      props.onToast('Fecha pendiente completada');
      await props.onRefresh();
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'Error completando fecha', true);
    } finally {
      setSaving(false);
    }
  }

  async function handleToggleEnListas() {
    if (!props.docente) return;
    try {
      await actualizarDocente(
        props.docente.id,
        { en_listas: !props.docente.en_listas },
        undefined,
        props.userEmail
      );
      props.onToast(
        props.docente.en_listas
          ? 'Quitado de las listas del año vigente'
          : 'Vuelto a incluir en las listas del año vigente'
      );
      await props.onRefresh();
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'Error', true);
    }
  }

  async function handleQuitarPeriodo(pid: number) {
    if (!props.docente || !window.confirm('¿Quitar este período del historial?')) return;
    try {
      await eliminarPeriodo(props.docente.id, pid, periodosDoc, props.userEmail);
      props.onToast('Período quitado del historial');
      await props.onRefresh();
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'Error quitando período', true);
    }
  }

  async function handleUnificar() {
    if (!props.docente || !dupSelId) return;
    const dupDoc = props.todosDocentes.find((x) => x.id === Number(dupSelId));
    if (
      !window.confirm(
        `¿Unificar "${dupDoc?.apellido}, ${dupDoc?.nombre}" dentro de "${props.docente.apellido}, ${props.docente.nombre}"?\n\nSe conservan todos los períodos, jornadas y Horas Planta. La ficha duplicada se elimina.`
      )
    ) {
      return;
    }
    setSaving(true);
    try {
      await unificarDocentesRPC(props.docente.id, Number(dupSelId));
      props.onToast('Fichas unificadas correctamente');
      setDupSelId('');
      await props.onRefresh();
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'Error unificando fichas', true);
    } finally {
      setSaving(false);
    }
  }

  async function handleEliminarFicha() {
    if (!props.docente) return;
    if (
      !window.confirm(
        `¿Eliminar la ficha de "${props.docente.apellido}, ${props.docente.nombre}"?\n\nSus filas en Horas Planta NO se borran (quedan sin ficha).`
      )
    ) {
      return;
    }
    setSaving(true);
    try {
      await eliminarDocenteSeguro(props.docente.id);
      props.onToast('Ficha eliminada');
      await props.onRefresh();
      props.onClose();
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'Error eliminando ficha', true);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="drawer-bg" onClick={(e) => e.target === e.currentTarget && props.onClose()}>
      <aside className="drawer" role="dialog" aria-modal="true">
        <div className="drawer-head">
          <div style={{ minWidth: 0, flex: 1 }}>
            <h3>{esNuevo ? 'Nuevo docente' : `${props.docente!.apellido}, ${props.docente!.nombre}`}</h3>
            <p>
              {esNuevo
                ? 'Alta en el registro histórico único (el DNI es opcional)'
                : `${props.instituciones.find((i) => i.id === props.docente!.institucion_id)?.escuela || 'Sin escuela'} · ${ESTADOS_INFO[props.docente!.estado].label}`}
            </p>
          </div>
          <div className="row" style={{ gap: 6 }}>
            {!esNuevo && idxActual >= 0 && (
              <>
                <button
                  className="d-nav-btn"
                  disabled={idxActual <= 0}
                  onClick={() => props.onSelectDocente(props.visiblesIds[idxActual - 1])}
                  title="Docente anterior"
                >
                  <ChevronLeft size={14} />
                </button>
                <span className="tabular" style={{ fontSize: 11.5, color: '#94A3B8' }}>
                  {idxActual + 1} / {props.visiblesIds.length}
                </span>
                <button
                  className="d-nav-btn"
                  disabled={idxActual >= props.visiblesIds.length - 1}
                  onClick={() => props.onSelectDocente(props.visiblesIds[idxActual + 1])}
                  title="Siguiente docente"
                >
                  <ChevronRight size={14} />
                </button>
              </>
            )}
            <button className="d-nav-btn" onClick={props.onClose} title="Cerrar (Esc)">
              <X size={15} />
            </button>
          </div>
        </div>

        {!esNuevo && (
          <div className="drawer-tabs">
            <button className={`d-tab ${tab === 'datos' ? 'active' : ''}`} onClick={() => setTab('datos')}>
              Datos
            </button>
            <button className={`d-tab ${tab === 'periodos' ? 'active' : ''}`} onClick={() => setTab('periodos')}>
              Períodos y Estado ({periodosDoc.length})
            </button>
            <button className={`d-tab ${tab === 'horas' ? 'active' : ''}`} onClick={() => setTab('horas')}>
              Horas y Constancias
            </button>
            <button className={`d-tab ${tab === 'dup' ? 'active' : ''}`} onClick={() => setTab('dup')}>
              Duplicados
              {candidatosDup.coincidenciasFuertes.length > 0 && (
                <span className="badge b-warn" style={{ marginLeft: 6 }}>
                  {candidatosDup.coincidenciasFuertes.length}
                </span>
              )}
            </button>
          </div>
        )}

        <div className="drawer-body">
          {!esNuevo && tieneFechaPendiente && (
            <form onSubmit={handleCompletarFecha} className="banner banner-warn stack-sm">
              <strong>Falta cargar la fecha del último cambio de estado</strong>
              <div className="row">
                <input
                  type="date"
                  required
                  value={fechaPendVal}
                  onChange={(e) => setFechaPendVal(e.target.value)}
                  style={{ flex: 1, background: 'var(--card)' }}
                />
                <button type="submit" className="btn btn-primary btn-sm" disabled={saving}>
                  Guardar fecha
                </button>
              </div>
            </form>
          )}

          {tab === 'datos' && (
            <form onSubmit={(e) => guardarDatos(e, false)} className="card stack-md">
              <div className="form-2">
                <div>
                  <label>Apellido *</label>
                  <input type="text" required value={apellido} onChange={(e) => setApellido(e.target.value)} />
                </div>
                <div>
                  <label>Nombre *</label>
                  <input type="text" required value={nombre} onChange={(e) => setNombre(e.target.value)} />
                </div>
                <div>
                  <label>DNI (opcional)</label>
                  <input
                    type="text"
                    value={dni}
                    onChange={(e) => setDni(e.target.value)}
                    placeholder="Ej.: 28.451.902"
                  />
                </div>
                <div>
                  <label>Tratamiento</label>
                  <input
                    type="text"
                    value={tratamiento}
                    onChange={(e) => setTratamiento(e.target.value)}
                    placeholder="Prof., Lic., Sra."
                  />
                </div>
                <div>
                  <label>Escuela asignada</label>
                  <select value={instId} onChange={(e) => setInstId(e.target.value)}>
                    <option value="">Sin asignar (usa la primera)</option>
                    {props.instituciones.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.escuela || 'Escuela'} {s.diegep ? `(DIEGEP ${s.diegep})` : ''}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label>Cohorte</label>
                  <input type="text" value={cohorte} onChange={(e) => setCohorte(e.target.value)} />
                </div>
                <div>
                  <label>Cargo</label>
                  <input type="text" value={cargo} onChange={(e) => setCargo(e.target.value)} />
                </div>
                <div>
                  <label>Turno</label>
                  <input type="text" value={turno} onChange={(e) => setTurno(e.target.value)} placeholder="MAÑANA / TARDE" />
                </div>
                <div>
                  <label>Email</label>
                  <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} />
                </div>
                <div>
                  <label>Teléfono</label>
                  <input type="text" value={telefono} onChange={(e) => setTelefono(e.target.value)} />
                </div>
                <div>
                  <label>Teléfono 2</label>
                  <input type="text" value={telefono2} onChange={(e) => setTelefono2(e.target.value)} />
                </div>
                <div>
                  <label>Fecha de nacimiento</label>
                  <input type="date" value={fechaNac} onChange={(e) => setFechaNac(e.target.value)} />
                </div>
                <div>
                  <label>Fecha de ingreso</label>
                  <input type="date" value={fechaIng} onChange={(e) => setFechaIng(e.target.value)} />
                </div>

                {props.camposExtra.map((ce) => (
                  <div key={ce.id}>
                    <label>{ce.nombre}</label>
                    <input
                      type="text"
                      value={extras[ce.id] || ''}
                      onChange={(e) => setExtras((prev) => ({ ...prev, [ce.id]: e.target.value }))}
                    />
                  </div>
                ))}

                <div className="span-all">
                  <label>Observaciones</label>
                  <textarea rows={3} value={obs} onChange={(e) => setObs(e.target.value)} />
                </div>
              </div>

              <div className="row">
                <button type="submit" className="btn btn-primary btn-sm" disabled={saving}>
                  {saving ? 'Guardando…' : esNuevo ? 'Crear docente' : 'Guardar cambios'}
                </button>
                {!esNuevo && idxActual >= 0 && idxActual < props.visiblesIds.length - 1 && (
                  <button
                    type="button"
                    className="btn btn-sm"
                    disabled={saving}
                    onClick={(e) => guardarDatos(e, true)}
                  >
                    Guardar y siguiente ›
                  </button>
                )}
              </div>
            </form>
          )}

          {!esNuevo && tab === 'periodos' && (
            <>
              {(props.docente!.estado === 'jubilado' || props.docente!.estado === 'licencia') && (
                <div className="card p-sm row" style={{ justifyContent: 'space-between' }}>
                  <div>
                    <strong style={{ display: 'block', fontSize: 13 }}>Presencia en Lista por año</strong>
                    <span className="sub">
                      {props.docente!.en_listas
                        ? 'Actualmente figura en la lista del año vigente.'
                        : 'Excluido de las listas vigentes (conserva su estado).'}
                    </span>
                  </div>
                  <button className="btn btn-sm" onClick={handleToggleEnListas}>
                    {props.docente!.en_listas ? 'Quitar de listas' : 'Volver a incluir'}
                  </button>
                </div>
              )}

              <div className="card stack-sm">
                <div className="row" style={{ justifyContent: 'space-between' }}>
                  <h4 className="sec-title">Historial de períodos ({periodosDoc.length})</h4>
                  {dupsPer.size > 0 && <span className="badge b-warn">{dupsPer.size} duplicado(s)</span>}
                </div>
                {periodosDoc.map((p) => {
                  const esDup = dupsPer.has(p.id);
                  return (
                    <div
                      key={p.id}
                      className="item-box"
                      style={esDup ? { borderColor: 'var(--warning)', background: 'var(--warning-bg)' } : undefined}
                    >
                      <div>
                        <strong className="tabular">
                          {p.desde ? formatearFecha(p.desde) : 'Sin fecha'} →{' '}
                          {p.hasta ? formatearFecha(p.hasta) : p.hasta_desconocida ? 'fecha pendiente' : 'hoy'}
                        </strong>
                        {p.motivo && <div className="text-11">{p.motivo}</div>}
                      </div>
                      <div className="row" style={{ gap: 5 }}>
                        {esDup && <span className="badge b-warn">Duplicado</span>}
                        <span className={`badge ${ESTADOS_INFO[p.estado].badge}`}>{ESTADOS_INFO[p.estado].label}</span>
                        {periodosDoc.length > 1 && (
                          <button
                            className="btn btn-danger btn-sm"
                            onClick={() => handleQuitarPeriodo(p.id)}
                            title="Quitar período"
                          >
                            <Trash2 size={12} />
                          </button>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>

              <form onSubmit={handleCambiarEstado} className="card stack-sm">
                <h4 className="sec-title">Registrar cambio de estado</h4>
                <div className="form-2">
                  <div>
                    <label>Nuevo estado</label>
                    <select value={nuevoEstado} onChange={(e) => setNuevoEstado(e.target.value as EstadoDocente)}>
                      <option value="activo">Activo</option>
                      <option value="jubilado">Jubilado</option>
                      <option value="licencia">En licencia</option>
                      <option value="baja">Baja</option>
                      <option value="fallecido">Fallecido</option>
                    </select>
                  </div>
                  <div>
                    <label>Desde el día (opcional)</label>
                    <input type="date" value={fechaEstado} onChange={(e) => setFechaEstado(e.target.value)} />
                  </div>
                  <div className="span-all">
                    <label>Motivo (opcional)</label>
                    <input
                      type="text"
                      value={motivoEstado}
                      onChange={(e) => setMotivoEstado(e.target.value)}
                      placeholder="Ej.: Jubilación ordinaria, licencia médica…"
                    />
                  </div>
                </div>
                {(nuevoEstado === 'jubilado' || nuevoEstado === 'licencia') && (
                  <label className="check-inline">
                    <input
                      type="checkbox"
                      checked={enListasNuevo}
                      onChange={(e) => setEnListasNuevo(e.target.checked)}
                    />
                    Incluir en las listas del año vigente
                  </label>
                )}
                <div>
                  <button type="submit" className="btn btn-primary btn-sm" disabled={saving}>
                    Actualizar estado
                  </button>
                </div>
              </form>
            </>
          )}

          {!esNuevo && tab === 'horas' && (
            <>
              <div className="card stack-sm">
                <h4 className="sec-title">Horas Planta por año</h4>
                {horasDocente.length === 0 ? (
                  <p className="sub">No figura en ninguna planilla de Horas Planta todavía.</p>
                ) : (
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Año</th>
                        <th>Total</th>
                        <th>Observación</th>
                      </tr>
                    </thead>
                    <tbody>
                      {horasDocente.map((h) => (
                        <tr key={h.anio}>
                          <td><strong>{h.anio}</strong></td>
                          <td className="tabular"><strong>{h.total || '—'}</strong></td>
                          <td className="sub">{h.obs || '—'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>

              <div className="card stack-sm">
                <h4 className="sec-title">Acciones rápidas para este docente</h4>
                <div className="row">
                  <button
                    className="btn btn-primary btn-sm"
                    onClick={() => {
                      props.onClose();
                      props.onIrConstancia(props.docente!.id);
                    }}
                  >
                    <FileText size={14} /> Emitir constancia laboral
                  </button>
                  <button
                    className="btn btn-sm"
                    onClick={() => {
                      props.onClose();
                      props.onIrLibro(props.docente!.id);
                    }}
                  >
                    Generar libro de asistencia
                  </button>
                </div>
              </div>
            </>
          )}

          {!esNuevo && tab === 'dup' && (
            <>
              <div className="card stack-sm">
                <h4 className="sec-title">Unificar con otra ficha duplicada</h4>
                <p className="sub" style={{ margin: 0 }}>
                  <strong>Esta ficha queda como principal</strong> y absorbe datos faltantes, períodos, jornadas y Horas Planta en una transacción atómica sin perder nada.
                </p>
                <select value={dupSelId} onChange={(e) => setDupSelId(e.target.value)}>
                  <option value="">Elegí la ficha duplicada a absorber…</option>
                  {candidatosDup.coincidenciasFuertes.length > 0 && (
                    <optgroup label="Posibles coincidencias (mismo apellido o DNI)">
                      {candidatosDup.coincidenciasFuertes.map((c) => (
                        <option key={c.id} value={c.id}>
                          {c.apellido}, {c.nombre} — {c.dni ? `DNI ${formatearDni(c.dni)}` : 'sin DNI'} · {ESTADOS_INFO[c.estado].label}
                        </option>
                      ))}
                    </optgroup>
                  )}
                  <optgroup label="Otros docentes">
                    {candidatosDup.resto.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.apellido}, {c.nombre} — {c.dni ? `DNI ${formatearDni(c.dni)}` : 'sin DNI'}
                      </option>
                    ))}
                  </optgroup>
                </select>
                <div>
                  <button
                    className="btn btn-primary btn-sm"
                    disabled={!dupSelId || saving}
                    onClick={handleUnificar}
                  >
                    Unificar en esta ficha
                  </button>
                </div>
              </div>

              <div className="card stack-sm" style={{ borderColor: 'color-mix(in srgb, var(--error) 35%, var(--border))' }}>
                <h4 className="sec-title" style={{ color: 'var(--error)' }}>Eliminar esta ficha</h4>
                <div className="row" style={{ gap: 6 }}>
                  <span className="badge b-mut">{periodosDoc.length} período(s)</span>
                  <span className="badge b-mut">{cantAsist} jornada(s)</span>
                  <span className="badge b-mut">{horasDocente.length} año(s) en Horas Planta</span>
                </div>
                {(cantAsist > 0 || horasDocente.length > 0) && (
                  <div className="banner banner-warn">
                    <AlertTriangle size={14} style={{ verticalAlign: 'middle', marginRight: 6 }} />
                    Si es un docente repetido, conviene <strong>Unificar</strong> arriba. Si igual la eliminás, sus filas en Horas Planta nunca se borran (quedan sin ficha).
                  </div>
                )}
                <div>
                  <button className="btn btn-danger btn-sm" disabled={saving} onClick={handleEliminarFicha}>
                    Eliminar esta ficha
                  </button>
                </div>
              </div>
            </>
          )}
        </div>
      </aside>
    </div>
  );
}
