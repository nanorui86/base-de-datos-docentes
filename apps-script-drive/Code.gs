/**
 * Conector liviano de Google Apps Script para Secretaría Hölters.
 * Recibe un PDF en base64 desde el Worker de Cloudflare (autenticado por Supabase RLS)
 * y lo guarda ordenado en la carpeta institucional de Google Drive:
 *   <Carpeta raíz> / <Año> / <Categoría> / Constancia - ...pdf
 */

var DEFAULT_FOLDER_ID = '1mAMBHaPfPD6Vjuge_cxqutID4k7uyZJ7';
var PROP_TOKEN = 'UPLOAD_TOKEN';

function jsonOut_(obj) {
  return ContentService
    .createTextOutput(JSON.stringify(obj))
    .setMimeType(ContentService.MimeType.JSON);
}

/**
 * Ejecutá esta función UNA sola vez desde el editor de Apps Script:
 * 1) Autoriza el permiso de Google Drive en tu cuenta institucional.
 * 2) Verifica el acceso a la carpeta de constancias.
 * 3) Genera (si no existe) y muestra en el Registro la clave secreta para pegar en
 *    Secretaría Hölters → Configuración → Google Drive.
 */
function inicializarYMostrarClave() {
  var props = PropertiesService.getScriptProperties();
  var token = props.getProperty(PROP_TOKEN);
  if (!token) {
    token = 'hltr_' + Utilities.getUuid().replace(/-/g, '');
    props.setProperty(PROP_TOKEN, token);
  }
  var folder = DriveApp.getFolderById(DEFAULT_FOLDER_ID);
  Logger.log('===============================================');
  Logger.log('Carpeta verificada OK: ' + folder.getName());
  Logger.log('ID de carpeta: ' + folder.getId());
  Logger.log('CLAVE SECRETA (pegar en la app): ' + token);
  Logger.log('===============================================');
  return { carpeta: folder.getName(), token: token };
}

function obtenerOCrearSubcarpeta_(parent, nombre) {
  var limpio = String(nombre || '').trim();
  if (!limpio) return parent;
  var it = parent.getFoldersByName(limpio);
  if (it.hasNext()) return it.next();
  return parent.createFolder(limpio);
}

function nombreUnicoEnCarpeta_(folder, nombreBase) {
  var limpio = String(nombreBase || 'Constancia.pdf')
    .replace(/[\\/:*?"<>|]/g, '_')
    .trim();
  if (!/\.pdf$/i.test(limpio)) limpio += '.pdf';
  if (!folder.getFilesByName(limpio).hasNext()) return limpio;
  var sinExt = limpio.replace(/\.pdf$/i, '');
  for (var n = 2; n <= 99; n++) {
    var cand = sinExt + ' (' + n + ').pdf';
    if (!folder.getFilesByName(cand).hasNext()) return cand;
  }
  return sinExt + ' (' + Date.now() + ').pdf';
}

function doGet() {
  return jsonOut_({
    ok: true,
    servicio: 'secretaria-hoelters-drive',
    configurado: Boolean(PropertiesService.getScriptProperties().getProperty(PROP_TOKEN)),
  });
}

function doPost(e) {
  try {
    var raw = (e && e.postData && e.postData.contents) ? e.postData.contents : '';
    if (!raw) return jsonOut_({ ok: false, error: 'Solicitud vacía.' });
    var body = JSON.parse(raw);

    var esperado = PropertiesService.getScriptProperties().getProperty(PROP_TOKEN);
    if (!esperado) {
      return jsonOut_({
        ok: false,
        error: 'El script de Drive todavía no fue inicializado. Ejecutá inicializarYMostrarClave() en Apps Script.',
      });
    }
    if (!body.token || body.token !== esperado) {
      return jsonOut_({ ok: false, error: 'Clave secreta inválida.' });
    }

    var pdfBase64 = String(body.pdfBase64 || '').trim();
    if (!pdfBase64) {
      return jsonOut_({ ok: false, error: 'Falta el contenido del PDF.' });
    }

    var folderId = String(body.folderId || DEFAULT_FOLDER_ID).trim() || DEFAULT_FOLDER_ID;
    var root = DriveApp.getFolderById(folderId);

    var anio = String(body.anio || '').trim();
    var categoria = String(body.categoria || '').trim();
    var destino = root;
    var partesRuta = [];
    if (anio) {
      destino = obtenerOCrearSubcarpeta_(destino, anio);
      partesRuta.push(anio);
    }
    if (categoria) {
      destino = obtenerOCrearSubcarpeta_(destino, categoria);
      partesRuta.push(categoria);
    }

    var bytes = Utilities.base64Decode(pdfBase64);
    var nombreFinal = nombreUnicoEnCarpeta_(destino, body.nombreArchivo || 'Constancia.pdf');
    var blob = Utilities.newBlob(bytes, 'application/pdf', nombreFinal);
    var file = destino.createFile(blob);

    return jsonOut_({
      ok: true,
      fileId: file.getId(),
      url: file.getUrl(),
      nombre: file.getName(),
      carpeta: partesRuta.length ? partesRuta.join(' / ') : root.getName(),
    });
  } catch (err) {
    return jsonOut_({
      ok: false,
      error: 'Error guardando en Drive: ' + (err && err.message ? err.message : String(err)),
    });
  }
}
