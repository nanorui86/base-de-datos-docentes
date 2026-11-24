"""Constancias de una jornada: se sabe a quién ya se le emitió y solo se emite a los pendientes."""
import os
import re

import pytest

from basedocentes import db, docentes, documentos, eventos, horas
from basedocentes.web.app import crear_app


# ---------- licencia en horas planta ----------
@pytest.mark.parametrize("antes, ahora, nota, texto", [
    ("26", "", "LIC", "En licencia · antes 26 hs"),
    ("26", "", "Lic 1ºD y 3º C", "En licencia · antes 26 hs"),
    ("26", "", "licencia", "En licencia · antes 26 hs"),
    ("30", "", "Baja 3hs Renuncia", "BAJA 30 hs"),
    ("30", "", "", "BAJA 30 hs"),
    ("26", "10", "LIC", "BAJA 16 hs"),            # con horas todavía: es una baja de horas
    ("26", "", "PUBLICO", "BAJA 26 hs"),          # «lic» dentro de otra palabra no cuenta
])
def test_licencia_no_es_baja(antes, ahora, nota, texto):
    assert horas.comparar(antes, ahora, nota).texto == texto


# ---------- a quién ya se le emitió ----------
@pytest.fixture
def con(tmp_path):
    c = db.conectar(str(tmp_path / "t.db"))
    for i, (ap, no) in enumerate([("Pérez", "Ana"), ("Sosa", "Eva"), ("Gómez", "Luis")], 1):
        docentes.crear(c, ap, no, str(i), fecha_ingreso="2015-03-01")
    eventos.crear(c, "Jornada", "2026-11-24", 4)
    return c


def emitir(con, tmp_path, **kw):
    return eventos.emitir_constancias(con, 1, str(tmp_path / "C"), None, **kw)


def nombres(r):
    return sorted(os.path.basename(p) for p in r.generados)


def test_al_emitir_se_marca_a_quien_ya_tiene_constancia(con, tmp_path):
    eventos.marcar_presentes(con, 1, [1, 2])
    assert eventos.emitidas(con, 1) == {}
    emitir(con, tmp_path)
    assert set(eventos.emitidas(con, 1)) == {1, 2}


def test_un_docente_que_se_olvido_se_emite_solo_el_nuevo(con, tmp_path):
    eventos.marcar_presentes(con, 1, [1, 2])
    emitir(con, tmp_path)
    eventos.marcar_presentes(con, 1, [1, 2, 3])
    r = emitir(con, tmp_path)
    assert nombres(r) == ["GÓMEZ, Luis.docx"]
    assert eventos.pendientes(con, 1) == []


def test_guardar_presentes_no_borra_lo_ya_emitido(con, tmp_path):
    eventos.marcar_presentes(con, 1, [1, 2])
    emitir(con, tmp_path)
    antes = eventos.emitidas(con, 1)
    eventos.marcar_presentes(con, 1, [1, 2, 3])
    assert eventos.emitidas(con, 1) == antes
    assert eventos.pendientes(con, 1) == [3]


def test_se_puede_volver_a_emitir_todas(con, tmp_path):
    eventos.marcar_presentes(con, 1, [1, 2])
    emitir(con, tmp_path)
    r = emitir(con, tmp_path, reemitir=True)
    assert nombres(r) == ["PÉREZ, Ana.docx", "SOSA, Eva.docx"]


def test_si_no_hay_pendientes_no_se_genera_nada(con, tmp_path):
    eventos.marcar_presentes(con, 1, [1])
    emitir(con, tmp_path)
    assert emitir(con, tmp_path).generados == []


def test_si_falla_una_constancia_queda_pendiente(con, tmp_path, monkeypatch):
    original = documentos.generar

    def rompe(plantilla, ctx, destino, firma=None):
        if "PÉREZ" in destino:
            raise OSError("archivo abierto en Word")
        return original(plantilla, ctx, destino, firma)

    monkeypatch.setattr(documentos, "generar", rompe)
    eventos.marcar_presentes(con, 1, [1, 2])
    r = emitir(con, tmp_path)
    assert len(r.fallidos) == 1 and set(eventos.emitidas(con, 1)) == {2}
    assert eventos.pendientes(con, 1) == [1]


def test_si_se_cancela_solo_se_marcan_las_hechas(con, tmp_path):
    eventos.marcar_presentes(con, 1, [1, 2, 3])
    hechos = []
    emitir(con, tmp_path, progreso=lambda h, t, n: hechos.append(h),
           cancelado=lambda: len(hechos) >= 1)
    assert len(eventos.emitidas(con, 1)) == 1 and len(eventos.pendientes(con, 1)) == 2


def test_una_base_vieja_sin_la_columna_se_actualiza(tmp_path):
    import sqlite3
    ruta = str(tmp_path / "vieja.db")
    c = db.conectar(ruta)
    c.execute("DROP TABLE asistencia")
    c.execute("CREATE TABLE asistencia (evento_id INTEGER NOT NULL, docente_id INTEGER NOT NULL,"
              " PRIMARY KEY (evento_id, docente_id))")
    c.commit()
    c.close()
    c = db.conectar(ruta)
    assert "emitida" in {f[1] for f in sqlite3.connect(ruta).execute("PRAGMA table_info(asistencia)")}


# ---------- pantalla ----------
@pytest.fixture
def web(tmp_path):
    ruta = str(tmp_path / "docentes.db")
    c = db.conectar(ruta)
    for i, (ap, no) in enumerate([("Pérez", "Ana"), ("Sosa", "Eva"), ("Gómez", "Luis")], 1):
        docentes.crear(c, ap, no, str(i), fecha_ingreso="2015-03-01")
    c.close()
    cfg = {"salida": str(tmp_path / "salida"), "respaldos": str(tmp_path / "bk"),
           "carpeta_firmas": "", "plantillas": str(tmp_path / "pl"),
           "listas": str(tmp_path / "listas"), "base": str(tmp_path)}
    app = crear_app(ruta, cfg)
    app.config["TESTING"] = True
    cl = app.test_client()
    tok = re.search(r'name="csrf" content="([^"]+)"',
                    cl.get("/").get_data(as_text=True)).group(1)

    def post(url, data=None, **kw):
        return cl.post(url, data={**(data or {}), "csrf": tok}, **kw)
    post("/eventos", {"titulo": "J", "fecha": "2026-11-24", "horas": "4"})
    return cl, post, cfg


def texto(r):
    return r.get_data(as_text=True)


def test_la_pantalla_muestra_quien_ya_tiene_constancia(web):
    cl, post, cfg = web
    post("/evento/1/presentes", {"presentes": ["1", "2"]})
    post("/evento/1/emitir", {"formato": "docx"})
    t = texto(cl.get("/evento/1"))
    assert t.count("ya emitida") == 2
    assert "Emitir 0 constancias" in t or "No hay constancias pendientes" in t


def test_los_ya_emitidos_siguen_marcados_y_no_se_pueden_desmarcar_por_error(web):
    cl, post, cfg = web
    post("/evento/1/presentes", {"presentes": ["1"]})
    post("/evento/1/emitir", {"formato": "docx"})
    t = texto(cl.get("/evento/1"))
    assert re.search(r'<input type="hidden" name="presentes" value="1">', t)
    assert re.search(r'<input type="checkbox"[^>]*disabled[^>]*checked|'
                     r'<input type="checkbox"[^>]*checked[^>]*disabled', t)
    # guardar sin tocar nada no pierde a nadie
    post("/evento/1/presentes", {"presentes": ["1", "3"]})
    assert "ya emitida" in texto(cl.get("/evento/1"))


def test_emitir_de_nuevo_solo_genera_el_que_falta(web):
    cl, post, cfg = web
    post("/evento/1/presentes", {"presentes": ["1", "2"]})
    post("/evento/1/emitir", {"formato": "docx"})
    post("/evento/1/presentes", {"presentes": ["1", "2", "3"]})
    t = texto(cl.get("/evento/1"))
    assert "Emitir 1 constancia pendiente" in t
    r = post("/evento/1/emitir", {"formato": "docx"}, follow_redirects=True)
    t = texto(r)
    assert "GÓMEZ, Luis.docx" in t and "PÉREZ" not in t
    assert len(os.listdir(os.path.join(cfg["salida"], "Constancias 2026", "J"))) == 3


def test_volver_a_emitir_todas(web):
    cl, post, cfg = web
    post("/evento/1/presentes", {"presentes": ["1", "2"]})
    post("/evento/1/emitir", {"formato": "docx"})
    assert "Volver a emitir también" in texto(cl.get("/evento/1"))
    t = texto(post("/evento/1/emitir", {"formato": "docx", "reemitir": "1"},
                   follow_redirects=True))
    assert "PÉREZ, Ana.docx" in t and "SOSA, Eva.docx" in t


def test_sin_pendientes_no_arranca_un_trabajo_vacio(web):
    cl, post, cfg = web
    post("/evento/1/presentes", {"presentes": ["1"]})
    post("/evento/1/emitir", {"formato": "docx"})
    r = post("/evento/1/emitir", {"formato": "docx"}, follow_redirects=True)
    assert "No hay constancias pendientes" in texto(r)


# ---------- constancias emitidas antes de que existiera la marca ----------
def test_se_reconocen_las_constancias_que_ya_estaban_en_la_carpeta(con, tmp_path):
    carpeta = tmp_path / "C"
    carpeta.mkdir()
    (carpeta / "PÉREZ, Ana.docx").write_bytes(b"x")
    (carpeta / "SOSA, Eva.pdf").write_bytes(b"x")          # un PDF también cuenta
    eventos.marcar_presentes(con, 1, [1, 2, 3])
    assert eventos.reconciliar(con, 1, str(carpeta)) == 2
    assert set(eventos.emitidas(con, 1)) == {1, 2} and eventos.pendientes(con, 1) == [3]


def test_reconciliar_no_toca_lo_ya_marcado_ni_falla_sin_carpeta(con, tmp_path):
    eventos.marcar_presentes(con, 1, [1])
    assert eventos.reconciliar(con, 1, str(tmp_path / "no_existe")) == 0
    assert eventos.pendientes(con, 1) == [1]


def test_reconciliar_distingue_homonimos(con, tmp_path):
    carpeta = tmp_path / "C"
    carpeta.mkdir()
    (carpeta / "PÉREZ, Ana (9).docx").write_bytes(b"x")   # es de otro docente (id 9)
    eventos.marcar_presentes(con, 1, [1])
    assert eventos.reconciliar(con, 1, str(carpeta)) == 0


def test_la_pantalla_reconoce_lo_emitido_antes(web):
    cl, post, cfg = web
    carpeta = os.path.join(cfg["salida"], "Constancias 2026", "J")
    os.makedirs(carpeta)
    open(os.path.join(carpeta, "PÉREZ, Ana.docx"), "wb").write(b"x")
    post("/evento/1/presentes", {"presentes": ["1", "2"]})
    t = texto(cl.get("/evento/1"))
    assert t.count("ya emitida") == 1 and "Emitir 1 constancia pendiente" in t
