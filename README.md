# Base de docentes

Registro histórico único de los docentes de la escuela (activos, bajas y jubilados), con una app local que emite constancias, libros de asistencia, listas por año y la planilla de horas planta que se presenta a Recursos Humanos para liquidar.

**Este archivo es el punto de partida para quien herede el proyecto (persona o agente).** Dice cómo está armado, qué reglas de negocio no se deducen del código y dónde buscar lo demás. El diario de lo que se fue haciendo está en [`ESTADO.md`](ESTADO.md); cómo se usa, en [`MANUAL.md`](MANUAL.md).

## Para quién y por qué

- La persona que mantenía los datos (un Access más listas en Word por año) puede dejar de hacerlo. La app tiene que poder seguir usándola **alguien sin conocimientos técnicos**. Por eso es un único `.exe` con manual, y no un script, Excel ni una planilla en la nube.
- Todo es en español: la interfaz, los comentarios, los nombres de módulos y las pruebas.
- Se cuida el estilo visual de las apps de la escuela: Material, color índigo, menú lateral y tarjetas.

## Cómo está armado

Python 3.13 (mínimo 3.11), **Flask** local (solo `127.0.0.1`), **SQLite**, `docxtpl`/`python-docx` para Word, `openpyxl` para Excel y **Word por COM** (`pywin32`) para PDF y para leer `.doc`. Se empaqueta con **PyInstaller** en un solo `BaseDocentes.exe`.

Al abrir el `.exe` arranca el servidor en un puerto libre y se abre el navegador. Cerrar la pestaña **no** apaga la app: se usa el botón «Cerrar la app» (`POST /salir`).

```
basedocentes/
  db.py               esquema SQLite y migraciones automáticas (_actualizar_esquema)
  docentes.py         alta, edición, estados y búsqueda. Nunca se borra a nadie
  historial.py        quién estaba en actividad en cada año (activos_en)
  instituciones.py    las escuelas; cada docente tiene la suya
  eventos.py          jornadas, presentes y constancias (con marca de «ya emitida»)
  documentos.py       genera Word/PDF desde plantillas .docx con {{ marcadores }}; lote()
  planillas.py        libros de asistencia individuales (un Word por docente)
  trabajos.py         trabajos largos en segundo plano con avance y cancelar
  horas.py            lee celdas de horas, totaliza y compara años (el cálculo que se liquida)
  planilla_horas.py   planilla de horas por año: guardar, importar/exportar Excel, nuevo año
  importar_listas.py  lee listas viejas (Word/Excel) y reconstruye el historial
  migracion.py        migración única desde el Access (tabla LISTA PROF ACTUALIZAR)
  respaldo.py         copias fechadas de la base y restauración segura
  lanzador.py         arranque: config, respaldo al abrir, bloqueo de doble uso, navegador
  ventanas.py         abrir una carpeta en el Explorador y traerla al frente
  word.py             Word por COM, con instancia propia y reintentos
  web/app.py          todas las rutas Flask (crear_app)
  web/templates/      pantallas Jinja
  web/static/         estilo.css
plantillas/           constancia_jornada.docx y libro_asistencia.docx (sin datos)
scripts/              exportar_access.ps1, migrar_access.py, preparar_plantilla.py (uso único)
tests/                una suite por área (ver abajo)
iniciar.py            punto de entrada; BaseDocentes.spec arma el .exe
```

### Modelo de datos (SQLite, `docentes.db`)

| Tabla | Para qué |
|---|---|
| `docente` | persona: apellido, nombre, DNI (opcional), cohorte, turno, contacto, escuela (`institucion_id`), estado actual. |
| `periodo` | tramos de actividad: `desde`, `hasta`, `estado` (activo, jubilado, baja), `hasta_desconocida`. **La lista de cada año se calcula de acá.** |
| `institucion` | las dos escuelas (CUE, DIEGEP, distrito, región, representante legal). |
| `evento` / `asistencia` | jornadas y presentes; `asistencia.emitida` guarda cuándo se emitió la constancia de ese docente. |
| `plantilla`, `firma` | modelos de constancia subidos y firmas/sellos. |
| `campo_extra` / `valor_extra` | campos definibles por el usuario sin tocar código. |
| `hs_anio` / `hs_fila` | planilla de horas planta: un registro por año (fecha de corte, DIEGEP, notas al pie) y una fila por docente. |

El esquema se crea y se actualiza solo al abrir la base: una base vieja se migra sin perder datos. Cualquier cambio de esquema debe agregarse en `db.py` (tabla en `ESQUEMA` y, si es columna nueva, en `_actualizar_esquema`).

## Reglas de negocio (no se deducen del código: confirmadas con el usuario)

**Docentes y escuelas**
- Hay **dos escuelas**: la Escuela (DIEGEP 4258) y el Instituto Técnico (DIEGEP 4991). Cada docente tiene la suya y su constancia sale con esos datos; sin escuela asignada, sale con la primera.
- **El DNI es opcional**: en los datos viejos faltan y se completan después.
- **Nunca se borra a un docente**: cambia de estado.

**Estados y listas por año**
- **Jubilado no es baja.** Muchos jubilados siguen dando clases: **figuran en las listas**. Solo una **baja** saca a alguien de la lista.
- Un cambio de estado puede cargarse **sin fecha** y completarse después (queda marcado como pendiente).
- Un año figura si hubo un período activo o jubilado que lo toca (`historial.activos_en`).

**Constancias y libros**
- El usuario trabaja de a uno o de a pocos, **nunca generando 119 documentos de una vez**: se elige a quién, hay barra de avance y botón Cancelar (`trabajos.py`). Una sola generación a la vez.
- El formato (Word, PDF o ambos) y el turno se eligen al emitir.
- **A quien ya se le emitió la constancia de una jornada no se le vuelve a emitir** salvo que se pida. Quienes ya tienen constancia se muestran apagados y marcados, y se ocultan por defecto. Si falla un archivo o se cancela, esa persona queda pendiente. Al abrir la jornada se reconocen los archivos que ya estaban en su carpeta (`eventos.reconciliar`).

**Horas planta** (lo que se presenta a Recursos Humanos para **liquidar**: cambiar `horas.py` solo con acuerdo del usuario)
- Siempre se compara el año anterior con el vigente (2027 contra 2026).
- Columnas: horas subvencionadas y no subvencionadas de cada escuela (por DIEGEP) y «fuera de planta».
- En cada celda: los **números se suman**; las **letras** (C, P, LIC, JEF, INT, CONT, BIBLIO…) **no suman horas**, pero si cambian entre años figuran en la observación («Cambia: +BIBLIO»). Coma = decimal. **Un `*` es una llamada a una nota** y no quita horas (`12+3*` son 15). Lo que no se entiende queda como «Revisar», nunca se descarta.
- Observación: *Igual*, *Sube N hs*, *BAJA N hs*; con nota «LIC» y sin horas: *En licencia · antes N hs*.
- Se guarda **lo que se escribió**; total y observación se calculan (`Decimal`, sin errores de coma flotante). La fórmula de Excel que se usaba ignoraba el texto y fallaba en varios casos.
- La app **no descarta ninguna fila** de la planilla: las que no coinciden con un docente quedan «sin ficha» y se pueden vincular o crear su ficha.
- El Excel exportado reproduce el diseño que se presenta (valores, no fórmulas), con colores por grupo de columnas e impresión apaisada con encabezado repetido.

## Instalación y uso en varias PCs

- Una **carpeta compartida** de la red contiene `BaseDocentes.exe`, `docentes.db`, `config.json`, `respaldos`, `Documentos`, `Listas guardadas` y `plantillas_usuario`. Desde cualquier PC se abre el `.exe` por red.
- **Una sola PC a la vez**: un archivo `.lock` (con latido cada 60 s; se considera abandonado a los 10 min) avisa a quien intente abrirla. Esto también impide reemplazar el `.exe` mientras alguien la tenga abierta.
- Instalada en la PC `SECRETARIA`, dentro de `…\RECTORIA\Docentes\BaseDocentes`. La carpeta `RECTORIA` se sincroniza con el Drive de la escuela, por eso los respaldos quedan copiados allá. Las PCs son `SECRETARIA`, `SECRETARIA2` y `SECRETARIA3`.
- Respaldo automático al abrir (hasta 3 por día, 30 días). Las rutas de `config.json` pueden ser relativas a la carpeta base o de red.

## Desarrollo

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install flask docxtpl python-docx openpyxl markdown pywin32 pyinstaller pytest
.venv\Scripts\python -m pytest                      # toda la suite (~100 s)
.venv\Scripts\python iniciar.py                     # abrir la app en desarrollo
.venv\Scripts\python -m PyInstaller --noconfirm BaseDocentes.spec   # arma dist\BaseDocentes.exe
```

- Versiones con las que se desarrolló: Flask 3.1, docxtpl 0.20, python-docx 1.2, openpyxl 3.1, pywin32 312, PyInstaller 6.22, pytest 9.2.
- **Se necesita Microsoft Word instalado** (PDF y lectura de `.doc` por COM).
- En desarrollo la base y los documentos se crean en una carpeta local ignorada por git.
- **Pruebas (TDD):** se escribe primero la prueba y se la ve fallar. Suites por área: `test_docentes`, `test_historial`, `test_eventos`, `test_constancias_pendientes`, `test_trabajos`, `test_horas_calculo`, `test_horas_planilla`, `test_horas_web`, `test_escuelas`, `test_importar_listas`, `test_migracion`, `test_respaldo`, `test_lanzador`, `test_web` y otras de revisión.
- Seguridad de la app local: solo atiende `127.0.0.1`/`localhost` (control del encabezado `Host`), token CSRF en todo POST, cookie `SameSite=Strict`, subidas de hasta 25 MB, plantillas Word en entorno aislado (`SandboxedEnvironment`) y protección contra fórmulas en el Excel exportado.
- Trampas conocidas de Windows: en Git Bash usar `MSYS_NO_PATHCONV=1` con comandos que llevan rutas; los `.exe` de red no se reemplazan si están en uso; PyInstaller en modo «un archivo» lanza dos procesos.

## Datos personales: nunca al repositorio

La base (`*.db`), el Access, la planilla de Excel, las listas de personal y los documentos generados **no se versionan** (`.gitignore`). Las pruebas usan **nombres ficticios**: no pegar nombres reales de docentes, DNI ni situaciones laborales en pruebas, comentarios ni en `ESTADO.md`. Los commits usan el correo `noreply` de GitHub porque la cuenta bloquea los envíos que exponen el personal.

## Dónde seguir leyendo

| Archivo | Contenido |
|---|---|
| [`ESTADO.md`](ESTADO.md) | diario fechado: qué se hizo, qué se decidió y por qué, qué queda pendiente. **Empezar por las últimas secciones.** |
| [`MANUAL.md`](MANUAL.md) | manual para quien usa la app. |
| [`LEEME.txt`](LEEME.txt) | instructivo de una página que viaja junto al `.exe`. |
| `docs/superpowers/specs/…-design.md` | diseño original (la idea inicial: no refleja lo agregado después). |
| `docs/superpowers/plans/…` | plan de construcción original, con las tareas y las pruebas de cada una. |

## Pendientes principales (ver `ESTADO.md` para el detalle)

- Probar el uso real en `SECRETARIA` y `SECRETARIA2` y el bloqueo de doble uso entre PCs.
- Cargar la planilla de horas 2026 en la base instalada y resolver con el usuario los casos que difieren de su Excel; crear o vincular las fichas que faltan.
- Docentes que figuran en listas viejas pero no en el Access; reconstruir ingreso y baja de cada uno a partir de las listas.
- Asignar escuela a los docentes que no la tienen y completar los DNI faltantes.
- Acelerar la generación de libros por red (cada uno tarda ~2 s de procesamiento).
