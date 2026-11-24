"""Conexión a SQLite y esquema de la base de docentes."""
import sqlite3
import unicodedata

ESQUEMA = """
CREATE TABLE IF NOT EXISTS docente (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    apellido TEXT NOT NULL,
    nombre TEXT NOT NULL,
    tratamiento TEXT DEFAULT '',
    dni TEXT UNIQUE,
    cohorte TEXT DEFAULT '',
    email TEXT DEFAULT '',
    telefono TEXT DEFAULT '',
    telefono2 TEXT DEFAULT '',
    fecha_nacimiento TEXT,
    cargo TEXT DEFAULT '',
    turno TEXT DEFAULT '',
    estado TEXT NOT NULL DEFAULT 'activo'
        CHECK (estado IN ('activo','baja','jubilado')),
    fecha_ingreso TEXT,
    fecha_baja TEXT,
    observaciones TEXT DEFAULT '',
    busqueda TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS periodo (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    docente_id INTEGER NOT NULL REFERENCES docente(id),
    desde TEXT,
    hasta TEXT,
    estado TEXT NOT NULL,
    motivo TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS campo_extra (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS valor_extra (
    docente_id INTEGER NOT NULL REFERENCES docente(id),
    campo_id INTEGER NOT NULL REFERENCES campo_extra(id),
    valor TEXT DEFAULT '',
    PRIMARY KEY (docente_id, campo_id)
);
CREATE TABLE IF NOT EXISTS institucion (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    escuela TEXT DEFAULT '',
    cue TEXT DEFAULT '',
    diegep TEXT DEFAULT '',
    distrito TEXT DEFAULT '',
    representante_legal TEXT DEFAULT '',
    nivel TEXT DEFAULT '',
    region TEXT DEFAULT ''
);
INSERT OR IGNORE INTO institucion (id) VALUES (1);
CREATE TABLE IF NOT EXISTS evento (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    titulo TEXT NOT NULL,
    fecha TEXT NOT NULL,
    horas INTEGER NOT NULL DEFAULT 4
);
CREATE TABLE IF NOT EXISTS asistencia (
    evento_id INTEGER NOT NULL REFERENCES evento(id),
    docente_id INTEGER NOT NULL REFERENCES docente(id),
    PRIMARY KEY (evento_id, docente_id)
);
CREATE TABLE IF NOT EXISTS plantilla (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre TEXT NOT NULL,
    archivo TEXT NOT NULL,
    tipo TEXT NOT NULL DEFAULT 'constancia',
    lleva_firma INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS firma (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre TEXT NOT NULL,
    archivo TEXT NOT NULL
);
"""


def sin_tildes(texto: str) -> str:
    """Minúsculas y sin tildes: 'BENÍTEZ' -> 'benitez'."""
    nfd = unicodedata.normalize("NFD", texto or "")
    return "".join(c for c in nfd if unicodedata.category(c) != "Mn").lower()


def conectar(ruta: str, inicializar: bool = True) -> sqlite3.Connection:
    """Abre la base. El esquema se crea al arrancar, no en cada pedido (la base puede
    estar en una carpeta de red y cada escritura cuesta)."""
    con = sqlite3.connect(ruta)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    if inicializar:
        con.executescript(ESQUEMA)
        con.commit()
    return con
