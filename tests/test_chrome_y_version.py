"""Pruebas para apertura en Google Chrome (con fallback) y sistema de versiones."""
import os
import re
import subprocess
from pathlib import Path

import pytest

import basedocentes
from basedocentes import lanzador, version
from basedocentes.web.app import crear_app

RAIZ = Path(__file__).resolve().parent.parent


@pytest.fixture
def cliente(tmp_path):
    cfg = {
        "salida": str(tmp_path / "docs"),
        "respaldos": str(tmp_path / "resp"),
        "plantillas": str(tmp_path / "plant"),
        "listas": str(tmp_path / "listas"),
    }
    app = crear_app(str(tmp_path / "docentes.db"), cfg)
    app.config["TESTING"] = True
    return app.test_client()


def test_buscar_chrome_encuentra_ejecutable_en_programfiles(tmp_path, monkeypatch):
    chrome_falso = tmp_path / "Google" / "Chrome" / "Application" / "chrome.exe"
    chrome_falso.parent.mkdir(parents=True)
    chrome_falso.write_bytes(b"fake-chrome")

    monkeypatch.setenv("PROGRAMFILES", str(tmp_path))
    monkeypatch.delenv("PROGRAMFILES(X86)", raising=False)
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    monkeypatch.setattr(lanzador.shutil, "which", lambda _n: None)
    monkeypatch.setattr(lanzador, "_buscar_chrome_registro", lambda: None)

    assert lanzador.buscar_chrome() == str(chrome_falso)


def test_buscar_chrome_devuelve_none_si_no_existe(tmp_path, monkeypatch):
    monkeypatch.setenv("PROGRAMFILES", str(tmp_path / "pf"))
    monkeypatch.setenv("PROGRAMFILES(X86)", str(tmp_path / "pf86"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setattr(lanzador.shutil, "which", lambda _n: None)
    monkeypatch.setattr(lanzador, "_buscar_chrome_registro", lambda: None)

    assert lanzador.buscar_chrome() is None


def test_abrir_navegador_usa_chrome_cuando_existe(monkeypatch):
    llamadas_popen = []
    llamadas_web = []

    def fake_popen(args, **kwargs):
        llamadas_popen.append((args, kwargs))
        return object()

    monkeypatch.setattr(lanzador, "buscar_chrome", lambda: r"C:\Fake\chrome.exe")
    monkeypatch.setattr(lanzador.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(lanzador.webbrowser, "open", lambda u: llamadas_web.append(u))

    url = "http://127.0.0.1:51234/"
    modo = lanzador.abrir_navegador(url)

    assert modo == "chrome"
    assert len(llamadas_popen) == 1
    args, kwargs = llamadas_popen[0]
    assert args == [r"C:\Fake\chrome.exe", url]
    assert kwargs.get("stdin") == subprocess.DEVNULL
    assert kwargs.get("stdout") == subprocess.DEVNULL
    assert kwargs.get("stderr") == subprocess.DEVNULL
    if os.name == "nt":
        assert kwargs.get("creationflags") == subprocess.CREATE_NO_WINDOW
    assert llamadas_web == []


def test_abrir_navegador_hace_fallback_a_webbrowser_sin_chrome(monkeypatch):
    llamadas_web = []

    monkeypatch.setattr(lanzador, "buscar_chrome", lambda: None)
    monkeypatch.setattr(
        lanzador.subprocess,
        "Popen",
        lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("No debe llamar Popen")),
    )
    monkeypatch.setattr(lanzador.webbrowser, "open", lambda u: llamadas_web.append(u))

    url = "http://127.0.0.1:51234/"
    modo = lanzador.abrir_navegador(url)

    assert modo == "predeterminado"
    assert llamadas_web == [url]


def test_abrir_navegador_hace_fallback_si_popen_falla(monkeypatch):
    llamadas_web = []

    monkeypatch.setattr(lanzador, "buscar_chrome", lambda: r"C:\Fake\chrome.exe")
    monkeypatch.setattr(
        lanzador.subprocess,
        "Popen",
        lambda *_a, **_k: (_ for _ in ()).throw(OSError("no se pudo abrir")),
    )
    monkeypatch.setattr(lanzador.webbrowser, "open", lambda u: llamadas_web.append(u))

    url = "http://127.0.0.1:51234/"
    modo = lanzador.abrir_navegador(url)

    assert modo == "predeterminado"
    assert llamadas_web == [url]


def test_consistencia_version_modulo_instalador_e_historial():
    assert version.VERSION == basedocentes.__version__
    assert re.fullmatch(r"\d+\.\d+\.\d+", version.VERSION)
    assert version.HISTORIAL_VERSIONES, "El historial de versiones no puede estar vacío"

    primera = version.HISTORIAL_VERSIONES[0]
    assert primera["version"] == version.VERSION
    assert primera["fecha"] == version.FECHA_VERSION
    assert primera["cambios"]

    # Verificar que no haya versiones repetidas en el historial
    versiones = [item["version"] for item in version.HISTORIAL_VERSIONES]
    assert len(versiones) == len(set(versiones))

    # Sincronización con BaseDocentes.iss
    iss = (RAIZ / "BaseDocentes.iss").read_text(encoding="utf-8")
    m = re.search(r'^#define\s+AppVersion\s+"([^"]+)"', iss, flags=re.MULTILINE)
    assert m is not None, "Falta #define AppVersion en BaseDocentes.iss"
    assert m.group(1) == version.VERSION


def test_version_visible_en_barra_lateral_y_ayuda(cliente):
    r_lista = cliente.get("/")
    assert r_lista.status_code == 200
    html_lista = r_lista.get_data(as_text=True)
    assert f"Versión {version.VERSION}" in html_lista
    assert "/ayuda#versiones" in html_lista

    r_ayuda = cliente.get("/ayuda")
    assert r_ayuda.status_code == 200
    html_ayuda = r_ayuda.get_data(as_text=True)
    assert 'id="versiones"' in html_ayuda
    assert "Versión actual y registro de cambios" in html_ayuda
    assert f"v{version.VERSION}" in html_ayuda
    assert version.HISTORIAL_VERSIONES[0]["titulo"] in html_ayuda
    for entrada in version.HISTORIAL_VERSIONES:
        assert f"v{entrada['version']}" in html_ayuda
