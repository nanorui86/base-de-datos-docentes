import assert from 'node:assert/strict';
import test from 'node:test';
import {
  compararHoras,
  computarFilasAnio,
  dudososHoras,
  formatearHoras,
  leerCeldaHoras,
  sinLlamadas,
  totalHoras,
} from '../src/lib/horas.ts';
import {
  activosEn,
  detectarDuplicadosPeriodos,
  formatearDni,
  normalizarDni,
} from '../src/lib/historial.ts';
import {
  fechaEnLetras,
  parsearEstilosLinea,
  reemplazarMarcadores,
  tratamientoConArticulo,
} from '../src/lib/constancias.ts';
import worker from '../../worker/index.js';

test('horas.ts — aritmética exacta y parseo idéntico a basedocentes/horas.py', () => {
  // Suma con + y decimales con coma (0,1 + 0,2 = 0,3 exacto sin error flotante)
  assert.equal(totalHoras(['0,1', '0,2']), '0,3');
  assert.equal(totalHoras(['3+6+1', '4,5+0,5']), '15');

  // Llamadas al pie (*) no alteran las horas ni los códigos
  const c = leerCeldaHoras('12+3*');
  assert.equal(c.unidades, 150000);
  assert.equal(c.llamadas, true);
  assert.deepEqual(c.dudosos, []);
  assert.equal(sinLlamadas('12+3*'), '12+3');

  // Códigos institucionales (C, P, BIBLIO) no suman horas pero se conservan primero (paridad horas.py)
  assert.equal(totalHoras(['C+9', 'BIBLIO']), 'C+BIBLIO+9');
  assert.equal(formatearHoras(leerCeldaHoras('2,25+1,75').unidades), '4');

  // Tokens no reconocibles (dudosos) se señalan para Revisar
  assert.deepEqual(dudososHoras(['12+???', '4']), ['???']);

  // Comparación de horas y detección de licencia vs baja (textos exactos de horas.py)
  const cmpLic = compararHoras('12', '0', 'LIC médica');
  assert.equal(cmpLic.texto, 'En licencia · antes 12 hs');

  const cmpBaja = compararHoras('12', '0', '');
  assert.equal(cmpBaja.texto, 'BAJA 12 hs');

  const cmpSube = compararHoras('10', '14', '');
  assert.equal(cmpSube.texto, 'Sube 4 hs');

  const cmpCod = compararHoras('10 + C', '10 + BIBLIO', '');
  assert.equal(cmpCod.texto, 'Igual · Cambia: +BIBLIO, -C');

  // Filas computadas con anterior encadenado del año previo
  const todas = [
    {
      id: 1, anio: 2025, docente_id: 10, nombre: 'GARCÍA, Laura', orden: 1,
      anterior: '10', sub_1: '12', sub_2: '', nosub_1: '', nosub_2: '', fuera: '', nota: '',
    },
    {
      id: 2, anio: 2026, docente_id: 10, nombre: 'GARCÍA, Laura', orden: 1,
      anterior: null, sub_1: '14', sub_2: '', nosub_1: '', nosub_2: '', fuera: '', nota: '',
    },
  ];
  const res = computarFilasAnio(todas, 2026);
  assert.equal(res[0].anteriorCalc, '12');
  assert.equal(res[0].total, '14');
  assert.equal(res[0].comparacion, 'Sube 2 hs');
  assert.equal(res[0].tieneCambio, true);
});

test('historial.ts — activosEn respeta jubilados, licencias, bajas y en_listas', () => {
  const docentes = [
    {
      id: 1, apellido: 'GARCÍA', nombre: 'Laura', tratamiento: 'Prof.', dni: '28451902',
      cohorte: '', email: '', telefono: '', telefono2: '', fecha_nacimiento: null,
      cargo: '', turno: '', estado: 'activo', fecha_ingreso: '2020-03-01', fecha_baja: null,
      observaciones: '', busqueda: '', institucion_id: 1, en_listas: true,
    },
    {
      id: 2, apellido: 'PÉREZ', nombre: 'Carlos', tratamiento: 'Prof.', dni: '22111333',
      cohorte: '', email: '', telefono: '', telefono2: '', fecha_nacimiento: null,
      cargo: '', turno: '', estado: 'jubilado', fecha_ingreso: '2010-03-01', fecha_baja: null,
      observaciones: '', busqueda: '', institucion_id: 1, en_listas: true,
    },
    {
      id: 3, apellido: 'LÓPEZ', nombre: 'María', tratamiento: 'Prof.', dni: '30999888',
      cohorte: '', email: '', telefono: '', telefono2: '', fecha_nacimiento: null,
      cargo: '', turno: '', estado: 'licencia', fecha_ingreso: '2019-03-01', fecha_baja: null,
      observaciones: '', busqueda: '', institucion_id: 1, en_listas: false,
    },
    {
      id: 4, apellido: 'RUIZ', nombre: 'Jorge', tratamiento: 'Prof.', dni: '25000111',
      cohorte: '', email: '', telefono: '', telefono2: '', fecha_nacimiento: null,
      cargo: '', turno: '', estado: 'baja', fecha_ingreso: '2018-03-01', fecha_baja: '2025-06-01',
      observaciones: '', busqueda: '', institucion_id: 1, en_listas: false,
    },
  ];
  const periodos = [
    { id: 1, docente_id: 1, desde: '2020-03-01', hasta: null, estado: 'activo', motivo: '', hasta_desconocida: false },
    { id: 2, docente_id: 2, desde: '2010-03-01', hasta: null, estado: 'jubilado', motivo: '', hasta_desconocida: false },
    { id: 3, docente_id: 3, desde: '2019-03-01', hasta: null, estado: 'licencia', motivo: '', hasta_desconocida: false },
    { id: 4, docente_id: 4, desde: '2018-03-01', hasta: '2025-06-01', estado: 'activo', motivo: '', hasta_desconocida: false },
    { id: 5, docente_id: 4, desde: '2025-06-01', hasta: null, estado: 'baja', motivo: '', hasta_desconocida: false },
  ];

  const act2026 = activosEn(docentes, periodos, 2026, { excluirBajas: true });
  // Activo (1) y Jubilado con en_listas=true (2) figuran; Licencia con en_listas=false (3) y Baja (4) no
  assert.deepEqual(act2026.map((d) => d.id), [1, 2]);

  // Histórico 2025 (sin excluir bajas): incluye a los 4 porque Ruiz estuvo activo hasta junio 2025
  const hist2025 = activosEn(docentes, periodos, 2025, { excluirBajas: false });
  assert.deepEqual(hist2025.map((d) => d.id), [1, 3, 2, 4]);

  assert.equal(normalizarDni('28.451.902'), '28451902');
  assert.equal(formatearDni('28451902'), '28.451.902');

  const dups = detectarDuplicadosPeriodos([
    { id: 10, docente_id: 1, desde: '2024-01-01', hasta: null, estado: 'activo', motivo: '', hasta_desconocida: false },
    { id: 11, docente_id: 1, desde: '2024-01-01', hasta: null, estado: 'activo', motivo: '', hasta_desconocida: false },
  ]);
  assert.equal(dups.size, 2);
});

test('constancias.ts — fechaEnLetras, tratamientoConArticulo y estilos inline', () => {
  assert.equal(fechaEnLetras('2026-03-01'), 'al primer día del mes de marzo del año dos mil veintiséis');
  assert.equal(fechaEnLetras('2026-12-15'), 'a los quince días del mes de diciembre del año dos mil veintiséis');
  assert.equal(tratamientoConArticulo('Prof.'), 'el Prof.');
  assert.equal(tratamientoConArticulo('Sra.'), 'la Sra.');
  assert.equal(reemplazarMarcadores('Hola {{ nombre }}', { nombre: 'Laura' }), 'Hola Laura');

  const runs = parsearEstilosLinea('Normal **negrita** *cursiva* __subrayado__');
  assert.deepEqual(runs, [
    { texto: 'Normal ' },
    { texto: 'negrita', negrita: true },
    { texto: ' ' },
    { texto: 'cursiva', cursiva: true },
    { texto: ' ' },
    { texto: 'subrayado', subrayado: true },
  ]);
});

test('worker/index.js — /api/health y validación de /api/feriados/:anio', async () => {
  const resHealth = await worker.fetch(new Request('https://docentes-hoelters.secundaria.workers.dev/api/health'), {});
  assert.equal(resHealth.status, 200);
  const bodyHealth = await resHealth.json();
  assert.equal(bodyHealth.ok, true);
  assert.equal(bodyHealth.servicio, 'docentes-hoelters');

  // Año fuera de rango devuelve 400
  const resBad = await worker.fetch(new Request('https://docentes-hoelters.secundaria.workers.dev/api/feriados/1800'), {});
  assert.equal(resBad.status, 400);

  // Mock de ArgentinaDatos API: verifica normalización + feriados escolares PBA (11/09 y 21/09)
  const origFetch = globalThis.fetch;
  globalThis.fetch = async () =>
    new Response(
      JSON.stringify([
        { fecha: '2026-05-25', tipo: 'inamovible', nombre: 'Día de la Revolución de Mayo' },
        { fecha: '2026-07-09', tipo: 'inamovible', nombre: 'Día de la Independencia' },
      ]),
      { status: 200, headers: { 'Content-Type': 'application/json' } }
    );
  try {
    const resFer = await worker.fetch(
      new Request('https://docentes-hoelters.secundaria.workers.dev/api/feriados/2026?escolares=1'),
      {}
    );
    assert.equal(resFer.status, 200);
    const bodyFer = await resFer.json();
    assert.equal(bodyFer.ok, true);
    assert.equal(bodyFer.cantidad, 4);
    assert.deepEqual(
      bodyFer.feriados.map((f) => f.fecha),
      ['2026-05-25', '2026-07-09', '2026-09-11', '2026-09-21']
    );
  } finally {
    globalThis.fetch = origFetch;
  }
});
