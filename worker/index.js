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

const SUPABASE_URL = 'https://flkrrpiiigwtzpowqxjr.supabase.co';
const SUPABASE_ANON_KEY = 'sb_publishable_Z5QZJgGtqT3kG4GpZ4ggew_dMiIaDvk';
const DEFAULT_DRIVE_FOLDER_ID = '1mAMBHaPfPD6Vjuge_cxqutID4k7uyZJ7';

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

async function handleGuardarDrive(request) {
  const authHeader = request.headers.get('Authorization') || '';
  if (!authHeader.startsWith('Bearer ') || authHeader.length < 20) {
    return json({ ok: false, error: 'Sesión no válida. Volvé a iniciar sesión.' }, 401, {
      'Cache-Control': 'no-store',
    });
  }

  let body;
  try {
    body = await request.json();
  } catch {
    return json({ ok: false, error: 'Solicitud JSON inválida.' }, 400, { 'Cache-Control': 'no-store' });
  }

  const nombreArchivo = String(body?.nombreArchivo || '').trim();
  const pdfBase64 = String(body?.pdfBase64 || '').trim();
  const anio = String(body?.anio || '').trim();
  const categoria = String(body?.categoria || '').trim();

  if (!nombreArchivo || !pdfBase64) {
    return json({ ok: false, error: 'Falta el nombre o el contenido del PDF.' }, 400, {
      'Cache-Control': 'no-store',
    });
  }
  if (pdfBase64.length > 15_000_000) {
    return json({ ok: false, error: 'El PDF supera el tamaño máximo permitido (10 MB).' }, 413, {
      'Cache-Control': 'no-store',
    });
  }

  // Leer configuración desde docentes.config_app usando el JWT del usuario:
  // Supabase RLS garantiza que solo usuarios activos en usuarios_habilitados puedan leerla.
  let cfg = {};
  try {
    const cfgRes = await fetch(
      `${SUPABASE_URL}/rest/v1/config_app?select=clave,valor&clave=in.(drive_script_url,drive_script_token,drive_folder_id)`,
      {
        headers: {
          apikey: SUPABASE_ANON_KEY,
          Authorization: authHeader,
          'Accept-Profile': 'docentes',
          Accept: 'application/json',
        },
      }
    );
    if (!cfgRes.ok) {
      return json(
        { ok: false, error: `No se pudo verificar tu permiso en Supabase (HTTP ${cfgRes.status}).` },
        403,
        { 'Cache-Control': 'no-store' }
      );
    }
    const rows = await cfgRes.json();
    if (Array.isArray(rows)) {
      for (const r of rows) {
        if (r && r.clave) cfg[r.clave] = String(r.valor || '').trim();
      }
    }
  } catch (err) {
    return json(
      { ok: false, error: `Error consultando configuración de Drive: ${err?.message || err}` },
      502,
      { 'Cache-Control': 'no-store' }
    );
  }

  const scriptUrl = cfg.drive_script_url || '';
  const scriptToken = cfg.drive_script_token || '';
  const folderId = cfg.drive_folder_id || DEFAULT_DRIVE_FOLDER_ID;

  if (!scriptUrl || !scriptToken) {
    return json(
      {
        ok: false,
        error: 'Falta conectar Google Drive. Cargá la URL y clave del conector en Configuración → Google Drive.',
      },
      412,
      { 'Cache-Control': 'no-store' }
    );
  }

  try {
    const gasRes = await fetch(scriptUrl, {
      method: 'POST',
      redirect: 'follow',
      headers: { 'Content-Type': 'text/plain; charset=utf-8' },
      body: JSON.stringify({
        token: scriptToken,
        folderId,
        anio,
        categoria,
        nombreArchivo,
        pdfBase64,
      }),
    });
    const text = await gasRes.text();
    let data = null;
    try {
      data = JSON.parse(text);
    } catch {
      return json(
        {
          ok: false,
          error: `Google Apps Script devolvió una respuesta inesperada (HTTP ${gasRes.status}). Verificá que la implementación esté publicada con acceso "Cualquier usuario".`,
        },
        502,
        { 'Cache-Control': 'no-store' }
      );
    }
    if (!data?.ok) {
      return json({ ok: false, error: data?.error || 'No se pudo guardar el archivo en Drive.' }, 502, {
        'Cache-Control': 'no-store',
      });
    }
    return json(data, 200, { 'Cache-Control': 'no-store' });
  } catch (err) {
    return json(
      { ok: false, error: `Error conectando con Google Drive: ${err?.message || err}` },
      502,
      { 'Cache-Control': 'no-store' }
    );
  }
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

    if (url.pathname === '/api/guardar-drive' && request.method === 'POST') {
      return handleGuardarDrive(request);
    }

    if (url.pathname === '/api/health') {
      return json({ ok: true, servicio: 'docentes-hoelters', version: '3.7.1' }, 200, {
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
