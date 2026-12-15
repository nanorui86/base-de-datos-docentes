/**
 * Reglas puras de docentes, períodos, historial por año y detección de duplicados.
 * Paridad 100% con `basedocentes/docentes.py` y `basedocentes/historial.py`.
 */
import type { DocenteRow, EstadoDocente, PeriodoRow } from '../types';

export const ESTADOS_INFO: Record<EstadoDocente, { label: string; badge: string }> = {
  activo: { label: 'Activo', badge: 'b-ok' },
  jubilado: { label: 'Jubilado', badge: 'b-pri' },
  licencia: { label: 'En licencia', badge: 'b-info' },
  baja: { label: 'Baja', badge: 'b-err' },
  fallecido: { label: 'Fallecido', badge: 'b-mut' },
};

export function sinTildes(texto: string | null | undefined): string {
  return String(texto || '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase();
}

export function normalizarDni(texto: string | null | undefined): string {
  return String(texto || '').replace(/\D/g, '');
}

export function formatearDni(dni: string | null | undefined): string {
  const dig = normalizarDni(dni);
  if (!dig) return String(dni || '').trim();
  return dig.replace(/\B(?=(\d{3})+(?!\d))/g, '.');
}

export function formatearFecha(iso: string | null | undefined): string {
  if (!iso) return '';
  const m = String(iso).match(/^(\d{4})-(\d{2})-(\d{2})/);
  return m ? `${m[3]}/${m[2]}/${m[1]}` : String(iso);
}

export function construirBusqueda(apellido: string, nombre: string, dni: string | null): string {
  return sinTildes(`${apellido} ${nombre} ${normalizarDni(dni)}`).trim();
}

export function conFechaPendiente(periodos: PeriodoRow[]): Set<number> {
  const set = new Set<number>();
  for (const p of periodos) {
    if (p.hasta_desconocida) set.add(p.docente_id);
  }
  return set;
}

/**
 * Calcula qué docentes estuvieron en actividad durante `anio` a partir de sus períodos.
 * Regla confirmada: Jubilado y En licencia figuran (salvo `en_listas = false` al excluir bajas);
 * solo Baja y Fallecido excluyen.
 */
export function activosEn(
  docentes: DocenteRow[],
  periodos: PeriodoRow[],
  anio: number,
  opts?: { excluirBajas?: boolean; incluirJubilados?: boolean; incluirLicencias?: boolean }
): DocenteRow[] {
  const excluirBajas = opts?.excluirBajas ?? false;
  const incluirJubilados = opts?.incluirJubilados ?? true;
  const incluirLicencias = opts?.incluirLicencias ?? true;

  const inicio = `${anio}-01-01`;
  const fin = `${anio}-12-31`;
  const corte = `${new Date().getFullYear() - 1}-12-31`;

  const perPorDoc = new Map<number, PeriodoRow[]>();
  for (const p of periodos) {
    const arr = perPorDoc.get(p.docente_id) || [];
    arr.push(p);
    perPorDoc.set(p.docente_id, arr);
  }

  const activosIds = new Set<number>();
  for (const [docId, arr] of perPorDoc.entries()) {
    arr.sort((a, b) => a.id - b.id);
    for (let i = 0; i < arr.length; i++) {
      const p = arr[i];
      if (!['activo', 'jubilado', 'licencia'].includes(p.estado)) continue;
      let desde = p.desde;
      if (!desde) {
        for (let j = i - 1; j >= 0; j--) {
          if (arr[j].desde) {
            desde = arr[j].desde;
            break;
          }
        }
      }
      const cumpleDesde = !desde || desde <= fin;
      const cumpleHasta =
        (!p.hasta_desconocida && (!p.hasta || p.hasta >= inicio)) ||
        (p.hasta_desconocida && corte >= inicio);
      if (cumpleDesde && cumpleHasta) {
        activosIds.add(docId);
        break;
      }
    }
  }

  return docentes
    .filter((d) => {
      if (!activosIds.has(d.id)) return false;
      if (excluirBajas) {
        if (d.estado === 'baja' || d.estado === 'fallecido') return false;
        if ((d.estado === 'jubilado' || d.estado === 'licencia') && !d.en_listas) return false;
      }
      if (!incluirJubilados && d.estado === 'jubilado') return false;
      if (!incluirLicencias && d.estado === 'licencia') return false;
      return true;
    })
    .sort((a, b) => sinTildes(`${a.apellido} ${a.nombre}`).localeCompare(sinTildes(`${b.apellido} ${b.nombre}`)));
}

/** Detecta períodos duplicados heredados (misma lógica que `docentes.detectar_duplicados_periodos`). */
export function detectarDuplicadosPeriodos(periodos: PeriodoRow[]): Set<number> {
  if (periodos.length < 2) return new Set();
  const dup = new Set<number>();

  // 1) Mismo (estado, desde)
  const porClave = new Map<string, PeriodoRow[]>();
  for (const p of periodos) {
    if (!p.desde) continue;
    const k = `${p.estado}|${p.desde}`;
    const arr = porClave.get(k) || [];
    arr.push(p);
    porClave.set(k, arr);
  }
  for (const grupo of porClave.values()) {
    if (grupo.length < 2) continue;
    const abiertos = grupo.filter((p) => !p.hasta && !p.hasta_desconocida);
    const conservar = abiertos.length
      ? abiertos[abiertos.length - 1].id
      : Math.min(...grupo.map((p) => p.id));
    for (const p of grupo) {
      if (p.id !== conservar) dup.add(p.id);
    }
  }

  // 2) Filas exactas
  const vistos = new Set<string>();
  const porId = [...periodos].sort((a, b) => a.id - b.id);
  for (const p of porId) {
    const k = `${p.estado}|${p.desde || ''}|${p.hasta || ''}|${p.hasta_desconocida ? 1 : 0}`;
    if (vistos.has(k)) dup.add(p.id);
    else vistos.add(k);
  }

  // 3) Consecutivos redundantes
  for (let i = 0; i < porId.length - 1; i++) {
    const ant = porId[i];
    const sig = porId[i + 1];
    if (ant.estado !== sig.estado) continue;
    const mismoSinFecha = !ant.desde && !sig.desde;
    const dobleCierre = ant.estado === 'baja' || ant.estado === 'fallecido';
    if (mismoSinFecha || dobleCierre) {
      if (!sig.hasta && !sig.hasta_desconocida) dup.add(ant.id);
      else dup.add(sig.id);
    }
  }

  return dup;
}

/** Detecta posibles fichas duplicadas para sugerir unificación en la ficha. */
export function candidatosUnificacion(
  actual: DocenteRow,
  todos: DocenteRow[]
): { coincidenciasFuertes: DocenteRow[]; resto: DocenteRow[] } {
  const apAct = sinTildes(actual.apellido).trim();
  const nomAct = sinTildes(actual.nombre).trim().split(/\s+/)[0] || '';
  const dniAct = normalizarDni(actual.dni);

  const fuertes: DocenteRow[] = [];
  const resto: DocenteRow[] = [];

  for (const d of todos) {
    if (d.id === actual.id) continue;
    const mismoDni = Boolean(dniAct && normalizarDni(d.dni) === dniAct);
    const apD = sinTildes(d.apellido).trim();
    const nomD = sinTildes(d.nombre).trim().split(/\s+/)[0] || '';
    const mismoNombre = Boolean(apAct && apD === apAct && nomAct && nomD === nomAct);
    const mismoApellido = Boolean(apAct && apD === apAct);
    if (mismoDni || mismoNombre || mismoApellido) fuertes.push(d);
    else resto.push(d);
  }

  const cmp = (a: DocenteRow, b: DocenteRow) =>
    sinTildes(`${a.apellido} ${a.nombre}`).localeCompare(sinTildes(`${b.apellido} ${b.nombre}`));
  fuertes.sort(cmp);
  resto.sort(cmp);
  return { coincidenciasFuertes: fuertes, resto };
}
