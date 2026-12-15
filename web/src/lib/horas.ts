/**
 * Motor exacto de Horas Planta — paridad 100% con `basedocentes/horas.py`.
 * Usa aritmética entera en diezmilésimas (escala 10000) para eliminar cualquier error
 * de coma flotante (0.1 + 0.2 === 0.3 exacto).
 */
import type { HsFilaRow } from '../types';

const ESCALA = 10000;
const RE_NUMERO = /^\d+(?:[.,]\d+)?$/;
const RE_CODIGO = /^[A-Za-zÁÉÍÓÚÜÑáéíóúüñ.\s]{1,14}$/;
const RE_LLAMADA = /^(.*?)\s*\*+\d*\s*$/;
const RE_LICENCIA = /\blic/i;
const RE_QUITAR_LLAMADA = /\s*\*+\d*/g;

export const HS_COLUMNAS = ['sub_1', 'sub_2', 'nosub_1', 'nosub_2', 'fuera'] as const;
export type HsColumna = (typeof HS_COLUMNAS)[number];

export interface CeldaHoras {
  unidades: number; // horas * ESCALA (entero exacto)
  codigos: string[];
  llamadas: boolean;
  dudosos: string[];
}

export interface ComparacionHoras {
  unidadesAntes: number;
  unidadesAhora: number;
  diferencia: number;
  texto: string;
}

export interface FilaHorasComputada extends HsFilaRow {
  anteriorFijo: boolean;
  anteriorCalc: string;
  total: string;
  totalUnidades: number;
  comparacion: string;
  dudosas: string[];
  vinculada: boolean;
  tieneCambio: boolean;
}

function parseExacto(texto: string): number {
  const norm = texto.replace(',', '.');
  const [entStr, decStr = ''] = norm.split('.');
  const ent = Number(entStr) || 0;
  const decPadded = (decStr + '0000').slice(0, 4);
  const dec = Number(decPadded) || 0;
  return ent * ESCALA + dec;
}

export function leerCeldaHoras(valor: unknown): CeldaHoras {
  const c: CeldaHoras = { unidades: 0, codigos: [], llamadas: false, dudosos: [] };
  if (valor === null || valor === undefined) return c;
  if (typeof valor === 'number' && Number.isFinite(valor)) {
    c.unidades = Math.round(valor * ESCALA);
    return c;
  }
  for (const crudo of String(valor).split('+')) {
    let t = crudo.trim();
    const llamada = RE_LLAMADA.exec(t);
    if (llamada) {
      c.llamadas = true;
      t = llamada[1].trim();
    }
    if (!t || t === '-') continue;
    if (RE_NUMERO.test(t)) {
      c.unidades += parseExacto(t);
    } else {
      c.codigos.push(t);
      if (!RE_CODIGO.test(t)) {
        c.dudosos.push(t);
      }
    }
  }
  return c;
}

export function formatearHoras(unidades: number): string {
  const neg = unidades < 0;
  const abs = Math.abs(Math.round(unidades));
  const ent = Math.floor(abs / ESCALA);
  const rem = abs % ESCALA;
  if (rem === 0) return `${neg ? '-' : ''}${ent}`;
  const dec = String(rem).padStart(4, '0').replace(/0+$/, '');
  return `${neg ? '-' : ''}${ent},${dec}`;
}

function vacio(v: unknown): boolean {
  return v === null || v === undefined || String(v).trim() === '';
}

export function totalHoras(celdas: unknown[]): string {
  if (celdas.every(vacio)) return '';
  let suma = 0;
  const codigos: string[] = [];
  for (const v of celdas) {
    const c = leerCeldaHoras(v);
    suma += c.unidades;
    codigos.push(...c.codigos);
  }
  if (!codigos.length) return formatearHoras(suma);
  const unidos = codigos.join('+');
  return suma === 0 ? unidos : `${unidos}+${formatearHoras(suma)}`;
}

export function dudososHoras(celdas: unknown[]): string[] {
  const out: string[] = [];
  for (const v of celdas) {
    out.push(...leerCeldaHoras(v).dudosos);
  }
  return out;
}

export function compararHoras(antes: unknown, ahora: unknown, nota = ''): ComparacionHoras {
  const a = leerCeldaHoras(antes);
  const b = leerCeldaHoras(ahora);
  const dif = b.unidades - a.unidades;
  if (vacio(antes) && vacio(ahora)) {
    return { unidadesAntes: a.unidades, unidadesAhora: b.unidades, diferencia: dif, texto: '' };
  }
  let texto: string;
  if (dif > 0) {
    texto = `Sube ${formatearHoras(dif)} hs`;
  } else if (dif < 0 && b.unidades === 0 && RE_LICENCIA.test(nota || '')) {
    texto = `En licencia · antes ${formatearHoras(-dif)} hs`;
  } else if (dif < 0) {
    texto = `BAJA ${formatearHoras(-dif)} hs`;
  } else {
    texto = 'Igual';
  }

  const ca = new Map<string, number>();
  const cb = new Map<string, number>();
  for (const x of a.codigos) {
    const k = x.toUpperCase();
    ca.set(k, (ca.get(k) || 0) + 1);
  }
  for (const x of b.codigos) {
    const k = x.toUpperCase();
    cb.set(k, (cb.get(k) || 0) + 1);
  }

  const cambios: string[] = [];
  for (const k of [...cb.keys()].sort()) {
    const diff = (cb.get(k) || 0) - (ca.get(k) || 0);
    for (let i = 0; i < diff; i++) cambios.push(`+${k}`);
  }
  for (const k of [...ca.keys()].sort()) {
    const diff = (ca.get(k) || 0) - (cb.get(k) || 0);
    for (let i = 0; i < diff; i++) cambios.push(`-${k}`);
  }
  if (cambios.length) {
    texto += ` · Cambia: ${cambios.join(', ')}`;
  }

  return { unidadesAntes: a.unidades, unidadesAhora: b.unidades, diferencia: dif, texto };
}

export function sinLlamadas(texto: string): string {
  return (texto || '').replace(RE_QUITAR_LLAMADA, '').trim();
}

function normNombre(s: string): string {
  return (s || '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .trim();
}

function claveFila(f: HsFilaRow): string {
  return f.docente_id ? `d:${f.docente_id}` : `n:${normNombre(f.nombre)}`;
}

export function computarFilasAnio(todasFilas: HsFilaRow[], anio: number): FilaHorasComputada[] {
  const previas = new Map<string, string>();
  for (const f of todasFilas) {
    if (f.anio !== anio - 1) continue;
    previas.set(
      claveFila(f),
      totalHoras([f.sub_1, f.sub_2, f.nosub_1, f.nosub_2, f.fuera])
    );
  }

  return todasFilas
    .filter((f) => f.anio === anio)
    .sort((a, b) => a.orden - b.orden || a.id - b.id)
    .map((f) => {
      const anteriorFijo = f.anterior !== null && f.anterior !== undefined;
      const anteriorCalc = anteriorFijo ? String(f.anterior) : previas.get(claveFila(f)) || '';
      const celdas = [f.sub_1, f.sub_2, f.nosub_1, f.nosub_2, f.fuera];
      const total = totalHoras(celdas);
      const comp = compararHoras(anteriorCalc, total, f.nota);
      const dudosas = dudososHoras([anteriorCalc, ...celdas]);
      return {
        ...f,
        anteriorFijo,
        anteriorCalc,
        total,
        totalUnidades: comp.unidadesAhora,
        comparacion: comp.texto,
        dudosas,
        vinculada: f.docente_id !== null,
        tieneCambio: Boolean(comp.texto && comp.texto !== 'Igual'),
      };
    });
}
