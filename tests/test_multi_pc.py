"""Pruebas de funcionamiento multi-PC en red local (v2.5.0), SQLite seguro y lock de Word."""
import json
import os
import re
import socket
import threading
import time
from types import SimpleNamespace

import pytest

from basedocentes import db, lanzador, version, word
from basedocentes.web.app import crear_app


def _crear_entorno(tmp_path):
    cfg = {
        "salida": str(tmp_path / "Documentos"),
        "respaldos": str(tmp_path / "respaldos"),
        "plantillas": str(tmp_path / "plantillas_usuario"),
        "listas": str(tmp_path / "Listas guardadas"),
        "carpeta_firmas": "",
        "base": str(tmp_path),
    }
    app = crear_app(str(tmp_path / "docentes.db"), cfg)
    app.config["TESTING"] = True
    app.config["PUERTO"] = 5842
    app.config["PC_ANFITRIONA"] = "SECRETARIA"
    app.config["URL_RED"] = "http://SECRETARIA:5842/"
    app.config["HOSTS_PERMITIDOS"] = {"192.168.10.50", "secretaria"}
    return app, cfg


def _csrf(cliente, **kw):
    html = cliente.get("/", **kw).get_data(as_text=True)
    return re.search(r'name="csrf" content="([^"]+)"', html).group(1)


# ---------- 1. /salud y validación de Host LAN ----------
def test_salud_devuelve_estado_minimo_sin_datos_personales(tmp_path):
    app, _ = _crear_entorno(tmp_path)
    c = app.test_client()
    r = c.get("/salud", headers={"Host": "192.168.10.50:5842"})
    assert r.status_code == 200
    datos = r.get_json()
    assert datos == {
        "ok": True,
        "version": version.VERSION,
        "pc": "SECRETARIA",
        "puerto": 5842,
    }


def test_proteger_acepta_hosts_lan_y_rechaza_ajenos(tmp_path):
    app, _ = _crear_entorno(tmp_path)
    c = app.test_client()
    for host_ok in ("127.0.0.1:5842", "localhost:5842", "192.168.10.50:5842", "SECRETARIA:5842"):
        assert c.get("/", headers={"Host": host_ok}).status_code == 200
    for host_malo in ("evil.example:5842", "atacante.test", "8.8.8.8:5842"):
        assert c.get("/", headers={"Host": host_malo}).status_code == 400
        assert c.get("/salud", headers={"Host": host_malo}).status_code == 400


# ---------- 2. Descubrimiento de servidor en lanzador ----------
def test_elegir_puerto_usa_preferido_o_hace_fallback():
    libre = lanzador._puerto_libre("127.0.0.1")
    assert lanzador.elegir_puerto(libre, host="127.0.0.1") == libre

    # Si el puerto preferido está ocupado, elige otro libre sin fallar
    with socket.socket() as ocupado:
        ocupado.bind(("127.0.0.1", 0))
        ocupado.listen(1)
        p_ocupado = ocupado.getsockname()[1]
        alternativo = lanzador.elegir_puerto(p_ocupado, host="127.0.0.1")
        assert alternativo != p_ocupado and alternativo > 0


def test_descubrir_servidor_activo_respondiendo_salud(tmp_path, monkeypatch):
    lanzador.escribir_servidor(str(tmp_path), ip="192.168.10.50", puerto=5842, host="SECRETARIA", pid=9999)
    consultadas = []

    def fake_salud(url, timeout=2.0):
        consultadas.append(url)
        if "192.168.10.50" in url:
            return {"ok": True, "version": version.VERSION, "pc": "SECRETARIA", "puerto": 5842}
        return None

    monkeypatch.setattr(lanzador, "consultar_salud", fake_salud)
    estado, info = lanzador.descubrir_servidor_activo(str(tmp_path))
    assert estado == "activo"
    assert info is not None
    assert info["url_activa"] == "http://192.168.10.50:5842/"
    assert consultadas


def test_descubrir_servidor_reciente_sin_respuesta_detecta_firewall(tmp_path, monkeypatch):
    lanzador.escribir_servidor(str(tmp_path), ip="192.168.10.50", puerto=5842, host="SECRETARIA-OTRA", pid=9999)
    monkeypatch.setattr(lanzador, "consultar_salud", lambda url, timeout=2.0: None)

    estado, info = lanzador.descubrir_servidor_activo(str(tmp_path))
    assert estado == "inaccesible"
    assert info is not None and info["pc"] == "SECRETARIA-OTRA"


def test_descubrir_servidor_vencido_se_marca_caido(tmp_path, monkeypatch):
    lanzador.escribir_servidor(str(tmp_path), ip="192.168.10.50", puerto=5842, host="SECRETARIA-OTRA", pid=9999)
    ruta = tmp_path / lanzador.ARCHIVO_SERVIDOR
    viejo = time.time() - (lanzador.SERVIDOR_RECIENTE + 30)
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    datos["ts"] = viejo
    ruta.write_text(json.dumps(datos), encoding="utf-8")
    os.utime(ruta, (viejo, viejo))

    monkeypatch.setattr(lanzador, "consultar_salud", lambda url, timeout=2.0: None)
    estado, _ = lanzador.descubrir_servidor_activo(str(tmp_path))
    assert estado == "caido"


def test_arrancar_abre_chrome_en_servidor_activo_sin_levantar_otro(tmp_path, monkeypatch):
    abiertas = []
    monkeypatch.setattr(lanzador, "carpeta_base", lambda: str(tmp_path))
    monkeypatch.setattr(
        lanzador,
        "descubrir_servidor_activo",
        lambda _b: ("activo", {"url_activa": "http://192.168.10.50:5842/", "pc": "SECRETARIA"}),
    )
    monkeypatch.setattr(lanzador, "abrir_navegador", lambda u: abiertas.append(u))
    monkeypatch.setattr(
        lanzador,
        "preparar",
        lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("No debe preparar ni tocar la DB")),
    )

    lanzador._arrancar()
    assert abiertas == ["http://192.168.10.50:5842/"]


# ---------- 3. SQLite: WAL local vs DELETE en UNC y busy_timeout ----------
def test_sqlite_usa_wal_en_ruta_local_y_busy_timeout(tmp_path):
    ruta = str(tmp_path / "local.db")
    assert not db.es_ruta_red(ruta)
    con = db.conectar(ruta)
    try:
        modo = con.execute("PRAGMA journal_mode").fetchone()[0].lower()
        timeout_ms = con.execute("PRAGMA busy_timeout").fetchone()[0]
        assert modo == "wal"
        assert timeout_ms == db.BUSY_TIMEOUT_MS
    finally:
        con.close()


def test_sqlite_detecta_unc_y_usa_delete_en_red(tmp_path, monkeypatch):
    assert db.es_ruta_red(r"\\SECRETARIA\Compartida\docentes.db")
    assert db.es_ruta_red("//SECRETARIA/Compartida/docentes.db")

    ruta = str(tmp_path / "simulada_red.db")
    monkeypatch.setattr(db, "es_ruta_red", lambda _r: True)
    con = db.conectar(ruta)
    try:
        modo = con.execute("PRAGMA journal_mode").fetchone()[0].lower()
        timeout_ms = con.execute("PRAGMA busy_timeout").fetchone()[0]
        assert modo == "delete"
        assert timeout_ms == db.BUSY_TIMEOUT_MS
    finally:
        con.close()


# ---------- 4. Lock global en word.py ----------
def test_word_lock_serializa_llamadas_concurrentes(tmp_path, monkeypatch):
    en_uso = 0
    max_simultaneos = 0
    candado_metricas = threading.Lock()

    class FakeDoc:
        def Close(self, _save):
            pass

    class FakeDocs:
        def Open(self, _ruta, ReadOnly=True):
            return FakeDoc()

    class FakeWord:
        Visible = False
        DisplayAlerts = 0
        AutomationSecurity = 0
        Documents = FakeDocs()

        def Quit(self):
            pass

    fake_pythoncom = SimpleNamespace(CoInitialize=lambda: None, CoUninitialize=lambda: None)
    fake_pywintypes = SimpleNamespace(com_error=RuntimeError)
    fake_win32 = SimpleNamespace(client=SimpleNamespace(DispatchEx=lambda _prog: FakeWord()))

    import sys
    monkeypatch.setitem(sys.modules, "pythoncom", fake_pythoncom)
    monkeypatch.setitem(sys.modules, "pywintypes", fake_pywintypes)
    monkeypatch.setitem(sys.modules, "win32com", SimpleNamespace(client=fake_win32.client))
    monkeypatch.setitem(sys.modules, "win32com.client", fake_win32.client)

    def accion_lenta(_doc):
        nonlocal en_uso, max_simultaneos
        with candado_metricas:
            en_uso += 1
            max_simultaneos = max(max_simultaneos, en_uso)
        time.sleep(0.06)
        with candado_metricas:
            en_uso -= 1
        return "ok"

    archivo = tmp_path / "prueba.docx"
    archivo.write_bytes(b"ficticio")
    resultados = []

    def worker():
        resultados.append(word.con_documento(str(archivo), accion_lenta))

    hilos = [threading.Thread(target=worker) for _ in range(3)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()

    assert resultados == ["ok", "ok", "ok"]
    assert max_simultaneos == 1


# ---------- 5. Descarga segura /descargar-documento ----------
def test_descargar_documento_permite_salida_y_bloquea_traversal(tmp_path):
    app, cfg = _crear_entorno(tmp_path)
    sub = os.path.join(cfg["salida"], "Constancias 2026", "Individuales")
    os.makedirs(sub, exist_ok=True)
    ok_file = os.path.join(sub, "Constancia - Ejemplo.pdf")
    with open(ok_file, "wb") as f:
        f.write(b"%PDF-1.4 ficticio")

    secreto = tmp_path / "secreto.txt"
    secreto.write_text("no-descargar", encoding="utf-8")

    c = app.test_client()
    r_ok = c.get("/descargar-documento", query_string={"ruta": ok_file})
    assert r_ok.status_code == 200
    assert r_ok.data == b"%PDF-1.4 ficticio"

    r_ok2 = c.get("/descargar-documento", query_string={"carpeta": sub, "archivo": "Constancia - Ejemplo.pdf"})
    assert r_ok2.status_code == 200

    # Intentos de path traversal y rutas fuera de salida/listas
    assert c.get("/descargar-documento", query_string={"ruta": str(secreto)}).status_code == 403
    assert c.get("/descargar-documento", query_string={"ruta": os.path.join(cfg["salida"], "..", "docentes.db")}).status_code == 403
    assert c.get("/descargar-documento", query_string={"carpeta": sub, "archivo": "..\\..\\docentes.db"}).status_code == 403
    assert c.get("/descargar-documento", query_string={"ruta": os.path.join(sub, "inexistente.pdf")}).status_code == 404


# ---------- 6. /salir, /abrir y /pulso diferenciados para cliente remoto vs local ----------
def test_remoto_no_apaga_servidor_ni_abre_explorer_y_mantiene_vivo_monitor(tmp_path):
    app, cfg = _crear_entorno(tmp_path)
    mon = lanzador.MonitorActividad(ahora=0.0)
    app.config["MONITOR"] = mon
    apagado = []
    app.config["APAGAR"] = lambda: apagado.append(True)
    abiertas = []
    app.config["ABRIR"] = lambda ruta: abiertas.append(ruta)

    env_remoto = {"REMOTE_ADDR": "192.168.10.62"}
    hdr_lan = {"Host": "192.168.10.50:5842"}
    c_remoto = app.test_client()
    tok_rem = _csrf(c_remoto, headers=hdr_lan, environ_base=env_remoto)

    # 1) /pulso remoto registra cliente y mantiene vivo el servidor aunque local cierre su pestaña
    r_pulso = c_remoto.post("/pulso", data={"csrf": tok_rem, "tab": "tab-sec2"},
                            headers=hdr_lan, environ_base=env_remoto)
    assert r_pulso.status_code == 204
    assert mon.clientes_remotos_activos() == ["192.168.10.62"]
    mon.pulso("tab-local", cliente="127.0.0.1")
    mon.cerrar_pestana("tab-local")
    assert not mon.debe_cerrar()

    # 2) /abrir desde remoto NO ejecuta Explorer en la PC anfitriona
    r_abrir = c_remoto.post("/abrir", data={"csrf": tok_rem, "ruta": cfg["salida"]},
                            headers=hdr_lan, environ_base=env_remoto)
    assert r_abrir.status_code == 200
    assert r_abrir.get_json()["remoto"] is True
    assert abiertas == []

    # 3) /salir desde remoto NO apaga el servidor
    r_salir_rem = c_remoto.post("/salir", data={"csrf": tok_rem},
                                headers=hdr_lan, environ_base=env_remoto)
    assert r_salir_rem.status_code == 200
    assert "Podés cerrar esta pestaña" in r_salir_rem.get_data(as_text=True)
    assert apagado == []

    # 4) /salir desde local con remoto activo pide confirmación antes de apagar
    c_local = app.test_client()
    tok_loc = _csrf(c_local)
    r_aviso = c_local.post("/salir", data={"csrf": tok_loc})
    assert r_aviso.status_code == 200
    html_aviso = r_aviso.get_data(as_text=True)
    assert "Hay otras PCs trabajando ahora" in html_aviso
    assert "192.168.10.62" in html_aviso
    assert apagado == []

    # 5) Al confirmar explícitamente desde local, sí apaga
    r_conf = c_local.post("/salir", data={"csrf": tok_loc, "confirmar_remotos": "1"})
    assert r_conf.status_code == 200
    assert apagado == [True]


def test_barra_lateral_muestra_info_red_local_y_remota(tmp_path):
    app, _ = _crear_entorno(tmp_path)
    c = app.test_client()

    html_local = c.get("/").get_data(as_text=True)
    assert "En red:" in html_local
    assert "SECRETARIA:5842" in html_local

    html_rem = c.get("/", headers={"Host": "192.168.10.50:5842"},
                     environ_base={"REMOTE_ADDR": "192.168.10.63"}).get_data(as_text=True)
    assert "Conectado a <strong>SECRETARIA</strong>" in html_rem
    assert 'data-remoto="1"' in html_rem
