import { useMemo, useState, type FormEvent } from 'react';
import {
  Building2,
  Check,
  ExternalLink,
  HardDrive,
  ListPlus,
  Plus,
  ShieldCheck,
  Trash2,
  Upload,
} from 'lucide-react';
import {
  DEFAULT_DRIVE_FOLDER_ID,
  agregarCampoExtra,
  agregarPeriodoHistorico,
  crearDocente,
  eliminarCampoExtra,
  guardarConfigApp,
  guardarInstitucion,
  guardarUsuarioHabilitado,
  toggleUsuarioHabilitado,
} from '../lib/api';
import { leerNombresDeLista } from '../lib/documentos';
import { sinTildes } from '../lib/historial';
import type {
  AssetRow,
  CampoExtraRow,
  DocenteRow,
  InstitucionRow,
  PeriodoRow,
  UsuarioHabilitadoRow,
} from '../types';

interface ConfigViewProps {
  instituciones: InstitucionRow[];
  docentes: DocenteRow[];
  periodos: PeriodoRow[];
  camposExtra: CampoExtraRow[];
  assets: AssetRow[];
  usuarios: UsuarioHabilitadoRow[];
  configApp: Record<string, string>;
  userEmail: string;
  onRefresh: () => Promise<void>;
  onToast: (msg: string, isError?: boolean) => void;
}

interface PreviewListaItem {
  crudo: string;
  docente: DocenteRow | null;
  yaTieneAnio: boolean;
}

const INST_VACIA: Partial<InstitucionRow> = {
  escuela: '',
  diegep: '',
  cue: '',
  distrito: 'General San Martín',
  region: 'VI',
  nivel: 'Nivel Secundario',
  representante_legal: '',
  sello: '',
};

export function ConfigView(props: ConfigViewProps) {
  const [tab, setTab] = useState<'escuelas' | 'importar' | 'campos' | 'drive' | 'usuarios'>('escuelas');

  // Google Drive (guardar constancias en Workspace)
  const [driveFolder, setDriveFolder] = useState(
    props.configApp?.drive_folder_id || DEFAULT_DRIVE_FOLDER_ID
  );
  const [driveScriptUrl, setDriveScriptUrl] = useState(props.configApp?.drive_script_url || '');
  const [driveScriptToken, setDriveScriptToken] = useState(props.configApp?.drive_script_token || '');
  const [savingDrive, setSavingDrive] = useState(false);

  // Escuelas
  const [editInst, setEditInst] = useState<Partial<InstitucionRow> | null>(null);
  const [savingInst, setSavingInst] = useState(false);

  // Importar listas históricas
  const [anioImport, setAnioImport] = useState(new Date().getFullYear() - 1);
  const [previewLista, setPreviewLista] = useState<PreviewListaItem[] | null>(null);
  const [crearFaltantes, setCrearFaltantes] = useState(false);
  const [importando, setImportando] = useState(false);

  // Campos extra
  const [nuevoCampo, setNuevoCampo] = useState('');

  // Usuarios habilitados (lista blanca)
  const [nuevoEmail, setNuevoEmail] = useState('');
  const [nuevoRol, setNuevoRol] = useState<'admin' | 'editor' | 'lectura'>('editor');
  const [nuevaNota, setNuevaNota] = useState('');

  const sellos = useMemo(() => props.assets.filter((a) => a.tipo === 'sello'), [props.assets]);

  async function handleGuardarInst(e: FormEvent) {
    e.preventDefault();
    if (!editInst?.escuela?.trim()) {
      props.onToast('Escribí el nombre de la escuela.', true);
      return;
    }
    setSavingInst(true);
    try {
      await guardarInstitucion(editInst, props.userEmail);
      await props.onRefresh();
      setEditInst(null);
      props.onToast('Datos de la escuela guardados');
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'Error guardando escuela', true);
    } finally {
      setSavingInst(false);
    }
  }

  async function handleLeerLista(file: File) {
    try {
      const nombres = await leerNombresDeLista(file);
      if (!nombres.length) {
        props.onToast('No se encontraron nombres con formato "APELLIDO, Nombre" en ese archivo.', true);
        return;
      }

      const idxDoc = new Map<string, DocenteRow>();
      for (const d of props.docentes) {
        idxDoc.set(sinTildes(`${d.apellido}, ${d.nombre}`).replace(/\s+/g, ' ').trim(), d);
        idxDoc.set(sinTildes(`${d.apellido} ${d.nombre}`).replace(/\s+/g, ' ').trim(), d);
      }

      const items: PreviewListaItem[] = nombres.map((crudo) => {
        const k1 = sinTildes(crudo).replace(/\s+/g, ' ').trim();
        const k2 = sinTildes(crudo.replace(',', ' ')).replace(/\s+/g, ' ').trim();
        const doc = idxDoc.get(k1) || idxDoc.get(k2) || null;
        const yaTieneAnio = doc
          ? props.periodos.some(
              (p) =>
                p.docente_id === doc.id &&
                ((p.desde && p.desde.startsWith(String(anioImport))) ||
                  (p.hasta && p.hasta.startsWith(String(anioImport))))
            )
          : false;
        return { crudo, docente: doc, yaTieneAnio };
      });
      setPreviewLista(items);
      props.onToast(`Leídos ${items.length} nombres de ${file.name}`);
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'Error leyendo lista', true);
    }
  }

  async function handleAplicarImport() {
    if (!previewLista) return;
    setImportando(true);
    let registrados = 0;
    let creados = 0;
    try {
      for (const item of previewLista) {
        let docId = item.docente?.id;
        if (!docId && crearFaltantes) {
          const [ap, ...resto] = item.crudo.split(',');
          const apellido = (ap || '').trim();
          const nombre = resto.join(',').trim() || '(sin nombre)';
          if (apellido) {
            const nuevo = await crearDocente({ apellido, nombre }, props.userEmail);
            docId = nuevo.id;
            creados++;
          }
        }
        if (docId && !item.yaTieneAnio) {
          await agregarPeriodoHistorico(docId, anioImport, props.userEmail);
          registrados++;
        }
      }
      await props.onRefresh();
      setPreviewLista(null);
      props.onToast(
        `Importación ${anioImport} completa: ${registrados} períodos registrados${creados ? ` · ${creados} fichas nuevas` : ''}`
      );
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'Error aplicando importación', true);
    } finally {
      setImportando(false);
    }
  }

  async function handleAgregarCampo(e: FormEvent) {
    e.preventDefault();
    if (!nuevoCampo.trim()) return;
    try {
      await agregarCampoExtra(nuevoCampo.trim());
      setNuevoCampo('');
      await props.onRefresh();
      props.onToast('Campo extra agregado');
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'No se pudo agregar el campo', true);
    }
  }

  async function handleBorrarCampo(c: CampoExtraRow) {
    if (!window.confirm(`¿Eliminar el campo extra "${c.nombre}" y sus valores?`)) return;
    try {
      await eliminarCampoExtra(c.id);
      await props.onRefresh();
      props.onToast('Campo eliminado');
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'Error eliminando campo', true);
    }
  }

  async function handleAgregarUsuario(e: FormEvent) {
    e.preventDefault();
    const clean = nuevoEmail.trim().toLowerCase();
    if (!clean || !clean.includes('@')) {
      props.onToast('Ingresá un correo electrónico válido.', true);
      return;
    }
    try {
      await guardarUsuarioHabilitado(clean, nuevoRol, nuevaNota);
      setNuevoEmail('');
      setNuevaNota('');
      await props.onRefresh();
      props.onToast(`Acceso habilitado para ${clean}`);
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'No se pudo guardar el usuario', true);
    }
  }

  async function handleToggleUsuario(u: UsuarioHabilitadoRow) {
    if (u.email.toLowerCase() === props.userEmail.toLowerCase() && u.activo) {
      props.onToast('No podés desactivar tu propia cuenta mientras estás conectado.', true);
      return;
    }
    try {
      await toggleUsuarioHabilitado(u.email, !u.activo);
      await props.onRefresh();
      props.onToast(u.activo ? `Acceso revocado a ${u.email}` : `Acceso reactivado a ${u.email}`);
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'Error actualizando usuario', true);
    }
  }

  async function handleGuardarDrive(e: FormEvent) {
    e.preventDefault();
    const rawFolder = driveFolder.trim();
    const mFolder = rawFolder.match(/\/folders\/([a-zA-Z0-9_-]+)/);
    const folderIdLimpio = (mFolder ? mFolder[1] : rawFolder) || DEFAULT_DRIVE_FOLDER_ID;
    setSavingDrive(true);
    try {
      await Promise.all([
        guardarConfigApp('drive_folder_id', folderIdLimpio, props.userEmail),
        guardarConfigApp('drive_script_url', driveScriptUrl.trim(), props.userEmail),
        guardarConfigApp('drive_script_token', driveScriptToken.trim(), props.userEmail),
      ]);
      setDriveFolder(folderIdLimpio);
      await props.onRefresh();
      props.onToast('Configuración de Google Drive guardada');
    } catch (err) {
      props.onToast(err instanceof Error ? err.message : 'No se pudo guardar la configuración de Drive', true);
    } finally {
      setSavingDrive(false);
    }
  }

  return (
    <div className="stack">
      <div>
        <h2 className="page-title">Configuración</h2>
        <p className="page-sub">
          Datos de las escuelas, importación de listas históricas, campos personalizados y lista blanca de usuarios.
        </p>
      </div>

      <div className="toolbar">
        <button
          type="button"
          className={`chip ${tab === 'escuelas' ? 'active' : ''}`}
          onClick={() => setTab('escuelas')}
        >
          <Building2 size={14} /> Escuelas ({props.instituciones.length})
        </button>
        <button
          type="button"
          className={`chip ${tab === 'importar' ? 'active' : ''}`}
          onClick={() => setTab('importar')}
        >
          <Upload size={14} /> Importar listas históricas
        </button>
        <button
          type="button"
          className={`chip ${tab === 'campos' ? 'active' : ''}`}
          onClick={() => setTab('campos')}
        >
          <ListPlus size={14} /> Campos extra ({props.camposExtra.length})
        </button>
        <button
          type="button"
          className={`chip ${tab === 'drive' ? 'active' : ''}`}
          onClick={() => setTab('drive')}
        >
          <HardDrive size={14} /> Google Drive
        </button>
        <button
          type="button"
          className={`chip ${tab === 'usuarios' ? 'active' : ''}`}
          onClick={() => setTab('usuarios')}
        >
          <ShieldCheck size={14} /> Acceso y seguridad ({props.usuarios.filter((u) => u.activo).length})
        </button>
      </div>

      {/* ══ ESCUELAS ═══════════════════════════════════════════════════════ */}
      {tab === 'escuelas' && (
        <div className="stack">
          <div className="card">
            <div className="card-head">
              <div>
                <h3>Escuelas registradas</h3>
                <div className="sub">Estos datos completan automáticamente los encabezados de constancias y libros.</div>
              </div>
              <button type="button" className="btn btn-primary btn-sm" onClick={() => setEditInst({ ...INST_VACIA })}>
                <Plus size={14} /> Nueva escuela
              </button>
            </div>
            <div className="card-body stack-sm">
              {props.instituciones.map((inst) => (
                <div key={inst.id} className="item-box">
                  <div>
                    <strong>{inst.escuela || `DIEGEP ${inst.diegep}`}</strong>
                    <div className="sub">
                      DIEGEP {inst.diegep || '—'} · CUE {inst.cue || '—'} · {inst.nivel || 'Secundario'} · Distrito {inst.distrito || '—'}
                      {inst.sello ? ` · Sello predeterminado configurado` : ''}
                    </div>
                  </div>
                  <button type="button" className="btn btn-sm" onClick={() => setEditInst({ ...inst })}>
                    Editar
                  </button>
                </div>
              ))}
              {props.instituciones.length === 0 && (
                <div className="sub">No hay escuelas cargadas todavía.</div>
              )}
            </div>
          </div>

          {editInst && (
            <form className="card" onSubmit={handleGuardarInst}>
              <div className="card-head">
                <h3>{editInst.id ? 'Editar escuela' : 'Nueva escuela'}</h3>
                <button type="button" className="btn btn-sm" onClick={() => setEditInst(null)}>
                  Cancelar
                </button>
              </div>
              <div className="card-body stack-sm">
                <div className="form-2">
                  <div className="field">
                    <label>Nombre oficial de la escuela</label>
                    <input
                      required
                      value={editInst.escuela || ''}
                      onChange={(e) => setEditInst({ ...editInst, escuela: e.target.value })}
                      placeholder="Ej. Escuela Secundaria Hölters"
                    />
                  </div>
                  <div className="field">
                    <label>Nivel</label>
                    <input
                      value={editInst.nivel || ''}
                      onChange={(e) => setEditInst({ ...editInst, nivel: e.target.value })}
                    />
                  </div>
                </div>

                <div className="form-3">
                  <div className="field">
                    <label>DIEGEP</label>
                    <input
                      value={editInst.diegep || ''}
                      onChange={(e) => setEditInst({ ...editInst, diegep: e.target.value })}
                    />
                  </div>
                  <div className="field">
                    <label>CUE</label>
                    <input
                      value={editInst.cue || ''}
                      onChange={(e) => setEditInst({ ...editInst, cue: e.target.value })}
                    />
                  </div>
                  <div className="field">
                    <label>Región</label>
                    <input
                      value={editInst.region || ''}
                      onChange={(e) => setEditInst({ ...editInst, region: e.target.value })}
                    />
                  </div>
                </div>

                <div className="form-3">
                  <div className="field">
                    <label>Distrito</label>
                    <input
                      value={editInst.distrito || ''}
                      onChange={(e) => setEditInst({ ...editInst, distrito: e.target.value })}
                    />
                  </div>
                  <div className="field">
                    <label>Representante legal</label>
                    <input
                      value={editInst.representante_legal || ''}
                      onChange={(e) => setEditInst({ ...editInst, representante_legal: e.target.value })}
                    />
                  </div>
                  <div className="field">
                    <label>Sello predeterminado de la escuela</label>
                    <select
                      value={editInst.sello || ''}
                      onChange={(e) => setEditInst({ ...editInst, sello: e.target.value })}
                    >
                      <option value="">Sin sello asignado</option>
                      {sellos.map((s) => (
                        <option key={s.id} value={s.id}>{s.nombre}</option>
                      ))}
                    </select>
                  </div>
                </div>

                <div className="row" style={{ justifyContent: 'flex-end' }}>
                  <button type="submit" className="btn btn-primary" disabled={savingInst}>
                    <Check size={14} /> {savingInst ? 'Guardando…' : 'Guardar cambios'}
                  </button>
                </div>
              </div>
            </form>
          )}
        </div>
      )}

      {/* ══ IMPORTAR LISTAS HISTÓRICAS ═════════════════════════════════════ */}
      {tab === 'importar' && (
        <div className="card">
          <div className="card-head">
            <div>
              <h3>Importar lista histórica de personal (.xlsx o .docx)</h3>
              <div className="sub">
                Lee nombres en formato "APELLIDO, Nombre" y registra el período de actividad de ese año para reconstruir el historial.
              </div>
            </div>
          </div>
          <div className="card-body stack-sm">
            <div className="row">
              <div className="field" style={{ width: 130 }}>
                <label>Año de la lista</label>
                <input
                  type="number"
                  min={1990}
                  max={2040}
                  value={anioImport}
                  onChange={(e) => setAnioImport(Number(e.target.value) || new Date().getFullYear())}
                />
              </div>
              <div className="field" style={{ paddingTop: 18 }}>
                <label className="btn btn-primary" style={{ cursor: 'pointer', marginBottom: 0 }}>
                  <Upload size={14} /> Elegir archivo .xlsx o .docx
                  <input
                    type="file"
                    accept=".xlsx,.docx"
                    style={{ display: 'none' }}
                    onChange={(e) => {
                      const f = e.target.files?.[0];
                      if (f) void handleLeerLista(f);
                      e.target.value = '';
                    }}
                  />
                </label>
              </div>
            </div>

            {previewLista && (
              <div className="stack-sm" style={{ marginTop: 8 }}>
                <div className="banner banner-info">
                  Se detectaron <strong>{previewLista.length}</strong> personas:{' '}
                  <strong>{previewLista.filter((x) => x.docente).length}</strong> coinciden con fichas existentes y{' '}
                  <strong>{previewLista.filter((x) => !x.docente).length}</strong> no figuran todavía.
                </div>

                <label className="check-inline">
                  <input
                    type="checkbox"
                    checked={crearFaltantes}
                    onChange={(e) => setCrearFaltantes(e.target.checked)}
                  />
                  <span>Crear ficha nueva para los nombres que todavía no están en la base</span>
                </label>

                <div className="table-wrap" style={{ maxHeight: 320, overflowY: 'auto' }}>
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Nombre leído del archivo</th>
                        <th>Coincidencia en la base</th>
                        <th>Estado para {anioImport}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {previewLista.map((it, idx) => (
                        <tr key={idx}>
                          <td>{it.crudo}</td>
                          <td>
                            {it.docente ? (
                              <span className="badge b-ok">
                                {it.docente.apellido}, {it.docente.nombre}
                              </span>
                            ) : (
                              <span className="badge b-warn">Sin ficha</span>
                            )}
                          </td>
                          <td>
                            {it.yaTieneAnio ? (
                              <span className="sub">Ya figura en {anioImport}</span>
                            ) : it.docente || crearFaltantes ? (
                              <span className="badge b-info">Se agregará período {anioImport}</span>
                            ) : (
                              <span className="sub">Se omitirá</span>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                <div className="row" style={{ justifyContent: 'flex-end' }}>
                  <button type="button" className="btn" onClick={() => setPreviewLista(null)}>
                    Cancelar
                  </button>
                  <button
                    type="button"
                    className="btn btn-primary"
                    disabled={importando}
                    onClick={handleAplicarImport}
                  >
                    <Check size={14} /> {importando ? 'Importando…' : `Aplicar lista ${anioImport}`}
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* ══ CAMPOS EXTRA ═══════════════════════════════════════════════════ */}
      {tab === 'campos' && (
        <div className="card">
          <div className="card-head">
            <div>
              <h3>Campos extra de la ficha docente</h3>
              <div className="sub">
                Agregá cualquier dato propio de la escuela (ej. CUIL, Legajo RR.HH., Obra social) y aparecerá en todas las fichas.
              </div>
            </div>
          </div>
          <div className="card-body stack-sm">
            <form className="row" onSubmit={handleAgregarCampo}>
              <input
                style={{ maxWidth: 340 }}
                value={nuevoCampo}
                onChange={(e) => setNuevoCampo(e.target.value)}
                placeholder="Nombre del nuevo campo (ej. Legajo RR.HH.)"
              />
              <button type="submit" className="btn btn-primary">
                <Plus size={14} /> Agregar campo
              </button>
            </form>

            {props.camposExtra.length === 0 ? (
              <div className="sub">Todavía no creaste campos extra.</div>
            ) : (
              <div className="stack-sm">
                {props.camposExtra.map((c) => (
                  <div key={c.id} className="item-box">
                    <strong>{c.nombre}</strong>
                    <button
                      type="button"
                      className="btn btn-sm btn-ghost"
                      onClick={() => handleBorrarCampo(c)}
                    >
                      <Trash2 size={13} /> Eliminar
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* ══ GOOGLE DRIVE (GUARDADO DE CONSTANCIAS EN WORKSPACE) ═══════════ */}
      {tab === 'drive' && (
        <div className="stack">
          <div className="card">
            <div className="card-head">
              <div>
                <h3>Guardar constancias en Google Drive</h3>
                <div className="sub">
                  Al tocar «Guardar en Drive» en Constancias, el PDF se archiva automáticamente en tu Google Workspace ordenado por año y categoría, sin usar espacio de Supabase.
                </div>
              </div>
              <span
                className={`badge ${
                  props.configApp?.drive_script_url && props.configApp?.drive_script_token
                    ? 'b-ok'
                    : 'b-warn'
                }`}
              >
                {props.configApp?.drive_script_url && props.configApp?.drive_script_token
                  ? 'Conectado'
                  : 'Pendiente de conectar'}
              </span>
            </div>
            <form className="card-body stack-md" onSubmit={handleGuardarDrive}>
              <div className="field">
                <label>Carpeta de destino en Google Drive (ID o link completo)</label>
                <div className="row" style={{ gap: 8 }}>
                  <input
                    type="text"
                    style={{ flex: 1 }}
                    value={driveFolder}
                    onChange={(e) => setDriveFolder(e.target.value)}
                    placeholder={DEFAULT_DRIVE_FOLDER_ID}
                  />
                  <a
                    className="btn"
                    href={`https://drive.google.com/drive/folders/${
                      (driveFolder.match(/\/folders\/([a-zA-Z0-9_-]+)/)?.[1] || driveFolder).trim() ||
                      DEFAULT_DRIVE_FOLDER_ID
                    }`}
                    target="_blank"
                    rel="noreferrer"
                  >
                    Abrir carpeta <ExternalLink size={13} />
                  </a>
                </div>
                <span className="hint">
                  Dentro de esta carpeta se crean automáticamente subcarpetas por año y tipo (ej. <code>2026 / Alumnos y generales</code>, <code>2026 / Docentes</code>).
                </span>
              </div>

              <div className="field">
                <label>URL de la aplicación web de Apps Script</label>
                <input
                  type="url"
                  value={driveScriptUrl}
                  onChange={(e) => setDriveScriptUrl(e.target.value)}
                  placeholder="https://script.google.com/macros/s/…/exec"
                />
              </div>

              <div className="field">
                <label>Clave secreta del conector (generada por Apps Script)</label>
                <input
                  type="password"
                  value={driveScriptToken}
                  onChange={(e) => setDriveScriptToken(e.target.value)}
                  placeholder="hltr_…"
                />
                <span className="hint">
                  Se guarda protegida en Supabase (solo accesible para usuarios habilitados de Secretaría).
                </span>
              </div>

              <div className="row" style={{ justifyContent: 'flex-end' }}>
                <button type="submit" className="btn btn-primary" disabled={savingDrive}>
                  <Check size={14} /> {savingDrive ? 'Guardando…' : 'Guardar configuración de Drive'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* ══ ACCESO Y SEGURIDAD (LISTA BLANCA ESTRICTA) ═════════════════════ */}
      {tab === 'usuarios' && (
        <div className="stack">
          <div className="card">
            <div className="card-head">
              <div>
                <h3>Lista blanca de acceso (solo correos autorizados)</h3>
                <div className="sub">
                  A diferencia de otras apps del colegio, los datos de personal y sueldos nunca se abren a todo el dominio @hoelters.edu.ar: solo pueden ingresar las cuentas listadas abajo.
                </div>
              </div>
            </div>
            <div className="card-body stack-sm">
              <form className="row" onSubmit={handleAgregarUsuario}>
                <input
                  type="email"
                  required
                  style={{ flex: 1, minWidth: 220 }}
                  value={nuevoEmail}
                  onChange={(e) => setNuevoEmail(e.target.value)}
                  placeholder="correo@hoelters.edu.ar"
                />
                <select
                  style={{ width: 140 }}
                  value={nuevoRol}
                  onChange={(e) => setNuevoRol(e.target.value as 'admin' | 'editor' | 'lectura')}
                >
                  <option value="admin">Admin</option>
                  <option value="editor">Editor</option>
                  <option value="lectura">Lectura</option>
                </select>
                <input
                  style={{ width: 220 }}
                  value={nuevaNota}
                  onChange={(e) => setNuevaNota(e.target.value)}
                  placeholder="Cargo / referencia (opcional)"
                />
                <button type="submit" className="btn btn-primary">
                  <Plus size={14} /> Autorizar correo
                </button>
              </form>

              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Correo</th>
                      <th>Rol</th>
                      <th>Referencia</th>
                      <th>Estado</th>
                      <th style={{ textAlign: 'right' }}>Acción</th>
                    </tr>
                  </thead>
                  <tbody>
                    {props.usuarios.map((u) => (
                      <tr key={u.email}>
                        <td>
                          <strong>{u.email}</strong>
                          {u.email.toLowerCase() === props.userEmail.toLowerCase() && (
                            <span className="badge b-info" style={{ marginLeft: 8 }}>Tu sesión</span>
                          )}
                        </td>
                        <td><span className="badge b-pri">{u.rol}</span></td>
                        <td className="sub">{u.notas || '—'}</td>
                        <td>
                          <span className={`badge ${u.activo ? 'b-ok' : 'b-err'}`}>
                            {u.activo ? 'Activo' : 'Bloqueado'}
                          </span>
                        </td>
                        <td style={{ textAlign: 'right' }}>
                          <button
                            type="button"
                            className="btn btn-sm"
                            onClick={() => handleToggleUsuario(u)}
                          >
                            {u.activo ? 'Revocar acceso' : 'Reactivar'}
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>

          <div className="card">
            <div className="card-head">
              <h3>Ecosistema Web Hölters</h3>
              <span className="sub">Accesos directos entre los sistemas institucionales</span>
            </div>
            <div className="card-body row">
              <a
                className="btn"
                href="https://trayectorias-hoelters.secundaria.workers.dev"
                target="_blank"
                rel="noreferrer"
              >
                Trayectorias y Matrícula <ExternalLink size={13} />
              </a>
              <a
                className="btn"
                href="https://titulos-hoelters.secundaria.workers.dev"
                target="_blank"
                rel="noreferrer"
              >
                Títulos en trámite <ExternalLink size={13} />
              </a>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
