# Base de datos de docentes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** App local de Windows que guarda a todos los docentes (activos, bajas, jubilados) con historial y emite constancias y planillas de asistencia en Word/PDF.

**Architecture:** Paquete Python `basedocentes` con una capa de datos SQLite (`db.py`, `docentes.py`, `historial.py`), generación de documentos con docxtpl (`documentos.py`), interfaz web local Flask (`web/`) y un lanzador que se empaqueta con PyInstaller en `BaseDocentes.exe`. Los datos iniciales se migran una sola vez desde el Access.

**Tech Stack:** Python 3.13, SQLite (stdlib `sqlite3`), Flask, docxtpl, pytest, PyInstaller. Lectura del `.mdb` vía ADODB/ACE con PowerShell (sin librerías extra).

**Spec:** `docs/superpowers/specs/2026-11-24-base-docentes-design.md`

## Global Constraints

- Interfaz y mensajes en español rioplatense; nombres de código en español sin tildes (`docente`, `estado`).
- Estados válidos: `activo`, `baja`, `jubilado`. Nunca se borra un docente.
- Cohorte es texto libre (ej. `SEGUNDA COHORTE`).
- Datos personales (`*.db`, `*.mdb`, respaldos, documentos generados) nunca se commitean.
- Documentos generados van a `\\Secretaria\Users\User\Documents\WINWORD\SECRET\RECTORIA\Docentes\Lista Personal y Premio Asistencia`, subcarpetas por año (`Planillas 2026\APELLIDO, Nombre.docx`). La ruta es configurable (`config.json`), nunca fija en el código.
- Fuente a migrar: tabla `LISTA PROF ACTUALIZAR` (118 filas).
- La app corre en Windows sin Python instalado (un solo `.exe`).
- Una sola persona edita a la vez; se avisa si otra la tiene abierta.

## Review Focus

- DNI con puntos (`12.345.678`) y sin ellos: se normalizan al guardar y se buscan igual; un DNI duplicado se rechaza con mensaje claro.
- Apellidos con tildes, ñ y mayúsculas mezcladas (`BENÍTEZ`, `Muiño`): orden y búsqueda sin distinguir tildes ni mayúsculas.
- Docente sin fecha de ingreso (los datos viejos no la tienen): cuenta como activo en todos los años hasta su baja.
- Docente que se reincorpora tras una baja: el historial admite varios períodos.
- `.db` bloqueado, respaldo corrupto o carpeta compartida no disponible: la app muestra un error entendible y no pierde datos.

---

### Task 1: Esqueleto y capa de datos

**Files:**
- Create: `pyproject.toml`, `basedocentes/__init__.py`, `basedocentes/db.py`, `basedocentes/docentes.py`, `tests/test_docentes.py`

**Interfaces:**
- Produces:
  - `db.conectar(ruta: str) -> sqlite3.Connection` (crea el esquema si no existe; `row_factory=sqlite3.Row`; claves foráneas activas)
  - `docentes.crear(con, apellido: str, nombre: str, dni: str, **campos) -> int`
  - `docentes.obtener(con, id: int) -> sqlite3.Row`
  - `docentes.actualizar(con, id: int, **campos) -> None`
  - `docentes.cambiar_estado(con, id: int, estado: str, fecha: str | None, motivo: str = "") -> None`
  - `docentes.buscar(con, texto: str = "", estado: str | None = None) -> list[sqlite3.Row]`
  - `docentes.normalizar_dni(texto: str) -> str`
  - Tablas: `docente`, `periodo` (docente_id, desde, hasta, estado), `campo_extra`, `valor_extra`, `institucion`, `evento`, `asistencia`, `plantilla`, `firma`.

- [ ] **Step 1: Write the failing tests** in `tests/test_docentes.py`: `test_normalizar_dni_quita_puntos` (`"12.345.678"` → `"12345678"`), `test_crear_y_obtener`, `test_dni_duplicado_falla` (levanta `ValueError` con texto "DNI"), `test_buscar_sin_tildes_ni_mayusculas` (buscar `"benitez"` encuentra `BENÍTEZ`), `test_cambiar_estado_no_borra` (tras `jubilado` sigue en `buscar(estado="jubilado")`).
- [ ] **Step 2: Run** `pytest tests/test_docentes.py -v`. Expected: FAIL (módulo inexistente).
- [ ] **Step 3: Implement** las firmas de Interfaces. Búsqueda: columna auxiliar `busqueda` (apellido+nombre+dni sin tildes en minúsculas) mantenida al crear/actualizar. `cambiar_estado` cierra el período abierto y abre uno nuevo.
- [ ] **Step 4: Run** los tests. Expected: PASS.
- [ ] **Step 5: Commit** `feat: capa de datos de docentes`.

### Task 2: Historial por año

**Files:**
- Create: `basedocentes/historial.py`, `tests/test_historial.py`

**Interfaces:**
- Consumes: `db.conectar`, `docentes.crear`, `docentes.cambiar_estado`.
- Produces: `historial.activos_en(con, anio: int) -> list[sqlite3.Row]` (docentes con algún período activo que cubra el año, ordenados por apellido sin tildes); `historial.agregar_periodo(con, docente_id, desde: str, hasta: str | None) -> None`.

- [ ] **Step 1: Failing tests:** `test_jubilado_2026_figura_en_2025_no_en_2027`, `test_sin_fecha_de_ingreso_cuenta_como_activo`, `test_reincorporacion_dos_periodos`, `test_orden_con_enie_y_tildes`.
- [ ] **Step 2: Run** `pytest tests/test_historial.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `activos_en`: un docente figura en el año si algún período `activo` tiene `desde <= 31/12/anio` (o `desde` nulo) y `hasta >= 01/01/anio` (o `hasta` nulo).
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `feat: historial por año`.

### Task 3: Migración desde Access

**Files:**
- Create: `scripts/exportar_access.ps1`, `basedocentes/migracion.py`, `tests/test_migracion.py`

**Interfaces:**
- Consumes: `docentes.crear`, `db.conectar`.
- Produces: `migracion.importar_filas(con, filas: list[dict]) -> dict` con `{"importados": int, "omitidos": list[str]}`; el script `.ps1` copia el `.mdb` a una carpeta temporal (nunca abre el original) y escribe `docentes.json` con las columnas de `LISTA PROF ACTUALIZAR`.

- [ ] **Step 1: Failing tests** con filas inventadas (no datos reales): `test_mapea_columnas` (`Apellidos`→`apellido`, `COHORTE`→`cohorte`, `Email`→`email`), `test_institucion_se_toma_una_vez` (CUE/ESCUELA/DIEGEP/DISTRITO/REPRESENTANTE LEGAL pasan a `institucion`), `test_fila_sin_dni_se_omite_y_se_informa`, `test_reimportar_no_duplica`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** `importar_filas` y el `.ps1` (proveedor `Microsoft.ACE.OLEDB.12.0`, `Mode=Read`).
- [ ] **Step 4: Run tests.** Luego, manual: ejecutar el `.ps1` sobre el backup real y verificar `importados == 118` menos los omitidos informados.
- [ ] **Step 5: Commit** `feat: migración desde Access`.

### Task 4: Respaldo y restauración

**Files:**
- Create: `basedocentes/respaldo.py`, `tests/test_respaldo.py`

**Interfaces:**
- Produces: `respaldo.hacer(ruta_db: str, carpeta: str) -> str` (devuelve la ruta `docentes-AAAA-MM-DD-HHMMSS.db`, usa la API de backup de SQLite, conserva los últimos 30); `respaldo.restaurar(ruta_respaldo: str, ruta_db: str) -> None` (primero guarda una copia de seguridad de la base actual); `respaldo.es_valido(ruta: str) -> bool` (`PRAGMA integrity_check`).

- [ ] **Step 1: Failing tests:** `test_hacer_crea_copia_valida`, `test_conserva_solo_30`, `test_restaurar_guarda_copia_previa`, `test_archivo_corrupto_no_es_valido`.
- [ ] **Step 2: Run.** FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run.** PASS.
- [ ] **Step 5: Commit** `feat: respaldo y restauración`.

### Task 5: Documentos desde plantillas

**Files:**
- Create: `basedocentes/documentos.py`, `plantillas/constancia_jornada.docx`, `plantillas/planilla_individual.docx`, `scripts/preparar_plantilla.py`, `tests/test_documentos.py`

**Interfaces:**
- Consumes: `docentes.obtener`, `institucion`, `evento`.
- Produces:
  - `documentos.contexto(docente, institucion, evento | None, fecha: date) -> dict` con claves `nombre_completo`, `apellido`, `nombre`, `dni` (formateado `12.345.678`), `cohorte`, `escuela`, `cue`, `dia`, `mes` (en mayúsculas, español), `anio`, `jornada`.
  - `documentos.generar(plantilla: str, contexto: dict, salida: str, firma: str | None = None) -> str` (docxtpl; inserta la imagen de firma/sello donde la plantilla tiene `{{ firma }}`; si `firma` es `None`, deja vacío).
  - `documentos.a_pdf(docx: str) -> str | None` (usa Word por COM si está instalado, si no devuelve `None` y la app lo informa).
  - `scripts/preparar_plantilla.py <entrada.doc|docx> <salida.docx>`: convierte `.doc` a `.docx` con Word y reemplaza los `MERGEFIELD` por marcadores `{{ }}`.

- [ ] **Step 1: Failing tests:** `test_contexto_formatea_dni_y_mes`, `test_generar_reemplaza_marcadores` (el texto del `.docx` generado contiene el nombre y no contiene `{{`), `test_generar_sin_firma_no_deja_marcador`, `test_generar_con_firma_incluye_imagen`.
- [ ] **Step 2: Run.** FAIL.
- [ ] **Step 3: Implement.** Preparar las dos plantillas con el script a partir de `Constancia PNFP-FS.docx` y `Planilla de Asistencia Docente Mensual.docx` (sin datos reales de personas: usar marcadores). Mapear los 14 `MERGEFIELD` de la constancia a las claves de `contexto`.
- [ ] **Step 4: Run.** PASS. Manual: abrir un `.docx` generado en Word y compararlo con `Constancia PNFP-FS.docx`.
- [ ] **Step 5: Commit** `feat: generación de documentos`.

### Task 6: Eventos, asistencia y constancias en lote

**Files:**
- Create: `basedocentes/eventos.py`, `tests/test_eventos.py`

**Interfaces:**
- Consumes: `documentos.contexto`, `documentos.generar`.
- Produces: `eventos.crear(con, titulo: str, fecha: str) -> int`; `eventos.marcar_presentes(con, evento_id: int, docente_ids: list[int]) -> None`; `eventos.emitir_constancias(con, evento_id: int, carpeta: str, firma: str | None) -> list[str]` (una por presente, nombre `APELLIDO, Nombre.docx`; informa y sigue si un archivo está abierto en Word).

- [ ] **Step 1: Failing tests:** `test_solo_presentes_reciben_constancia`, `test_nombre_de_archivo_sin_caracteres_invalidos`, `test_archivo_bloqueado_no_corta_el_lote`.
- [ ] **Step 2: Run.** FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run.** PASS.
- [ ] **Step 5: Commit** `feat: eventos y constancias en lote`.

### Task 7: Interfaz web

**Files:**
- Create: `basedocentes/web/app.py`, `basedocentes/web/templates/*.html`, `basedocentes/web/static/estilo.css`, `tests/test_web.py`

**Interfaces:**
- Consumes: todo lo anterior.
- Produces: `app.crear_app(ruta_db: str, config: dict) -> flask.Flask`. Rutas: `/` (lista con búsqueda y filtro de estado), `/docente/nuevo`, `/docente/<id>` (editar, cambiar estado), `/anio/<anio>` (lista del año, descargable en Word y Excel), `/eventos` (crear, marcar presentes, emitir constancias, elegir firma/sello), `/plantillas` (subir nuevas y ver marcadores disponibles), `/respaldos` (hacer y restaurar), `/campos` (campos extra), `/ayuda` (muestra `MANUAL.md`).

- [ ] **Step 1: Failing tests** con el cliente de prueba de Flask: `test_lista_muestra_docentes`, `test_busqueda_sin_tildes`, `test_dni_duplicado_muestra_mensaje`, `test_baja_no_borra`, `test_pagina_ayuda_responde`.
- [ ] **Step 2: Run.** FAIL.
- [ ] **Step 3: Implement.** Diseño sobrio, paleta cálida, tipografía legible; sin dependencias de internet (CSS local). Confirmación antes de cambiar estado.
- [ ] **Step 4: Run.** PASS. Manual: recorrer las pantallas en el navegador.
- [ ] **Step 5: Commit** `feat: interfaz web`.

### Task 8: Importador de listas viejas

**Files:**
- Create: `basedocentes/importar_listas.py`, `tests/test_importar_listas.py`

**Interfaces:**
- Produces: `importar_listas.leer_lista(ruta: str) -> list[dict]` (`.docx` o `.xlsx`: tabla con apellido y nombre); `importar_listas.reconstruir_historial(con, anio: int, filas: list[dict]) -> dict` (`{"coinciden": int, "nuevos": list[str], "ausentes": list[str]}`; nunca modifica sin confirmación, devuelve el resumen para que la pantalla lo muestre).

- [ ] **Step 1: Failing tests** con listas inventadas: `test_coincide_por_dni`, `test_nuevos_y_ausentes_se_informan`, `test_no_modifica_sin_confirmar`.
- [ ] **Step 2–4:** Run (FAIL) → implementar → Run (PASS).
- [ ] **Step 5: Commit** `feat: importador de listas viejas`.

### Task 9: Lanzador, empaquetado y manual

**Files:**
- Create: `basedocentes/lanzador.py`, `BaseDocentes.spec`, `MANUAL.md`, `ESTADO.md`, `tests/test_lanzador.py`

**Interfaces:**
- Produces: `lanzador.main() -> None` (lee `config.json` junto al `.exe`, hace respaldo, avisa si hay otra instancia abierta mediante un archivo `.lock`, levanta Flask en `127.0.0.1` en un puerto libre y abre el navegador); `lanzador.liberar_lock() -> None` al cerrar.

- [ ] **Step 1: Failing tests:** `test_segundo_arranque_detecta_lock`, `test_lock_viejo_se_considera_caido` (más de 12 h), `test_hace_respaldo_al_abrir`.
- [ ] **Step 2: Run.** FAIL.
- [ ] **Step 3: Implement.** Empaquetar con `pyinstaller BaseDocentes.spec` (modo un archivo, plantillas y estáticos incluidos). `MANUAL.md` en español: abrir la app, agregar y editar, baja y jubilación, constancias (con/sin firma), planillas, plantillas nuevas, respaldar y restaurar, si algo falla, traspaso a otra persona.
- [ ] **Step 4: Run tests.** PASS. Manual: copiar `BaseDocentes.exe` a otra PC sin Python y abrirla; revisar el manual siguiendo cada paso.
- [ ] **Step 5: Commit** `feat: lanzador, empaquetado y manual`.

### Task 10: Revisión final

- [ ] Ejecutar `pytest -v`; todos pasan.
- [ ] Usar `code-review` y `security-review` (datos de personas, permisos de carpeta, inyección en nombres de archivo).
- [ ] Usar `simplify` sobre el código escrito.
- [ ] Usar `superpowers:verification-before-completion`; actualizar `ESTADO.md` y la memoria.
- [ ] Commit `chore: revisión final`. No se hace push sin autorización.
