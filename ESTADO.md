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
