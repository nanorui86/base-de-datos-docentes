"""Conexión a SQLite y esquema de la base de docentes."""
import ctypes
import os
import sqlite3
import unicodedata

TIMEOUT_SQLITE = 15.0
BUSY_TIMEOUT_MS = 15000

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
        CHECK (estado IN ('activo','baja','jubilado','licencia','fallecido')),
    fecha_ingreso TEXT,
    fecha_baja TEXT,
    observaciones TEXT DEFAULT '',
    busqueda TEXT NOT NULL DEFAULT '',
    institucion_id INTEGER REFERENCES institucion(id),
    en_listas INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS periodo (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    docente_id INTEGER NOT NULL REFERENCES docente(id),
    desde TEXT,
    hasta TEXT,
    estado TEXT NOT NULL,
    motivo TEXT DEFAULT '',
    hasta_desconocida INTEGER NOT NULL DEFAULT 0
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
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    escuela TEXT DEFAULT '',
    cue TEXT DEFAULT '',
    diegep TEXT DEFAULT '',
    distrito TEXT DEFAULT '',
    representante_legal TEXT DEFAULT '',
    nivel TEXT DEFAULT '',
    region TEXT DEFAULT '',
    sello TEXT NOT NULL DEFAULT ''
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
    emitida TEXT,
    PRIMARY KEY (evento_id, docente_id)
);
CREATE TABLE IF NOT EXISTS plantilla (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre TEXT NOT NULL,
    archivo TEXT NOT NULL,
    tipo TEXT NOT NULL DEFAULT 'constancia',
    lleva_firma INTEGER NOT NULL DEFAULT 0,
    predeterminada_para TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS firma (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre TEXT NOT NULL,
    archivo TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS hs_anio (
    anio INTEGER PRIMARY KEY,
    corte TEXT NOT NULL DEFAULT '',
    escuela_1 TEXT NOT NULL DEFAULT '',
    escuela_2 TEXT NOT NULL DEFAULT '',
    anotaciones TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS hs_fila (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    anio INTEGER NOT NULL REFERENCES hs_anio(anio),
    docente_id INTEGER REFERENCES docente(id),
    nombre TEXT NOT NULL,
    orden INTEGER NOT NULL DEFAULT 0,
    anterior TEXT,
    sub_1 TEXT NOT NULL DEFAULT '', sub_2 TEXT NOT NULL DEFAULT '',
    nosub_1 TEXT NOT NULL DEFAULT '', nosub_2 TEXT NOT NULL DEFAULT '',
    fuera TEXT NOT NULL DEFAULT '',
    nota TEXT NOT NULL DEFAULT '',
    UNIQUE (anio, docente_id)
);
CREATE TABLE IF NOT EXISTS constancia_general (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    emitida_en TEXT NOT NULL,
    fecha TEXT NOT NULL,
    tratamiento TEXT NOT NULL DEFAULT '',
    nombre_completo TEXT NOT NULL,
    dni TEXT NOT NULL DEFAULT '',
    vinculo TEXT NOT NULL DEFAULT '',
    alumno TEXT NOT NULL DEFAULT '',
    curso TEXT NOT NULL DEFAULT '',
    motivo TEXT NOT NULL,
    localidad TEXT NOT NULL DEFAULT 'Villa Ballester',
    destinatario TEXT NOT NULL DEFAULT 'quien corresponda',
    formato TEXT NOT NULL DEFAULT 'docx',
    firma TEXT NOT NULL DEFAULT '',
    sello TEXT NOT NULL DEFAULT '',
    pie_firma TEXT NOT NULL DEFAULT '',
    archivo TEXT NOT NULL DEFAULT '',
    carpeta TEXT NOT NULL DEFAULT ''
);
"""


def sin_tildes(texto: str) -> str:
    """Minúsculas y sin tildes: 'BENÍTEZ' -> 'benitez'."""
    nfd = unicodedata.normalize("NFD", texto or "")
    return "".join(c for c in nfd if unicodedata.category(c) != "Mn").lower()


def es_ruta_red(ruta: str) -> bool:
    """True si `ruta` apunta a una carpeta compartida UNC (\\\\...) o unidad de red mapeada."""
    if not ruta or ruta == ":memory:":
        return False
    bruta = ruta.strip()
    if bruta.startswith(("\\\\", "//")):
        return True
    if os.name == "nt":
        abs_ruta = os.path.abspath(bruta)
        if abs_ruta.startswith("\\\\"):
            return True
        unidad, _ = os.path.splitdrive(abs_ruta)
        if unidad and len(unidad) == 2 and unidad[1] == ":":
            try:
                # DRIVE_REMOTE == 4
                return ctypes.windll.kernel32.GetDriveTypeW(unidad + "\\") == 4
            except (AttributeError, OSError):
                return False
    return False


def conectar(ruta: str, inicializar: bool = True) -> sqlite3.Connection:
    """Abre la base con timeout seguro. Activa WAL solo en disco local (nunca sobre SMB/red)
    y crea/actualiza el esquema al arrancar."""
    con = sqlite3.connect(ruta, timeout=TIMEOUT_SQLITE)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
    if inicializar:
        if ruta != ":memory:":
            modo = "DELETE" if es_ruta_red(ruta) else "WAL"
            try:
                con.execute(f"PRAGMA journal_mode = {modo}")
            except sqlite3.OperationalError:
                pass
        con.executescript(ESQUEMA)
        _actualizar_esquema(con)
        con.commit()
    return con


def _actualizar_esquema(con: sqlite3.Connection) -> None:
    """Pone al día una base creada con una versión anterior, sin perder datos."""
    sql = con.execute("SELECT sql FROM sqlite_master WHERE name = 'institucion'").fetchone()[0]
    if "CHECK (id = 1)" in sql:  # antes había una sola escuela
        con.executescript("""
            ALTER TABLE institucion RENAME TO institucion_vieja;
            CREATE TABLE institucion (
                id INTEGER PRIMARY KEY AUTOINCREMENT, escuela TEXT DEFAULT '',
                cue TEXT DEFAULT '', diegep TEXT DEFAULT '', distrito TEXT DEFAULT '',
                representante_legal TEXT DEFAULT '', nivel TEXT DEFAULT '',
                region TEXT DEFAULT '');
            INSERT INTO institucion (id, escuela, cue, diegep, distrito,
                representante_legal, nivel, region)
              SELECT id, escuela, cue, diegep, distrito, representante_legal, nivel, region
              FROM institucion_vieja;
            DROP TABLE institucion_vieja;""")
    cols_inst = {f[1] for f in con.execute("PRAGMA table_info(institucion)")}
    if "sello" not in cols_inst:
        con.execute("ALTER TABLE institucion ADD COLUMN sello TEXT NOT NULL DEFAULT ''")
    if "hasta_desconocida" not in {f[1] for f in con.execute("PRAGMA table_info(periodo)")}:
        con.execute("ALTER TABLE periodo ADD COLUMN hasta_desconocida "
                    "INTEGER NOT NULL DEFAULT 0")
    if "emitida" not in {f[1] for f in con.execute("PRAGMA table_info(asistencia)")}:
        con.execute("ALTER TABLE asistencia ADD COLUMN emitida TEXT")  # cuándo se le emitió
    columnas = {f[1] for f in con.execute("PRAGMA table_info(docente)")}
    if "institucion_id" not in columnas:
        con.execute("ALTER TABLE docente ADD COLUMN institucion_id INTEGER "
                    "REFERENCES institucion(id)")
    if "en_listas" not in columnas:
        con.execute("ALTER TABLE docente ADD COLUMN en_listas INTEGER NOT NULL DEFAULT 1")
    sql_doc = con.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'docente'"
    ).fetchone()[0]
    if "'fallecido'" not in sql_doc:
        # Ampliar el CHECK de docente.estado sin renombrar la tabla original (evita que
        # SQLite reescriba las foreign keys de periodo/asistencia/hs_fila hacia docente_vieja).
        con.commit()
        con.execute("PRAGMA foreign_keys = OFF")
        con.executescript("""
            BEGIN;
            CREATE TABLE docente_nueva (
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
                    CHECK (estado IN ('activo','baja','jubilado','licencia','fallecido')),
                fecha_ingreso TEXT,
                fecha_baja TEXT,
                observaciones TEXT DEFAULT '',
                busqueda TEXT NOT NULL DEFAULT '',
                institucion_id INTEGER REFERENCES institucion(id),
                en_listas INTEGER NOT NULL DEFAULT 1
            );
            INSERT INTO docente_nueva (id, apellido, nombre, tratamiento, dni, cohorte, email,
                telefono, telefono2, fecha_nacimiento, cargo, turno, estado, fecha_ingreso,
                fecha_baja, observaciones, busqueda, institucion_id, en_listas)
              SELECT id, apellido, nombre, tratamiento, dni, cohorte, email,
                telefono, telefono2, fecha_nacimiento, cargo, turno, estado, fecha_ingreso,
                fecha_baja, observaciones, busqueda, institucion_id, en_listas
              FROM docente;
            DROP TABLE docente;
            ALTER TABLE docente_nueva RENAME TO docente;
            COMMIT;
        """)
        con.execute("PRAGMA foreign_keys = ON")
    cols_plantilla = {f[1] for f in con.execute("PRAGMA table_info(plantilla)")}
    if "predeterminada_para" not in cols_plantilla:
        con.execute("ALTER TABLE plantilla ADD COLUMN predeterminada_para TEXT "
                    "NOT NULL DEFAULT ''")
    con.execute("""
        CREATE TABLE IF NOT EXISTS constancia_general (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            emitida_en TEXT NOT NULL,
            fecha TEXT NOT NULL,
            tratamiento TEXT NOT NULL DEFAULT '',
            nombre_completo TEXT NOT NULL,
            dni TEXT NOT NULL DEFAULT '',
            vinculo TEXT NOT NULL DEFAULT '',
            alumno TEXT NOT NULL DEFAULT '',
            curso TEXT NOT NULL DEFAULT '',
            motivo TEXT NOT NULL,
            localidad TEXT NOT NULL DEFAULT 'Villa Ballester',
            destinatario TEXT NOT NULL DEFAULT 'quien corresponda',
            formato TEXT NOT NULL DEFAULT 'docx',
            firma TEXT NOT NULL DEFAULT '',
            sello TEXT NOT NULL DEFAULT '',
            pie_firma TEXT NOT NULL DEFAULT '',
            archivo TEXT NOT NULL DEFAULT '',
            carpeta TEXT NOT NULL DEFAULT ''
        )
    """)
    cols_cg = {f[1] for f in con.execute("PRAGMA table_info(constancia_general)")}
    if "sello" not in cols_cg:
        con.execute("ALTER TABLE constancia_general ADD COLUMN sello TEXT NOT NULL DEFAULT ''")
