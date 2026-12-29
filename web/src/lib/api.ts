import { STORAGE_BUCKET, supabase } from './supabase';
import { construirBusqueda, normalizarDni } from './historial';
import { HS_COLUMNAS, totalHoras } from './horas';
import type {
  AssetRow,
  AsistenciaRow,
  CampoExtraRow,
  ConstanciaGeneralRow,
  ConstanciaLaboralRow,
  DatosCompletos,
  DocenteRow,
  EstadoDocente,
  EventoRow,
  FeriadoItem,
  HsAnioRow,
  HsFilaRow,
  InstitucionRow,
  PeriodoRow,
  PlantillaMeta,
  PlantillaRow,
  TipoAsset,
  UsoPlantilla,
  UsuarioHabilitadoRow,
  ValorExtraRow,
} from '../types';

async function fetchAll<T>(table: string, select = '*'): Promise<T[]> {
  const all: T[] = [];
  const step = 1000;
  let from = 0;
  while (true) {
    const { data, error } = await supabase.from(table).select(select).range(from, from + step - 1);
    if (error) throw error;
    const rows = (data || []) as T[];
    all.push(...rows);
    if (rows.length < step) break;
    from += step;
  }
  return all;
}

async function fetchAllSafe<T>(table: string, select = '*'): Promise<T[]> {
  try {
    return await fetchAll<T>(table, select);
  } catch {
    return [];
  }
}

export async function verificarMiAcceso(): Promise<boolean> {
  const { data, error } = await supabase.rpc('mi_acceso');
  if (error) throw error;
  return Boolean(data);
}

export async function cargarDatosCompletos(): Promise<DatosCompletos> {
  const [
    instituciones,
    docentes,
    periodos,
    camposExtra,
    valoresExtra,
    eventos,
    asistencias,
    plantillas,
    assets,
    hsAnios,
    hsFilas,
    constanciasGeneralesRes,
    constanciasLaboralesRes,
    usuariosRes,
    configRes,
  ] = await Promise.all([
    fetchAll<InstitucionRow>('instituciones'),
    fetchAll<DocenteRow>('docentes'),
    fetchAll<PeriodoRow>('periodos'),
    fetchAllSafe<CampoExtraRow>('campos_extra'),
    fetchAllSafe<ValorExtraRow>('valores_extra'),
    fetchAllSafe<EventoRow>('eventos'),
    fetchAllSafe<AsistenciaRow>('asistencias'),
    fetchAllSafe<PlantillaRow>('plantillas'),
    fetchAllSafe<AssetRow>('assets'),
    fetchAllSafe<HsAnioRow>('hs_anios'),
    fetchAllSafe<HsFilaRow>('hs_filas'),
    supabase.from('constancias_generales').select('*').order('emitida_en', { ascending: false }).limit(200),
    supabase.from('constancias_laborales').select('*').order('emitida_en', { ascending: false }).limit(200),
    supabase.from('usuarios_habilitados').select('*').order('creado_en', { ascending: false }),
    supabase.from('config_app').select('*'),
  ]);

  const configApp: Record<string, string> = {};
  if (!configRes.error && configRes.data) {
    for (const r of configRes.data as Array<{ clave: string; valor: string }>) {
      configApp[r.clave] = r.valor;
    }
  }

  return {
    instituciones: instituciones.sort((a, b) => a.id - b.id),
    docentes,
    periodos,
    camposExtra: camposExtra.sort((a, b) => a.nombre.localeCompare(b.nombre, 'es')),
    valoresExtra,
    eventos: eventos.sort((a, b) => b.fecha.localeCompare(a.fecha) || b.id - a.id),
    asistencias,
    plantillas: plantillas.sort((a, b) => a.id - b.id),
    assets: assets.sort((a, b) => a.nombre.localeCompare(b.nombre, 'es')),
    hsAnios: hsAnios.sort((a, b) => a.anio - b.anio),
    hsFilas,
    constanciasGenerales: (!constanciasGeneralesRes.error ? (constanciasGeneralesRes.data || []) : []) as ConstanciaGeneralRow[],
    constanciasLaborales: (!constanciasLaboralesRes.error ? (constanciasLaboralesRes.data || []) : []) as ConstanciaLaboralRow[],
    usuarios: (!usuariosRes.error ? (usuariosRes.data || []) : []) as UsuarioHabilitadoRow[],
    configApp,
  };
}

// ── STORAGE URLS FIRMADAS (CACHÉ EN MEMORIA) ────────────────────────────────

const signedUrlCache = new Map<string, { url: string; exp: number }>();

export async function obtenerAssetUrl(storagePath: string): Promise<string> {
  if (!storagePath) return '';
  const now = Date.now();
  const cached = signedUrlCache.get(storagePath);
  if (cached && cached.exp > now) return cached.url;
  const { data, error } = await supabase.storage
    .from(STORAGE_BUCKET)
    .createSignedUrl(storagePath, 3600);
  if (error || !data?.signedUrl) return '';
  signedUrlCache.set(storagePath, { url: data.signedUrl, exp: now + 3000_000 });
  return data.signedUrl;
}

export async function subirAssetImagen(params: {
  tipo: TipoAsset;
  nombre: string;
  file: Blob;
  ext: string;
  mime: string;
  footerBlob?: Blob;
  footerExt?: string;
  footerMime?: string;
  userEmail: string;
}): Promise<AssetRow> {
  const rand = crypto.randomUUID().slice(0, 8);
  const prefijo = params.tipo === 'membrete' ? 'propio' : params.tipo;
  const id = `${prefijo}_${rand}`;
  const pathMain = `${params.tipo}s/${id}.${params.ext}`;

  const { error: upErr } = await supabase.storage
    .from(STORAGE_BUCKET)
    .upload(pathMain, params.file, { contentType: params.mime, upsert: true });
  if (upErr) throw upErr;

  let pathFooter = '';
  if (params.footerBlob && params.footerExt) {
    pathFooter = `${params.tipo}s/${id}_footer.${params.footerExt}`;
    const { error: fErr } = await supabase.storage
      .from(STORAGE_BUCKET)
      .upload(pathFooter, params.footerBlob, {
        contentType: params.footerMime || 'image/png',
        upsert: true,
      });
    if (fErr) throw fErr;
  }

  const { data, error } = await supabase
    .from('assets')
    .insert({
      id,
      tipo: params.tipo,
      nombre: params.nombre.trim(),
      storage_path: pathMain,
      footer_storage_path: pathFooter,
      mime: params.mime,
      actualizado_por: params.userEmail,
    })
    .select('*')
    .single();
  if (error) throw error;
  return data as AssetRow;
}

export async function eliminarAsset(asset: AssetRow): Promise<void> {
  const rutas = [asset.storage_path, asset.footer_storage_path].filter(Boolean);
  if (rutas.length) {
    await supabase.storage.from(STORAGE_BUCKET).remove(rutas);
  }
  const { error } = await supabase.from('assets').delete().eq('id', asset.id);
  if (error) throw error;
}

// ── DOCENTES Y PERÍODOS ─────────────────────────────────────────────────────

export async function crearDocente(
  datos: Partial<DocenteRow> & { apellido: string; nombre: string },
  userEmail: string
): Promise<DocenteRow> {
  const ap = datos.apellido.trim();
  const nom = datos.nombre.trim();
  if (!ap || !nom) throw new Error('Faltan apellido y nombre.');
  const dni = normalizarDni(datos.dni) || null;
  const { data, error } = await supabase
    .from('docentes')
    .insert({
      apellido: ap,
      nombre: nom,
      tratamiento: (datos.tratamiento || '').trim(),
      dni,
      cohorte: (datos.cohorte || '').trim(),
      email: (datos.email || '').trim(),
      telefono: (datos.telefono || '').trim(),
      telefono2: (datos.telefono2 || '').trim(),
      fecha_nacimiento: datos.fecha_nacimiento || null,
      cargo: (datos.cargo || '').trim(),
      turno: (datos.turno || '').trim(),
      estado: 'activo',
      fecha_ingreso: datos.fecha_ingreso || null,
      observaciones: (datos.observaciones || '').trim(),
      busqueda: construirBusqueda(ap, nom, dni),
      institucion_id: datos.institucion_id || null,
      en_listas: true,
      actualizado_por: userEmail,
    })
    .select('*')
    .single();
  if (error) {
    if (error.code === '23505') throw new Error(`Ya existe un docente con el DNI ${dni}.`);
    throw error;
  }
  const doc = data as DocenteRow;
  await supabase.from('periodos').insert({
    docente_id: doc.id,
    desde: doc.fecha_ingreso || null,
    estado: 'activo',
    motivo: '',
    hasta_desconocida: false,
    actualizado_por: userEmail,
  });
  return doc;
}

export async function actualizarDocente(
  id: number,
  cambios: Partial<DocenteRow>,
  extras: Record<number, string> | undefined,
  userEmail: string
): Promise<void> {
  const patch: Record<string, unknown> = {
    ...cambios,
    actualizado_por: userEmail,
    actualizado_en: new Date().toISOString(),
  };
  if ('dni' in cambios) {
    patch.dni = normalizarDni(cambios.dni) || null;
  }
  if (cambios.apellido !== undefined && cambios.nombre !== undefined) {
    patch.busqueda = construirBusqueda(
      cambios.apellido,
      cambios.nombre,
      (patch.dni as string | null) ?? cambios.dni ?? null
    );
  }
  const { error } = await supabase.from('docentes').update(patch).eq('id', id);
  if (error) {
    if (error.code === '23505') throw new Error(`Ya existe otro docente con ese DNI.`);
    throw error;
  }
  if (extras) {
    const rows = Object.entries(extras).map(([cid, valor]) => ({
      docente_id: id,
      campo_id: Number(cid),
      valor: valor.trim(),
    }));
    if (rows.length) {
      const { error: exErr } = await supabase
        .from('valores_extra')
        .upsert(rows, { onConflict: 'docente_id,campo_id' });
      if (exErr) throw exErr;
    }
  }
}

export async function cambiarEstadoDocente(params: {
  docenteId: number;
  periodosActuales: PeriodoRow[];
  estado: EstadoDocente;
  fecha: string | null;
  motivo: string;
  enListas?: boolean;
  userEmail: string;
}): Promise<void> {
  const fecha = (params.fecha || '').trim() || null;
  const abiertos = params.periodosActuales
    .filter((p) => !p.hasta && !p.hasta_desconocida)
    .sort((a, b) => b.id - a.id);
  const abierto = abiertos[0];

  if (abierto && abierto.estado === params.estado) {
    if (abierto.desde === fecha || !fecha || params.estado !== 'licencia') {
      throw new Error(
        `Este docente ya figura con ese estado. Para corregir fechas sin duplicar, quitá el período previo o completá la fecha pendiente.`
      );
    }
  }
  if (fecha && abierto?.desde && fecha < abierto.desde) {
    throw new Error(`La fecha no puede ser anterior al inicio del período actual (${abierto.desde}).`);
  }

  for (const ab of abiertos) {
    const { error } = await supabase
      .from('periodos')
      .update({
        hasta: fecha,
        hasta_desconocida: !fecha,
        actualizado_por: params.userEmail,
        actualizado_en: new Date().toISOString(),
      })
      .eq('id', ab.id);
    if (error) throw error;
  }

  const { error: insErr } = await supabase.from('periodos').insert({
    docente_id: params.docenteId,
    desde: fecha,
    hasta: null,
    estado: params.estado,
    motivo: params.motivo.trim(),
    hasta_desconocida: false,
    actualizado_por: params.userEmail,
  });
  if (insErr) throw insErr;

  const enListas =
    params.estado === 'baja' || params.estado === 'fallecido'
      ? false
      : params.estado === 'activo'
        ? true
        : (params.enListas ?? true);

  const { error: uErr } = await supabase
    .from('docentes')
    .update({
      estado: params.estado,
      fecha_baja: params.estado === 'baja' || params.estado === 'fallecido' ? fecha : null,
      en_listas: enListas,
      actualizado_por: params.userEmail,
      actualizado_en: new Date().toISOString(),
    })
    .eq('id', params.docenteId);
  if (uErr) throw uErr;
}

export async function completarFechaPendiente(
  docenteId: number,
  periodosDoc: PeriodoRow[],
  fecha: string,
  userEmail: string
): Promise<void> {
  const pend = periodosDoc.filter((p) => p.hasta_desconocida).sort((a, b) => b.id - a.id)[0];
  if (!pend) throw new Error('No hay fecha pendiente para completar.');
  const { error: e1 } = await supabase
    .from('periodos')
    .update({ hasta: fecha, hasta_desconocida: false, actualizado_por: userEmail, actualizado_en: new Date().toISOString() })
    .eq('id', pend.id);
  if (e1) throw e1;

  const sig = periodosDoc.find((p) => p.id > pend.id && !p.desde);
  if (sig) {
    await supabase
      .from('periodos')
      .update({ desde: fecha, actualizado_por: userEmail, actualizado_en: new Date().toISOString() })
      .eq('id', sig.id);
    if (sig.estado === 'baja' || sig.estado === 'fallecido') {
      await supabase
        .from('docentes')
        .update({ fecha_baja: fecha, actualizado_por: userEmail, actualizado_en: new Date().toISOString() })
        .eq('id', docenteId);
    }
  }
}

export async function eliminarPeriodo(
  docenteId: number,
  periodoId: number,
  periodosDoc: PeriodoRow[],
  userEmail: string
): Promise<void> {
  if (periodosDoc.length <= 1) throw new Error('No se puede quitar el único período del docente.');
  const obj = periodosDoc.find((p) => p.id === periodoId);
  if (!obj) return;
  const eraAbierto = !obj.hasta && !obj.hasta_desconocida;
  const { error } = await supabase.from('periodos').delete().eq('id', periodoId);
  if (error) throw error;

  const rest = periodosDoc.filter((p) => p.id !== periodoId).sort((a, b) => a.id - b.id);
  const hayAbierto = rest.some((p) => !p.hasta && !p.hasta_desconocida);
  if (eraAbierto && !hayAbierto && rest.length) {
    const ult = rest[rest.length - 1];
    await supabase
      .from('periodos')
      .update({ hasta: null, hasta_desconocida: false, actualizado_por: userEmail })
      .eq('id', ult.id);
    await supabase
      .from('docentes')
      .update({
        estado: ult.estado,
        fecha_baja: ult.estado === 'baja' || ult.estado === 'fallecido' ? ult.desde : null,
        en_listas: ult.estado !== 'baja' && ult.estado !== 'fallecido',
        actualizado_por: userEmail,
      })
      .eq('id', docenteId);
  }
}

export async function unificarDocentesRPC(principalId: number, duplicadoId: number) {
  const { data, error } = await supabase.rpc('unificar_docentes', {
    p_principal_id: principalId,
    p_duplicado_id: duplicadoId,
  });
  if (error) throw error;
  return data;
}

export async function eliminarDocenteSeguro(docenteId: number): Promise<void> {
  // Desvincular hs_filas antes (el FK ya tiene ON DELETE SET NULL, pero aseguramos explícitamente)
  await supabase.from('hs_filas').update({ docente_id: null }).eq('docente_id', docenteId);
  const { error } = await supabase.from('docentes').delete().eq('id', docenteId);
  if (error) throw error;
}

// ── HORAS PLANTA (GUARDADO ATÓMICO POR FILA — MULTI-PC SEGURO) ─────────────

export async function guardarFilaHoras(
  id: number,
  cambios: Partial<Pick<HsFilaRow, 'anterior' | 'sub_1' | 'sub_2' | 'nosub_1' | 'nosub_2' | 'fuera' | 'nota'>>,
  userEmail: string
): Promise<void> {
  const { error } = await supabase
    .from('hs_filas')
    .update({ ...cambios, actualizado_por: userEmail, actualizado_en: new Date().toISOString() })
    .eq('id', id);
  if (error) throw error;
}

export async function guardarMetadatosHorasAnio(
  anio: number,
  cambios: Partial<Pick<HsAnioRow, 'corte' | 'escuela_1' | 'escuela_2' | 'anotaciones'>>,
  userEmail: string
): Promise<void> {
  const { error } = await supabase
    .from('hs_anios')
    .update({ ...cambios, actualizado_por: userEmail, actualizado_en: new Date().toISOString() })
    .eq('anio', anio);
  if (error) throw error;
}

export async function crearPlanillaHorasAnio(
  anio: number,
  anioBase: HsAnioRow | null,
  filasBase: HsFilaRow[],
  userEmail: string
): Promise<void> {
  const leyenda = anioBase
    ? anioBase.anotaciones
        .split('\n')
        .filter((x) => x.trim() && !x.trimStart().startsWith('*'))
        .join('\n')
    : '';
  const { error: e1 } = await supabase.from('hs_anios').insert({
    anio,
    corte: `AL 31/03/${anio}`,
    escuela_1: anioBase?.escuela_1 || '4258',
    escuela_2: anioBase?.escuela_2 || '4991',
    anotaciones: leyenda,
    actualizado_por: userEmail,
  });
  if (e1) throw e1;

  if (filasBase.length) {
    const ordenadas = [...filasBase].sort((a, b) => a.orden - b.orden || a.id - b.id);
    const nuevas = ordenadas
      .filter((f) => {
        const tot = totalHoras([f.sub_1, f.sub_2, f.nosub_1, f.nosub_2, f.fuera]);
        return tot !== '' && tot !== '0';
      })
      .map((f, idx) => ({
        anio,
        docente_id: f.docente_id,
        nombre: f.nombre,
        orden: idx + 1,
        anterior: null,
        sub_1: '',
        sub_2: '',
        nosub_1: '',
        nosub_2: '',
        fuera: '',
        nota: '',
        actualizado_por: userEmail,
      }));
    if (nuevas.length) {
      const { error: e2 } = await supabase.from('hs_filas').insert(nuevas);
      if (e2) throw e2;
    }
  }
}

export async function vaciarHorasAnio(anio: number, userEmail: string): Promise<void> {
  const { error } = await supabase
    .from('hs_filas')
    .update({
      sub_1: '',
      sub_2: '',
      nosub_1: '',
      nosub_2: '',
      fuera: '',
      nota: '',
      actualizado_por: userEmail,
      actualizado_en: new Date().toISOString(),
    })
    .eq('anio', anio);
  if (error) throw error;
}

export async function eliminarPlanillaHorasAnio(anio: number): Promise<void> {
  const { error } = await supabase.from('hs_anios').delete().eq('anio', anio);
  if (error) throw error;
}

export async function agregarDocenteAPlanilla(anio: number, docente: DocenteRow, orden: number, userEmail: string) {
  const { error } = await supabase.from('hs_filas').insert({
    anio,
    docente_id: docente.id,
    nombre: `${docente.apellido.toUpperCase()}, ${docente.nombre}`,
    orden,
    actualizado_por: userEmail,
  });
  if (error) throw error;
}

export async function quitarFilaHoras(id: number) {
  const { error } = await supabase.from('hs_filas').delete().eq('id', id);
  if (error) throw error;
}

export async function vincularFilaHoras(filaId: number, docenteId: number, userEmail: string) {
  const { error } = await supabase
    .from('hs_filas')
    .update({ docente_id: docenteId, actualizado_por: userEmail, actualizado_en: new Date().toISOString() })
    .eq('id', filaId);
  if (error) throw error;
}

export async function reemplazarHorasDesdeImport(
  anio: number,
  meta: { corte: string; escuela_1: string; escuela_2: string; anotaciones: string },
  filas: Array<{
    docente_id: number | null;
    nombre: string;
    anterior: string | null;
    sub_1: string;
    sub_2: string;
    nosub_1: string;
    nosub_2: string;
    fuera: string;
    nota: string;
  }>,
  userEmail: string
) {
  const { error: eAnio } = await supabase.from('hs_anios').upsert(
    {
      anio,
      corte: meta.corte || `AL 31/03/${anio}`,
      escuela_1: meta.escuela_1 || '4258',
      escuela_2: meta.escuela_2 || '4991',
      anotaciones: meta.anotaciones,
      actualizado_por: userEmail,
      actualizado_en: new Date().toISOString(),
    },
    { onConflict: 'anio' }
  );
  if (eAnio) throw eAnio;

  await supabase.from('hs_filas').delete().eq('anio', anio);
  if (filas.length) {
    const vistosDoc = new Set<number>();
    const payload = filas.map((f, idx) => {
      let did = f.docente_id;
      if (did && vistosDoc.has(did)) did = null;
      if (did) vistosDoc.add(did);
      const obj: Record<string, unknown> = {
        anio,
        docente_id: did,
        nombre: f.nombre,
        orden: idx + 1,
        anterior: f.anterior,
        nota: f.nota,
        actualizado_por: userEmail,
      };
      for (const c of HS_COLUMNAS) obj[c] = f[c];
      return obj;
    });
    const { error } = await supabase.from('hs_filas').insert(payload);
    if (error) throw error;
  }
}

// ── JORNADAS, CONSTANCIAS Y PLANTILLAS ──────────────────────────────────────

export async function crearEvento(titulo: string, fecha: string, horas: number, userEmail: string) {
  const { data, error } = await supabase
    .from('eventos')
    .insert({ titulo: titulo.trim(), fecha, horas, actualizado_por: userEmail })
    .select('*')
    .single();
  if (error) throw error;
  return data as EventoRow;
}

export async function eliminarEvento(id: number) {
  const { error } = await supabase.from('eventos').delete().eq('id', id);
  if (error) throw error;
}

export async function guardarAsistentesEvento(eventoId: number, docenteIds: number[], actuales: AsistenciaRow[]) {
  const mapAct = new Map(actuales.filter((a) => a.evento_id === eventoId).map((a) => [a.docente_id, a.emitida]));
  const nuevosSet = new Set(docenteIds);
  const aBorrar = [...mapAct.keys()].filter((id) => !nuevosSet.has(id));
  if (aBorrar.length) {
    await supabase.from('asistencias').delete().eq('evento_id', eventoId).in('docente_id', aBorrar);
  }
  const aInsertar = docenteIds
    .filter((id) => !mapAct.has(id))
    .map((docente_id) => ({ evento_id: eventoId, docente_id, emitida: null }));
  if (aInsertar.length) {
    const { error } = await supabase.from('asistencias').insert(aInsertar);
    if (error) throw error;
  }
}

export async function marcarConstanciasJornadaEmitidas(eventoId: number, docenteIds: number[]) {
  if (!docenteIds.length) return;
  const hoy = new Date().toISOString().slice(0, 10);
  const rows = docenteIds.map((docente_id) => ({ evento_id: eventoId, docente_id, emitida: hoy }));
  const { error } = await supabase
    .from('asistencias')
    .upsert(rows, { onConflict: 'evento_id,docente_id' });
  if (error) throw error;
}

export async function registrarConstanciaLaboral(
  payload: Omit<ConstanciaLaboralRow, 'id' | 'emitida_en'>
) {
  const { error } = await supabase.from('constancias_laborales').insert(payload);
  if (error) throw error;
}

export async function eliminarConstanciaLaboral(id: number) {
  const { error } = await supabase.from('constancias_laborales').delete().eq('id', id);
  if (error) throw error;
}

export async function registrarConstanciaGeneral(
  payload: Omit<ConstanciaGeneralRow, 'id' | 'emitida_en'>
) {
  const { error } = await supabase.from('constancias_generales').insert(payload);
  if (error) throw error;
}

export async function eliminarConstanciaGeneral(id: number) {
  const { error } = await supabase.from('constancias_generales').delete().eq('id', id);
  if (error) throw error;
}

export async function guardarPlantilla(params: {
  id?: number;
  nombre: string;
  uso: UsoPlantilla;
  meta: PlantillaMeta;
  predeterminada?: boolean;
  userEmail: string;
}): Promise<PlantillaRow> {
  if (params.predeterminada) {
    // Quitar predeterminada previa de ese mismo uso
    await supabase
      .from('plantillas')
      .update({ predeterminada_para: '' })
      .eq('uso', params.uso);
  }
  const base = {
    nombre: params.nombre.trim(),
    uso: params.uso,
    meta: params.meta,
    editable: true,
    actualizado_por: params.userEmail,
    actualizado_en: new Date().toISOString(),
    ...(params.predeterminada !== undefined
      ? { predeterminada_para: params.predeterminada ? params.uso : '' }
      : {}),
  };

  if (params.id) {
    const { data, error } = await supabase
      .from('plantillas')
      .update(base)
      .eq('id', params.id)
      .select('*')
      .single();
    if (error) throw error;
    return data as PlantillaRow;
  }
  const { data, error } = await supabase
    .from('plantillas')
    .insert({ ...base, predeterminada_para: params.predeterminada ? params.uso : '' })
    .select('*')
    .single();
  if (error) throw error;
  return data as PlantillaRow;
}

export async function predeterminarPlantilla(uso: UsoPlantilla, plantillaId: number | null) {
  await supabase.from('plantillas').update({ predeterminada_para: '' }).eq('uso', uso);
  if (plantillaId) {
    const { error } = await supabase
      .from('plantillas')
      .update({ predeterminada_para: uso })
      .eq('id', plantillaId);
    if (error) throw error;
  }
}

export async function eliminarPlantilla(id: number) {
  const { error } = await supabase.from('plantillas').delete().eq('id', id);
  if (error) throw error;
}

// ── INSTITUCIONES, CAMPOS EXTRA, USUARIOS Y FERIADOS ────────────────────────

export async function guardarInstitucion(datos: Partial<InstitucionRow>, userEmail: string) {
  const payload = {
    escuela: (datos.escuela || '').trim(),
    cue: (datos.cue || '').trim(),
    diegep: (datos.diegep || '').trim(),
    distrito: (datos.distrito || '').trim(),
    representante_legal: (datos.representante_legal || '').trim(),
    nivel: (datos.nivel || '').trim(),
    region: (datos.region || '').trim(),
    sello: (datos.sello || '').trim(),
    actualizado_por: userEmail,
    actualizado_en: new Date().toISOString(),
  };
  if (datos.id) {
    const { error } = await supabase.from('instituciones').update(payload).eq('id', datos.id);
    if (error) throw error;
  } else {
    const { error } = await supabase.from('instituciones').insert(payload);
    if (error) throw error;
  }
}

export async function agregarCampoExtra(nombre: string) {
  const { error } = await supabase.from('campos_extra').insert({ nombre: nombre.trim() });
  if (error) throw error;
}

export async function eliminarCampoExtra(id: number) {
  const { error } = await supabase.from('campos_extra').delete().eq('id', id);
  if (error) throw error;
}

export async function guardarUsuarioHabilitado(email: string, rol: 'admin' | 'editor' | 'lectura', notas: string) {
  const { error } = await supabase.from('usuarios_habilitados').upsert(
    { email: email.trim().toLowerCase(), rol, notas: notas.trim(), activo: true },
    { onConflict: 'email' }
  );
  if (error) throw error;
}

export async function toggleUsuarioHabilitado(email: string, activo: boolean) {
  const { error } = await supabase
    .from('usuarios_habilitados')
    .update({ activo })
    .eq('email', email);
  if (error) throw error;
}

export const DEFAULT_DRIVE_FOLDER_ID = '1mAMBHaPfPD6Vjuge_cxqutID4k7uyZJ7';

export interface ResultadoDrive {
  fileId: string;
  url: string;
  nombre: string;
  carpeta: string;
}

export async function guardarConstanciaEnDrive(params: {
  nombreArchivo: string;
  pdfBase64: string;
  anio: string;
  categoria: string;
}): Promise<ResultadoDrive> {
  const { data: ses } = await supabase.auth.getSession();
  const token = ses.session?.access_token;
  if (!token) {
    throw new Error('Tu sesión venció. Volvé a ingresar para guardar en Drive.');
  }
  const res = await fetch('/api/guardar-drive', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify(params),
  });
  const data = (await res.json().catch(() => null)) as
    | ({ ok: true } & ResultadoDrive)
    | { ok: false; error?: string }
    | null;
  if (!res.ok || !data || !data.ok) {
    throw new Error(
      (data && 'error' in data && data.error) || `No se pudo guardar en Google Drive (HTTP ${res.status}).`
    );
  }
  return {
    fileId: data.fileId,
    url: data.url,
    nombre: data.nombre,
    carpeta: data.carpeta,
  };
}

export async function guardarConfigApp(clave: string, valor: string, userEmail: string) {
  const { error } = await supabase.from('config_app').upsert(
    {
      clave,
      valor,
      actualizado_por: userEmail,
      actualizado_en: new Date().toISOString(),
    },
    { onConflict: 'clave' }
  );
  if (error) throw error;
}

export async function agregarPeriodoHistorico(docenteId: number, anio: number, userEmail: string) {
  const desde = `${anio}-01-01`;
  const hasta = `${anio}-12-31`;
  const { error } = await supabase.from('periodos').insert({
    docente_id: docenteId,
    desde,
    hasta,
    estado: 'activo',
    motivo: `Importado de lista ${anio}`,
    hasta_desconocida: false,
    actualizado_por: userEmail,
  });
  if (error) throw error;
}

/**
 * Consulta feriados nacionales de ArgentinaDatos (`https://api.argentinadatos.com/v1/feriados/{anio}`)
 * a través de `/api/feriados/:anio` en el Worker de Cloudflare (con fallback directo en desarrollo local).
 */
export async function consultarFeriadosArgentina(
  anio: number,
  incluirEscolares = true
): Promise<FeriadoItem[]> {
  try {
    const res = await fetch(`/api/feriados/${anio}?escolares=${incluirEscolares ? '1' : '0'}`);
    if (res.ok) {
      const data = await res.json();
      if (data.ok && Array.isArray(data.feriados)) return data.feriados as FeriadoItem[];
    }
  } catch {
    // fallback en dev local sin Wrangler
  }

  const resDirect = await fetch(`https://api.argentinadatos.com/v1/feriados/${anio}`);
  if (!resDirect.ok) throw new Error(`No se pudieron traer los feriados de ${anio}.`);
  const raw = (await resDirect.json()) as Array<{ fecha: string; nombre: string; tipo: string }>;
  const lista: FeriadoItem[] = raw
    .filter((x) => /^\d{4}-\d{2}-\d{2}$/.test(String(x.fecha || '')))
    .map((x) => ({ fecha: x.fecha, nombre: x.nombre || '', tipo: x.tipo || '' }));
  if (incluirEscolares) {
    const set = new Set(lista.map((x) => x.fecha));
    for (const [m, d, n] of [
      ['09', '11', 'Día del Maestro'],
      ['09', '21', 'Día del Estudiante'],
    ] as const) {
      const iso = `${anio}-${m}-${d}`;
      if (!set.has(iso)) lista.push({ fecha: iso, nombre: n, tipo: 'escolar' });
    }
  }
  return lista.sort((a, b) => a.fecha.localeCompare(b.fecha));
}
