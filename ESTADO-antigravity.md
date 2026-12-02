# Estado del proyecto: App Base de Docentes

**Fecha:** 2026-11-25  
**Repositorio de referencia:** `https://github.com/nanorui86/base-de-datos-docentes`  
**Prototipo interactivo:** [base_docentes_app.html](file:///home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/d6f5c745-953f-4fa8-b2ff-c7e9711817be/base_docentes_app.html)

---

## 1. Qué hicimos

### Relevamiento del proyecto original
- Se clonó y analizó el repositorio `nanorui86/base-de-datos-docentes`: documentación (`README.md`, `MANUAL.md`, `ESTADO.md`, diseño original), esquema SQLite (`db.py`), reglas de negocio (`docentes.py`, `historial.py`, `horas.py`, `planilla_horas.py`, `web/app.py`) y plantillas Word incluidas (`plantillas/constancia_jornada.docx` y `plantillas/libro_asistencia.docx`).

### Construcción de la app web interactiva (`base_docentes_app.html`)
Se implementaron en una interfaz renovada, limpia y práctica todas las tareas descriptas en el proyecto:
- **Docentes y fichas:** búsqueda instantánea sin tildes (apellido, nombre, DNI o cohorte), filtros por estado y alertas (*Sin DNI*, *Fecha pendiente*, *Sin escuela*), alta/edición sin borrado, cambios de estado con o sin fecha, carga de fechas pendientes, resumen de horas planta y línea de tiempo de períodos.
- **Lista por año y libros de asistencia:** cálculo automático desde los períodos (`activo` y `jubilado` incluidos; `baja` excluida desde su fecha; baja sin fecha contada hasta el año anterior), exportación a Word (`.doc`) y Excel (`.xls`), archivado en listas guardadas y generación individual o por selección con barra de avance, cancelación y vista previa imprimible.
- **Jornadas y constancias:** creación de jornadas, registro de presentes con control de constancias ya emitidas (ocultas por defecto para no duplicar), selección de firma/sello, plantilla, turno, escuela y salida en Word o PDF/impresión.
- **Horas planta (RR.HH.):** motor de cálculo decimal exacto fiel a `horas.py` (sumas `3+6+1`, coma decimal `2,5`, códigos `C`/`P`/`BIBLIO`/`LIC`, llamadas con `*` que conservan las horas, regla de `LIC` como *En licencia* en lugar de *BAJA*, detección de celdas `Revisar`), gestión de filas `sin ficha` (vincular o crear ficha), paso automático al año siguiente y exportación a Excel con colores por grupo y hoja apaisada.
- **Plantillas, membretes y firmas:** carga de imágenes de firmas/sellos y membretes oficiales (PNG/JPG), editor visual de constancias y modelos guardados reutilizables.
- **Importar listas históricas, Escuelas, Campos extra, Respaldos (`.json` + copias locales con restauración segura) y Manual integrado.**

### Mejoras realizadas a partir de tus pruebas y feedback
1. **Tema claro cálido por defecto:** paleta en tonos crema/papel suaves para evitar fatiga visual, con selector de apariencia (`Cálido` / `Sistema` / `Oscuro`) en la barra lateral.
2. **Editor visual de constancias sin código:** se eliminó todo el HTML visible; ahora se edita en español normal con botones de inserción de datos automáticos (`+ Nombre completo`, `+ DNI`, `+ Jornada`, etc.) y **vista previa en vivo** al costado.
3. **Membretes / encabezados flexibles:** cada modelo permite elegir entre encabezado de texto editable (3 líneas), imagen oficial subida o sin membrete (para hojas ya membretadas).
4. **Corrección visual en Docentes:** se ajustó el margen izquierdo del buscador para que la lupa no tape el texto.
5. **Exportación a navegador externo:** se agregó el botón `Abrir en navegador (.html)` con descarga directa y respaldo de copia de código en caso de que el visor integrado bloquee descargas.
6. **Verificación automática:** se ejecutaron pruebas de sintaxis JavaScript y verificación de reglas de negocio (`horas`, `activosEn`, fechas pendientes y paso de año en Horas Planta).

---

## 2. Qué decisiones tomamos y por qué

| Decisión | Por qué |
|---|---|
| **Construir primero un prototipo web autónomo con datos ficticios (`localStorage`)** | Permite probar y pulir el diseño, los colores y el flujo de trabajo rápido y sin riesgo de tocar `docentes.db` ni exponer datos personales reales. |
| **Usar tema claro cálido como predeterminado (con opción Sistema y Oscuro)** | El tema inicial resultaba cansador para la vista en uso prolongado; los tonos papel/crema mantienen alto contraste con menos brillo. |
| **Reemplazar el editor HTML por un editor visual en español + membrete editable o en imagen** | La app va a ser usada por varias personas sin perfil técnico; mostrar etiquetas HTML genera confusión y riesgo de romper el formato. |
| **Mantener intactas las reglas de negocio del repositorio original** | Reglas críticas ya validadas en Secretaría: nunca borrar docentes, *Jubilado* sigue en listas (solo *Baja* sale), cálculo decimal exacto en Horas Planta para liquidación, y no reemitir constancias ya entregadas. |
| **Integrar el diseño aprobado luego sobre `BaseDocentes.exe` (Python/Flask/SQLite)** | La app web del navegador no puede leer `docentes.db` en red (`\\SECRETARIA\...`) ni automatizar Microsoft Word. Llevar este diseño al proyecto Python conserva el doble clic en `BaseDocentes.exe`, los datos reales, las carpetas compartidas y el bloqueo entre PCs sin migraciones. |

---

## 3. Qué falta

### Próximos pasos inmediatos
- [ ] **Revisar los archivos de referencia locales** (`C:\Users\User\Desktop\Archivos para leer`, compartidos por el chat o en `.zip`) para ajustar el formato exacto de:
  - Constancia de jornadas.
  - Lista de personal por año.
  - Listado / libro de asistencia individual.
- [ ] **Validar el diseño y la facilidad de uso** (tema cálido, editor de constancias y membretes, pantallas principales) antes de pasarlo al programa real.

### Paso a producción con datos reales (`BaseDocentes.exe`)
- [ ] **Aplicar este nuevo diseño al proyecto Python/Flask** (`basedocentes/web/static/estilo.css` y `basedocentes/web/templates/`), incluyendo el tema claro cálido, el buscador corregido y las mejoras en plantillas/membretes/firmas leyendo automáticamente las carpetas configuradas en `config.json`.
- [ ] **Correr la suite de pruebas (`pytest`)** del repositorio para asegurar que ninguna regla de negocio ni ruta se rompa.
- [ ] **Recompilar `BaseDocentes.exe`** (PyInstaller) y reemplazarlo en la carpeta compartida de Secretaría.
- [ ] **Probar en red** desde `SECRETARIA`, `SECRETARIA2` y `SECRETARIA3` (incluyendo el bloqueo de doble uso y la apertura con los datos reales de `docentes.db`).

### Pendientes operativos heredados de la base real
- [ ] Completar los DNI y escuelas faltantes en las fichas reales de `docentes.db`.
- [ ] Cargar la planilla de Horas Planta 2026 en la base instalada y resolver filas sin ficha o diferencias con el Excel original.
- [ ] Incorporar ex-docentes de listas viejas y reconstruir fechas de ingreso/baja históricas.

## Contexto de Antigravity desde el 25/11/2026

## 2026-11-26 — Relevamiento offline/instalación y mejoras en Horas planta

### 1. Relevamiento de instalación y funcionamiento sin internet
- Se auditó el arranque (`lanzador.py`), empaquetado (`BaseDocentes.spec`), servidor local Flask (`web/app.py`), conversión a PDF y lectura `.doc` por Word COM (`word.py`, `documentos.py`, `importar_listas.py`), consulta de feriados (`feriados.py`) y todos los recursos frontend (`base.html`, `estilo.css`, plantillas HTML).
- **Frontend y uso diario 100% sin internet:** no hay dependencias de CDN, fuentes ni librerías externas; todo se sirve localmente desde `127.0.0.1` embebido en `BaseDocentes.exe`.
- **Red local (LAN) vs. internet:** las 3 PCs (`SECRETARIA`, `SECRETARIA2`, `SECRETARIA3`) comparten una sola carpeta de red con `BaseDocentes.exe`, `docentes.db` y `config.json` (rutas relativas o UNC), usando red local sin necesidad de internet.
- **Microsoft Word local:** requerido en cada PC solo para generar PDF y leer listas viejas `.doc` (sin Word igualmente funcionan `.docx`, `.xlsx`, fichas y Horas planta).
- **Únicas funciones que usan internet (opcionales y no bloqueantes):** el botón «Traer feriados (ArgentinaDatos)» en *Lista por año* (degrada con aviso claro y carga manual) y la sincronización en la nube de `respaldos` vía Google Drive.

### 2. Reorganización de recuadros inferiores en «Horas planta» (sin tocar la planilla)
- Se mantuvo intacta la planilla `#tabla-horas` (columnas, estructura, totales sticky, colores por grupo y cálculos).
- Se reemplazaron las dos grillas desparejas debajo de la planilla por una sección estructurada («Notas y gestión de la planilla AAAA») respetando la paleta cálida/índigo y los temas Cálido / Sistema / Oscuro:
  - Grilla equilibrada de 2 columnas: **Leyendas y notas al pie** (izquierda, asociada al formulario `#horas` vía `form="horas"`) y una columna derecha con **Agregar un docente a la planilla AAAA** + **Volver a cargar AAAA desde Excel** (desplegable integrado en una sola tarjeta, sin doble recuadro).
  - Panel de ancho completo con acento ámbar para **Filas sin ficha (N)** cuando existen pendientes (más acceso rápido en la barra superior), con filas alineadas en grilla y scroll acotado para listas largas.

### 3. Revisión y correcciones para otros años de «Horas planta»
- **Navegación a años anteriores y no cargados:** se incorporó acceso directo al año previo (`‹ AAAA`) y a los años cargados en la cabecera, permitiendo abrir o importar años anteriores (ej. 2025, 2024…) sin editar la URL a mano.
- **Etiquetas y acciones dinámicas por año:** todos los títulos, ayudas (`no pasan a AAAA+1`), acciones de recarga, alta, vinculación y filas sin ficha reflejan el año activo y operan aislados por año.
- **Correcciones backend:** validación explícita en español al enviar «Agregar» o «Vincular» sin elegir docente (evitando error crudo de conversión a entero), cierre limpio del workbook en `importar_xlsx`, y manejo seguro al importar sobre un `hs_anio` vacío existente.
- **Pruebas:** ampliada la suite `tests/test_horas_web.py` cubriendo años anteriores, año vigente, año futuro, navegación, validaciones y recuadros dinámicos.

## 2026-12-01 — Nueva sección «Constancias generales»
- **Nueva pantalla `/constancias-generales`** (menú lateral *Gestión diaria* → *Constancias generales*, debajo de *Jornadas y constancias*) para emitir constancias a familias, padres, visitas o reuniones sin tocar la tabla de docentes:
  - Diseño en 2 columnas (formulario a la izquierda y **vista previa en vivo** en hoja A4 a la derecha), respetando la paleta cálida/índigo y los temas Cálido / Sistema / Oscuro.
  - Campos: Tratamiento, Nombre y apellido (obligatorio), DNI (opcional con puntos automáticos), desplegable opcional *Referencia a alumno/a* (vínculo, alumno/a y curso/orientación), motivos rápidos de 1 clic + texto editable, Fecha (fecha automática en letras), Localidad (`Villa Ballester`), Ante quién (`quien corresponda`), Modelo, Formato (`Solo Word`, `Solo PDF`, `Word y PDF`), Firma/sello y Pie de firma opcionales.
  - **Plantilla oficial `plantillas/constancia_general.docx`** con encabezado institucional de mayor nitidez y pie oficial Hölters (actualizado también en `plantillas/constancia_laboral.docx`), e integración completa en *Plantillas y firmas* (`PRESET_GENERAL`, personalización y selección predeterminada independiente para uso `general`).
  - **Guardado sin pisar archivos** en `Documentos\Constancias AAAA\Generales\` (sufijos `(2)`, `(3)`…) con enlace clicable para abrir la carpeta.
  - **Historial propio en tabla aparte (`constancia_general`)** en `basedocentes/db.py` (tanto en `ESQUEMA` como en `_actualizar_esquema()` para 100% compatibilidad hacia atrás), con buscador instantáneo y botón **«Reutilizar datos»** de 1 clic.
- **Pruebas:** nueva suite `tests/test_constancias_generales.py` (con datos ficticios) + recompilación de `dist\BaseDocentes.exe`.

## 2026-12-01 — Reestructuración UX (Opción A): Centro único «Constancias» y «Plantillas y firmas» en Configuración
- **Barra lateral simplificada en 2 bloques (`basedocentes/web/templates/base.html`):** se eliminó el grupo intermedio *Archivo y modelos*.
  - **Gestión diaria:** *Docentes*, *Lista por año*, **Constancias** (activo en cualquiera de sus 3 pestañas y en el detalle de jornada) y *Horas planta*.
  - **Configuración:** *Escuelas*, **Plantillas y firmas**, *Carpetas*, *Importar listas*, *Campos extra*, *Respaldos* y *Ayuda y manual*.
- **Centro único «Constancias» con 3 pestañas compartidas (`_constancias_tabs.html`, ruta `/constancias` → `/eventos`):** encabezado único con botón discreto `Configurar modelos y firmas` y tres pestañas claras:
  1. **De jornadas (masivas)** (`/eventos`, `/evento/<id>`): conserva intacto el flujo de jornadas y filtra el desplegable de modelos para mostrar solo modelos de Jornada.
  2. **De un docente (laboral)** (nueva pantalla `/constancias/docente`, también con `?docente_id=<id>`): diseño de 2 columnas con buscador/selector de docente, resumen de DNI/escuela/ingreso, botones rápidos de motivo, localidad editable (`{{ localidad }}` en `constancia_laboral.docx`), formato, firma/sello, pie de firma y **vista previa A4 en vivo**; guarda sin pisar archivos en `Documentos\Constancias AAAA\Individuales\`. En la *Ficha docente* se reemplazó el formulario duplicado por un acceso directo **«Emitir constancia a este docente»** (manteniendo compatibilidad de `POST /docente/<id>/constancia`).
  3. **Generales / Familias** (`/constancias-generales`): integrada en las 3 pestañas con vista previa en vivo, historial reutilizable y modelos filtrados solo a Generales.
- **«Plantillas y firmas» solo como configuración (`/plantillas`):** aviso visible de solo configuración + enlace `← Volver a emitir constancias`, tarjetas de modelos activos primero y **editor visual plegado por defecto** (se abre solo al tocar *Personalizar texto*, *Editar*, *+ Nuevo modelo* o al importar un Word), con aviso *«Vista previa de prueba — esta pantalla guarda el modelo base, no emite constancias finales»* y botón *Cerrar editor*.
- **Compatibilidad y pruebas:** 0 cambios en el esquema de `docentes.db`, nueva suite `tests/test_centro_constancias.py` (datos ficticios), verificación visual en Edge headless y recompilación de `dist\BaseDocentes.exe` y `dist\Instalar_BaseDocentes.exe`.

## 2026-12-01 — Membretes editables (subida por imagen o `.docx`) y vistas previas A4 sincronizadas
- **Diagnóstico del problema:**
  - Los modelos oficiales embebidos (`constancia_laboral.docx` y `constancia_general.docx` con membrete Hölters, y `constancia_jornada.docx` con membrete PNFP) solo ofrecían 2 membretes fijos compilados dentro del `.exe`, sin posibilidad de subir nuevos desde la interfaz.
  - Además, las vistas previas A4 en **Constancias → De un docente** y **Constancias → Generales / Familias** tenían la imagen de membrete Hölters hardcodeada y no reflejaban el membrete del modelo personalizado elegido.
- **Gestión de «Membretes y encabezados» en Configuración → Plantillas y firmas (`/plantillas`):**
  - Nueva sección visible **Membretes y encabezados** con miniaturas de los membretes oficiales y los subidos por el usuario, formulario simple para subir nuevos y botón *Quitar* con confirmación para los propios.
  - Acepta **imágenes (`.png`, `.jpg`, `.jpeg`)** para encabezado (y pie de página opcional) y **archivos Word (`.docx`)** extrayendo automáticamente la imagen del encabezado y del pie de página (con respaldo si la imagen está al inicio del cuerpo).
  - Se guardan en `plantillas_usuario\membretes\` (dentro de la carpeta de plantillas configurada en `config.json`), compartiéndose automáticamente entre las 3 PCs sin recompilar el `.exe` y sin cambios en el esquema de `docentes.db`.
- **Selector en el editor y generación `.docx` proporcional:**
  - El desplegable **Encabezado / Membrete** del editor de *Plantillas y firmas* lista todos los membretes propios subidos, los oficiales, texto de 3 líneas y «Sin membrete».
  - `plantillas_editor.construir_docx()` incrusta las imágenes elegidas en el encabezado y pie del `.docx` escaladas proporcionalmente al ancho útil de hoja A4 (16,2 cm) ajustando márgenes superior/inferior para evitar superposiciones.
- **Vistas previas A4 en vivo sincronizadas en las 3 constancias:**
  - *Plantillas y firmas*, *Constancias → De un docente* y *Constancias → Generales / Familias* muestran el membrete, título y texto reales del modelo seleccionado (incluyendo modelos con membrete subido o Word subido directo).
  - En *Constancias → De jornadas* (`/evento/<id>`) se agregó una miniatura compacta del membrete del modelo seleccionado con enlace directo para cambiarlo.
- **Pruebas y compilación:** nueva suite `tests/test_membretes.py` (con datos ficticios e imágenes PNG sintéticas), verificación visual en Edge headless, suite completa `pytest` sin fallos y recompilación de `dist\BaseDocentes.exe` y `dist\Instalar_BaseDocentes.exe`.

## 2026-12-01 — Botón «Deshacer» en emisión de Constancias (De un docente y Generales / Familias)
- **Botón `↶ Deshacer` integrado en los dos formularios de emisión con vista previa A4:**
  - **Constancias → De un docente (laboral)** (`basedocentes/web/templates/constancias_docente.html`, `#btn-deshacer-cd`): deshace paso a paso ediciones en el texto/detalle laboral, clics en botones de *motivos rápidos* (recuperando el texto anterior y el estado activo de los chips), filtro/selección de docente, fecha, localidad, ante quién, modelo, formato, firma/sello, pie de firma y escuela.
  - **Constancias → Generales / Familias** (`basedocentes/web/templates/constancias_generales.html`, `#btn-deshacer-cg`, junto a *Limpiar*): deshace paso a paso ediciones en el motivo, clics en *motivos rápidos*, tratamiento, nombre y apellido, DNI, referencia a alumno/a (vínculo, alumno, curso y estado del desplegable), fecha, localidad, ante quién, modelo, formato, firma/sello, pie de firma, así como las acciones **«Reutilizar datos»** y **«Limpiar»**.
- **Comportamiento y estética coherente con Plantillas:**
  - Misma estética `.btn .btn-sm` (`↶ Deshacer`) compatible con los temas *Cálido*, *Sistema* y *Oscuro*; permanece deshabilitado cuando no hay cambios para deshacer y muestra la cantidad de pasos disponibles en el tooltip.
  - Pila de historial limpia (hasta 50 pasos) con agrupamiento suave al escribir (*debounce* de 650 ms) y guardado inmediato antes de botones rápidos, desplegables, *Limpiar* y *Reutilizar datos*, actualizando en el acto la **vista previa A4 en vivo** y los estados visuales.
  - Sin cambios en `docentes.db` y sin regresiones en el botón `↶ Deshacer` de `plantillas.html`.
- **Pruebas y compilación:** pruebas automatizadas en `tests/test_centro_constancias.py` y `tests/test_constancias_generales.py`, verificación funcional completa en navegador headless Edge (0 errores JS), suite completa `pytest` sin fallos y recompilación de `dist\BaseDocentes.exe` y `dist\Instalar_BaseDocentes.exe`.

## 2026-12-01 — Editor de formato, posición vertical y ajuste rápido al emitir constancias
- **Editor de formato y espaciado en Configuración → Plantillas y firmas (`basedocentes/plantillas_editor.py`, `basedocentes/web/templates/plantillas.html`):**
  - Se incorporaron opciones guardadas en el `.docx.json` del modelo (100% retrocompatibles con modelos previos sin estos campos, que conservan Times New Roman 12 pt): **Tipografía** (*Calibri* recomendada por defecto para modelos nuevos, *Arial*, *Times New Roman*, *Georgia*), **Tamaño del cuerpo** (`11`, `12`, `13`, `14` pt) y **del título** (`14`, `16`, `18` pt), **Interlineado** (*Compacto 1,15*, *Normal 1,35*, *Amplio 1,5*, *Doble 2,0*), **Alineación** (*Justificado*, *Izquierda*, *Centrado*), **Bajar texto debajo del membrete** (*Pegado ~0,5 cm*, *Normal ~1,5 cm*, *Medio ~2,8 cm*, *Centrado en la hoja ~4,5 cm*) y **Espacio antes de la firma** (*Compacto*, *Normal*, *Amplio*).
  - **Estilo en título y cuerpo sin romper marcadores `{{ ... }}`:** toggles **N / K / S** para el título y mini-barra **N** (`**negrita**`), **K** (`*cursiva*`), **S** (`__subrayado__`) en el cuerpo, integrada con el botón `↶ Deshacer` y reflejada tanto en la **vista previa A4 en vivo** como en runs reales de Word dentro de `construir_docx()`.
  - **Corrección vertical en plantillas oficiales (`plantillas/constancia_general.docx` y `plantillas/constancia_laboral.docx`):** se ajustó el margen superior a `4,25 cm` (~1,5 cm de aire real debajo del membrete Hölters de 2,75 cm) para que las constancias recién emitidas no queden pegadas arriba.
- **Bloque plegable «Ajustar formato del texto y posición (opcional)» al emitir (`_ajuste_formato_constancia.html`, `constancias_docente.html`, `constancias_generales.html`, `evento.html`):**
  - Cerrado por defecto y con todos los selectores en **«Según el modelo»** (no altera nada si no se abre). Permite retocar tipografía, tamaño, interlineado, alineación, bajada vertical debajo del membrete y espacio antes de la firma para una emisión puntual, funcionando sobre **todos** los modelos (oficiales, editados y Word subidos) sin modificar la plantilla base ni el esquema de `docentes.db`.
  - Reflejo inmediato en la **vista previa A4 en vivo** e integración completa con `↶ Deshacer` (y *Limpiar* en Generales).
- **Pruebas y compilación:** nueva suite `tests/test_formato_constancias.py` (con datos ficticios), validación de sintaxis JS con Node en las 4 pantallas, suite completa `pytest` con 0 fallos y recompilación de `dist\BaseDocentes.exe` y `dist\Instalar_BaseDocentes.exe`.

## 2026-12-01 — Prevención/corrección de períodos duplicados, visibilidad del historial y persistencia de filtros en Docentes
- **Ficha docente — prevención y corrección en 1 clic de períodos duplicados (`basedocentes/docentes.py`, `basedocentes/historial.py`, `basedocentes/web/app.py`, `basedocentes/web/templates/docente.html`):**
  - `docentes.cambiar_estado()` ahora bloquea la carga de períodos duplicados (repetir una baja o estado ya vigente con la misma fecha, sin fecha o con otra fecha sobre un estado cerrado sin transición real) devolviendo un aviso claro en español en lugar de cerrar el período vigente e insertar una fila repetida. `historial.agregar_periodo()` también omite duplicados exactos.
  - Detección automática de períodos duplicados heredados (`detectar_duplicados_periodos()`): las filas redundantes se destacan visualmente con etiqueta `Duplicado` y un aviso discreto en el historial.
  - Nueva acción segura **«Quitar»** (`POST /docente/<id>/periodo/<pid>/eliminar`, con confirmación en español) para eliminar períodos duplicados en 1 clic desde la ficha sin perder ningún dato del docente: reabre automáticamente el período anterior cuando corresponde, sincroniza `estado`, `fecha_baja` y `en_listas`, e impide eliminar el único período restante del docente.
  - **Reubicación de «Historial de períodos»:** subido al tope de la columna lateral derecha, inmediatamente encima de **«Cambiar estado»** (visible sin bajar al fondo de la ficha). Además, justo encima del campo de fecha en **«Cambiar estado»**, se muestra un resumen compacto de una línea con el estado vigente y la última fecha registrada (ej. `Estado actual: Baja desde 15/03/2026`).
- **Lista de docentes — persistencia del filtro activo al abrir fichas y volver (`basedocentes/web/app.py`, `basedocentes/web/templates/lista.html`, `_resultado_docentes.html`, `docente.html`):**
  - Al filtrar *Docentes* (por *Sin DNI*, *Fecha pendiente*, *Sin escuela*, *Bajas*, *Activos*, *Todos* o búsqueda `q`), cada enlace a una ficha propaga el parámetro `volver` validado estrictamente como ruta local segura (`_url_volver_segura()`, rechazando URLs externas o esquemas inseguros).
  - El parámetro `volver` se conserva a través de todos los `POST` de la ficha (guardar datos, cambiar estado, completar fecha pendiente, presencia en listas, quitar período y generar libro), y los botones de retorno muestran el filtro activo (ej. `← Volver a docentes (Sin DNI)`).
  - Nuevo botón **«Guardar y volver (filtro)»** junto a «Guardar cambios» para agilizar la carga secuencial de DNIs o datos faltantes volviendo directo a la lista filtrada.
  - En la lista de *Docentes*, se agregó el chip **«✕ Quitar filtro»** cuando hay un filtro o búsqueda activa, se sincroniza el resaltado `.active-kpi` al filtrar dinámicamente y se generan URLs limpias.
- **Compatibilidad, pruebas y compilación:** 0 cambios en el esquema de `docentes.db`, nueva suite `tests/test_ficha_historial_y_filtros.py` (datos ficticios), verificación JS con `node --check`, suite completa `pytest` en verde y recompilación de `dist\BaseDocentes.exe` y `dist\Instalar_BaseDocentes.exe`.

## 2026-12-01 — Unificar/fusionar y eliminar fichas docentes duplicadas
- **Lógica transaccional y segura en `basedocentes/docentes.py` (0 cambios de esquema en `docentes.db`):**
  - `unificar(con, id_principal, id_duplicado)`: fusiona la ficha duplicada dentro de la principal en una sola transacción atómica sin `IntegrityError`: conserva los datos ya cargados en la principal y completa los campos vacíos (incluyendo DNI sin conflicto `UNIQUE`, escuela, fecha de ingreso y observaciones combinadas sin repetir), transfiere períodos evitando duplicados exactos, fusiona asistencias a jornadas conservando constancias ya emitidas, reasigna filas de *Horas planta* por año (y si ambas fichas ya figuraban en el mismo año, deja la fila sobrante sin vincular en la planilla para nunca perder datos de liquidación), completa campos extra faltantes y elimina la ficha duplicada devolviendo un resumen claro en español.
  - `resumen_vinculos(con, docente_id)` y `candidatos_unificacion(con, docente_id)`: cuentan períodos, jornadas, años en *Horas planta* y campos extra, y detectan posibles duplicados (por DNI o apellido/nombre normalizado) priorizándolos en el selector.
  - `eliminar(con, docente_id)`: elimina de forma segura una ficha duplicada o errónea en una sola transacción, limpiando períodos, asistencias y campos extra de esa ficha y **desvinculando (`docente_id = NULL`)** cualquier fila de *Horas planta* sin borrarla jamás.
- **Interfaz en Ficha docente (`basedocentes/web/app.py`, `basedocentes/web/templates/docente.html`, `basedocentes/web/static/estilo.css`):**
  - Aviso superior discreto cuando existe otra ficha con posible duplicación (mismo DNI o mismo apellido y primer nombre sin tildes), con acceso directo al bloque de unificación.
  - Bloque desplegable **«¿Ficha duplicada? Unificar o eliminar»** (`#bloque-duplicados`) con dos paneles claros:
    1. **Unificar con otra ficha** (`POST /docente/<id>/unificar`): buscador rápido, selector agrupado con *Posibles coincidencias* primero, vista previa clara de qué ficha queda (principal) y cuál se elimina tras absorber sus datos, confirmación explícita en español y preservación del parámetro `volver`.
    2. **Eliminar esta ficha** (`POST /docente/<id>/eliminar`): muestra el resumen de períodos, jornadas, *Horas planta* y campos extra vinculados, recomienda unificar cuando hay registros asociados, ofrece botón rojo discreto con confirmación explícita y regresa a la lista preservando `volver`.
- **Pruebas y compilación:** nueva suite `tests/test_unificar_eliminar_docente.py` (datos 100% ficticios), validación JS con `node --check`, suite completa `pytest` en verde y recompilación de `dist\BaseDocentes.exe` y `dist\Instalar_BaseDocentes.exe`.

## 2026-12-02 — Apertura automática en Google Chrome y sistema de versiones (`v2.3.0`)
- **Apertura en Google Chrome con respaldo seguro (`basedocentes/lanzador.py`):**
  - Nuevas funciones `buscar_chrome()` y `abrir_navegador(url)` usadas al iniciar la app y al reabrir una instancia ya abierta en la misma PC.
  - Busca `chrome.exe` en `%PROGRAMFILES%`, `%PROGRAMFILES(X86)%`, `%LOCALAPPDATA%`, `PATH` (`chrome` / `google-chrome`) y `App Paths` del registro de Windows (`HKCU` / `HKLM`) sin fallar si no existe.
  - Cuando encuentra Chrome, lanza la URL con `subprocess.Popen` sin bloquear el servidor ni mostrar ventana de consola (`CREATE_NO_WINDOW`, `DEVNULL`). Si Chrome no está instalado (o falla el lanzamiento), cae automáticamente a `webbrowser.open(url)` sin mostrar error.
- **Fuente única de versión y registro de cambios (`basedocentes/version.py`, `basedocentes/__init__.py`, `BaseDocentes.iss`, `AGENTS.md`):**
  - Se creó `basedocentes/version.py` con `VERSION = "2.3.0"`, `FECHA_VERSION = "02/12/2026"` y `HISTORIAL_VERSIONES` en español claro (cubriendo de la más reciente a `2.0.0` sin datos personales reales), exportado también en `basedocentes.__version__`.
  - Se sincronizó `BaseDocentes.iss` (`AppVersion`, `VersionInfoVersion`, `VersionInfoTextVersion`) con `2.3.0` y se sumó el recordatorio en `AGENTS.md`.
- **Interfaz visible (`basedocentes/web/app.py`, `base.html`, `ayuda.html`, `estilo.css`):**
  - Pie de la barra lateral con la versión instalada (`Versión 2.3.0 · Novedades →`) como enlace directo a `/ayuda#versiones`.
  - Nueva sección **«Versión actual y registro de cambios»** en *Ayuda y manual* (`/ayuda#versiones`) compatible con los temas *Cálido*, *Sistema* y *Oscuro*.
- **Compatibilidad, pruebas y compilación:** 0 cambios en el esquema de `docentes.db`, nueva suite `tests/test_chrome_y_version.py`, suite completa `pytest` en verde y recompilación de `dist\BaseDocentes.exe` y `dist\Instalar_BaseDocentes.exe`.

## 2026-12-02 — Sello de la escuela (izquierda) en constancias y predeterminado por escuela (`v2.4.0`)
- **Gestión compartida de sellos en Configuración → Plantillas y firmas (`basedocentes/plantillas_editor.py`, `basedocentes/web/app.py`, `plantillas.html`):**
  - Nueva sección **«Sellos de la escuela»** (`#seccion-sellos`) con almacenamiento en `plantillas_usuario/sellos/` (`.png`/`.jpg` validado con `_validar_imagen_bytes()` + metadatos `.json`), miniaturas, subida con nombre descriptivo, borrado con confirmación y ruta `GET /plantillas/sellos/<sid>` protegida contra *path traversal*.
  - En todos los selectores de sello al emitir se muestran primero los sellos subidos (`Sellos de la escuela`) y, como respaldo, las imágenes que existan en `carpeta_firmas` (`Imágenes de carpeta de firmas`).
- **Sello predeterminado por escuela y migración retrocompatible (`basedocentes/db.py`, `basedocentes/instituciones.py`, `escuela.html`):**
  - Se agregaron `institucion.sello` y `constancia_general.sello` (ambas `TEXT NOT NULL DEFAULT ''`) tanto en `ESQUEMA` como en `_actualizar_esquema()`, manteniendo 100% compatibilidad hacia atrás con bases existentes.
  - Desde **Configuración → Escuelas** cada escuela puede definir su sello predeterminado, que queda preseleccionado al emitir en *De un docente*, *Generales / Familias* y *De jornadas* (siempre modificable a otro sello o «Sin sello»).
- **Bloque inferior invisible 1×2 en `.docx` / PDF y compatibilidad con plantillas viejas (`basedocentes/documentos.py`, `basedocentes/plantillas_editor.py`, `plantillas/*.docx`):**
  - Las tres plantillas oficiales (`constancia_laboral.docx`, `constancia_general.docx`, `constancia_jornada.docx`) y los modelos creados desde el editor (`construir_docx()`) usan una tabla invisible 1×2 con alineación vertical inferior: `{{ sello }}` a la izquierda (`ANCHO_SELLO_MM = 38`) y `{{ firma }}` + pie a la derecha.
  - **Retrocompatibilidad automática:** si se elige un sello sobre una plantilla vieja o personalizada sin el marcador `{{ sello }}`, `documentos.generar()` envuelve el bloque final de firma en la tabla invisible 1×2 e inserta el sello a la izquierda sin romper el documento.
  - `aplicar_formato_docx()` reconoce tanto la tabla final 1×2 como los párrafos legados alineados a la derecha, conservando *Espacio antes de la firma* y tamaño del pie.
- **Formularios, vistas previas A4, «Deshacer» e historial (`constancias_docente.html`, `constancias_generales.html`, `evento.html`, `plantillas.html`):**
  - Selectores separados **Sello de la escuela (izquierda)** y **Firma (derecha)** en las 3 pestañas (y en la ruta heredada `/docente/<id>/constancia`).
  - Vistas previas A4 en vivo con bloque inferior `flex` (sello a la izquierda, firma + pie a la derecha), integración con `↶ Deshacer` y persistencia/reutilización del sello en el historial de *Constancias generales*.
- **Versión, pruebas y compilación:** subida a **`v2.4.0`** (`basedocentes/version.py` y `BaseDocentes.iss`), nueva suite `tests/test_sello_constancias.py` (datos ficticios e imágenes PNG sintéticas), validación JS con `node --check`, `pytest` en verde y recompilación de `dist\BaseDocentes.exe` y `dist\Instalar_BaseDocentes.exe`.

## 2026-12-02 — Uso simultáneo en las 3 PCs de Secretaría en red local (`v2.5.0`)
- **Servidor único en red local (LAN) con descubrimiento automático (`basedocentes/lanzador.py`):**
  - La app escucha en `0.0.0.0:<puerto>` con `threaded=True`, leyendo `"puerto"` opcional de `config.json` (`5842` por defecto, con fallback automático a un puerto libre si estuviera ocupado) y registrando su estado vivo en `.servidor.json` en la carpeta compartida (`url`, `url_host`, `ip`, `host`, `pc`, `puerto`, `pid`, `ts`, `version`), renovado cada 30 s.
  - Al ejecutar `BaseDocentes.exe` en otra PC (`SECRETARIA2`, `SECRETARIA3`), primero consulta `GET /salud` (ignorando proxies de Windows): si responde `{"ok": true}`, abre Google Chrome directo en esa URL sin abrir conexiones SQLite ni bloquear nada.
  - Si el latido en otra PC es reciente (< 2 min) pero `/salud` no responde, muestra un aviso claro sobre el Firewall de Windows («Permitir acceso» en redes privadas) con opciones para Reintentar, Abrir igualmente (solo si la otra PC ya se cerró) o Cancelar.
  - `MonitorActividad` registra pestañas locales y remotas (con IP por pestaña), manteniendo vivo el servidor mientras cualquier PC siga trabajando.
- **Seguridad LAN, SQLite seguro y concurrencia de Word COM (`basedocentes/web/app.py`, `basedocentes/db.py`, `basedocentes/respaldo.py`, `basedocentes/word.py`):**
  - Nuevo endpoint `GET /salud` (sin datos personales) y validación de `Host` en `proteger()` que permite `127.0.0.1`, `localhost`, el hostname local y las IPs LAN del servidor mientras rechaza hosts ajenos (anti DNS rebinding intacto).
  - SQLite configurado con `timeout=15.0` y `PRAGMA busy_timeout = 15000`; `PRAGMA journal_mode = WAL` únicamente en disco local y `PRAGMA journal_mode = DELETE` en rutas UNC (`\\...`) o unidades de red mapeadas (`db.es_ruta_red()`). `respaldo.diagnostico()` y `_copiar()` con timeouts seguros.
  - `threading.Lock()` global (`_LOCK_WORD`) en `basedocentes/word.py` serializando `con_documento()` y `SesionWord` para evitar colisiones COM cuando dos PCs emiten PDFs simultáneamente.
- **Experiencia completa para PCs remotas (`basedocentes/web/app.py`, `base.html`, `error.html`, `trabajo.html`, `constancias_docente.html`, `constancias_generales.html`, `evento.html`, `anio.html`, `carpetas.html`, `estilo.css`):**
  - Nuevo endpoint `GET /descargar-documento` validado estrictamente con `os.path.realpath` dentro de `salida` y `listas` (bloqueando *path traversal* y archivos ajenos) con botones «Descargar Word» / «Descargar PDF» / «Descargar Excel» al emitir constancias, libros y listas.
  - `POST /abrir` nunca ejecuta `explorer.exe` en la PC anfitriona si el pedido viene de un cliente remoto; en su lugar permite copiar la ruta de red al portapapeles.
  - `POST /salir` no apaga el servidor cuando lo pulsa una PC remota, y solicita confirmación explícita en la PC anfitriona si hay otras PCs activas en los últimos 2 minutos.
  - Barra lateral con indicador discreto de red (`En red: <PC>:<puerto>` clicable para copiar o `Conectado a <PC>`).
- **Versión, pruebas y compilación:** subida a **`v2.5.0`** (`basedocentes/version.py` y `BaseDocentes.iss`), nueva suite `tests/test_multi_pc.py` (datos ficticios), validación JS con `node --check`, `pytest` en verde y recompilación de `dist\BaseDocentes.exe` y `dist\Instalar_BaseDocentes.exe`.

## Directiva operativa para agentes (Gugel / Orca / Antigravity)
- Ver [`AGENTS.md`](AGENTS.md): **siempre** correr las pruebas con `.venv\Scripts\python -m pytest` y **recompilar `dist\BaseDocentes.exe`** con `.venv\Scripts\python -m PyInstaller --noconfirm BaseDocentes.spec` tras cada cambio de código, HTML o CSS, para que el usuario pueda probar inmediatamente el ejecutable actualizado.
