# Estado del proyecto: Base de datos de docentes

## 2026-11-24
**Hecho**
- Relevamiento de archivos (constancia, listas, planillas, Access `LISTA PROF ACTUALIZAR`, firmas y sellos). Solo lectura; copia de trabajo del `.mdb` fuera del repo.
- Diseño aprobado: `docs/superpowers/specs/2026-11-24-base-docentes-design.md`.
- Plan de implementación: `docs/superpowers/plans/2026-11-24-base-docentes.md` (10 tareas).

**Decisiones**
- Opción C: app local (`BaseDocentes.exe`, Python + Flask + SQLite) en lugar de Excel o Google Sheets, con manual para quien herede. Por qué: la prioridad es que otra persona pueda seguir usándola.
- Historial: una ficha por docente con períodos de actividad; la lista de cada año se calcula.
- Cohorte: texto libre editable.
- Base, respaldos y `.exe` en `BaseDocentes\` dentro de la carpeta compartida de Docentes.
- Datos personales fuera del repositorio (`.gitignore`).

**Pendiente**
- Elegir método de ejecución del plan (subagentes o nativo) y construir.
- Confirmar formato exacto de planilla individual y libro de asistencia.
- Cómo convertir a PDF (depende de que haya Word en las PCs).
- Fecha de nacimiento: campo nuevo, hay que cargarla.

## 2026-11-24 (tarde): app construida
**Hecho**
- Plan de 10 tareas ejecutado con TDD: 106 pruebas en verde. App `BaseDocentes.exe` (Python + Flask + SQLite) probada de punta a punta desde una carpeta limpia: abre, migra, emite constancias en Word y PDF, genera libros de asistencia, respalda, bloquea el doble uso y cierra limpio.
- Interfaz en el formato Material índigo de las apps de la escuela (referencia: `libro-firmas/app.py`).
- Datos reales migrados en una copia de prueba: 117 docentes importados de 118 filas (1 vacía); **19 sin DNI** (hay que completarlos).
- Revisión final independiente (seguridad y pérdida de datos): 1 crítico y 9 importantes, todos corregidos en el código con test previo.

**Decisiones**
- DNI opcional (19 filas reales no lo tienen). `Tratamiento` del Access trae el nombre completo y se descarta.
- Fecha obligatoria al cambiar de estado; cargar la fecha de ingreso actualiza el primer período.
- Lock con latido de 60 s, caído a los 10 min; respaldo solo cuando la app abre de verdad, 3 por día durante 30 días.
- Mapa de textos del ejemplo para convertir plantillas queda fuera del repo (llevaba datos reales).

**Pendiente**
- (Hecho 2026-11-24) Historial de git reescrito: el nombre y DNI de la persona real ya no están en ningún commit (0 coincidencias).
- Migrar la base real: correr `scripts/exportar_access.ps1` y `scripts/migrar_access.py` sobre `BaseDocentes\docentes.db` en la carpeta compartida, y completar los 19 DNI y las fechas de nacimiento.
- Copiar `dist\BaseDocentes.exe` + `config.json` (con `carpeta_firmas`) a la carpeta compartida y probar con otra persona.
- Cargar «Datos de la escuela» (región, CUE, distrito, nivel) en la app real.
- Importar las listas viejas por año para reconstruir el historial.
- Menores diferidos: orden de la ñ; restaurar las copias «antes-de-restaurar» desde la pantalla.
- Carpeta de prueba con datos reales en el Escritorio (`BaseDocentes prueba`, 119 docentes, 20 sin DNI). Falta confirmar el CUE: el Access dice 0607306-00 y la constancia 0601627-00 (en la prueba se usó el de la constancia).

## 2026-11-24 (noche): ajustes tras probar con datos reales
**Hecho** (129 pruebas en verde, `.exe` reconstruido y probado sobre la base de prueba migrada)
- Buscador de docentes filtra mientras se escribe.
- Cartel «Generando…» al emitir constancias, generar libros, importar y guardar listas; no deja enviar dos veces.
- Las rutas de resultado son clicables y abren la carpeta en el Explorador (solo carpetas configuradas).
- Pantalla **Carpetas**: salida, listas, plantillas, respaldos y firmas se configuran y se guardan en `config.json`, con efecto inmediato.
- Pantalla **Plantillas** reescrita con explicación y pasos; se pueden bajar las plantillas incluidas para editarlas. Se quitó el selector «Tipo» (solo la constancia lo usaba).
- **Dos escuelas** (tabla `institucion` con varias filas, `docente.institucion_id`): constancias y libros salen con la escuela de cada docente o con una elegida. Las bases viejas se actualizan solas. En la prueba, 89 docentes asignados por el CUE del Access; 30 sin escuela.
- Importar lista vieja: aclarado que no pisa nada; se guarda una copia en la carpeta de listas (`Listas guardadas\<año>`). «Lista por año» puede guardar Word y Excel ahí.
- Campos extra: explicado qué hacen y dónde aparecen (solo en la ficha; no salen en constancias).

**Decisiones**
- «Guardar en el drive o local para ver las listas emitidas» se interpretó como una carpeta de listas configurable (importadas + guardadas por año). Corregir si se quería otra cosa.
- Campos extra no se exponen como marcadores de plantilla (pendiente si se necesita).

**Pendiente**
- Asignar escuela a los 30 docentes sin ella (en la ficha de cada uno).
- Reordenar la `docentes.db` real: migrar a la carpeta compartida con el `.exe` nuevo.
- Lo de la sesión anterior (completar DNI, importar listas por año, probar con otra persona).

## 2026-11-24 (noche, 2): segundo ajuste con datos reales
**Hecho** (149 pruebas en verde, `.exe` reconstruido, base de prueba actualizada)
- **Estado sin fecha:** se puede pasar a Jubilado/Baja sin fecha; queda «Fecha pendiente» (marca en la lista y aviso en la ficha para cargarla después). Mientras falta, figura en los años anteriores y no en el actual.
- **Turno:** la plantilla ya lo tenía; no salía porque ningún docente lo tiene cargado. Ahora se puede escribir al emitir (vale para todas) y la ficha lo ofrece con sugerencias.
- **Formato:** Solo Word / Solo PDF / Word y PDF.
- **Abrir carpeta:** ahora con `explorer.exe` (antes `startfile`, que no traía la ventana al frente). Sin verificar el foco en la PC del usuario.
- **Varias PCs:** pantalla Carpetas explica cómo y avisa si una ruta empieza con letra de unidad o si el programa está en un disco local. Sección nueva en el MANUAL.
- **Archivos que faltaban:** `LISTA DE PERSONAL 2026.doc` y `Horas Planta FINAL.xlsx` (una hoja por año 2021–2026) cargados en la base de prueba; el importador ahora acepta Excel con una hoja por año. Copias en `Listas guardadas`.

**Hallazgos**
- Las listas traen personas que no están en el Access (2026: 15; 2021: 44) porque el Access solo tiene personal actual. Para un registro histórico completo hay que cargarlas (por ejemplo, como «Baja» sin DNI).
- «Aplicar» una lista solo agrega períodos a quien no era activo ese año; como los docentes sin fecha de ingreso cuentan activos en todos los años, la lista por año todavía no refleja la realidad. Falta reconstruir ingreso/baja a partir de las listas (primer y último año en que aparece cada docente).
- `Horas Planta FINAL` tiene además horas por escuela (4991/4258) y observaciones («JUBILADO», «MONOTRIB»); no se importan las horas.

**Pendiente**
- Decidir dónde instalar (recomendado: carpeta compartida en `\SECRETARIA`, respaldos en otra PC o Drive) y qué hacer con la carpeta de listas / Drive.
- Cargar ex-docentes desde las listas y reconstruir ingreso/baja.

## 2026-11-24 (noche, 3): jubilados y foco
- **Regla de jubilados (decisión del usuario):** Jubilado no es Baja. Un jubilado puede seguir trabajando y sigue en las listas y constancias; solo una Baja saca a alguien de las listas. `fecha_baja` ahora se llena solo con Baja. Si un jubilado deja de trabajar, se lo pasa a Baja.
- **Foco de la carpeta:** `basedocentes/ventanas.py` restaura la ventana, simula Alt y acopla el hilo de entrada para traerla al frente. Probado en la PC de desarrollo con el navegador al frente, también con la ventana minimizada, y desde el `.exe`. 154 pruebas en verde.
- **Orden acordado con el usuario:** 1) corregir errores, 2) instalación en el resto de las PCs (SECRETARIA, SECRETARIA2, SECRETARIA3), 3) Horas Planta FINAL.

## 2026-11-24 (noche, 4): instalación en SECRETARIA
- **Instalado en** `\Secretaria\Users\User\Documents\WINWORD\SECRET\RECTORIA\Docentes\BaseDocentes` (decisión del usuario: «instalá nomás»). Base limpia hecha de nuevo desde el Access (119 docentes, 20 sin DNI, 29 sin escuela), con las dos escuelas, las listas 2026 y Horas Planta 2021–2026 aplicadas, y la jornada «TERCERA JORNADA INSTITUCIONAL» (24/11/2026, 4 hs) sin presentes. Los 4 cambios de estado hechos al probar NO se copiaron.
- **Respaldos:** `BaseDocentes\respaldos` dentro de RECTORIA, que el usuario dice que se sincroniza con el Drive de la escuela (no verificado desde acá).
- **Verificado desde SECRETARIA3 por red:** abre, respalda al abrir, lee/escribe SQLite en la red, genera 119 libros (tardó ~5 min, ~2,8 s cada uno), cierra y libera el bloqueo.
- **Archivos en la carpeta:** BaseDocentes.exe, docentes.db, config.json, MANUAL.md, LEEME.txt, Listas guardadas, respaldos, plantillas_usuario.
- La carpeta de prueba del Escritorio (`BaseDocentes prueba`) queda como estaba; se puede borrar.

**Pendiente**
- Probar desde SECRETARIA y SECRETARIA2 (alguien en cada PC) y el bloqueo de doble uso entre PCs.
- Confirmar que el Drive sincroniza `respaldos` (mirar la carpeta en el Drive mañana).
- Asignar escuela a los 29 docentes sin ella; completar 20 DNI; rehacer los cambios de estado reales (cuatro cambios de estado hechos al probar: una jubilación y tres bajas, si eran reales).
- Horas Planta FINAL (horas por escuela, observaciones), ex-docentes de las listas e ingreso/baja deducidos de las listas.
- Posible mejora: generar los libros en local y copiar a la red (tarda).

## 2026-11-24 (noche, 5): generar uno a uno, con avance y cancelar
- Pedido del usuario: generar los 119 libros de una era inservible (~5 min, sin cancelar); trabaja de a uno.
- Hecho: casillas por docente + filtro + «Seleccionar todos» en la lista del año; libro individual desde la ficha; generación en segundo plano (`trabajos.py`) con barra de avance, Cancelar y resultado con carpeta clicable; constancias igual. Una generación a la vez. 170 pruebas.
- Medición: ~2 s por libro, es CPU (docxtpl), no la red; por eso no se aceleró, se evita generar de más.
- Instalado en la carpeta de red; el usuario lo probó y dice «todo ok».

## 2026-11-24 (noche, 6): horas planta
- Pedido: la planilla actual (2026) que se presenta a Recursos Humanos para liquidar; siempre compara año anterior vs. vigente; la fórmula de «Observaciones» no era robusta. El usuario aclaró: `*` = llamada a una nota (las horas cuentan), los códigos (C, P, LIC, JEF, INT, CONT) no suman horas, el diseño es para RR.HH. pero también se usa internamente.
- Hecho: `horas.py` (leer celda, total, comparar), `planilla_horas.py` (tablas `hs_anio`/`hs_fila`, importar Excel, nuevo año, exportar con el mismo diseño y valores en vez de fórmulas, vincular/crear ficha), pantalla **Horas planta** + tarjeta en la ficha + menú, manual. 255 pruebas.
- Se guarda lo escrito en cada celda; total y observación se calculan (Decimal, sin errores de coma flotante; códigos comparados como multiconjunto). Celdas que no se entienden quedan marcadas «Revisar» y no se descartan.
- Verificación con la hoja real: 117 filas importadas = 117 de la hoja; las sumas por columna coinciden; al exportar coinciden nombre, año anterior, D–H y notas; difieren 3 totales y 13 observaciones (ver abajo).
- (Detalle de casos concretos con nombres de personas: retirado del repositorio; se informó al usuario y está en su planilla.)
- (Detalle de casos concretos con nombres de personas: retirado del repositorio; se informó al usuario y está en su planilla.)
- **Pendiente:** instalar el exe nuevo (la app estaba abierta en SECRETARIA3 y no se pudo reemplazar); cargar la planilla 2026 en la base instalada desde la pantalla; que el usuario decida los casos de arriba y las 10 fichas; ex-docentes de las listas viejas y reconstruir ingreso/baja (sigue pendiente de antes).

## 2026-11-24 (noche, 7): ajustes tras probar horas planta y constancias
- Pedidos del usuario: (1) un docente está en baja y otro de licencia; (2) colores para distinguir las columnas del Excel; (3) la tabla de horas se veía cortada y debe entrar en la ventana sin scroll lateral; (4) en las constancias de jornada, quien ya tiene constancia no debe volver a emitirse ni confundirse con los pendientes.
- Hecho: regla de licencia (`LIC` en la nota + sin horas = «En licencia · antes N hs»; con otra nota o sin nota sigue siendo BAJA); colores por grupo en Excel y pantalla (+ color de la observación según el cambio); tabla de ancho fijo que entra en 1280 px (verificado con captura en el navegador); `asistencia.emitida` (migración automática), `marcar_presentes` conserva lo emitido, se emite solo a los pendientes (o a todos con «Volver a emitir»), lo que falla o se cancela queda pendiente; la jornada muestra los ya emitidos apagados y marcados, los oculta por defecto y tiene buscador. 278 pruebas.
- (Detalle de casos concretos con nombres de personas: retirado del repositorio; se informó al usuario y está en su planilla.)
- Constancias emitidas antes de existir la marca: al abrir la jornada la app reconoce los Word/PDF que ya están en su carpeta (`eventos.reconciliar`) y los marca como emitidos, para no regenerarlos. 282 pruebas.

## 2026-11-24 (noche, 8): repositorio en GitHub
- Subido a `https://github.com/nanorui86/base-de-datos-docentes` (privado), rama `base-de-datos-docentes`.
- Antes de subir: se reemplazaron en archivos e historial los nombres reales de la planilla por ficticios (pruebas) o se retiraron (este archivo), y se verificó que no queda ninguno. Los commits llevan el correo `noreply` de GitHub porque la cuenta bloquea pushes que exponen el correo personal.
- La base de datos, la planilla de Excel y los documentos generados no están en el repositorio (`.gitignore`).
