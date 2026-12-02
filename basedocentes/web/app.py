"""Interfaz web local y en red LAN de la base de docentes (Flask)."""
import datetime
import io
import json
import os
import re
import secrets
import shutil
import socket
import sqlite3
import tempfile
import threading
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import markdown
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt
from flask import (Flask, abort, flash, g, jsonify, redirect, render_template, request,
                   send_file, session, url_for)
from openpyxl import Workbook

from .. import (constancias_generales as cg, db, docentes, documentos, eventos, feriados,
                historial, importar_listas, instituciones, lanzador, planilla_horas as ph,
                planillas as libros, plantillas_editor, respaldo, trabajos, ventanas,
                version as app_version, word)

RAIZ = Path(__file__).resolve().parent.parent.parent
ESTADOS = {"activo": "Activo", "jubilado": "Jubilado", "licencia": "En licencia",
           "baja": "Baja", "fallecido": "Fallecido"}
MARCADORES = [
    ("nombre_completo", "Apellido y nombre, en mayúsculas"), ("apellido", "Apellido"),
    ("nombre", "Nombre"), ("dni", "DNI con puntos"), ("cargo", "Cargo"),
    ("turno", "Turno"), ("cohorte", "Cohorte"), ("escuela", "Escuela"),
    ("cue", "CUE"), ("distrito", "Distrito"), ("region", "Región"),
    ("nivel", "Nivel o modalidad"), ("jornada", "Jornada (ej. DE LA PRIMERA JORNADA)"),
    ("dia", "Día"), ("mes", "Mes en mayúsculas"), ("anio", "Año"),
    ("fecha_en_letras", "Fecha en letras (ej. a los veinticinco días del mes de…)"),
    ("tratamiento_art", "Tratamiento con artículo (ej. el Prof. / la Sra.)"),
    ("persona_completa", "Persona completa en constancias generales (tratamiento, nombre, DNI y vínculo)"),
    ("motivo", "Motivo de la constancia general"),
    ("localidad", "Localidad de emisión (ej. Villa Ballester)"),
    ("horas", "Carga horaria"), ("firma", "Imagen de firma"),
    ("sello", "Imagen de sello de la escuela"),
]
CAMPOS_FORM = ["apellido", "nombre", "tratamiento", "dni", "cohorte", "email",
               "telefono", "telefono2", "fecha_nacimiento", "cargo", "turno",
               "fecha_ingreso", "institucion_id", "observaciones"]
OPCIONALES = ("fecha_nacimiento", "fecha_ingreso", "institucion_id")
CARPETAS = ("salida", "respaldos", "plantillas", "listas")
PLANTILLAS_BASE = {"constancia_jornada.docx": "Constancia de jornada (PNFP / Formación Situada)",
                   "constancia_laboral.docx": "Constancia laboral / general (con fecha en letras)",
                   "constancia_general.docx": "Constancia general (familias / visitas / reuniones)",
                   "libro_asistencia.docx": "Libro de asistencia individual"}


def _nombre_seguro(nombre: str) -> str:
    """Nombre de carpeta o archivo sin caracteres raros, sin puntos solos ni al borde."""
    limpio = re.sub(r"[^\w .,()-]", "", nombre, flags=re.UNICODE).strip(" .")
    return limpio or "archivo"


def _celda(valor):
    """Un texto que empieza con = + - @ se tomaría como fórmula en Excel."""
    if isinstance(valor, str) and valor[:1] in ("=", "+", "-", "@"):
        return "'" + valor
    return valor


ALERTAS_ETIQUETAS = {
    "sin_dni": "Sin DNI",
    "pendiente": "Fecha pendiente",
    "sin_escuela": "Sin escuela",
}
ESTADOS_FILTRO_ETIQUETAS = {
    "todos": "Todos",
    "activo": "Activos",
    "jubilado": "Jubilados",
    "licencia": "En licencia",
    "baja": "Bajas",
    "fallecido": "Fallecidos",
}


def _url_volver_segura(raw: str | None) -> str:
    """Valida que `volver` sea una ruta local segura (empieza con '/' y nunca '//')."""
    if not raw:
        return ""
    raw = raw.strip()
    if not raw.startswith("/") or raw.startswith("//") or "\\" in raw:
        return ""
    if any(c in raw for c in ("\r", "\n")):
        return ""
    p = urlsplit(raw)
    if p.scheme or p.netloc or not p.path.startswith("/"):
        return ""
    return raw


def _etiqueta_volver(volver: str) -> str:
    """Texto corto y amigable para mostrar el filtro al que vuelve el botón de la ficha."""
    if not volver:
        return ""
    p = urlsplit(volver)
    if p.path != "/" or not p.query:
        return ""
    qs = parse_qs(p.query)
    partes = []
    alerta = (qs.get("alerta") or [""])[0]
    estado = (qs.get("estado") or [""])[0]
    q = (qs.get("q") or [""])[0].strip()
    if alerta in ALERTAS_ETIQUETAS:
        partes.append(ALERTAS_ETIQUETAS[alerta])
    elif estado in ESTADOS_FILTRO_ETIQUETAS:
        partes.append(ESTADOS_FILTRO_ETIQUETAS[estado])
    if q:
        q_corto = q if len(q) <= 22 else q[:21] + "…"
        partes.append(f"«{q_corto}»")
    return " · ".join(partes)


def _host_sin_puerto(host_header: str) -> str:
    h = (host_header or "").strip().lower()
    if h.startswith("["):
        fin = h.find("]")
        return h[1:fin] if fin != -1 else h
    return h.split(":")[0]


def _etiqueta_descarga(nombre: str) -> str:
    ext = os.path.splitext((nombre or "").strip())[1].lower()
    if ext == ".pdf":
        return "Descargar PDF"
    if ext in (".docx", ".doc"):
        return "Descargar Word"
    if ext in (".xlsx", ".xls"):
        return "Descargar Excel"
    return "Descargar archivo"


def crear_app(ruta_db: str, config: dict) -> Flask:
    app = Flask(__name__)
    app.secret_key = secrets.token_hex(32)
    app.config["SESSION_COOKIE_SAMESITE"] = "Strict"
    app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024
    app.config["TRABAJOS"] = trabajos.Registro()
    mi_host = socket.gethostname().lower()
    mi_fqdn = socket.getfqdn().lower()
    HOSTS_BASE = (
        {"127.0.0.1", "localhost", "::1", mi_host, mi_host.split(".")[0], mi_fqdn}
        | {ip.lower() for ip in lanzador.obtener_ips_locales()}
    )
    config.setdefault("listas", os.path.join(os.path.dirname(config["salida"]),
                                             "Listas guardadas"))
    # La carpeta se abre en segundo plano (esperar su ventana tarda) y se trae al frente.
    app.config["ABRIR"] = ((lambda ruta: threading.Thread(
        target=ventanas.abrir_carpeta, args=(ruta,), daemon=True).start())
        if os.name == "nt" else None)
    for clave in CARPETAS:
        os.makedirs(config[clave], exist_ok=True)
    db.conectar(ruta_db).close()  # crea el esquema si hace falta
    carpeta_importar = os.path.join(config["salida"], "_importar")
    if os.path.isdir(carpeta_importar):  # listas subidas y nunca aplicadas
        for f in os.listdir(carpeta_importar):
            try:
                os.remove(os.path.join(carpeta_importar, f))
            except OSError:
                pass

    def _hosts_permitidos() -> set[str]:
        extras = {str(h).strip().lower() for h in (app.config.get("HOSTS_PERMITIDOS") or ()) if h}
        return HOSTS_BASE | extras

    def _es_cliente_remoto() -> bool:
        addr = (request.remote_addr or "").strip().lower()
        return bool(addr) and addr not in ("127.0.0.1", "::1", "localhost")

    def _pc_anfitriona() -> str:
        return str(app.config.get("PC_ANFITRIONA") or socket.gethostname())

    def _esta_dentro(ruta_real: str, bases: tuple[str, ...]) -> bool:
        for clave in bases:
            raiz_cfg = config.get(clave)
            if not raiz_cfg:
                continue
            raiz_real = os.path.realpath(raiz_cfg)
            try:
                if os.path.commonpath([raiz_real, ruta_real]) == raiz_real:
                    return True
            except ValueError:
                continue
        return False

    def con() -> sqlite3.Connection:
        if "con" not in g:
            g.con = db.conectar(ruta_db, inicializar=False)
        return g.con

    @app.teardown_appcontext
    def cerrar(_exc):
        c = g.pop("con", None)
        if c is not None:
            c.close()

    @app.before_request
    def proteger():
        # Solo se atiende a quien entra por 127.0.0.1, localhost o el hostname/IP LAN propio:
        # una página ajena que apunte su dominio a esta PC (DNS rebinding) llega con otro Host.
        if _host_sin_puerto(request.host) not in _hosts_permitidos():
            abort(400, "Esta app solo se abre desde la red local de Secretaría.")
        if request.path == "/salud" and request.method == "GET":
            return None
        mon = app.config.get("MONITOR")
        if mon is not None and request.path != "/pulso-salida":
            mon.entrar_peticion()
            g._mon_activo = True
        if "csrf" not in session:
            session["csrf"] = secrets.token_hex(16)
        if request.method == "POST" and request.form.get("csrf") != session["csrf"]:
            abort(400, "La página venció. Volvé a abrirla e intentá de nuevo.")

    @app.teardown_request
    def fin_peticion(_exc):
        if getattr(g, "_mon_activo", False):
            mon = app.config.get("MONITOR")
            if mon is not None:
                mon.salir_peticion()
            g._mon_activo = False

    @app.context_processor
    def comunes():
        return {"csrf": session.get("csrf", ""), "ESTADOS": ESTADOS,
                "escuelas": lambda: instituciones.listar(con()),
                "total_fichas": lambda: con().execute("SELECT COUNT(*) FROM docente").fetchone()[0],
                "anio_actual": datetime.date.today().year, "endpoint": request.endpoint,
                "app_version": app_version.VERSION,
                "app_fecha_version": app_version.FECHA_VERSION,
                "es_cliente_remoto": _es_cliente_remoto(),
                "pc_anfitriona": _pc_anfitriona(),
                "url_red": app.config.get("URL_RED", ""),
                "url_red_ip": app.config.get("URL_RED_IP", ""),
                "etiqueta_descarga": _etiqueta_descarga}

    @app.get("/salud")
    def salud():
        return jsonify({
            "ok": True,
            "version": app_version.VERSION,
            "pc": _pc_anfitriona(),
            "puerto": int(app.config.get("PUERTO") or 0),
        })

    @app.get("/descargar-documento")
    def descargar_documento():
        ruta_raw = request.args.get("ruta", "").strip()
        if not ruta_raw:
            carpeta_raw = request.args.get("carpeta", "").strip()
            archivo_raw = request.args.get("archivo", "").strip()
            if not carpeta_raw or not archivo_raw:
                abort(400, "Indicá qué archivo querés descargar.")
            if (archivo_raw != os.path.basename(archivo_raw)
                    or "/" in archivo_raw or "\\" in archivo_raw
                    or archivo_raw in (".", "..")):
                abort(403, "Ese archivo no se puede descargar desde acá.")
            ruta_raw = os.path.join(carpeta_raw, archivo_raw)
        real = os.path.realpath(ruta_raw)
        bases_permitidas = ("salida", "listas")
        es_raiz = any(
            config.get(k) and real == os.path.realpath(config[k])
            for k in bases_permitidas
        )
        if es_raiz or not _esta_dentro(real, bases_permitidas):
            abort(403, "Ese archivo no se puede descargar desde acá.")
        if not os.path.isfile(real):
            abort(404, "Ese archivo ya no está disponible en la carpeta.")
        return send_file(real, as_attachment=True, download_name=os.path.basename(real))

    @app.template_filter("fecha")
    def fecha_es(valor):
        if not valor:
            return ""
        try:
            return datetime.date.fromisoformat(valor).strftime("%d/%m/%Y")
        except ValueError:
            return valor

    @app.template_filter("dni")
    def dni_fmt(valor):
        return documentos._formatear_dni(valor)

    # ---------- Docentes ----------
    @app.get("/")
    def lista():
        q = request.args.get("q", "")
        estado = request.args.get("estado", "")
        alerta = request.args.get("alerta", "")
        pendientes = docentes.con_fecha_pendiente(con())
        if estado == "todos":
            filas = docentes.buscar(con(), q, None)
        elif estado in ESTADOS:
            filas = docentes.buscar(con(), q, estado)
        elif alerta:
            filas = docentes.buscar(con(), q, None)
        else:
            # Por defecto oculta las bajas; quedan visibles en los chips «Bajas» y «Todos»
            filas = docentes.buscar(con(), q, None, excluir_bajas=True)
        if alerta == "sin_dni":
            filas = [f for f in filas if not (f["dni"] or "").strip()]
        elif alerta == "pendiente":
            filas = [f for f in filas if f["id"] in pendientes]
        elif alerta == "sin_escuela":
            filas = [f for f in filas if not f["institucion_id"]]
        cuentas = {e: len(docentes.buscar(con(), q, e)) for e in ESTADOS}
        en_actividad = cuentas["activo"] + cuentas["jubilado"] + cuentas["licencia"]
        todos_base = con().execute("SELECT id, estado, dni, institucion_id FROM docente").fetchall()
        kpi = {
            "activos": sum(1 for r in todos_base if r["estado"] == "activo"),
            "jubilados": sum(1 for r in todos_base if r["estado"] == "jubilado"),
            "licencias": sum(1 for r in todos_base if r["estado"] == "licencia"),
            "bajas": sum(1 for r in todos_base if r["estado"] == "baja"),
            "fallecidos": sum(1 for r in todos_base if r["estado"] == "fallecido"),
            "total": len(todos_base),
            "sin_dni": sum(1 for r in todos_base if not (r["dni"] or "").strip()),
            "pendientes": len(pendientes),
            "sin_escuela": sum(1 for r in todos_base if not r["institucion_id"]),
        }
        nombres = {i["id"]: i["escuela"] for i in instituciones.listar(con())}
        params_volver = {k: v for k, v in (("q", q), ("estado", estado), ("alerta", alerta)) if v}
        url_volver = ("/?" + urlencode(params_volver)) if params_volver else ""
        plantilla = "_resultado_docentes.html" if request.args.get("parcial") else "lista.html"
        return render_template(plantilla, filas=filas, q=q, estado=estado, alerta=alerta,
                               nombres=nombres, pendientes=pendientes, kpi=kpi,
                               cuentas=cuentas, en_actividad=en_actividad,
                               total=sum(cuentas.values()), url_volver=url_volver)

    def _leer_volver() -> str:
        raw = request.form.get("volver") if request.method == "POST" else None
        if not raw:
            raw = request.args.get("volver")
        return _url_volver_segura(raw)

    def _url_docente(docente_id: int, volver: str = "") -> str:
        return url_for("docente", id=docente_id, volver=volver) if volver else url_for("docente", id=docente_id)

    def _extras(docente_id=None):
        filas = con().execute(
            "SELECT c.id, c.nombre, COALESCE(v.valor, '') AS valor FROM campo_extra c "
            "LEFT JOIN valor_extra v ON v.campo_id = c.id AND v.docente_id = ? "
            "ORDER BY c.nombre", (docente_id,)).fetchall()
        return filas

    def _guardar_extras(docente_id):
        for c in _extras(docente_id):
            valor = request.form.get(f"extra_{c['id']}", "").strip()
            con().execute(
                "INSERT INTO valor_extra (docente_id, campo_id, valor) VALUES (?,?,?) "
                "ON CONFLICT(docente_id, campo_id) DO UPDATE SET valor = excluded.valor",
                (docente_id, c["id"], valor))
        con().commit()

    def _form_docente():
        datos = {c: request.form.get(c, "").strip() for c in CAMPOS_FORM}
        for k in OPCIONALES:
            datos[k] = datos[k] or None
        if datos["institucion_id"] is not None:
            if not datos["institucion_id"].isdigit():
                abort(400, "Esa escuela no existe.")
            try:
                instituciones.obtener(con(), int(datos["institucion_id"]))
            except KeyError:
                abort(400, "Esa escuela no existe.")
            datos["institucion_id"] = int(datos["institucion_id"])
        return datos

    @app.route("/docente/nuevo", methods=["GET", "POST"])
    def docente_nuevo():
        volver = _leer_volver()
        datos = _form_docente() if request.method == "POST" else {}
        if request.method == "POST":
            try:
                d = {k: v for k, v in datos.items() if k not in ("apellido", "nombre", "dni")}
                nuevo = docentes.crear(con(), datos["apellido"], datos["nombre"],
                                       datos["dni"], **d)
                _guardar_extras(nuevo)
                flash("Docente guardado.", "ok")
                return redirect(_url_docente(nuevo, volver))
            except ValueError as e:
                flash(str(e), "error")
        return render_template("docente.html", d=datos, nuevo=True, extras=_extras(),
                               periodos=[], duplicados=set(), ultimo_periodo=None,
                               vinculos=None, candidatos_dup=None,
                               volver=volver, href_volver=volver or url_for("lista"),
                               etiqueta_volver=_etiqueta_volver(volver))

    @app.route("/docente/<int:id>", methods=["GET", "POST"])
    def docente(id):
        try:
            actual = docentes.obtener(con(), id)
        except KeyError:
            abort(404)
        volver = _leer_volver()
        if request.method == "POST":
            datos = _form_docente()
            try:
                docentes.actualizar(con(), id, **datos)
                _guardar_extras(id)
                flash("Cambios guardados.", "ok")
                if request.form.get("accion") == "guardar_y_volver":
                    return redirect(volver or url_for("lista"))
                return redirect(_url_docente(id, volver))
            except ValueError as e:
                flash(str(e), "error")
                actual = {**dict(actual), **datos}
        periodos = con().execute(
            "SELECT * FROM periodo WHERE docente_id = ? ORDER BY COALESCE(desde, ''), id",
            (id,)).fetchall()
        duplicados = docentes.detectar_duplicados_periodos(periodos)
        ultimo_periodo = con().execute(
            "SELECT * FROM periodo WHERE docente_id = ? "
            "ORDER BY (hasta IS NULL AND hasta_desconocida = 0) DESC, id DESC LIMIT 1",
            (id,)).fetchone()
        return render_template("docente.html", d=actual, nuevo=False, id=id,
                               extras=_extras(id), periodos=periodos,
                               duplicados=duplicados, ultimo_periodo=ultimo_periodo,
                               vinculos=docentes.resumen_vinculos(con(), id),
                               candidatos_dup=docentes.candidatos_unificacion(con(), id),
                               volver=volver, href_volver=volver or url_for("lista"),
                               etiqueta_volver=_etiqueta_volver(volver),
                               horas_docente=ph.del_docente(con(), id),
                               firmas=_firmas(), plantillas=_plantillas_para("laboral"),
                               plantilla_predeterminada=_predeterminada_para("laboral"),
                               hoy=datetime.date.today().isoformat(),
                               pendiente=id in docentes.con_fecha_pendiente(con()))

    @app.post("/docente/<int:id>/unificar")
    def docente_unificar(id):
        volver = _leer_volver()
        try:
            docentes.obtener(con(), id)
        except KeyError:
            abort(404)
        dup_raw = request.form.get("duplicado_id", "").strip()
        if not dup_raw.isdigit():
            flash("Elegí primero la ficha duplicada que querés unificar.", "error")
            return redirect(_url_docente(id, volver))
        try:
            res = docentes.unificar(con(), id, int(dup_raw))
            flash(res["resumen"], "ok")
        except KeyError:
            flash("La ficha seleccionada ya no existe.", "error")
        except ValueError as e:
            flash(str(e), "error")
        return redirect(_url_docente(id, volver))

    @app.post("/docente/<int:id>/eliminar")
    def docente_eliminar(id):
        volver = _leer_volver()
        try:
            res = docentes.eliminar(con(), id)
            flash(res["resumen"], "ok")
        except KeyError:
            abort(404)
        except ValueError as e:
            flash(str(e), "error")
            return redirect(_url_docente(id, volver))
        return redirect(volver or url_for("lista"))

    @app.post("/docente/<int:id>/estado")
    def docente_estado(id):
        volver = _leer_volver()
        try:
            est = request.form.get("estado", "")
            en_listas = (bool(request.form.get("en_listas"))
                         if request.form.get("en_listas_enviado") else None)
            docentes.cambiar_estado(con(), id, est,
                                    request.form.get("fecha") or None,
                                    request.form.get("motivo", "").strip(),
                                    en_listas=en_listas)
            if request.form.get("fecha"):
                flash("Estado actualizado. El historial quedó guardado.", "ok")
            elif est in ("baja", "fallecido"):
                flash("Estado actualizado sin fecha. Cuando la tengas, cargala en la ficha "
                      "(aviso amarillo): hasta entonces figura en los años anteriores y no "
                      "en el actual.", "ok")
            elif en_listas is False:
                flash("Estado actualizado (excluido de las listas del año vigente).", "ok")
            else:
                flash("Estado actualizado sin fecha. Cuando la tengas, cargala en la ficha "
                      "(aviso amarillo). Sigue figurando en las listas.", "ok")
        except (ValueError, KeyError) as e:
            flash(str(e), "error")
        return redirect(_url_docente(id, volver))

    @app.post("/docente/<int:id>/periodo/<int:pid>/eliminar")
    def docente_periodo_eliminar(id, pid):
        volver = _leer_volver()
        try:
            docentes.eliminar_periodo(con(), id, pid)
            flash("Período quitado del historial.", "ok")
        except KeyError:
            abort(404)
        except ValueError as e:
            flash(str(e), "error")
        return redirect(_url_docente(id, volver))

    @app.post("/docente/<int:id>/en-listas")
    def docente_en_listas(id):
        volver = _leer_volver()
        try:
            d = docentes.obtener(con(), id)
        except KeyError:
            abort(404)
        nuevo = 1 if request.form.get("en_listas") == "1" else 0
        docentes.actualizar(con(), id, en_listas=nuevo)
        if nuevo:
            flash(f"{d['apellido']}, {d['nombre']} vuelve a figurar en las listas del año.", "ok")
        else:
            flash(f"{d['apellido']}, {d['nombre']} quedó excluido de las listas del año vigente.", "ok")
        return redirect(_url_docente(id, volver))

    @app.post("/docente/<int:id>/fecha")
    def docente_fecha(id):
        volver = _leer_volver()
        try:
            docentes.completar_fecha(con(), id, request.form.get("fecha", ""))
            flash("Fecha cargada. El historial quedó completo.", "ok")
        except KeyError:
            abort(404)
        except ValueError as e:
            flash(str(e), "error")
        return redirect(_url_docente(id, volver))

    # ---------- Listas por año ----------
    def _opciones_anio():
        src = request.form if request.method == "POST" else request.args
        inc_jub = src.get("jubilados", "1") != "0"
        inc_lic = src.get("licencias", "1") != "0"
        return inc_jub, inc_lic

    def _filas_anio(anio, incluir_jubilados=True, incluir_licencias=True):
        return historial.activos_en(
            con(), anio, excluir_bajas=(anio >= datetime.date.today().year),
            incluir_jubilados=incluir_jubilados,
            incluir_licencias=incluir_licencias)

    @app.get("/anio/<int:anio>")
    def anio(anio):
        inc_jub, inc_lic = _opciones_anio()
        todas_vig = _filas_anio(anio, incluir_jubilados=True, incluir_licencias=True)
        filas = _filas_anio(anio, incluir_jubilados=inc_jub, incluir_licencias=inc_lic)
        n_jub = sum(1 for f in todas_vig if f["estado"] == "jubilado")
        n_lic = sum(1 for f in todas_vig if f["estado"] == "licencia")
        return render_template("anio.html", anio=anio, resultado=None, guardada=None,
                               filas=filas, inc_jub=inc_jub, inc_lic=inc_lic,
                               n_jub=n_jub, n_lic=n_lic)

    def _escuela_elegida():
        v = request.form.get("institucion", "")
        if not v:
            return None
        try:
            return instituciones.obtener(con(), int(v))["id"] if v.isdigit() else None
        except KeyError:
            pass
        abort(400, "Esa escuela no existe.")

    def _lanzar(titulo, total, carpeta, hacer, volver):
        """Arranca la generación en segundo plano y lleva a la pantalla de avance."""
        def tarea(t):
            c = db.conectar(ruta_db, inicializar=False)  # el hilo usa su propia conexión
            try:
                r = hacer(c, t)
            finally:
                c.close()
            t.generados, t.fallidos = list(r.generados), list(r.fallidos)
        registro = app.config["TRABAJOS"]
        try:
            t = registro.iniciar(titulo, total, carpeta, tarea, volver=volver,
                                 sincrono=bool(app.config.get("TESTING")))
        except RuntimeError as e:
            flash(str(e), "error")
            return redirect(url_for("trabajo", id=registro.en_curso().id))
        return redirect(url_for("trabajo", id=t.id))

    def _libros(anio, ids, volver):
        carpeta = os.path.join(config["salida"], f"Planillas {anio}")
        escuela = _escuela_elegida()
        formato = request.form.get("formato", "docx")
        if formato not in ("docx", "pdf", "ambos"):
            abort(400, "Ese formato no existe.")
        modo = request.form.get("modo", "individual")
        if modo not in ("combinado", "individual"):
            abort(400, "Ese modo de salida no existe.")
        combinado = modo == "combinado"
        tachar_enero = (bool(request.form.get("tachar_enero"))
                        if request.form.get("calendario_enviado") else True)
        fechas_fer = feriados.parsear_fechas(request.form.get("feriados", ""), anio)
        return _lanzar(
            f"Libros de asistencia {anio}", len(ids), carpeta,
            lambda c, t: libros.generar_libros(
                c, anio, carpeta, institucion_id=escuela, ids=ids,
                formato=formato, combinado=combinado,
                tachar_enero=tachar_enero, feriados=fechas_fer,
                progreso=lambda h, total, nombre: t.avanzar(h, nombre),
                cancelado=lambda: t.cancelado), volver)

    @app.get("/api/feriados/<int:anio>")
    def api_feriados(anio):
        if not (1990 <= anio <= 2100):
            return jsonify({"ok": False, "error": "Año inválido."}), 400
        incluir_escolares = request.args.get("escolares", "1") != "0"
        omitir_enero = request.args.get("omitir_enero", "1") != "0"
        try:
            lista_f = feriados.obtener_feriados(anio, incluir_escolares=incluir_escolares)
        except RuntimeError as e:
            return jsonify({"ok": False, "error": str(e)}), 502
        return jsonify({
            "ok": True,
            "anio": anio,
            "cantidad": len(lista_f),
            "texto": feriados.formatear_fechas(lista_f, omitir_enero=omitir_enero),
            "feriados": lista_f,
        })

    @app.post("/anio/<int:anio>/libros")
    def anio_libros(anio):
        pedidos = [int(x) for x in request.form.getlist("docentes") if x.isdigit()]
        existentes = {r[0] for r in con().execute("SELECT id FROM docente")}
        ids = [i for i in dict.fromkeys(pedidos) if i in existentes]
        if not ids:
            flash("Elegí al menos un docente.", "error")
            return redirect(url_for("anio", anio=anio))
        return _libros(anio, ids, url_for("anio", anio=anio))

    @app.post("/docente/<int:id>/libro")
    def docente_libro(id):
        volver = _leer_volver()
        try:
            docentes.obtener(con(), id)
        except KeyError:
            abort(404)
        anio_txt = request.form.get("anio", str(datetime.date.today().year))
        if not (anio_txt.isdigit() and 1990 <= int(anio_txt) <= 2100):
            abort(400, "Ese año no es válido.")
        return _libros(int(anio_txt), [id], _url_docente(id, volver))

    @app.post("/docente/<int:id>/constancia")
    def docente_constancia(id):
        volver = _leer_volver()
        try:
            d = docentes.obtener(con(), id)
        except KeyError:
            abort(404)
        texto_lab = request.form.get("texto_laboral", "").strip()
        if not texto_lab:
            flash("Escribí el detalle laboral o motivo de la constancia.", "error")
            return redirect(_url_docente(id, volver))
        destinatario = request.form.get("destinatario", "").strip() or "quien corresponda"
        localidad = request.form.get("localidad", "").strip() or "Villa Ballester"
        pie_firma = request.form.get("pie_firma", "").strip() or "Dirección de Educación Secundaria"
        try:
            fecha = datetime.date.fromisoformat(
                request.form.get("fecha") or datetime.date.today().isoformat())
        except ValueError:
            abort(400, "Esa fecha no es válida.")
        formato = request.form.get("formato", "docx")
        if formato not in ("docx", "pdf", "ambos"):
            abort(400, "Ese formato no existe.")
        firma = request.form.get("firma", "")
        ruta_firma = None
        if firma:
            if firma != os.path.basename(firma) or firma not in _firmas():
                abort(400, "Esa firma no está en la carpeta de firmas.")
            ruta_firma = os.path.join(config["carpeta_firmas"], firma)
        sello = request.form.get("sello", "").strip()
        ruta_sello, _ = _resolver_sello(sello)
        escuela = _escuela_elegida()
        carpeta = os.path.join(config["salida"], f"Constancias {fecha.year}", "Individuales")
        plantilla = str(RAIZ / "plantillas" / "constancia_laboral.docx")
        if request.form.get("plantilla"):
            p = con().execute("SELECT * FROM plantilla WHERE id = ?",
                              (request.form["plantilla"],)).fetchone()
            if p is None:
                abort(400, "No existe esa plantilla.")
            plantilla = os.path.join(config["plantillas"], p["archivo"])
        nombre_doc = f"Constancia - {documentos.nombre_archivo(d['apellido'], d['nombre'])}"
        return _lanzar(
            f"Constancia individual: {d['apellido']}, {d['nombre']}", 1, carpeta,
            lambda c, t: documentos.lote(
                [docentes.obtener(c, id)], plantilla, carpeta,
                lambda doc_row: documentos.contexto(
                    doc_row, instituciones.para_docente(c, doc_row, escuela), None, fecha,
                    texto_laboral=texto_lab, destinatario=destinatario, pie_firma=pie_firma,
                    localidad=localidad),
                ruta_firma, formato=formato, combinado=True, nombre_combinado=nombre_doc,
                sello=ruta_sello,
                progreso=lambda h, total, nombre: t.avanzar(h, nombre),
                cancelado=lambda: t.cancelado),
            _url_docente(id, volver))

    @app.get("/trabajo/<int:id>")
    def trabajo(id):
        t = app.config["TRABAJOS"].obtener(id)
        if t is None:
            abort(404)
        return render_template("trabajo.html", t=t.datos())

    @app.get("/trabajo/<int:id>.json")
    def trabajo_json(id):
        t = app.config["TRABAJOS"].obtener(id)
        if t is None:
            abort(404)
        return jsonify(t.datos())

    @app.post("/trabajo/<int:id>/cancelar")
    def trabajo_cancelar(id):
        t = app.config["TRABAJOS"].obtener(id)
        if t is None:
            abort(404)
        t.cancelar()
        flash("Cancelando: se detiene al terminar el documento en curso. Lo ya generado queda guardado.", "ok")
        return redirect(url_for("trabajo", id=id))

    @app.post("/anio/<int:anio>/guardar")
    def anio_guardar(anio):
        inc_jub, inc_lic = _opciones_anio()
        carpeta = os.path.join(config["listas"], str(anio))
        os.makedirs(carpeta, exist_ok=True)
        archivos = []
        for nombre, armar in (
            (f"Lista de personal {anio}.docx", lambda a: _docx_anio(a, inc_jub, inc_lic)),
            (f"Lista de personal {anio}.xlsx", lambda a: _xlsx_anio(a, inc_jub, inc_lic)),
        ):
            with open(os.path.join(carpeta, nombre), "wb") as f:
                f.write(armar(anio).getvalue())
            archivos.append(nombre)
        todas_vig = _filas_anio(anio, True, True)
        return render_template(
            "anio.html", anio=anio, filas=_filas_anio(anio, inc_jub, inc_lic),
            inc_jub=inc_jub, inc_lic=inc_lic,
            n_jub=sum(1 for f in todas_vig if f["estado"] == "jubilado"),
            n_lic=sum(1 for f in todas_vig if f["estado"] == "licencia"),
            resultado=None, guardada={"carpeta": carpeta, "archivos": archivos})

    def _xlsx_anio(anio, incluir_jubilados=True, incluir_licencias=True):
        wb = Workbook()
        ws = wb.active
        ws.title = f"Personal {anio}"
        ws.append(["Apellido y nombre", "DNI", "Cohorte", "Email", "Cargo"])
        for f in _filas_anio(anio, incluir_jubilados, incluir_licencias):
            ws.append([_celda(x) for x in (
                f"{f['apellido']}, {f['nombre']}", documentos._formatear_dni(f["dni"]),
                f["cohorte"], f["email"], f["cargo"])])
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        return buf

    @app.get("/anio/<int:anio>.xlsx")
    def anio_xlsx(anio):
        inc_jub, inc_lic = _opciones_anio()
        return send_file(_xlsx_anio(anio, inc_jub, inc_lic), as_attachment=True,
                         download_name=f"Lista de personal {anio}.xlsx")

    def _docx_anio(anio, incluir_jubilados=True, incluir_licencias=True):
        """Formato oficial fiel a LISTA DE PERSONAL 2026.doc: recuadro centrado,
        Times New Roman 12pt cursiva y línea punteada de firmas a la derecha."""
        doc = Document()
        sec = doc.sections[0]
        sec.page_width = Cm(21.0)
        sec.page_height = Cm(29.7)
        sec.top_margin = Cm(1.2)
        sec.bottom_margin = Cm(1.1)
        sec.left_margin = Cm(2.6)
        sec.right_margin = Cm(2.5)

        # Recuadro negro centrado con el título espaciado
        tbl_tit = doc.add_table(rows=1, cols=1)
        tbl_tit.autofit = False
        cell_t = tbl_tit.rows[0].cells[0]
        cell_t.width = Cm(15.9)
        tc_pr = cell_t._tc.get_or_add_tcPr()
        borders = OxmlElement("w:tcBorders")
        for lado in ("top", "left", "bottom", "right"):
            b = OxmlElement(f"w:{lado}")
            b.set(qn("w:val"), "single")
            b.set(qn("w:sz"), "12")
            b.set(qn("w:space"), "0")
            b.set(qn("w:color"), "000000")
            borders.append(b)
        tc_pr.append(borders)
        pt = cell_t.paragraphs[0]
        pt.alignment = WD_ALIGN_PARAGRAPH.CENTER
        pt.paragraph_format.space_before = Pt(8)
        pt.paragraph_format.space_after = Pt(8)
        rt = pt.add_run(f"L I S T A   D E   P E R S O N A L   D O C E N T E   {anio}")
        rt.font.name = "Times New Roman"
        rt.font.size = Pt(12)
        rt.bold = True

        sp = doc.add_paragraph()
        sp.paragraph_format.space_before = Pt(0)
        sp.paragraph_format.space_after = Pt(12)

        filas = _filas_anio(anio, incluir_jubilados, incluir_licencias)
        tbl = doc.add_table(rows=0, cols=2)
        tbl.autofit = False
        # Quitar todos los bordes de la tabla de nombres/firmas
        tbl_pr = tbl._tbl.tblPr
        tb = OxmlElement("w:tblBorders")
        for lado in ("top", "left", "bottom", "right", "insideH", "insideV"):
            b = OxmlElement(f"w:{lado}")
            b.set(qn("w:val"), "none")
            tb.append(b)
        tbl_pr.append(tb)

        puntos = "." * 82
        vigente = anio >= datetime.date.today().year
        for f in filas:
            row = tbl.add_row()
            c0, c1 = row.cells[0], row.cells[1]
            c0.width = Cm(6.7)
            c1.width = Cm(9.2)
            p0 = c0.paragraphs[0]
            p0.paragraph_format.space_before = Pt(7)
            p0.paragraph_format.space_after = Pt(7)
            r0 = p0.add_run(f"{f['apellido'].upper()}, {documentos.nombre_tipo_titulo(f['nombre'])}")
            r0.font.name = "Times New Roman"
            r0.font.size = Pt(12)
            r0.italic = True

            p1 = c1.paragraphs[0]
            p1.paragraph_format.space_before = Pt(7)
            p1.paragraph_format.space_after = Pt(7)
            if vigente and f["estado"] == "licencia":
                p1.alignment = WD_ALIGN_PARAGRAPH.CENTER
                r1 = p1.add_run("LICENCIA")
                r1.font.name = "Times New Roman"
                r1.font.size = Pt(12)
                r1.bold = True
            else:
                r1 = p1.add_run(puntos)
                r1.font.name = "Times New Roman"
                r1.font.size = Pt(10.5)

        buf = io.BytesIO()
        doc.save(buf)
        buf.seek(0)
        return buf

    def _docx_anio_tabla(anio, incluir_jubilados=True, incluir_licencias=True):
        """Tabla alternativa con DNI, Cohorte y columna Firma."""
        doc = Document()
        doc.add_heading(f"Lista de personal {anio}", level=1)
        filas = _filas_anio(anio, incluir_jubilados, incluir_licencias)
        vigente = anio >= datetime.date.today().year
        t = doc.add_table(rows=1, cols=4)
        t.style = "Table Grid"
        for c, txt in zip(t.rows[0].cells, ["Apellido y nombre", "DNI", "Cohorte", "Firma"]):
            c.text = txt
        for f in filas:
            r = t.add_row().cells
            r[0].text = f"{f['apellido']}, {f['nombre']}"
            r[1].text = documentos._formatear_dni(f["dni"])
            r[2].text = f["cohorte"] or ""
            r[3].text = "LICENCIA" if (vigente and f["estado"] == "licencia") else ""
        buf = io.BytesIO()
        doc.save(buf)
        buf.seek(0)
        return buf

    @app.get("/anio/<int:anio>.docx")
    def anio_docx(anio):
        inc_jub, inc_lic = _opciones_anio()
        return send_file(_docx_anio(anio, inc_jub, inc_lic), as_attachment=True,
                         download_name=f"Lista de personal {anio}.docx")

    @app.get("/anio/<int:anio>-tabla.docx")
    def anio_docx_tabla(anio):
        inc_jub, inc_lic = _opciones_anio()
        return send_file(_docx_anio_tabla(anio, inc_jub, inc_lic), as_attachment=True,
                         download_name=f"Lista de personal {anio} (tabla con DNI).docx")

    # ---------- Jornadas y constancias ----------
    USOS_CONSTANCIA = ("jornada", "laboral", "general")

    def _usos_predeterminados(valor: str | None) -> set[str]:
        v = (valor or "").strip()
        if not v:
            return set()
        if v == "ambos":
            return {"jornada", "laboral"}
        return {p.strip() for p in v.split(",") if p.strip() in USOS_CONSTANCIA}

    def _serializar_usos(usos: set[str]) -> str:
        limpios = {u for u in usos if u in USOS_CONSTANCIA}
        if limpios == {"jornada", "laboral"}:
            return "ambos"
        return ",".join(u for u in USOS_CONSTANCIA if u in limpios)

    def _plantillas(tipo="constancia"):
        return con().execute("SELECT * FROM plantilla WHERE tipo = ? ORDER BY nombre",
                             (tipo,)).fetchall()

    def _plantillas_para(uso: str):
        """Filtra los modelos de constancia propios según el uso ('jornada', 'laboral' o 'general')."""
        filas_p = _plantillas("constancia")
        filtradas = []
        for p in filas_p:
            ruta_p = os.path.join(config["plantillas"], p["archivo"])
            meta = plantillas_editor.leer_meta(ruta_p)
            pred = p["predeterminada_para"] if "predeterminada_para" in p.keys() else ""
            usos_pred = _usos_predeterminados(pred)
            if meta is not None:
                uso_meta = (meta.get("uso") or "jornada").strip()
                usos_modelo = {"jornada", "laboral"} if uso_meta == "ambos" else {uso_meta}
                if uso in usos_modelo or uso in usos_pred:
                    filtradas.append(p)
            else:
                # Word subido directo sin metadatos del editor: si se fijó uso predeterminado,
                # se respeta; si no, queda disponible en todos los tipos.
                if not usos_pred or uso in usos_pred:
                    filtradas.append(p)
        return filtradas

    def _predeterminada_para(uso: str):
        for r in con().execute(
            "SELECT id, predeterminada_para FROM plantilla WHERE tipo = 'constancia' "
            "ORDER BY id DESC"
        ):
            if uso in _usos_predeterminados(r["predeterminada_para"]):
                return r["id"]
        return None

    def _quitar_predeterminada(uso: str):
        for r in con().execute(
            "SELECT id, predeterminada_para FROM plantilla WHERE tipo = 'constancia'"
        ).fetchall():
            usos = _usos_predeterminados(r["predeterminada_para"])
            if uso in usos:
                usos.discard(uso)
                con().execute("UPDATE plantilla SET predeterminada_para = ? WHERE id = ?",
                              (_serializar_usos(usos), r["id"]))

    def _fijar_predeterminada(plantilla_id: int, uso: str):
        objetivos = ("jornada", "laboral") if uso == "ambos" else (
            (uso,) if uso in USOS_CONSTANCIA else ()
        )
        if not objetivos:
            return
        for u in objetivos:
            _quitar_predeterminada(u)
        actual = con().execute("SELECT predeterminada_para FROM plantilla WHERE id = ?",
                               (plantilla_id,)).fetchone()
        usos = _usos_predeterminados(actual["predeterminada_para"] if actual else "")
        usos.update(objetivos)
        con().execute("UPDATE plantilla SET predeterminada_para = ? WHERE id = ?",
                      (_serializar_usos(usos), plantilla_id))

    def _firmas():
        carpeta = config.get("carpeta_firmas") or ""
        if not carpeta or not os.path.isdir(carpeta):
            return []
        return sorted(f for f in os.listdir(carpeta)
                      if f.lower().endswith((".png", ".jpg", ".jpeg")))

    def _sellos_propios():
        return plantillas_editor.listar_sellos_propios(config["plantillas"])

    def _sellos_info_mapa() -> dict:
        """Mapa valor_sello -> info visual (nombre, url, origen) para sellos propios y respaldo."""
        mapa: dict = {}
        for s in _sellos_propios():
            mapa[s["id"]] = {
                "valor": s["id"],
                "nombre": s["nombre"],
                "url": url_for("plantilla_sello_img", sid=s["id"]),
                "origen": "propio",
            }
        for f in _firmas():
            clave = f"firma:{f}"
            mapa[clave] = {
                "valor": clave,
                "nombre": f,
                "url": url_for("firma_imagen", nombre=f),
                "origen": "carpeta_firmas",
            }
        return mapa

    def _resolver_sello(valor: str) -> tuple[str | None, str]:
        """Valida un identificador de sello y devuelve (ruta_absoluta_o_None, valor_normalizado)."""
        v = (valor or "").strip()
        if not v:
            return None, ""
        if plantillas_editor.SELLO_ID_RE.fullmatch(v):
            info = plantillas_editor.obtener_sello_propio(config["plantillas"], v)
            if info is None:
                abort(400, "Ese sello no existe.")
            return info["path"], v
        if v.startswith("firma:"):
            fn = v[6:]
            if not fn or fn != os.path.basename(fn) or fn not in _firmas():
                abort(400, "Ese sello no está en la carpeta de firmas.")
            return os.path.join(config["carpeta_firmas"], fn), f"firma:{fn}"
        if v == os.path.basename(v) and v in _firmas():
            return os.path.join(config["carpeta_firmas"], v), f"firma:{v}"
        abort(400, "Ese sello no existe.")

    def _sello_predeterminado_valido(valor: str | None) -> str:
        """Devuelve el valor normalizado si el sello sigue disponible; si fue borrado, devuelve ''."""
        v = (valor or "").strip()
        if not v:
            return ""
        if plantillas_editor.SELLO_ID_RE.fullmatch(v):
            return v if plantillas_editor.obtener_sello_propio(config["plantillas"], v) else ""
        if v.startswith("firma:"):
            fn = v[6:]
            return f"firma:{fn}" if (fn and fn == os.path.basename(fn) and fn in _firmas()) else ""
        if v == os.path.basename(v) and v in _firmas():
            return f"firma:{v}"
        return ""

    def _membrete_preview_info(clave: str) -> dict | None:
        """Devuelve la configuración visual (URLs de imagen o tipo) para un membrete dado."""
        c = (clave or "").strip()
        if c == "holters":
            return {
                "clave": "holters",
                "nombre": "Membrete Hölters Schule (oficial)",
                "tipo": "imagen",
                "header_url": url_for("plantilla_membrete_img", clave="holters_header"),
                "footer_url": url_for("plantilla_membrete_img", clave="holters_footer"),
            }
        if c == "pnfp":
            return {
                "clave": "pnfp",
                "nombre": "Membrete Buenos Aires Provincia (PNFP)",
                "tipo": "imagen",
                "header_url": url_for("plantilla_membrete_img", clave="pnfp_header"),
                "footer_url": "",
            }
        if c == "texto":
            return {
                "clave": "texto",
                "nombre": "Encabezado de texto (3 líneas)",
                "tipo": "texto",
                "header_url": "",
                "footer_url": "",
            }
        if c == "ninguno":
            return {
                "clave": "ninguno",
                "nombre": "Sin membrete",
                "tipo": "ninguno",
                "header_url": "",
                "footer_url": "",
            }
        propio = plantillas_editor.obtener_membrete_propio(config["plantillas"], c)
        if propio:
            return {
                "clave": propio["id"],
                "nombre": propio["nombre"],
                "tipo": "imagen",
                "header_url": (url_for("plantilla_membrete_img", clave=f"{propio['id']}_header")
                               if propio["tiene_header"] else ""),
                "footer_url": (url_for("plantilla_membrete_img", clave=f"{propio['id']}_footer")
                               if propio["tiene_footer"] else ""),
            }
        return None

    def _membretes_preview_mapa() -> dict:
        """Mapa clave -> info visual de todos los membretes disponibles (oficiales + subidos)."""
        mapa = {
            k: _membrete_preview_info(k)
            for k in ("holters", "pnfp", "texto", "ninguno")
        }
        for mp in plantillas_editor.listar_membretes_propios(config["plantillas"]):
            mapa[mp["id"]] = _membrete_preview_info(mp["id"])
        return mapa

    def _formato_opciones() -> dict:
        return {
            "fuentes": plantillas_editor.FUENTES,
            "tamanos_cuerpo": plantillas_editor.TAMANOS_CUERPO,
            "tamanos_titulo": plantillas_editor.TAMANOS_TITULO,
            "interlineados": plantillas_editor.INTERLINEADOS,
            "alineaciones": plantillas_editor.ALINEACIONES,
            "posiciones": plantillas_editor.POSICIONES_VERTICALES,
            "espacios_firma": plantillas_editor.ESPACIOS_FIRMA,
        }

    def _ajustes_formato_form() -> dict:
        return plantillas_editor.normalizar_ajustes_formato({
            "fuente": request.form.get("fmt_fuente", ""),
            "tamano_cuerpo": request.form.get("fmt_tamano", ""),
            "interlineado": request.form.get("fmt_interlineado", ""),
            "alineacion": request.form.get("fmt_alineacion", ""),
            "posicion_vertical": request.form.get("fmt_posicion", ""),
            "espacio_firma": request.form.get("fmt_espacio_firma", ""),
        })

    def _modelos_preview_mapa(uso: str, filas_plantillas) -> dict:
        """Mapa de vista previa para el modelo oficial ('') y cada plantilla propia del uso dado."""
        if uso == "laboral":
            base_preset = plantillas_editor.PRESET_LABORAL
            base_nombre = "Constancia laboral oficial (Hölters)"
            base_mem = _membrete_preview_info("holters")
        elif uso == "general":
            base_preset = plantillas_editor.PRESET_GENERAL
            base_nombre = "Constancia general oficial (Hölters)"
            base_mem = _membrete_preview_info("holters")
        else:
            base_preset = plantillas_editor.PRESET_JORNADA
            base_nombre = "Constancia de jornada (PNFP oficial)"
            base_mem = _membrete_preview_info("pnfp")

        base_fmt = plantillas_editor.normalizar_formato(base_preset)
        mapa = {
            "": {
                "nombre": base_nombre,
                "es_oficial": True,
                "es_raw": False,
                "titulo": base_preset["titulo"],
                "cuerpo": base_preset["cuerpo"],
                "pie_firma": base_preset["pie_firma"],
                "membrete": base_mem["clave"],
                "membrete_nombre": base_mem["nombre"],
                "membrete_tipo": base_mem["tipo"],
                "header_url": base_mem["header_url"],
                "footer_url": base_mem["footer_url"],
                "membrete_l1": base_preset.get("membrete_l1", ""),
                "membrete_l2": base_preset.get("membrete_l2", ""),
                "membrete_l3": base_preset.get("membrete_l3", ""),
                **base_fmt,
            }
        }
        for p in filas_plantillas:
            ruta_p = os.path.join(config["plantillas"], p["archivo"])
            meta = plantillas_editor.leer_meta(ruta_p)
            if meta is not None:
                clave_mem = (meta.get("membrete") or "holters").strip()
                info_m = _membrete_preview_info(clave_mem)
                if info_m is None and os.path.isfile(ruta_p):
                    # El membrete propio fue borrado después, pero el .docx aún conserva su imagen
                    try:
                        hdr_b, ftr_b = plantillas_editor.extraer_membrete_de_docx(ruta_p)
                    except Exception:  # noqa: BLE001
                        hdr_b, ftr_b = None, None
                    info_m = {
                        "clave": clave_mem,
                        "nombre": "Membrete incrustado en el modelo",
                        "tipo": "imagen" if (hdr_b or ftr_b) else "ninguno",
                        "header_url": (url_for("plantilla_docx_membrete_img", id=p["id"], parte="header")
                                       if hdr_b else ""),
                        "footer_url": (url_for("plantilla_docx_membrete_img", id=p["id"], parte="footer")
                                       if ftr_b else ""),
                    }
                if info_m is None:
                    info_m = _membrete_preview_info("ninguno")
                fmt_m = plantillas_editor.normalizar_formato(meta)
                mapa[str(p["id"])] = {
                    "nombre": p["nombre"],
                    "es_oficial": False,
                    "es_raw": False,
                    "titulo": meta.get("titulo", ""),
                    "cuerpo": meta.get("cuerpo", ""),
                    "pie_firma": meta.get("pie_firma", ""),
                    "membrete": info_m["clave"],
                    "membrete_nombre": info_m["nombre"],
                    "membrete_tipo": info_m["tipo"],
                    "header_url": info_m["header_url"],
                    "footer_url": info_m["footer_url"],
                    "membrete_l1": meta.get("membrete_l1", ""),
                    "membrete_l2": meta.get("membrete_l2", ""),
                    "membrete_l3": meta.get("membrete_l3", ""),
                    **fmt_m,
                }
            else:
                hdr_b = ftr_b = None
                ext_txt = {"titulo": "CONSTANCIA", "cuerpo": ""}
                if os.path.isfile(ruta_p):
                    try:
                        hdr_b, ftr_b = plantillas_editor.extraer_membrete_de_docx(ruta_p)
                    except Exception:  # noqa: BLE001
                        pass
                    try:
                        ext_txt = plantillas_editor.extraer_desde_docx(ruta_p)
                    except Exception:  # noqa: BLE001
                        pass
                mapa[str(p["id"])] = {
                    "nombre": p["nombre"],
                    "es_oficial": False,
                    "es_raw": True,
                    "titulo": ext_txt.get("titulo", ""),
                    "cuerpo": ext_txt.get("cuerpo", ""),
                    "pie_firma": "{{ pie_firma }}",
                    "membrete": "docx",
                    "membrete_nombre": "Membrete del archivo Word" if (hdr_b or ftr_b) else "Sin imagen de membrete",
                    "membrete_tipo": "imagen" if (hdr_b or ftr_b) else "ninguno",
                    "header_url": (url_for("plantilla_docx_membrete_img", id=p["id"], parte="header")
                                   if hdr_b else ""),
                    "footer_url": (url_for("plantilla_docx_membrete_img", id=p["id"], parte="footer")
                                   if ftr_b else ""),
                    "membrete_l1": "",
                    "membrete_l2": "",
                    "membrete_l3": "",
                    **plantillas_editor.normalizar_formato({}),
                }
        return mapa

    @app.get("/constancias")
    def constancias_inicio():
        return redirect(url_for("eventos_lista"))

    @app.route("/eventos", methods=["GET", "POST"])
    def eventos_lista():
        if request.method == "POST":
            titulo = request.form.get("titulo", "").strip()
            try:
                datetime.date.fromisoformat(request.form.get("fecha", ""))
                horas = int(request.form.get("horas") or 4)
            except ValueError:
                flash("Revisá la fecha y la carga horaria.", "error")
            else:
                if not titulo:
                    flash("Escribí el nombre de la jornada.", "error")
                else:
                    nuevo = eventos.crear(con(), titulo, request.form["fecha"], horas)
                    return redirect(url_for("evento", id=nuevo))
        filas = con().execute(
            "SELECT e.*, "
            "(SELECT COUNT(*) FROM asistencia a WHERE a.evento_id = e.id) AS n, "
            "(SELECT COUNT(*) FROM asistencia a WHERE a.evento_id = e.id AND a.emitida IS NOT NULL) AS n_emitidas "
            "FROM evento e ORDER BY fecha DESC").fetchall()
        return render_template("eventos.html", filas=filas,
                               hoy=datetime.date.today().isoformat())

    def _evento(id):
        e = con().execute("SELECT * FROM evento WHERE id = ?", (id,)).fetchone()
        if e is None:
            abort(404)
        return e

    def _carpeta_constancias(e):
        return os.path.join(config["salida"], f"Constancias {e['fecha'][:4]}",
                            _nombre_seguro(e["titulo"]))

    @app.get("/evento/<int:id>")
    def evento(id):
        e = _evento(id)
        eventos.reconciliar(con(), id, _carpeta_constancias(e))   # lo emitido antes de la marca
        año = int(e["fecha"][:4])
        candidatos = list(_filas_anio(año))
        # quien ya figura como presente se muestra siempre, aunque hoy no esté en actividad
        ids = {c["id"] for c in candidatos}
        for p in eventos.presentes(con(), id):
            if p not in ids:
                candidatos.append(docentes.obtener(con(), p))
        candidatos.sort(key=lambda c: c["busqueda"])
        hechas = eventos.emitidas(con(), id)
        plantillas_jor = _plantillas_para("jornada")
        esc_lista = instituciones.listar(con())
        sello_pred = _sello_predeterminado_valido(esc_lista[0]["sello"] if esc_lista else "")
        escuelas_sellos = {
            str(i["id"]): _sello_predeterminado_valido(i["sello"])
            for i in esc_lista
        }
        return render_template("evento.html", e=e, candidatos=candidatos,
                               presentes=set(eventos.presentes(con(), id)),
                               emitidas=hechas,
                               pendientes=len(eventos.pendientes(con(), id)),
                               firmas=_firmas(),
                               sellos_propios=_sellos_propios(),
                               sellos_info=_sellos_info_mapa(),
                               sello_predeterminado=sello_pred,
                               escuelas_sellos=escuelas_sellos,
                               plantillas=plantillas_jor,
                               plantilla_predeterminada=_predeterminada_para("jornada"),
                               modelos_preview=_modelos_preview_mapa("jornada", plantillas_jor),
                               formato_opciones=_formato_opciones(),
                               resultado=None)

    @app.post("/evento/<int:id>/presentes")
    def evento_presentes(id):
        _evento(id)
        ids = [int(x) for x in request.form.getlist("presentes") if x.isdigit()]
        eventos.marcar_presentes(con(), id, ids)
        flash(f"Guardado: {len(ids)} presentes.", "ok")
        return redirect(url_for("evento", id=id))

    @app.post("/evento/<int:id>/eliminar")
    def evento_eliminar(id):
        e = _evento(id)
        eventos.eliminar(con(), id)
        flash(f"Jornada «{e['titulo']}» eliminada. Las constancias ya guardadas en tu carpeta no se borraron.", "ok")
        return redirect(url_for("eventos_lista"))

    @app.post("/evento/<int:id>/emitir")
    def evento_emitir(id):
        e = _evento(id)
        firma = request.form.get("firma", "")
        ruta_firma = None
        if firma:
            if firma != os.path.basename(firma) or firma not in _firmas():
                abort(400, "Esa firma no está en la carpeta de firmas.")
            ruta_firma = os.path.join(config["carpeta_firmas"], firma)
        sello = request.form.get("sello", "").strip()
        ruta_sello, _ = _resolver_sello(sello)
        plantilla = eventos.PLANTILLA_CONSTANCIA
        if request.form.get("plantilla"):
            p = con().execute("SELECT * FROM plantilla WHERE id = ?",
                              (request.form["plantilla"],)).fetchone()
            if p is None:
                abort(400, "No existe esa plantilla.")
            plantilla = os.path.join(config["plantillas"], p["archivo"])
        carpeta = _carpeta_constancias(e)
        formato = request.form.get("formato", "docx")
        if formato not in ("docx", "pdf", "ambos"):
            abort(400, "Ese formato no existe.")
        modo = request.form.get("modo", "individual")
        if modo not in ("combinado", "individual"):
            abort(400, "Ese modo de salida no existe.")
        combinado = modo == "combinado"
        turno = request.form.get("turno", "").strip()[:30] or None
        escuela = _escuela_elegida()
        reemitir = bool(request.form.get("reemitir"))
        ajustes_fmt = _ajustes_formato_form()
        if not eventos.presentes(con(), id):
            flash("Marcá y guardá los presentes antes de emitir.", "error")
            return redirect(url_for("evento", id=id))
        n = len(eventos.presentes(con(), id)) if reemitir else len(eventos.pendientes(con(), id))
        if not n:
            flash("No hay constancias pendientes: a todos los presentes ya se les emitió. "
                  "Si necesitás repetirlas, tildá «Volver a emitir también las ya hechas».",
                  "error")
            return redirect(url_for("evento", id=id))
        return _lanzar(
            f"Constancias: {e['titulo']}", n, carpeta,
            lambda c, t: eventos.emitir_constancias(
                c, id, carpeta, ruta_firma, plantilla, institucion_id=escuela, turno=turno,
                formato=formato, reemitir=reemitir, combinado=combinado,
                ajustes_formato=ajustes_fmt, sello=ruta_sello,
                progreso=lambda h, total, nombre: t.avanzar(h, nombre),
                cancelado=lambda: t.cancelado), url_for("evento", id=id))

    # ---------- Constancia individual de un docente ----------
    @app.route("/constancias/docente", methods=["GET", "POST"])
    def constancias_docente():
        form_prev = None
        if request.method == "POST":
            doc_raw = request.form.get("docente_id", "").strip()
            texto_lab = request.form.get("texto_laboral", "").strip()
            localidad = request.form.get("localidad", "").strip() or "Villa Ballester"
            destinatario = request.form.get("destinatario", "").strip() or "quien corresponda"
            pie_firma = request.form.get("pie_firma", "").strip()
            formato = request.form.get("formato", "docx").strip()
            firma = request.form.get("firma", "").strip()
            sello = request.form.get("sello", "").strip()
            plantilla_id = request.form.get("plantilla", "").strip()
            inst_raw = request.form.get("institucion", "").strip()
            fecha_raw = request.form.get("fecha", "").strip() or datetime.date.today().isoformat()
            ajustes_fmt = _ajustes_formato_form()

            form_prev = {
                "docente_id": doc_raw,
                "texto_laboral": texto_lab,
                "localidad": localidad,
                "destinatario": destinatario,
                "pie_firma": pie_firma,
                "formato": formato,
                "firma": firma,
                "sello": sello,
                "plantilla": plantilla_id,
                "institucion": inst_raw,
                "fecha": fecha_raw,
                "fmt_fuente": request.form.get("fmt_fuente", "").strip(),
                "fmt_tamano": request.form.get("fmt_tamano", "").strip(),
                "fmt_interlineado": request.form.get("fmt_interlineado", "").strip(),
                "fmt_alineacion": request.form.get("fmt_alineacion", "").strip(),
                "fmt_posicion": request.form.get("fmt_posicion", "").strip(),
                "fmt_espacio_firma": request.form.get("fmt_espacio_firma", "").strip(),
            }

            if formato not in ("docx", "pdf", "ambos"):
                abort(400, "Ese formato no existe.")

            d = None
            if not doc_raw.isdigit():
                flash("Elegí un docente de la lista.", "error")
            else:
                try:
                    d = docentes.obtener(con(), int(doc_raw))
                except KeyError:
                    flash("No se encontró ese docente.", "error")

            if d is not None and not texto_lab:
                flash("Escribí el detalle laboral o motivo de la constancia.", "error")

            fecha = None
            try:
                fecha = datetime.date.fromisoformat(fecha_raw)
            except ValueError:
                flash("Revisá la fecha de la constancia.", "error")

            ruta_firma = None
            if firma:
                if firma != os.path.basename(firma) or firma not in _firmas():
                    abort(400, "Esa firma no está en la carpeta de firmas.")
                ruta_firma = os.path.join(config["carpeta_firmas"], firma)
            ruta_sello, _ = _resolver_sello(sello)

            plantilla = str(RAIZ / "plantillas" / "constancia_laboral.docx")
            if plantilla_id:
                p = con().execute("SELECT * FROM plantilla WHERE id = ?",
                                  (plantilla_id,)).fetchone()
                if p is None:
                    abort(400, "No existe esa plantilla.")
                plantilla = os.path.join(config["plantillas"], p["archivo"])

            escuela = _escuela_elegida()

            if d is not None and texto_lab and fecha is not None:
                carpeta = os.path.join(config["salida"], f"Constancias {fecha.year}", "Individuales")
                os.makedirs(carpeta, exist_ok=True)
                base_doc = f"Constancia - {documentos.nombre_archivo(d['apellido'], d['nombre'])}"
                exts = (".docx",) if formato == "docx" else (".pdf",) if formato == "pdf" else (".docx", ".pdf")
                nombre_unico = cg.elegir_nombre_unico(carpeta, base_doc, exts)
                res = documentos.lote(
                    [d], plantilla, carpeta,
                    lambda doc_row: documentos.contexto(
                        doc_row, instituciones.para_docente(con(), doc_row, escuela), None, fecha,
                        texto_laboral=texto_lab, destinatario=destinatario,
                        pie_firma=pie_firma, localidad=localidad),
                    ruta_firma, formato=formato, combinado=True, nombre_combinado=nombre_unico,
                    ajustes_formato=ajustes_fmt, sello=ruta_sello,
                )
                session["cd_resultado"] = {
                    "generados": [os.path.basename(r) for r in res.generados],
                    "fallidos": res.fallidos,
                    "carpeta": carpeta,
                    "docente": f"{d['apellido']}, {d['nombre']}",
                }
                return redirect(url_for("constancias_docente", docente_id=d["id"]))

        resultado = session.pop("cd_resultado", None)
        esc_lista = instituciones.listar(con())
        esc_mapa = {i["id"]: i["escuela"] for i in esc_lista}
        esc_def = esc_lista[0]["escuela"] if esc_lista else ""
        filas_doc = con().execute(
            "SELECT id, apellido, nombre, tratamiento, dni, cargo, turno, "
            "institucion_id, fecha_ingreso, estado FROM docente ORDER BY busqueda"
        ).fetchall()
        docentes_lista = []
        for dd in filas_doc:
            trat = (dd["tratamiento"] or "").strip()
            ing_fmt = fecha_es(dd["fecha_ingreso"]) if dd["fecha_ingreso"] else ""
            dni_f = documentos._formatear_dni(dd["dni"])
            esc_nom = esc_mapa.get(dd["institucion_id"]) or esc_def
            docentes_lista.append({
                "id": dd["id"],
                "etiqueta": f"{dd['apellido']}, {dd['nombre']}",
                "apellido": dd["apellido"],
                "nombre": dd["nombre"],
                "nombre_completo": f"{dd['apellido']}, {dd['nombre']}".upper(),
                "tratamiento": trat or "Prof.",
                "tratamiento_art": documentos.tratamiento_con_articulo(trat),
                "dni": dni_f,
                "cargo": dd["cargo"] or "",
                "turno": dd["turno"] or "",
                "fecha_ingreso": dd["fecha_ingreso"] or "",
                "fecha_ingreso_fmt": ing_fmt,
                "institucion_id": dd["institucion_id"],
                "escuela": esc_nom,
                "estado": dd["estado"],
                "estado_lbl": ESTADOS.get(dd["estado"], dd["estado"]),
            })

        doc_sel_raw = (form_prev or {}).get("docente_id") or request.args.get("docente_id", "").strip()
        docente_sel_id = int(doc_sel_raw) if doc_sel_raw.isdigit() and any(
            d["id"] == int(doc_sel_raw) for d in docentes_lista
        ) else None

        plantillas_lab = _plantillas_para("laboral")
        escuelas_info = {}
        for i in esc_lista:
            d_i = dict(i)
            d_i["sello"] = _sello_predeterminado_valido(d_i.get("sello", ""))
            escuelas_info[str(i["id"])] = d_i
        esc_def_info = (
            escuelas_info[str(esc_lista[0]["id"])]
            if esc_lista else {
                "escuela": "", "cue": "", "diegep": "", "distrito": "",
                "region": "", "nivel": "", "sello": "",
            }
        )
        sello_pred = esc_def_info.get("sello", "")
        if docente_sel_id is not None:
            doc_sel_obj = next((dd for dd in docentes_lista if dd["id"] == docente_sel_id), None)
            if doc_sel_obj and doc_sel_obj.get("institucion_id"):
                esc_doc = escuelas_info.get(str(doc_sel_obj["institucion_id"]))
                if esc_doc is not None:
                    sello_pred = esc_doc.get("sello", "")
        return render_template(
            "constancias_docente.html",
            hoy=datetime.date.today().isoformat(),
            docentes_lista=docentes_lista,
            docente_sel_id=docente_sel_id,
            plantillas=plantillas_lab,
            plantilla_predeterminada=_predeterminada_para("laboral"),
            modelos_preview=_modelos_preview_mapa("laboral", plantillas_lab),
            formato_opciones=_formato_opciones(),
            escuelas_info=escuelas_info,
            esc_def_info=esc_def_info,
            firmas=_firmas(),
            sellos_propios=_sellos_propios(),
            sellos_info=_sellos_info_mapa(),
            sello_predeterminado=sello_pred,
            resultado=resultado,
            form_prev=form_prev,
        )

    # ---------- Constancias generales ----------
    @app.route("/constancias-generales", methods=["GET", "POST"])
    def constancias_generales_vista():
        form_prev = None
        if request.method == "POST":
            tratamiento = request.form.get("tratamiento", "").strip()
            nombre_completo = request.form.get("nombre_completo", "").strip()
            dni = request.form.get("dni", "").strip()
            vinculo = request.form.get("vinculo", "").strip()
            alumno = request.form.get("alumno", "").strip()
            curso = request.form.get("curso", "").strip()
            motivo = request.form.get("motivo", "").strip()
            localidad = request.form.get("localidad", "").strip() or "Villa Ballester"
            destinatario = request.form.get("destinatario", "").strip() or "quien corresponda"
            pie_firma = request.form.get("pie_firma", "").strip()
            formato = request.form.get("formato", "docx").strip()
            firma = request.form.get("firma", "").strip()
            sello = request.form.get("sello", "").strip()
            plantilla_id = request.form.get("plantilla", "").strip()
            fecha_raw = request.form.get("fecha", "").strip() or datetime.date.today().isoformat()
            ajustes_fmt = _ajustes_formato_form()

            form_prev = {
                "tratamiento": tratamiento, "nombre_completo": nombre_completo, "dni": dni,
                "vinculo": vinculo, "alumno": alumno, "curso": curso, "motivo": motivo,
                "localidad": localidad, "destinatario": destinatario, "pie_firma": pie_firma,
                "formato": formato, "firma": firma, "sello": sello, "plantilla": plantilla_id, "fecha": fecha_raw,
                "fmt_fuente": request.form.get("fmt_fuente", "").strip(),
                "fmt_tamano": request.form.get("fmt_tamano", "").strip(),
                "fmt_interlineado": request.form.get("fmt_interlineado", "").strip(),
                "fmt_alineacion": request.form.get("fmt_alineacion", "").strip(),
                "fmt_posicion": request.form.get("fmt_posicion", "").strip(),
                "fmt_espacio_firma": request.form.get("fmt_espacio_firma", "").strip(),
            }

            if formato not in ("docx", "pdf", "ambos"):
                abort(400, "Ese formato no existe.")
            try:
                fecha = datetime.date.fromisoformat(fecha_raw)
            except ValueError:
                flash("Revisá la fecha de la constancia.", "error")
                fecha = None

            ruta_firma = None
            if firma:
                if firma != os.path.basename(firma) or firma not in _firmas():
                    abort(400, "Esa firma no está en la carpeta de firmas.")
                ruta_firma = os.path.join(config["carpeta_firmas"], firma)
            ruta_sello, sello_norm = _resolver_sello(sello)

            plantilla = cg.PLANTILLA_GENERAL
            if plantilla_id:
                p = con().execute("SELECT * FROM plantilla WHERE id = ?",
                                  (plantilla_id,)).fetchone()
                if p is None:
                    abort(400, "No existe esa plantilla.")
                plantilla = os.path.join(config["plantillas"], p["archivo"])

            if fecha is not None:
                carpeta = os.path.join(config["salida"], f"Constancias {fecha.year}", "Generales")
                esc_lista = instituciones.listar(con())
                inst = esc_lista[0] if esc_lista else None
                try:
                    res = cg.emitir(
                        con(),
                        tratamiento=tratamiento,
                        nombre_completo=nombre_completo,
                        motivo=motivo,
                        fecha=fecha,
                        carpeta=carpeta,
                        plantilla=plantilla,
                        formato=formato,
                        dni=dni,
                        vinculo=vinculo,
                        alumno=alumno,
                        curso=curso,
                        localidad=localidad,
                        destinatario=destinatario,
                        firma=ruta_firma,
                        firma_nombre=firma,
                        sello=ruta_sello,
                        sello_nombre=sello_norm,
                        pie_firma=pie_firma,
                        institucion=inst,
                        ajustes_formato=ajustes_fmt,
                    )
                except ValueError as e:
                    flash(str(e), "error")
                else:
                    session["cg_resultado"] = {
                        "generados": [os.path.basename(r) for r in res.generados],
                        "fallidos": res.fallidos,
                        "carpeta": res.carpeta,
                        "nombre": nombre_completo,
                    }
                    return redirect(url_for("constancias_generales_vista"))

        q = request.args.get("q", "").strip()
        resultado = session.pop("cg_resultado", None)
        historial_filas = cg.listar_historial(con(), q=q)
        plantillas_gen = _plantillas_para("general")
        esc_lista = instituciones.listar(con())
        esc_def_info = dict(esc_lista[0]) if esc_lista else {
            "escuela": "", "cue": "", "diegep": "", "distrito": "", "region": "", "nivel": "", "sello": "",
        }
        sello_pred = _sello_predeterminado_valido(esc_def_info.get("sello", ""))
        esc_def_info["sello"] = sello_pred
        return render_template(
            "constancias_generales.html",
            hoy=datetime.date.today().isoformat(),
            tratamientos=cg.TRATAMIENTOS,
            motivos_rapidos=cg.MOTIVOS_RAPIDOS,
            plantillas=plantillas_gen,
            plantilla_predeterminada=_predeterminada_para("general"),
            modelos_preview=_modelos_preview_mapa("general", plantillas_gen),
            formato_opciones=_formato_opciones(),
            esc_def_info=esc_def_info,
            firmas=_firmas(),
            sellos_propios=_sellos_propios(),
            sellos_info=_sellos_info_mapa(),
            sello_predeterminado=sello_pred,
            historial=historial_filas,
            q=q,
            resultado=resultado,
            form_prev=form_prev,
        )

    @app.post("/constancias-generales/<int:id>/eliminar")
    def constancia_general_eliminar(id):
        try:
            fila = cg.obtener(con(), id)
        except KeyError:
            abort(404)
        cg.eliminar_historial(con(), id)
        flash(
            f"Se quitó del historial la constancia de «{fila['nombre_completo']}». "
            "Los archivos guardados en tu carpeta no se borraron.",
            "ok",
        )
        return redirect(url_for("constancias_generales_vista"))

    # ---------- Horas planta ----------
    def _fila_horas(fila_id):
        try:
            return ph.fila(con(), fila_id)
        except KeyError:
            abort(404)

    @app.get("/horas")
    def horas_inicio():
        existentes = ph.anios(con())
        return redirect(url_for("horas_anio", anio=existentes[-1] if existentes
                                else datetime.date.today().year))

    @app.get("/horas/<int:anio>")
    def horas_anio(anio):
        if not (1990 <= anio <= 2100):
            abort(404)
        existentes = ph.anios(con())
        anios_nav = sorted(set(existentes) | {anio})
        if anio not in existentes:
            return render_template("horas.html", anio=anio, existe=False, anios=existentes,
                                   anios_nav=anios_nav, hay_previo=(anio - 1) in existentes)
        filas_ = ph.filas(con(), anio)
        en_planilla = {f["docente_id"] for f in filas_ if f["docente_id"]}
        faltan = [d for d in con().execute(
            "SELECT id, apellido, nombre FROM docente ORDER BY busqueda")
            if d["id"] not in en_planilla]
        por_diegep = {i["diegep"]: i["escuela"] for i in instituciones.listar(con())
                      if i["diegep"]}
        from .. import horas as _hs
        sumas = {}
        for col in ("anterior", *ph.COLUMNAS, "total"):
            tot_c = sum((_hs.leer(f[col]).horas for f in filas_), start=_hs.Decimal(0))
            sumas[col] = _hs.formatear(tot_c)
        return render_template(
            "horas.html", anio=anio, existe=True, anios=existentes, anios_nav=anios_nav,
            a=ph.anio(con(), anio), filas=filas_, faltan=faltan, columnas=ph.COLUMNAS,
            por_diegep=por_diegep, sumas=sumas,
            sin_ficha=[f for f in filas_ if not f["vinculada"]],
            para_revisar=sum(1 for f in filas_ if f["dudosas"]))

    @app.post("/horas/<int:anio>/guardar")
    def horas_guardar(anio):
        if anio not in ph.anios(con()):
            abort(404)
        for f in ph.filas(con(), anio):
            cambios = {}
            for c in ph.COLUMNAS + ["nota"] + (["anterior"] if f["anterior_fijo"] else []):
                nuevo = request.form.get(f"f{f['id']}_{c}")
                if nuevo is not None and nuevo.strip() != f[c].strip():
                    cambios[c] = nuevo
            if cambios:
                ph.guardar_fila(con(), f["id"], cambios)
        ph.guardar_anio(con(), anio, corte=request.form.get("corte"),
                        anotaciones=request.form.get("anotaciones"),
                        escuela_1=request.form.get("escuela_1"),
                        escuela_2=request.form.get("escuela_2"))
        flash("Guardado.", "ok")
        return redirect(url_for("horas_anio", anio=anio))

    @app.post("/horas/<int:anio>/crear")
    def horas_crear(anio):
        previo = anio - 1 if (anio - 1) in ph.anios(con()) else None
        try:
            ph.crear_anio(con(), anio, desde=previo)
            flash(f"Planilla {anio} creada" + (f" con las horas de {previo} para editar."
                                               if previo else "."), "ok")
        except ValueError as e:
            flash(str(e), "error")
        return redirect(url_for("horas_anio", anio=anio))

    @app.post("/horas/<int:anio>/importar")
    def horas_importar(anio):
        archivo = request.files.get("archivo")
        if not archivo or not archivo.filename.lower().endswith(".xlsx"):
            flash("Elegí la planilla de Excel (.xlsx).", "error")
            return redirect(url_for("horas_anio", anio=anio))
        with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as tmp:
            archivo.save(tmp)
        try:
            r = ph.importar_xlsx(con(), tmp.name, anio,
                                 reemplazar=bool(request.form.get("reemplazar")))
            partes = [f"Se cargaron {r['filas']} filas."]
            if r["sin_vincular"]:
                partes.append(f"{len(r['sin_vincular'])} no coinciden con ningún docente "
                              "(más abajo podés vincularlas o crear su ficha).")
            if r["dudosas"]:
                partes.append(f"{len(r['dudosas'])} celdas para revisar.")
            flash(" ".join(partes), "ok")
        except ValueError as e:
            flash(str(e), "error")
        except Exception:  # noqa: BLE001 - archivo dañado o protegido
            flash("No se pudo leer ese archivo. Revisá que sea la planilla de Excel, sin "
                  "contraseña.", "error")
        finally:
            os.remove(tmp.name)
        return redirect(url_for("horas_anio", anio=anio))

    @app.get("/horas/<int:anio>.xlsx")
    def horas_xlsx(anio):
        if anio not in ph.anios(con()):
            abort(404)
        buf = io.BytesIO()
        ph.exportar_xlsx(con(), anio, buf)
        buf.seek(0)
        return send_file(buf, as_attachment=True, download_name=f"Horas Planta {anio}.xlsx")

    @app.post("/horas/<int:anio>/agregar")
    def horas_agregar(anio):
        doc_raw = request.form.get("docente", "").strip()
        if not doc_raw.isdigit():
            flash("Elegí un docente.", "error")
            return redirect(url_for("horas_anio", anio=anio))
        try:
            ph.agregar_docente(con(), anio, int(doc_raw))
            flash("Docente agregado.", "ok")
        except (ValueError, KeyError) as e:
            flash(str(e) if isinstance(e, ValueError) else "Elegí un docente.", "error")
        return redirect(url_for("horas_anio", anio=anio))

    @app.post("/horas/fila/<int:id>/quitar")
    def horas_quitar(id):
        f = _fila_horas(id)
        ph.quitar_fila(con(), id)
        flash(f"Se quitó a {f['nombre']} de la planilla {f['anio']}.", "ok")
        return redirect(url_for("horas_anio", anio=f["anio"]))

    @app.post("/horas/fila/<int:id>/vincular")
    def horas_vincular(id):
        f = _fila_horas(id)
        doc_raw = request.form.get("docente", "").strip()
        if not doc_raw.isdigit():
            flash("Elegí un docente.", "error")
            return redirect(url_for("horas_anio", anio=f["anio"]))
        try:
            ph.vincular(con(), id, int(doc_raw))
            flash("Vinculada.", "ok")
        except (ValueError, KeyError) as e:
            flash(str(e) if isinstance(e, ValueError) else "Elegí un docente.", "error")
        return redirect(url_for("horas_anio", anio=f["anio"]))

    @app.post("/horas/fila/<int:id>/ficha")
    def horas_ficha(id):
        f = _fila_horas(id)
        try:
            ph.crear_ficha(con(), id)
            flash(f"Se creó la ficha de {f['nombre']}. Completá su DNI y demás datos desde "
                  "Docentes.", "ok")
        except ValueError as e:
            flash(str(e), "error")
        return redirect(url_for("horas_anio", anio=f["anio"]))

    # ---------- Plantillas ----------
    def _plantillas_detalladas():
        filas_p = _plantillas("constancia")
        resultado_p = []
        for p in filas_p:
            ruta_p = os.path.join(config["plantillas"], p["archivo"])
            meta = plantillas_editor.leer_meta(ruta_p)
            pred = p["predeterminada_para"] if "predeterminada_para" in p.keys() else ""
            usos_pred = _usos_predeterminados(pred)
            mem_clave = (meta or {}).get("membrete", "")
            mem_etq = (plantillas_editor.etiqueta_membrete(mem_clave, config["plantillas"])
                       if meta is not None else "Membrete propio del archivo Word")
            resultado_p.append({
                "id": p["id"],
                "nombre": p["nombre"],
                "archivo": p["archivo"],
                "editable": meta is not None,
                "meta": meta,
                "predeterminada_para": pred or "",
                "usos_pred": usos_pred,
                "uso": (meta or {}).get("uso", "jornada"),
                "membrete_etiqueta": mem_etq,
            })
        return resultado_p

    @app.route("/plantillas", methods=["GET", "POST"])
    def plantillas():
        if request.method == "POST":
            archivo = request.files.get("archivo")
            nombre = request.form.get("nombre", "").strip()
            abrir_editor = bool(request.form.get("abrir_en_editor"))
            ext = os.path.splitext(archivo.filename or "")[1].lower() if archivo else ""
            cabecera = archivo.stream.read(5) if archivo else b""
            if archivo:
                archivo.stream.seek(0)
            es_docx_valido = ext == ".docx" and cabecera.startswith(b"PK\x03\x04")
            es_doc_valido = ext == ".doc" and (
                cabecera.startswith(b"\xd0\xcf\x11\xe0")
                or cabecera.startswith(b"{\\rtf")
                or cabecera.startswith(b"PK\x03\x04")
            )
            if not archivo or not (es_docx_valido or es_doc_valido) \
                    or (not abrir_editor and not nombre):
                flash("Elegí un archivo Word (.doc o .docx) y escribile un nombre.", "error")
            else:
                nombre_base = nombre or os.path.splitext(os.path.basename(archivo.filename))[0].strip()
                with tempfile.TemporaryDirectory() as tmp_pl:
                    ruta_subida = os.path.join(tmp_pl, "subido" + ext)
                    archivo.save(ruta_subida)
                    ruta_docx = ruta_subida
                    if ext == ".doc":
                        if cabecera.startswith(b"PK\x03\x04"):
                            ruta_docx = os.path.join(tmp_pl, "convertido.docx")
                            shutil.copyfile(ruta_subida, ruta_docx)
                        else:
                            ruta_docx = os.path.join(tmp_pl, "convertido.docx")
                            try:
                                word.a_docx(ruta_subida, ruta_docx)
                            except Exception:  # noqa: BLE001
                                flash("No se pudo abrir ese archivo .doc con Word. Probá guardarlo como .docx en Word y subirlo de nuevo.", "error")
                                return redirect(url_for("plantillas"))
                    if abrir_editor:
                        try:
                            ext_txt = plantillas_editor.extraer_desde_docx(ruta_docx)
                        except Exception:  # noqa: BLE001
                            flash("No se pudo leer el texto de ese archivo Word.", "error")
                            return redirect(url_for("plantillas"))
                        session["editor_importado"] = {
                            "nombre": nombre_base,
                            "origen": os.path.basename(archivo.filename),
                            "titulo": ext_txt["titulo"],
                            "cuerpo": ext_txt["cuerpo"],
                        }
                        flash(f"Texto traído de «{os.path.basename(archivo.filename)}». Reemplazá los datos fijos por los botones automáticos y guardá el modelo.", "ok")
                        return redirect(url_for("plantillas", importado="1") + "#editor-constancias")
                    destino = f"{secrets.token_hex(4)}-{_nombre_seguro(nombre_base)}.docx"
                    shutil.copyfile(ruta_docx, os.path.join(config["plantillas"], destino))
                    con().execute("INSERT INTO plantilla (nombre, archivo, tipo) VALUES (?,?,?)",
                                  (nombre_base, destino, "constancia"))
                    con().commit()
                    flash("Plantilla agregada.", "ok")
                    return redirect(url_for("plantillas"))

        filas_det = _plantillas_detalladas()
        editar_id = request.args.get("editar", "")
        base_req = request.args.get("base", "")
        importado_req = request.args.get("importado", "")
        nuevo_req = request.args.get("nuevo", "")
        editando = None
        origen_importado = ""
        if editar_id.isdigit():
            for item in filas_det:
                if item["id"] == int(editar_id) and item["editable"]:
                    editando = item
                    break

        imp_data = session.pop("editor_importado", None) if importado_req == "1" else None
        editor_abierto = bool(
            editando or imp_data or base_req in ("jornada", "laboral", "general") or nuevo_req == "1"
        )
        if editando:
            modelo_inicial = editando["meta"]
            nombre_sugerido = editando["nombre"]
            uso_inicial = editando["meta"].get("uso", "jornada")
            pred_inicial = bool(editando["predeterminada_para"])
            modo_editor = "editar"
        elif imp_data:
            modelo_inicial = {
                **plantillas_editor.PRESET_LABORAL,
                "titulo": imp_data.get("titulo") or "CONSTANCIA",
                "cuerpo": imp_data.get("cuerpo") or "",
            }
            nombre_sugerido = imp_data.get("nombre") or ""
            origen_importado = imp_data.get("origen") or ""
            uso_inicial = "laboral"
            pred_inicial = False
            modo_editor = "importado"
        elif base_req == "jornada":
            modelo_inicial = dict(plantillas_editor.PRESET_JORNADA)
            nombre_sugerido = "Constancia de jornada (personalizada)"
            uso_inicial = "jornada"
            pred_inicial = True
            modo_editor = "personalizar_jornada"
        elif base_req == "laboral":
            modelo_inicial = dict(plantillas_editor.PRESET_LABORAL)
            nombre_sugerido = "Constancia laboral (personalizada)"
            uso_inicial = "laboral"
            pred_inicial = True
            modo_editor = "personalizar_laboral"
        elif base_req == "general":
            modelo_inicial = dict(plantillas_editor.PRESET_GENERAL)
            nombre_sugerido = "Constancia general (personalizada)"
            uso_inicial = "general"
            pred_inicial = True
            modo_editor = "personalizar_general"
        else:
            modelo_inicial = dict(plantillas_editor.PRESET_JORNADA)
            nombre_sugerido = ""
            uso_inicial = "jornada"
            pred_inicial = False
            modo_editor = "nuevo"

        esc_lista = instituciones.listar(con())
        escuelas_demo = [dict(i) for i in esc_lista]
        esc_demo = escuelas_demo[0] if escuelas_demo else {
            "id": 0, "escuela": "Escuela de Educación Secundaria", "cue": "060000000",
            "diegep": "0000", "distrito": "General San Martín", "region": "7",
            "nivel": "Secundaria",
        }
        filas_doc = con().execute(
            "SELECT id, apellido, nombre, tratamiento, dni, cargo, turno, cohorte, "
            "institucion_id, fecha_ingreso FROM docente "
            "WHERE estado IN ('activo', 'jubilado', 'licencia') ORDER BY busqueda LIMIT 200"
        ).fetchall()
        docentes_demo = []
        for dd in filas_doc:
            trat = (dd["tratamiento"] or "").strip()
            ing_txt = fecha_es(dd["fecha_ingreso"]) if dd["fecha_ingreso"] else ""
            docentes_demo.append({
                "id": dd["id"],
                "etiqueta": f"{dd['apellido'].upper()}, {dd['nombre']}",
                "tratamiento": trat or "Prof.",
                "tratamiento_art": documentos.tratamiento_con_articulo(trat),
                "nombre_completo": f"{dd['apellido'].upper()}, {dd['nombre'].upper()}",
                "apellido": dd["apellido"],
                "nombre": dd["nombre"],
                "dni": documentos._formatear_dni(dd["dni"]),
                "cargo": dd["cargo"] or "",
                "turno": dd["turno"] or "",
                "cohorte": dd["cohorte"] or "",
                "institucion_id": dd["institucion_id"],
                "texto_laboral": (
                    f"trabaja en nuestra institución desde el {ing_txt} y continúa"
                    if ing_txt else "trabaja en nuestra institución y continúa"
                ),
            })
        membretes_propios = plantillas_editor.listar_membretes_propios(config["plantillas"])
        membretes_info = _membretes_preview_mapa()
        carpeta_membretes = plantillas_editor.dir_membretes(config["plantillas"]) or ""
        sellos_propios = _sellos_propios()
        carpeta_sellos = plantillas_editor.dir_sellos(config["plantillas"]) or ""
        return render_template(
            "plantillas.html", filas=filas_det, marcadores=MARCADORES,
            base=PLANTILLAS_BASE, firmas=_firmas(),
            sellos_propios=sellos_propios,
            carpeta_sellos=carpeta_sellos,
            carpeta_firmas=config.get("carpeta_firmas", ""),
            carpeta_membretes=carpeta_membretes,
            membretes=plantillas_editor.membretes_disponibles(config["plantillas"]),
            membretes_oficiales=plantillas_editor.MEMBRETES,
            membretes_propios=membretes_propios,
            membretes_info=membretes_info,
            editando=editando, modelo=modelo_inicial,
            nombre_sugerido=nombre_sugerido, uso_inicial=uso_inicial,
            pred_inicial=pred_inicial, modo_editor=modo_editor,
            editor_abierto=editor_abierto,
            origen_importado=origen_importado,
            pred_jornada=_predeterminada_para("jornada"),
            pred_laboral=_predeterminada_para("laboral"),
            pred_general=_predeterminada_para("general"),
            preset_laboral=plantillas_editor.PRESET_LABORAL,
            preset_jornada=plantillas_editor.PRESET_JORNADA,
            preset_general=plantillas_editor.PRESET_GENERAL,
            formato_opciones=_formato_opciones(),
            esc_demo=esc_demo, escuelas_demo=escuelas_demo,
            docentes_demo=docentes_demo)

    @app.post("/plantillas/editor")
    def plantillas_editor_guardar():
        nombre = request.form.get("nombre", "").strip()
        cuerpo = request.form.get("cuerpo", "").strip()
        if not nombre or not cuerpo:
            flash("Escribí un nombre y el texto de la constancia.", "error")
            return redirect(url_for("plantillas"))
        uso = request.form.get("uso", "jornada").strip()
        if uso not in ("jornada", "laboral", "general", "ambos"):
            uso = "jornada"
        usar_defecto = bool(request.form.get("usar_por_defecto"))
        fmt_enviado = bool(request.form.get("formato_enviado"))
        fmt_raw = {
            "fuente": request.form.get("fuente", ""),
            "tamano_cuerpo": request.form.get("tamano_cuerpo", ""),
            "tamano_titulo": request.form.get("tamano_titulo", ""),
            "interlineado": request.form.get("interlineado", ""),
            "alineacion": request.form.get("alineacion", ""),
            "posicion_vertical": request.form.get("posicion_vertical", ""),
            "espacio_firma": request.form.get("espacio_firma", ""),
        }
        if fmt_enviado:
            fmt_raw["titulo_negrita"] = bool(request.form.get("titulo_negrita"))
            fmt_raw["titulo_cursiva"] = bool(request.form.get("titulo_cursiva"))
            fmt_raw["titulo_subrayado"] = bool(request.form.get("titulo_subrayado"))
        fmt_norm = plantillas_editor.normalizar_formato(fmt_raw)
        modelo = {
            "uso": uso,
            "titulo": request.form.get("titulo", "").strip(),
            "membrete": request.form.get("membrete", "holters").strip(),
            "membrete_l1": request.form.get("membrete_l1", "").strip(),
            "membrete_l2": request.form.get("membrete_l2", "").strip(),
            "membrete_l3": request.form.get("membrete_l3", "").strip(),
            "cuerpo": cuerpo,
            "pie_firma": request.form.get("pie_firma", "").strip(),
            **fmt_norm,
        }
        edit_id = request.form.get("id", "").strip()
        if edit_id.isdigit():
            p = con().execute("SELECT * FROM plantilla WHERE id = ?", (int(edit_id),)).fetchone()
            if p is None:
                abort(404)
            ruta = os.path.join(config["plantillas"], p["archivo"])
            plantillas_editor.construir_docx(modelo, ruta, carpeta_plantillas=config["plantillas"])
            con().execute("UPDATE plantilla SET nombre = ? WHERE id = ?", (nombre, int(edit_id)))
            pid = int(edit_id)
            accion = "actualizado"
        else:
            archivo = f"{secrets.token_hex(4)}-{_nombre_seguro(nombre)}.docx"
            ruta = os.path.join(config["plantillas"], archivo)
            plantillas_editor.construir_docx(modelo, ruta, carpeta_plantillas=config["plantillas"])
            cur = con().execute("INSERT INTO plantilla (nombre, archivo, tipo) VALUES (?,?,?)",
                                (nombre, archivo, "constancia"))
            pid = cur.lastrowid
            accion = "guardado"
        if usar_defecto:
            _fijar_predeterminada(pid, uso)
        elif edit_id.isdigit():
            con().execute("UPDATE plantilla SET predeterminada_para = '' WHERE id = ?", (pid,))
        con().commit()
        donde = {"jornada": "Constancias → De jornadas",
                 "laboral": "Constancias → De un docente",
                 "general": "Constancias generales",
                 "ambos": "De jornadas y De un docente"}[uso]
        extra = f" y activado por defecto en {donde}" if usar_defecto else ""
        flash(f"Modelo «{nombre}» {accion}{extra}.", "ok")
        return redirect(url_for("plantillas"))

    @app.post("/plantillas/<int:id>/predeterminar")
    def plantilla_predeterminar(id):
        p = con().execute("SELECT * FROM plantilla WHERE id = ?", (id,)).fetchone()
        if p is None:
            abort(404)
        uso = request.form.get("uso", "jornada").strip()
        if uso not in USOS_CONSTANCIA:
            abort(400, "Destino no válido.")
        _fijar_predeterminada(id, uso)
        con().commit()
        donde = {"jornada": "Constancias → De jornadas",
                 "laboral": "Constancias → De un docente",
                 "general": "Constancias generales"}[uso]
        flash(f"«{p['nombre']}» ahora es el modelo predeterminado en {donde}.", "ok")
        return redirect(url_for("plantillas"))

    @app.post("/plantillas/base/predeterminar")
    def plantilla_base_predeterminar():
        uso = request.form.get("uso", "jornada").strip()
        if uso not in USOS_CONSTANCIA:
            abort(400, "Destino no válido.")
        _quitar_predeterminada(uso)
        con().commit()
        donde = {"jornada": "Constancias → De jornadas",
                 "laboral": "Constancias → De un docente",
                 "general": "Constancias generales"}[uso]
        flash(f"Se restableció el modelo oficial original por defecto en {donde}.", "ok")
        return redirect(url_for("plantillas"))

    @app.get("/plantillas/<int:id>/bajar")
    def plantilla_bajar(id):
        p = con().execute("SELECT * FROM plantilla WHERE id = ?", (id,)).fetchone()
        if p is None:
            abort(404)
        ruta = os.path.join(config["plantillas"], p["archivo"])
        if not os.path.exists(ruta):
            abort(404)
        return send_file(ruta, as_attachment=True,
                         download_name=f"{_nombre_seguro(p['nombre'])}.docx")

    @app.post("/plantillas/<int:id>/eliminar")
    def plantilla_eliminar(id):
        p = con().execute("SELECT * FROM plantilla WHERE id = ?", (id,)).fetchone()
        if p is None:
            abort(404)
        ruta = os.path.join(config["plantillas"], p["archivo"])
        con().execute("DELETE FROM plantilla WHERE id = ?", (id,))
        con().commit()
        for f_del in (ruta, plantillas_editor.ruta_meta(ruta)):
            try:
                if os.path.exists(f_del):
                    os.remove(f_del)
            except OSError:
                pass
        flash(f"Plantilla «{p['nombre']}» eliminada.", "ok")
        return redirect(url_for("plantillas"))

    @app.post("/plantillas/membretes/subir")
    def plantilla_membrete_subir():
        nombre = request.form.get("nombre", "").strip()
        arch_hdr = request.files.get("archivo_encabezado")
        arch_ftr = request.files.get("archivo_pie")
        if not nombre:
            flash("Escribí un nombre descriptivo para el membrete.", "error")
            return redirect(url_for("plantillas") + "#seccion-membretes")
        if not arch_hdr or not (arch_hdr.filename or "").strip():
            flash("Elegí una imagen (.png o .jpg) o un archivo Word (.docx) con el membrete.", "error")
            return redirect(url_for("plantillas") + "#seccion-membretes")

        origen = os.path.basename(arch_hdr.filename)
        ext = os.path.splitext(origen)[1].lower()
        try:
            if ext == ".docx":
                cabecera = arch_hdr.stream.read(4)
                arch_hdr.stream.seek(0)
                if not cabecera.startswith(b"PK\x03\x04"):
                    raise ValueError("Ese archivo no es un Word (.docx) válido.")
                with tempfile.TemporaryDirectory() as tmp_m:
                    ruta_tmp = os.path.join(tmp_m, "membrete.docx")
                    arch_hdr.save(ruta_tmp)
                    guardado = plantillas_editor.guardar_membrete_desde_docx(
                        config["plantillas"], nombre, ruta_tmp, origen=origen
                    )
            elif ext == ".doc":
                cabecera = arch_hdr.stream.read(5)
                arch_hdr.stream.seek(0)
                with tempfile.TemporaryDirectory() as tmp_m:
                    ruta_sub = os.path.join(tmp_m, "membrete.doc")
                    arch_hdr.save(ruta_sub)
                    ruta_docx = os.path.join(tmp_m, "membrete.docx")
                    if cabecera.startswith(b"PK\x03\x04"):
                        shutil.copyfile(ruta_sub, ruta_docx)
                    else:
                        try:
                            word.a_docx(ruta_sub, ruta_docx)
                        except Exception:  # noqa: BLE001
                            raise ValueError(
                                "No se pudo convertir ese archivo .doc viejo. Guardalo como .docx en Word "
                                "o subí directamente la imagen (.png o .jpg)."
                            ) from None
                    guardado = plantillas_editor.guardar_membrete_desde_docx(
                        config["plantillas"], nombre, ruta_docx, origen=origen
                    )
            elif ext in (".png", ".jpg", ".jpeg"):
                hdr_bytes = arch_hdr.read()
                ftr_bytes = None
                if arch_ftr and (arch_ftr.filename or "").strip():
                    ext_f = os.path.splitext(arch_ftr.filename)[1].lower()
                    if ext_f not in (".png", ".jpg", ".jpeg"):
                        raise ValueError("El pie de página debe ser una imagen PNG o JPG.")
                    ftr_bytes = arch_ftr.read()
                guardado = plantillas_editor.guardar_membrete_imagenes(
                    config["plantillas"], nombre, hdr_bytes, ftr_bytes, origen=origen
                )
            else:
                raise ValueError("Formato no admitido. Subí una imagen (.png, .jpg) o un Word (.docx).")
        except ValueError as e:
            flash(str(e), "error")
        else:
            if guardado["tiene_header"] and guardado["tiene_footer"]:
                detalle = " (encabezado y pie de página)"
            elif guardado["tiene_footer"]:
                detalle = " (pie de página)"
            else:
                detalle = " (encabezado)"
            flash(
                f"Membrete «{guardado['nombre']}» guardado{detalle}. "
                "Ya podés elegirlo al editar o personalizar cualquier modelo de constancia.",
                "ok",
            )
        return redirect(url_for("plantillas") + "#seccion-membretes")

    @app.post("/plantillas/membretes/<mid>/eliminar")
    def plantilla_membrete_eliminar(mid):
        info = plantillas_editor.obtener_membrete_propio(config["plantillas"], mid)
        if info is None:
            abort(404)
        plantillas_editor.eliminar_membrete(config["plantillas"], mid)
        flash(
            f"Membrete «{info['nombre']}» eliminado. Los modelos ya guardados conservan "
            "la imagen incrustada en su archivo Word.",
            "ok",
        )
        return redirect(url_for("plantillas") + "#seccion-membretes")

    @app.get("/plantillas/membrete/<clave>")
    def plantilla_membrete_img(clave):
        res = plantillas_editor.leer_imagen_membrete(clave, config["plantillas"])
        if res is None:
            abort(404)
        datos, mime = res
        return send_file(io.BytesIO(datos), mimetype=mime)

    @app.get("/plantillas/<int:id>/membrete/<parte>")
    def plantilla_docx_membrete_img(id, parte):
        if parte not in ("header", "footer"):
            abort(404)
        p = con().execute("SELECT * FROM plantilla WHERE id = ?", (id,)).fetchone()
        if p is None:
            abort(404)
        ruta = os.path.join(config["plantillas"], p["archivo"])
        res = plantillas_editor.leer_imagen_de_docx(ruta, parte)
        if res is None:
            abort(404)
        datos, mime = res
        return send_file(io.BytesIO(datos), mimetype=mime)

    @app.post("/plantillas/sellos/subir")
    def plantilla_sello_subir():
        nombre = request.form.get("nombre", "").strip()
        arch = request.files.get("archivo_sello")
        if not nombre:
            flash("Escribí un nombre descriptivo para el sello.", "error")
            return redirect(url_for("plantillas") + "#seccion-sellos")
        if not arch or not (arch.filename or "").strip():
            flash("Elegí una imagen (.png o .jpg) del sello de la escuela.", "error")
            return redirect(url_for("plantillas") + "#seccion-sellos")
        origen = os.path.basename(arch.filename)
        ext = os.path.splitext(origen)[1].lower()
        if ext not in (".png", ".jpg", ".jpeg"):
            flash("Formato no admitido. Subí una imagen PNG o JPG.", "error")
            return redirect(url_for("plantillas") + "#seccion-sellos")
        try:
            guardado = plantillas_editor.guardar_sello_imagen(
                config["plantillas"], nombre, arch.read(), origen=origen
            )
        except ValueError as e:
            flash(str(e), "error")
        else:
            flash(
                f"Sello «{guardado['nombre']}» guardado. Ya podés elegirlo al emitir constancias "
                "o definirlo como predeterminado en Escuelas.",
                "ok",
            )
        return redirect(url_for("plantillas") + "#seccion-sellos")

    @app.post("/plantillas/sellos/<sid>/eliminar")
    def plantilla_sello_eliminar(sid):
        info = plantillas_editor.obtener_sello_propio(config["plantillas"], sid)
        if info is None:
            abort(404)
        plantillas_editor.eliminar_sello(config["plantillas"], sid)
        con().execute("UPDATE institucion SET sello = '' WHERE sello = ?", (sid,))
        con().commit()
        flash(
            f"Sello «{info['nombre']}» eliminado. Las constancias ya emitidas no se modifican.",
            "ok",
        )
        return redirect(url_for("plantillas") + "#seccion-sellos")

    @app.get("/plantillas/sellos/<sid>")
    def plantilla_sello_img(sid):
        res = plantillas_editor.leer_imagen_sello(sid, config["plantillas"])
        if res is None:
            abort(404)
        datos, mime = res
        return send_file(io.BytesIO(datos), mimetype=mime)

    @app.get("/firmas/<nombre>")
    def firma_imagen(nombre):
        if nombre != os.path.basename(nombre) or nombre not in _firmas():
            abort(404)
        return send_file(os.path.join(config["carpeta_firmas"], nombre))

    @app.get("/plantillas/base/<nombre>")
    def plantilla_base(nombre):
        if nombre not in PLANTILLAS_BASE:
            abort(404)
        return send_file(RAIZ / "plantillas" / nombre, as_attachment=True)

    # ---------- Importar listas viejas ----------
    def _listas_guardadas():
        base = config["listas"]
        if not os.path.isdir(base):
            return []
        carpetas_ = sorted((d for d in os.listdir(base)
                            if os.path.isdir(os.path.join(base, d))), reverse=True)
        return [(a, sorted(os.listdir(os.path.join(base, a)))) for a in carpetas_]

    @app.route("/importar", methods=["GET", "POST"])
    def importar():
        resumen = token = multi = None
        anio_lista = request.form.get("anio", str(datetime.date.today().year - 1))
        if request.method == "POST":
            archivo = request.files.get("archivo")
            ext = os.path.splitext(archivo.filename)[1].lower() if archivo else ""
            if not archivo or ext not in (".xlsx", ".docx", ".doc") \
                    or not anio_lista.isdigit():
                flash("Elegí una lista en Word (.doc, .docx) o Excel (.xlsx) y el año.", "error")
            else:
                os.makedirs(carpeta_importar, exist_ok=True)
                token = secrets.token_hex(6)
                original = _nombre_seguro(os.path.splitext(archivo.filename)[0])
                ruta = os.path.join(carpeta_importar, f"{token}__{original}{ext}")
                archivo.save(ruta)
                try:
                    por_anio = (importar_listas.leer_xlsx_por_anio(ruta)
                                if ext == ".xlsx" else {})
                    if por_anio:  # una hoja por año
                        multi = [(a, importar_listas.reconstruir_historial(con(), a, f))
                                 for a, f in sorted(por_anio.items())]
                        anio_lista = "multi"
                    else:
                        resumen = importar_listas.reconstruir_historial(
                            con(), int(anio_lista), importar_listas.leer_lista(ruta))
                except Exception as e:  # noqa: BLE001 - archivo ilegible, Word caído, etc.
                    detalle = str(e) if isinstance(e, ValueError) else \
                        "Revisá que el archivo no esté dañado ni protegido con contraseña."
                    flash(f"No se pudo leer ese archivo. {detalle}", "error")
                    os.remove(ruta)
                    token = None
        return render_template("importar.html", resumen=resumen, multi=multi, token=token,
                               anio_lista=anio_lista, guardadas=_listas_guardadas())

    def _guardar_copia(ruta, anio_lista):
        """Deja la lista subida en la carpeta de listas para poder verla después."""
        carpeta = os.path.join(config["listas"],
                               "Varios años" if anio_lista == "multi" else anio_lista)
        os.makedirs(carpeta, exist_ok=True)
        nombre = os.path.basename(ruta).split("__", 1)[1]
        destino, n = os.path.join(carpeta, nombre), 2
        while os.path.exists(destino):
            raiz, ext = os.path.splitext(nombre)
            destino, n = os.path.join(carpeta, f"{raiz} ({n}){ext}"), n + 1
        shutil.copy2(ruta, destino)

    @app.post("/importar/aplicar")
    def importar_aplicar():
        token, anio_lista = request.form.get("token", ""), request.form.get("anio", "")
        if not re.fullmatch(r"[0-9a-f]{12}", token) \
                or not (anio_lista.isdigit() or anio_lista == "multi"):
            abort(400, "Ese archivo ya no está disponible. Subilo de nuevo.")
        candidatos = [f for f in (os.listdir(carpeta_importar)
                                  if os.path.isdir(carpeta_importar) else [])
                      if f.startswith(token + "__")]
        if not candidatos:
            abort(400, "Ese archivo ya no está disponible. Subilo de nuevo.")
        ruta = os.path.join(carpeta_importar, candidatos[0])
        try:
            if anio_lista == "multi":
                por_anio = importar_listas.leer_xlsx_por_anio(ruta)
                r = {"coinciden": sum(
                    importar_listas.reconstruir_historial(con(), a, f, aplicar=True)["coinciden"]
                    for a, f in sorted(por_anio.items()))}
            else:
                r = importar_listas.reconstruir_historial(
                    con(), int(anio_lista), importar_listas.leer_lista(ruta), aplicar=True)
        except Exception:  # noqa: BLE001
            flash("No se pudo aplicar la lista. No se cambió nada.", "error")
            return redirect(url_for("importar"))
        else:
            try:
                _guardar_copia(ruta, anio_lista)
            except OSError:
                flash("El historial se actualizó, pero no se pudo guardar la copia de la "
                      "lista en la carpeta de listas. Revisá «Carpetas».", "error")
        finally:
            os.remove(ruta)
        if anio_lista == "multi":
            flash("Listo: se anotaron los años de todas las hojas en el historial.", "ok")
            return redirect(url_for("importar"))
        flash(f"Listo: {r['coinciden']} docentes figuran ahora en {anio_lista}.", "ok")
        return redirect(url_for("anio", anio=int(anio_lista)))

    # ---------- Datos de la escuela y campos extra ----------
    @app.route("/escuela", methods=["GET", "POST"])
    def escuela():
        if request.method == "POST":
            datos = {c: request.form.get(c, "").strip() for c in instituciones.CAMPOS}
            if datos["sello"]:
                _, datos["sello"] = _resolver_sello(datos["sello"])
            ident = request.form.get("id", "")
            if ident.isdigit():
                try:
                    instituciones.actualizar(con(), int(ident), **datos)
                except KeyError:
                    abort(404)
                flash(f"Datos de «{datos['escuela'] or 'la escuela'}» guardados.", "ok")
            elif not datos["escuela"]:
                flash("Escribí el nombre de la escuela.", "error")
            else:
                instituciones.crear(con(), **datos)
                flash(f"Escuela «{datos['escuela']}» agregada.", "ok")
            return redirect(url_for("escuela"))
        cuentas = dict(con().execute(
            "SELECT institucion_id, COUNT(*) FROM docente GROUP BY institucion_id").fetchall())
        return render_template("escuela.html", escuelas=instituciones.listar(con()),
                               cuentas=cuentas,
                               sellos_propios=_sellos_propios(),
                               firmas=_firmas(),
                               sellos_info=_sellos_info_mapa())

    @app.route("/carpetas", methods=["GET", "POST"])
    def carpetas():
        ruta_cfg = os.path.join(config.get("base", ""), "config.json")
        try:
            with open(ruta_cfg, encoding="utf-8") as f:
                escrito = json.load(f)
        except (OSError, ValueError):
            escrito = {}
        valores = {k: escrito.get(k, "") for k in (*CARPETAS, "carpeta_firmas")}
        if request.method == "POST":
            if not config.get("base"):
                abort(400, "Esta copia de la app no guarda configuración.")
            nuevos = {k: request.form.get(k, "").strip() for k in valores}
            errores, absolutas = [], {}
            for k in CARPETAS:
                if not nuevos[k]:
                    errores.append(f"Escribí la carpeta de «{k}».")
                    continue
                absolutas[k] = os.path.join(config["base"], nuevos[k])
                try:
                    os.makedirs(absolutas[k], exist_ok=True)
                except OSError as e:
                    errores.append(f"No se pudo usar «{nuevos[k]}»: {e.strerror or e}")
            if nuevos["carpeta_firmas"] and not os.path.isdir(nuevos["carpeta_firmas"]):
                errores.append(f"La carpeta de firmas «{nuevos['carpeta_firmas']}» no existe "
                               "o no hay acceso desde esta PC.")
            for k, v in nuevos.items():
                if re.match(r"^[A-Za-z]:[\\/]", v):
                    flash(f"«{v}» empieza con una letra de unidad: esa ruta solo existe en "
                          "esta PC y las demás no la van a encontrar. Si la app se usa desde "
                          "otras PCs, usá la ruta de red (\\\\SECRETARIA\\...).", "aviso")
            if errores:
                for m in errores:
                    flash(m, "error")
                valores = nuevos
            else:
                with open(ruta_cfg, "w", encoding="utf-8") as f:
                    json.dump({**escrito, **nuevos}, f, ensure_ascii=False, indent=2)
                config.update(absolutas)
                config["carpeta_firmas"] = nuevos["carpeta_firmas"]
                flash("Carpetas guardadas. Ya se usan desde ahora.", "ok")
                return redirect(url_for("carpetas"))
        base = config.get("base", "")
        return render_template("carpetas.html", valores=valores, actuales=config,
                               pc=socket.gethostname(), base=base,
                               base_local=bool(re.match(r"^[A-Za-z]:[\\/]", base)))

    @app.post("/abrir")
    def abrir():
        ruta = os.path.realpath(request.form.get("ruta", ""))
        dentro = _esta_dentro(ruta, CARPETAS)
        if not dentro or not os.path.isdir(ruta):
            abort(400, "Esa carpeta no se puede abrir desde acá.")
        if _es_cliente_remoto():
            return jsonify({
                "ok": False,
                "remoto": True,
                "ruta": ruta,
                "mensaje": "Estás usando la app desde otra PC: copiá la ruta o descargá el archivo desde el navegador.",
            }), 200
        if not app.config.get("ABRIR"):
            abort(400, "Esa carpeta no se puede abrir desde acá.")
        app.config["ABRIR"](ruta)
        return "", 204

    @app.route("/campos", methods=["GET", "POST"])
    def campos():
        if request.method == "POST":
            nombre = request.form.get("nombre", "").strip()
            try:
                if nombre:
                    con().execute("INSERT INTO campo_extra (nombre) VALUES (?)", (nombre,))
                    con().commit()
                    flash("Campo agregado. Ya aparece en la ficha de cada docente.", "ok")
            except sqlite3.IntegrityError:
                flash("Ya existe un campo con ese nombre.", "error")
        return render_template("campos.html", filas=con().execute(
            "SELECT * FROM campo_extra ORDER BY nombre").fetchall())

    # ---------- Respaldos ----------
    def _respaldos():
        carpeta = config["respaldos"]
        if not os.path.isdir(carpeta):
            return []
        return sorted((f for f in os.listdir(carpeta)
                       if f.startswith("docentes-") and f.endswith(".db")), reverse=True)

    @app.get("/respaldos")
    def respaldos():
        return render_template("respaldos.html", filas=_respaldos())

    @app.post("/respaldos/hacer")
    def respaldos_hacer():
        respaldo.hacer(ruta_db, config["respaldos"])
        flash("Respaldo creado.", "ok")
        return redirect(url_for("respaldos"))

    @app.post("/respaldos/restaurar")
    def respaldos_restaurar():
        archivo = request.form.get("archivo", "")
        if archivo != os.path.basename(archivo) or archivo not in _respaldos():
            abort(400, "Ese respaldo no está en la carpeta de respaldos.")
        try:
            con().close()  # soltar la base antes de reemplazar el archivo
            g.pop("con", None)
            respaldo.restaurar(os.path.join(config["respaldos"], archivo), ruta_db)
            flash("Base restaurada. La anterior quedó guardada como «antes-de-restaurar».", "ok")
        except ValueError as e:
            flash(str(e), "error")
        return redirect(url_for("respaldos"))

    # ---------- Cerrar y latido de pestañas ----------
    @app.post("/pulso")
    def pulso():
        mon = app.config.get("MONITOR")
        if mon is not None:
            mon.pulso(request.form.get("tab", ""), cliente=request.remote_addr or "127.0.0.1")
        return "", 204

    @app.post("/pulso-salida")
    def pulso_salida():
        mon = app.config.get("MONITOR")
        if mon is not None:
            mon.cerrar_pestana(request.form.get("tab", ""))
        return "", 204

    @app.post("/salir")
    def salir():
        if _es_cliente_remoto():
            pc = _pc_anfitriona()
            return render_template(
                "error.html",
                titulo="Podés cerrar esta pestaña",
                mensaje=(
                    "Ya podés cerrar esta pestaña del navegador tranquila. "
                    f"La app sigue abierta en {pc} para que el resto de Secretaría "
                    "pueda seguir trabajando sin interrupciones."
                ),
            ), 200
        mon = app.config.get("MONITOR")
        remotos = mon.clientes_remotos_activos() if mon is not None else []
        if remotos and request.form.get("confirmar_remotos") != "1":
            cant = len(remotos)
            quienes = ", ".join(remotos)
            return render_template(
                "error.html",
                titulo="Hay otras PCs trabajando ahora",
                mensaje=(
                    f"En este momento hay {cant} otra{'s' if cant != 1 else ''} PC"
                    f"{'s' if cant != 1 else ''} conectada{'s' if cant != 1 else ''} "
                    f"({quienes}). Si cerrás la app en esta PC, se les va a cortar la conexión "
                    "(lo ya guardado no se pierde). ¿Querés cerrarla igualmente?"
                ),
                confirmar_cierre=True,
            ), 200
        apagar = app.config.get("APAGAR")
        if apagar:
            apagar()
        return render_template(
            "error.html", titulo="Listo, la app se cerró",
            mensaje="Ya podés cerrar esta pestaña. Para volver a usarla, abrí "
                    "BaseDocentes de nuevo."), 200

    # ---------- Ayuda ----------
    @app.get("/ayuda")
    def ayuda():
        ruta = RAIZ / "MANUAL.md"
        texto = ruta.read_text(encoding="utf-8") if ruta.exists() else \
            "# Ayuda\n\nTodavía no se escribió el manual."
        return render_template("ayuda.html",
                               contenido=markdown.markdown(texto, extensions=["tables"]),
                               historial_versiones=app_version.HISTORIAL_VERSIONES)

    @app.errorhandler(400)
    def error_400(e):
        return render_template("error.html", mensaje=e.description), 400

    @app.errorhandler(500)
    def error_500(_e):
        return render_template(
            "error.html",
            mensaje="Algo falló dentro del programa. No se perdió ningún dato ya guardado. "
                    "Probá de nuevo; si sigue pasando, avisá a quien mantiene la base."), 500

    @app.errorhandler(404)
    def error_404(_e):
        return render_template("error.html", mensaje="No encontramos esa página."), 404

    return app
