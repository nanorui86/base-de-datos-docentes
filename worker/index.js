/**
 * Cloudflare Worker para Base de Docentes — Colegio Hölters.
 * - Sirve los archivos estáticos de `./web/dist` (SPA fallback a index.html).
 * - Expone `GET /api/feriados/:anio` consultando la API oficial de ArgentinaDatos:
 *   https://api.argentinadatos.com/v1/feriados/{anio}
 *   (sumando opcionalmente los feriados escolares de PBA: Día del Maestro y del Estudiante).
 */

const ESCOLARES_PBA = [
  { mes: 9, dia: 11, nombre: 'Día del Maestro' },
  { mes: 9, dia: 21, nombre: 'Día del Estudiante' },
];

function json(data, status = 200, extraHeaders = {}) {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      'Content-Type': 'application/json; charset=utf-8',
      'Cache-Control': status === 200 ? 'public, max-age=43200' : 'no-store',
      ...extraHeaders,
    },
  });
}

async function handleFeriados(request, anioStr) {
  const anio = Number(anioStr);
  if (!Number.isInteger(anio) || anio < 1990 || anio > 2100) {
    return json({ ok: false, error: 'Año inválido (usá entre 1990 y 2100).' }, 400);
  }

  const url = new URL(request.url);
  const incluirEscolares = url.searchParams.get('escolares') !== '0';

  let lista = [];
  try {
    const apiUrl = `https://api.argentinadatos.com/v1/feriados/${anio}`;
    const res = await fetch(apiUrl, {
      headers: {
        Accept: 'application/json',
        'User-Agent': 'BaseDocentesHoelters/3.0',
      },
      cf: { cacheTtl: 43200, cacheEverything: true },
    });
    if (!res.ok) {
      return json(
        { ok: false, error: `ArgentinaDatos devolvió HTTP ${res.status} para ${anio}.` },
        502
      );
    }
    const raw = await res.json();
    if (!Array.isArray(raw)) {
      return json({ ok: false, error: 'Respuesta inesperada de ArgentinaDatos.' }, 502);
    }
    lista = raw
      .filter((it) => it && typeof it === 'object' && /^\d{4}-\d{2}-\d{2}$/.test(String(it.fecha || '')))
      .map((it) => ({
        fecha: String(it.fecha).trim(),
        nombre: String(it.nombre || '').trim(),
        tipo: String(it.tipo || '').trim(),
      }));
  } catch (err) {
    return json(
      { ok: false, error: `No se pudo consultar ArgentinaDatos: ${err?.message || err}` },
      502
    );
  }

  if (incluirEscolares) {
    const existentes = new Set(lista.map((x) => x.fecha));
    for (const esc of ESCOLARES_PBA) {
      const iso = `${String(anio).padStart(4, '0')}-${String(esc.mes).padStart(2, '0')}-${String(esc.dia).padStart(2, '0')}`;
      if (!existentes.has(iso)) {
        lista.push({ fecha: iso, nombre: esc.nombre, tipo: 'escolar' });
      }
    }
  }

  lista.sort((a, b) => a.fecha.localeCompare(b.fecha));
  return json({ ok: true, anio, cantidad: lista.length, feriados: lista });
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const matchFer = url.pathname.match(/^\/api\/feriados\/(\d{4})$/);
    if (matchFer && request.method === 'GET') {
      return handleFeriados(request, matchFer[1]);
    }

    if (url.pathname === '/api/health') {
      return json({ ok: true, servicio: 'docentes-hoelters', version: '3.4.10' }, 200, {
        'Cache-Control': 'no-store',
      });
    }

    // Servir assets estáticos de ./web/dist
    const res = await env.ASSETS.fetch(request);
    if (res.status === 404 && request.method === 'GET' && !url.pathname.includes('.')) {
      return env.ASSETS.fetch(new Request(new URL('/index.html', url), request));
    }
    return res;
  },
};
