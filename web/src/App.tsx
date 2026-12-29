import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  BookOpen,
  CalendarDays,
  ChevronLeft,
  ChevronRight,
  Clock,
  ExternalLink,
  FileText,
  LogOut,
  Menu,
  Palette,
  RefreshCw,
  Search,
  Settings,
  ShieldAlert,
  Users,
} from 'lucide-react';
import { AnioLibrosView } from './components/AnioLibrosView';
import { ConfigView } from './components/ConfigView';
import { ConstanciasView } from './components/ConstanciasView';
import { DocenteDrawer } from './components/DocenteDrawer';
import { DocentesView } from './components/DocentesView';
import { HorasView } from './components/HorasView';
import { LoginView } from './components/LoginView';
import { ModelosEditorView } from './components/ModelosEditorView';
import { cargarDatosCompletos, obtenerAssetUrl, verificarMiAcceso } from './lib/api';
import { ESTADOS_INFO, formatearDni, sinTildes } from './lib/historial';
import { supabase } from './lib/supabase';
import type { DatosCompletos } from './types';

type Seccion = 'docentes' | 'horas' | 'constancias' | 'anio' | 'modelos' | 'config';
type Tema = 'calido' | 'claro' | 'oscuro';

const APP_VERSION = 'v3.7.0 · Web Supabase';
const URL_TRAYECTORIAS = 'https://trayectorias-hoelters.secundaria.workers.dev';
const URL_TITULOS = 'https://titulos-hoelters.secundaria.workers.dev';

const SECCION_TITULOS: Record<Seccion, string> = {
  docentes: 'Personal docente',
  horas: 'Horas Planta',
  constancias: 'Constancias y certificados',
  anio: 'Listas por año y Libros de asistencia',
  modelos: 'Modelos, membretes y sellos',
  config: 'Configuración',
};

interface ToastItem {
  id: number;
  msg: string;
  isError?: boolean;
}

export function App() {
  const [userEmail, setUserEmail] = useState<string | null>(null);
  const [authReady, setAuthReady] = useState(false);
  const [autorizado, setAutorizado] = useState<boolean | null>(null);

  const [datos, setDatos] = useState<DatosCompletos | null>(null);
  const [assetUrls, setAssetUrls] = useState<Record<string, string>>({});
  const [cargando, setCargando] = useState(false);

  const [seccion, setSeccion] = useState<Seccion>('docentes');
  const [tema, setTema] = useState<Tema>(() => {
    const saved = localStorage.getItem('docentes_tema');
    return saved === 'claro' || saved === 'oscuro' || saved === 'calido' ? saved : 'calido';
  });
  const [sbMini, setSbMini] = useState(() => localStorage.getItem('docentes_sb_mini') === '1');
  const [sbMobOpen, setSbMobOpen] = useState(false);

  // Drawer de ficha 360° (null = cerrado; { modo: 'nuevo' } = alta; { modo: 'ver', id } = existente)
  const [drawer, setDrawer] = useState<
    | null
    | { modo: 'nuevo' }
    | { modo: 'ver'; id: number; visiblesIds: number[] }
  >(null);

  // Preselección cruzada desde ficha -> Constancia o Libro
  const [preConstanciaDocId, setPreConstanciaDocId] = useState<number | null>(null);
  const [preLibroDocId, setPreLibroDocId] = useState<number | null>(null);

  // Buscador global (Ctrl+K)
  const [gQuery, setGQuery] = useState('');
  const [gOpen, setGOpen] = useState(false);
  const gInputRef = useRef<HTMLInputElement | null>(null);

  // Toasts
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const toastIdRef = useRef(1);

  const onToast = useCallback((msg: string, isError = false) => {
    const id = toastIdRef.current++;
    setToasts((prev) => [...prev, { id, msg, isError }]);
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 3800);
  }, []);

  // Aplicar tema al documento
  useEffect(() => {
    document.documentElement.setAttribute('data-theme', tema);
    localStorage.setItem('docentes_tema', tema);
  }, [tema]);

  useEffect(() => {
    localStorage.setItem('docentes_sb_mini', sbMini ? '1' : '0');
  }, [sbMini]);

  // Atajo Ctrl+K para buscar docente desde cualquier pantalla
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        gInputRef.current?.focus();
        setGOpen(true);
      } else if (e.key === 'Escape') {
        setGOpen(false);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  // Autenticación Supabase
  useEffect(() => {
    let mounted = true;
    supabase.auth.getSession().then(({ data }) => {
      if (!mounted) return;
      setUserEmail(data.session?.user?.email ?? null);
      setAuthReady(true);
    });
    const { data: sub } = supabase.auth.onAuthStateChange((_ev, session) => {
      setUserEmail(session?.user?.email ?? null);
      setAuthReady(true);
    });
    return () => {
      mounted = false;
      sub.subscription.unsubscribe();
    };
  }, []);

  const recargar = useCallback(async () => {
    setCargando(true);
    try {
      const d = await cargarDatosCompletos();
      setDatos(d);

      // Resolver URLs firmadas para membretes, sellos y firmas en Storage privado
      const rutas = new Set<string>();
      for (const a of d.assets) {
        if (a.storage_path) rutas.add(a.storage_path);
        if (a.footer_storage_path) rutas.add(a.footer_storage_path);
      }
      if (rutas.size > 0) {
        const entries = await Promise.all(
          [...rutas].map(async (r) => [r, await obtenerAssetUrl(r)] as const)
        );
        const mapa: Record<string, string> = {};
        for (const [k, v] of entries) if (v) mapa[k] = v;
        setAssetUrls(mapa);
      } else {
        setAssetUrls({});
      }
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Error cargando datos', true);
    } finally {
      setCargando(false);
    }
  }, [onToast]);

  // Verificar lista blanca estricta al iniciar sesión
  useEffect(() => {
    if (!userEmail) {
      setAutorizado(null);
      setDatos(null);
      return;
    }
    let cancel = false;
    verificarMiAcceso()
      .then((ok) => {
        if (cancel) return;
        setAutorizado(ok);
        if (ok) void recargar();
      })
      .catch((err) => {
        if (cancel) return;
        setAutorizado(false);
        onToast(err instanceof Error ? err.message : 'Error verificando permisos', true);
      });
    return () => {
      cancel = true;
    };
  }, [userEmail, recargar, onToast]);

  // Suscripción Realtime multi-PC (refresco con debounce)
  useEffect(() => {
    if (!autorizado) return;
    let timer: ReturnType<typeof setTimeout> | null = null;
    const ch = supabase
      .channel('docentes-live')
      .on('postgres_changes', { event: '*', schema: 'docentes' }, () => {
        if (timer) clearTimeout(timer);
        timer = setTimeout(() => {
          void recargar();
        }, 700);
      })
      .subscribe();
    return () => {
      if (timer) clearTimeout(timer);
      void supabase.removeChannel(ch);
    };
  }, [autorizado, recargar]);

  // Badges informativos en el sidebar
  const badges = useMemo(() => {
    if (!datos) return { sinDni: 0, sinFichaHs: 0 };
    const sinDni = datos.docentes.filter(
      (d) => d.estado !== 'baja' && d.estado !== 'fallecido' && !d.dni
    ).length;
    const ultimoAnio = datos.hsAnios.length
      ? Math.max(...datos.hsAnios.map((a) => a.anio))
      : null;
    const sinFichaHs = ultimoAnio
      ? datos.hsFilas.filter((f) => f.anio === ultimoAnio && !f.docente_id).length
      : 0;
    return { sinDni, sinFichaHs };
  }, [datos]);

  // Resultados búsqueda global
  const gResultados = useMemo(() => {
    if (!datos || !gQuery.trim()) return [];
    const q = sinTildes(gQuery).trim();
    return datos.docentes
      .filter((d) => sinTildes(`${d.apellido} ${d.nombre} ${d.dni || ''} ${d.cargo}`).includes(q))
      .slice(0, 10);
  }, [datos, gQuery]);

  const docenteDrawerActual = useMemo(() => {
    if (!drawer || drawer.modo === 'nuevo' || !datos) return null;
    return datos.docentes.find((d) => d.id === drawer.id) || null;
  }, [drawer, datos]);

  async function handleSalir() {
    await supabase.auth.signOut();
    setDatos(null);
    setAutorizado(null);
    setDrawer(null);
  }

  function navegar(s: Seccion) {
    setSeccion(s);
    setSbMobOpen(false);
  }

  // ── PANTALLAS DE CARGA / LOGIN / SIN PERMISO ────────────────────────────

  if (!authReady) {
    return (
      <div className="login-wrap">
        <div className="card" style={{ padding: 28 }}>Verificando sesión…</div>
      </div>
    );
  }

  if (!userEmail) {
    return (
      <>
        <LoginView onToast={onToast} />
        <div className="toast-wrap">
          {toasts.map((t) => (
            <div key={t.id} className={`toast ${t.isError ? 'err' : ''}`}>{t.msg}</div>
          ))}
        </div>
      </>
    );
  }

  if (autorizado === false) {
    return (
      <div className="login-wrap">
        <div className="login-card stack-md" style={{ textAlign: 'center' }}>
          <div style={{ display: 'flex', justifyContent: 'center' }}>
            <span className="ico-sq warn" style={{ width: 48, height: 48 }}>
              <ShieldAlert size={24} />
            </span>
          </div>
          <div>
            <h2 style={{ margin: '0 0 6px' }}>Acceso restringido</h2>
            <p className="sub" style={{ fontSize: 13 }}>
              La cuenta <strong>{userEmail}</strong> no figura en la lista blanca de <strong>Secretaría Hölters</strong>.
              Pedile a Dirección / Secretaría que habilite tu correo en <em>Configuración → Acceso y seguridad</em>.
            </p>
          </div>
          <button type="button" className="btn btn-primary" onClick={handleSalir}>
            <LogOut size={15} /> Cerrar sesión y probar otra cuenta
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className={`app-shell ${sbMini ? 'sb-mini' : ''}`}>
      {/* ── SIDEBAR INSTITUCIONAL HÖLTERS ──────────────────────────────── */}
      <aside className={`sidebar ${sbMobOpen ? 'open' : ''}`}>
        <div className="sb-brand">
          <div className="brand-logo">H</div>
          <div className="sb-hide">
            <div className="brand-title">Secretaría Hölters</div>
            <div className="brand-sub">Personal, Horas y Constancias</div>
          </div>
        </div>

        <nav className="sb-nav">
          <div>
            <div className="nav-group sb-hide">Gestión diaria</div>
            <div className="nav-list">
              <button
                type="button"
                className={`nav-item ${seccion === 'docentes' ? 'active' : ''}`}
                onClick={() => navegar('docentes')}
                title="Personal docente"
              >
                <Users />
                <span className="sb-hide">Personal docente</span>
                {badges.sinDni > 0 && (
                  <span className="nav-pill sb-hide" title="Docentes sin DNI cargado">
                    {badges.sinDni}
                  </span>
                )}
              </button>

              <button
                type="button"
                className={`nav-item ${seccion === 'horas' ? 'active' : ''}`}
                onClick={() => navegar('horas')}
                title="Horas Planta"
              >
                <Clock />
                <span className="sb-hide">Horas Planta</span>
                {badges.sinFichaHs > 0 && (
                  <span className="nav-pill sb-hide" title="Filas sin ficha docente vinculada">
                    {badges.sinFichaHs}
                  </span>
                )}
              </button>

              <button
                type="button"
                className={`nav-item ${seccion === 'constancias' ? 'active' : ''}`}
                onClick={() => navegar('constancias')}
                title="Constancias"
              >
                <FileText />
                <span className="sb-hide">Constancias</span>
              </button>

              <button
                type="button"
                className={`nav-item ${seccion === 'anio' ? 'active' : ''}`}
                onClick={() => navegar('anio')}
                title="Listas y Libros"
              >
                <CalendarDays />
                <span className="sb-hide">Listas y Libros</span>
              </button>
            </div>
          </div>

          <div>
            <div className="nav-group sb-hide">Diseño y sistema</div>
            <div className="nav-list">
              <button
                type="button"
                className={`nav-item ${seccion === 'modelos' ? 'active' : ''}`}
                onClick={() => navegar('modelos')}
                title="Modelos y membretes"
              >
                <Palette />
                <span className="sb-hide">Modelos y membretes</span>
              </button>

              <button
                type="button"
                className={`nav-item ${seccion === 'config' ? 'active' : ''}`}
                onClick={() => navegar('config')}
                title="Configuración"
              >
                <Settings />
                <span className="sb-hide">Configuración</span>
              </button>
            </div>
          </div>
        </nav>

        <div className="sb-foot">
          <div className="sb-lbl sb-hide">Otros sistemas Hölters</div>
          <div className="eco-grid">
            <a
              className="eco-link"
              href={URL_TRAYECTORIAS}
              target="_blank"
              rel="noreferrer"
              title="Abrir Trayectorias y Matrícula"
            >
              <span className="sb-hide">Trayectorias</span>
              <ExternalLink size={12} />
            </a>
            <a
              className="eco-link"
              href={URL_TITULOS}
              target="_blank"
              rel="noreferrer"
              title="Abrir Títulos en trámite"
            >
              <span className="sb-hide">Títulos</span>
              <ExternalLink size={12} />
            </a>
          </div>

          <div className="tema-seg sb-hide" role="group" aria-label="Tema visual">
            {(['calido', 'claro', 'oscuro'] as Tema[]).map((t) => (
              <button
                key={t}
                type="button"
                className={tema === t ? 'on' : ''}
                onClick={() => setTema(t)}
              >
                {t === 'calido' ? 'Cálido' : t === 'claro' ? 'Claro' : 'Oscuro'}
              </button>
            ))}
          </div>

          <button
            type="button"
            className="sb-mini-btn"
            onClick={() => setSbMini((v) => !v)}
            title={sbMini ? 'Expandir menú lateral' : 'Achicar menú para ver tablas más anchas'}
          >
            <span className="sb-hide">Achicar menú</span>
            {sbMini ? <ChevronRight size={14} /> : <ChevronLeft size={14} />}
          </button>

          <div className="sb-meta sb-hide">
            <span><span className="dot-live" />{APP_VERSION}</span>
            <button
              type="button"
              onClick={handleSalir}
              title={`Cerrar sesión (${userEmail})`}
              style={{
                background: 'transparent',
                border: 0,
                color: '#94A3B8',
                cursor: 'pointer',
                display: 'inline-flex',
                alignItems: 'center',
                gap: 4,
                fontSize: 11,
              }}
            >
              <LogOut size={12} /> Salir
            </button>
          </div>
        </div>
      </aside>

      {/* ── CONTENIDO PRINCIPAL ─────────────────────────────────────────── */}
      <div className="main">
        <header className="topbar">
          <button
            type="button"
            className="mob-menu"
            onClick={() => setSbMobOpen((v) => !v)}
            aria-label="Abrir menú"
          >
            <Menu size={18} />
          </button>

          <div className="top-title">{SECCION_TITULOS[seccion]}</div>

          {/* Buscador global rápido (Ctrl+K) */}
          <div className="g-search">
            <span className="s-ico"><Search size={14} /></span>
            <input
              ref={gInputRef}
              type="search"
              value={gQuery}
              onFocus={() => setGOpen(true)}
              onBlur={() => setTimeout(() => setGOpen(false), 180)}
              onChange={(e) => {
                setGQuery(e.target.value);
                setGOpen(true);
              }}
              placeholder="Buscar docente por apellido, nombre o DNI…"
            />
            <span className="kbd">Ctrl K</span>
            {gOpen && gResultados.length > 0 && (
              <div className="g-drop">
                {gResultados.map((d) => (
                  <button
                    key={d.id}
                    type="button"
                    className="g-row"
                    onMouseDown={() => {
                      setDrawer({
                        modo: 'ver',
                        id: d.id,
                        visiblesIds: gResultados.map((x) => x.id),
                      });
                      setGQuery('');
                      setGOpen(false);
                    }}
                  >
                    <div>
                      <strong>{d.apellido}, {d.nombre}</strong>
                      <div className="sub">DNI {formatearDni(d.dni) || 'sin DNI'} · {d.cargo || 'Sin cargo'}</div>
                    </div>
                    <span className={`badge ${ESTADOS_INFO[d.estado].badge}`}>
                      {ESTADOS_INFO[d.estado].label}
                    </span>
                  </button>
                ))}
              </div>
            )}
          </div>

          <div className="top-right">
            <button
              type="button"
              className="btn btn-sm"
              disabled={cargando}
              onClick={() => void recargar()}
              title="Actualizar datos desde Supabase"
            >
              <RefreshCw size={13} /> {cargando ? 'Sincronizando…' : 'Actualizar'}
            </button>
            <span className="sub" style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
              <BookOpen size={13} /> {userEmail}
            </span>
          </div>
        </header>

        <main className="content">
          {!datos ? (
            <div className="card" style={{ padding: 28, textAlign: 'center' }}>
              Cargando Secretaría Hölters…
            </div>
          ) : (
            <>
              {seccion === 'docentes' && (
                <DocentesView
                  docentes={datos.docentes}
                  periodos={datos.periodos}
                  instituciones={datos.instituciones}
                  onAbrirFicha={(id, visiblesIds) => setDrawer({ modo: 'ver', id, visiblesIds })}
                  onNuevoDocente={() => setDrawer({ modo: 'nuevo' })}
                  onIrConstancia={(docId) => {
                    setPreConstanciaDocId(docId);
                    setSeccion('constancias');
                  }}
                  onToast={onToast}
                />
              )}

              {seccion === 'horas' && (
                <HorasView
                  docentes={datos.docentes}
                  hsAnios={datos.hsAnios}
                  hsFilas={datos.hsFilas}
                  userEmail={userEmail}
                  onToggleWide={() => setSbMini((v) => !v)}
                  onAbrirDocente={(id) => setDrawer({ modo: 'ver', id, visiblesIds: [id] })}
                  onRefresh={recargar}
                  onToast={onToast}
                />
              )}

              {seccion === 'constancias' && (
                <ConstanciasView
                  docentes={datos.docentes}
                  periodos={datos.periodos}
                  instituciones={datos.instituciones}
                  eventos={datos.eventos}
                  asistencias={datos.asistencias}
                  plantillas={datos.plantillas}
                  assets={datos.assets}
                  assetUrls={assetUrls}
                  constanciasLaborales={datos.constanciasLaborales}
                  constanciasGenerales={datos.constanciasGenerales}
                  configApp={datos.configApp}
                  preselectDocenteId={preConstanciaDocId}
                  onClearPreselect={() => setPreConstanciaDocId(null)}
                  userEmail={userEmail}
                  onIrModelos={() => setSeccion('modelos')}
                  onRefresh={recargar}
                  onToast={onToast}
                />
              )}

              {seccion === 'anio' && (
                <AnioLibrosView
                  docentes={datos.docentes}
                  periodos={datos.periodos}
                  instituciones={datos.instituciones}
                  preselectDocenteId={preLibroDocId}
                  onClearPreselect={() => setPreLibroDocId(null)}
                  onAbrirDocente={(id) => setDrawer({ modo: 'ver', id, visiblesIds: [id] })}
                  onToast={onToast}
                />
              )}

              {seccion === 'modelos' && (
                <ModelosEditorView
                  plantillas={datos.plantillas}
                  assets={datos.assets}
                  assetUrls={assetUrls}
                  instituciones={datos.instituciones}
                  userEmail={userEmail}
                  onRefresh={recargar}
                  onToast={onToast}
                />
              )}

              {seccion === 'config' && (
                <ConfigView
                  instituciones={datos.instituciones}
                  docentes={datos.docentes}
                  periodos={datos.periodos}
                  camposExtra={datos.camposExtra}
                  assets={datos.assets}
                  usuarios={datos.usuarios}
                  configApp={datos.configApp}
                  userEmail={userEmail}
                  onRefresh={recargar}
                  onToast={onToast}
                />
              )}
            </>
          )}
        </main>
      </div>

      {/* ── DRAWER FICHA 360° DEL DOCENTE ──────────────────────────────── */}
      {drawer && datos && (
        <DocenteDrawer
          docente={drawer.modo === 'nuevo' ? null : docenteDrawerActual}
          visiblesIds={drawer.modo === 'ver' ? drawer.visiblesIds : []}
          todosDocentes={datos.docentes}
          instituciones={datos.instituciones}
          periodos={datos.periodos}
          camposExtra={datos.camposExtra}
          valoresExtra={datos.valoresExtra}
          asistencias={datos.asistencias}
          hsAnios={datos.hsAnios}
          hsFilas={datos.hsFilas}
          userEmail={userEmail}
          onSelectDocente={(id) =>
            setDrawer((prev) =>
              prev && prev.modo === 'ver' ? { ...prev, id } : { modo: 'ver', id, visiblesIds: [id] }
            )
          }
          onIrConstancia={(docId) => {
            setDrawer(null);
            setPreConstanciaDocId(docId);
            setSeccion('constancias');
          }}
          onIrLibro={(docId) => {
            setDrawer(null);
            setPreLibroDocId(docId);
            setSeccion('anio');
          }}
          onClose={() => setDrawer(null)}
          onRefresh={recargar}
          onToast={onToast}
        />
      )}

      {/* ── TOASTS ─────────────────────────────────────────────────────── */}
      <div className="toast-wrap">
        {toasts.map((t) => (
          <div key={t.id} className={`toast ${t.isError ? 'err' : ''}`}>
            {t.msg}
          </div>
        ))}
      </div>
    </div>
  );
}
export default App;
