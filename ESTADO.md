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
