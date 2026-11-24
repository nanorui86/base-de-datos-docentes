# Base de datos de docentes + app de constancias: diseño

Fecha: 2026-11-24. Aprobado por el usuario en modo plan. El plan completo aprobado está resumido acá.

## Intención y por qué
Hoy los docentes están en un Access que mantiene una sola persona, más listas de personal en Word por año (2015–2026), planillas de asistencia en Word y constancias en Word (por ejemplo la de la jornada pedagógica). Hay mezcla de formatos y todo depende de una persona.
Se quiere **una base única** (activos, bajas, jubilados, con historial) y **una app que otra persona pueda seguir usando sin conocimientos técnicos** si el usuario renuncia o se jubila. La prioridad es la continuidad, no la cantidad de funciones.

## Objetivos
- Una ficha por docente, con estado (activo / baja / jubilado) y fechas de ingreso y baja o jubilación. Nadie se borra.
- Historial: la lista de cada año se calcula desde esas fechas.
- Emitir constancias (con o sin firma y sello, a elección) y listas/planillas de asistencia en Word, y constancias también en PDF.
- Incorporar plantillas y archivos nuevos sin tocar código.
- Un `MANUAL` en español para quien herede la base.

## No objetivos
- No es un sistema multiusuario simultáneo (una persona edita por vez).
- No usa internet, nube ni cuentas.
- No reemplaza otros sistemas de la escuela (liquidación, legajos).

## Anti-objetivos (fracaso aunque "funcione")
- Que solo pueda mantenerlo alguien técnico.
- Que los datos personales (DNI, emails) terminen en el repositorio o en la nube.
- Que se pierdan datos por un borrado o por un `.db` dañado sin respaldo.

## Restricciones
- Windows; PCs de la escuela sin Python instalado.
- Los datos reales viven en la carpeta compartida `\\Secretaria\Users\User\Documents\WINWORD\SECRET\RECTORIA\Docentes\Lista Personal y Premio Asistencia`.
- Las firmas y sellos están en `\\Secretaria\Users\User\Documents\WINWORD\SECRET\RECTORIA\Organización interna\Firmas y Sellos`.
- Fuente a migrar: tabla `LISTA PROF ACTUALIZAR` de `Datos Profesores SE ACTUALIZA por AÑO_Backup.mdb` (~118 filas).
- Los `.doc` antiguos hay que convertirlos a `.docx`.

## Approaches considerados
- **A. Excel + combinar correspondencia en Word**: lo más simple y portable, pero con poco control de errores y edición simultánea frágil.
- **B. Google Sheets + Docs**: multiusuario, pero los datos personales quedan en una cuenta de Google y su propiedad depende de una persona.
- **C. App local con SQLite** (elegida por el usuario): más cómoda y genera constancias con un clic. Costo: hace falta mantener la app; se mitiga con respaldo automático, un `.exe` de doble clic y el manual.

## Diseño elegido (C)
- **Formato**: `BaseDocentes.exe` (un solo programa, sin instalación). Al abrirse levanta un servidor local y abre la interfaz en el navegador (Edge/Chrome) de la PC, igual que una página web pero sin internet. Mis decisiones técnicas: Python + Flask + SQLite, empaquetado con PyInstaller.
- **Dónde vive**: carpeta `BaseDocentes\` dentro de la carpeta compartida de Docentes, con el `.exe`, la base `.db` y los respaldos. Los documentos generados van a subcarpetas de esa carpeta compartida, por año (`Planillas 2026\APELLIDO, Nombre.docx`). La app avisa si otra persona la tiene abierta.
- **Datos**:
  - `docente`: apellido, nombre, tratamiento, DNI, cohorte (texto libre, ej. "SEGUNDA COHORTE", con sugerencias), email, teléfonos, fecha de nacimiento (campo nuevo, no existe en Access), cargo, estado, fecha de ingreso, fecha de baja/jubilación, observaciones.
  - Campos extra definibles desde la app.
  - `institucion`: escuela, CUE, DIEGEP, distrito, representante legal (hoy repetidos en cada fila del Access).
  - `evento` y `asistencia`: jornada, fecha, docentes presentes.
  - `plantilla` y `firma`: plantillas `.docx` con marcadores y las imágenes de firma/sello elegibles.
- **Plantillas**: `.docx` con marcadores `{{ nombre }}`, `{{ dni }}`, etc. (docxtpl). Se pueden subir plantillas nuevas desde la app.
- **Constancias**: se elige evento y presentes, y se generan todas con o sin firma/sello.
- **Planillas individuales**: un `.docx` por docente desde la plantilla existente, guardado por año.
- **Importaciones**: una migración única del Access y un importador de Excel/Word para reconstruir el historial desde las listas viejas.
- **Respaldo**: copia fechada del `.db` cada vez que se abre la app, y función de restaurar.
- **Privacidad**: `.gitignore` excluye bases, respaldos y documentos generados.

## Hallazgos que condicionan el diseño
- `Constancia PNFP-FS.docx` ya es plantilla de combinar correspondencia (14 campos MERGEFIELD, membrete en imagen).
- Access no tiene fecha de nacimiento; los datos institucionales se repiten por fila.
- Hay driver ACE para leer `.mdb` en Windows; Python 3.13 instalado, sin librerías.

## Queda para quien construya
- Fijar los marcadores exactos de cada plantilla al convertirla.
- Cómo convertir a PDF (Word instalado o alternativa).
- Formato exacto de la planilla individual y del libro de asistencia.
- Diseño visual de las pantallas (sobrio, respetando la costumbre de la escuela).
