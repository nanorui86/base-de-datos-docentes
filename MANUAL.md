# Manual de la Base de docentes

Este manual es para quien use o herede la base. No hace falta saber de computación: alcanza con seguir los pasos.

## Qué es

Un programa que guarda a **todos** los docentes de la escuela: los que están, los que se fueron y los jubilados. Nadie se borra nunca; solo cambia de estado, así queda el historial de cada año. Con esos datos arma las constancias (por ejemplo, de una jornada pedagógica) y las listas de personal en Word y Excel.

## Cómo abrirla

1. Entrá a la carpeta `BaseDocentes` de la carpeta compartida de Docentes.
2. Hacé doble clic en **BaseDocentes.exe**.
3. Se abre una página en el navegador (Edge o Chrome). No usa internet: es solo la pantalla del programa.

Si te aparece un cartel de Windows que pide permiso, elegí «Más información» y luego «Ejecutar de todas formas».

**Una persona a la vez.** Si otra PC la tiene abierta, el programa avisa y no abre, para que no se pisen los cambios. Mientras la app esté abierta en una PC, esa PC la sigue marcando como en uso, **aunque se haya cerrado la pestaña del navegador**: hay que usar **Cerrar la app** (o abrirla de nuevo en esa misma PC y cerrarla bien). Solo si la PC se apagó o se cortó la luz, el aviso desaparece solo a los 10 minutos.

## Cómo cerrarla

Usá el botón **Cerrar la app** de la barra lateral izquierda. Cerrar solo la pestaña del navegador no apaga el programa.

## Tareas de todos los días

### Agregar un docente
1. En **Docentes**, tocá **Nuevo docente**.
2. Completá apellido, nombre y, si lo tenés, el DNI, la cohorte y el email.
3. Tocá **Guardar cambios**.

Si todavía no tenés el DNI, dejalo vacío y completalo después: en la lista aparece una marca amarilla «Sin DNI» para que no se olvide.

### Editar los datos de un docente
Buscá a la persona (por apellido, nombre o DNI; no importan las tildes ni las mayúsculas), tocá su nombre, cambiá lo que haga falta y **Guardar cambios**.

La **cohorte** es texto libre: escribí, por ejemplo, `SEGUNDA COHORTE`.

### Dar de baja o jubilar
1. Abrí la ficha del docente.
2. En **Cambiar estado**, elegí *Baja* o *Jubilado*, poné desde qué día y, si querés, el motivo.
3. Tocá **Cambiar estado**.

La persona deja de figurar en las listas de los años siguientes, pero **sigue en la base** con todo su historial. Si vuelve a trabajar, cambiale el estado a *Activo* con la fecha de regreso.

### Ver quién trabajó en un año
En **Lista por año** elegí el año con las flechas. Podés bajarla en Word o en Excel.

### Libro de asistencia de cada docente
En **Lista por año**, tocá **Generar el libro de asistencia de cada docente**. Se crea un Word por cada docente en actividad ese año, en la carpeta `Documentos\Planillas AAAA`, con el nombre `APELLIDO, Nombre.docx`. Si un archivo estaba abierto en Word, la pantalla lo avisa: cerralo y generá de nuevo.

## Constancias de una jornada

1. Entrá a **Jornadas y constancias** y creá la jornada (nombre, fecha y carga horaria). Ejemplo de nombre: `Primera jornada de noviembre`.
2. En la jornada, marcá quiénes estuvieron presentes y tocá **Guardar presentes**.
3. Elegí si la constancia lleva **firma y sello** (de la carpeta de firmas) y el formato: solo Word, o Word y PDF.
4. Tocá **Emitir constancias**. Se crea una por cada presente en la carpeta `Documentos\Constancias AAAA\<nombre de la jornada>`.

Si algún archivo estaba abierto en Word, la pantalla lo avisa: cerralo y volvé a emitir.

## Datos de la escuela
En **Datos de la escuela** se cargan una sola vez el nombre, el CUE, el distrito, la región y el nivel. Salen en todas las constancias.

## Plantillas nuevas
Para sumar otro modelo (por ejemplo, una constancia de curso):

1. Armá el documento en Word.
2. Donde tenga que ir un dato, escribí un marcador entre llaves dobles, por ejemplo `{{ nombre_completo }}` o `{{ dni }}`.
3. En **Plantillas** subí el archivo `.docx`. La pantalla muestra la lista completa de marcadores.
4. Al emitir constancias de una jornada vas a poder elegir ese modelo.

## Importar listas viejas
En **Importar listas** subí una lista de personal de un año anterior (Word o Excel) y el año. Primero el programa muestra qué encontró y qué faltaría cargar. Recién cuando tocás **Aplicar** se suma ese año al historial de cada docente que figura. No crea docentes nuevos: los que no están en la base hay que cargarlos a mano.

## Campos extra
Si necesitás un dato que la ficha no tiene (por ejemplo, título habilitante), agregalo en **Campos extra**. Aparece en la ficha de todos.

## Respaldos

- Cada vez que se abre, el programa **hace solo una copia** de la base en la carpeta `respaldos` y guarda las últimas 30.
- Podés hacer una copia extra cuando quieras desde **Respaldos**.
- Para volver a una copia anterior, en **Respaldos** tocá **Restaurar** al lado de la fecha. Antes de reemplazar, el programa guarda la base actual con el nombre `antes-de-restaurar-...`, así no se pierde nada.

**Recomendación:** una vez por mes, copiá la carpeta `respaldos` a un pendrive o a otro lugar.

## Dónde está cada cosa

Todo vive en la carpeta `BaseDocentes`:

| Archivo o carpeta | Qué es |
|---|---|
| `BaseDocentes.exe` | El programa |
| `docentes.db` | **La base de datos.** Es lo más importante |
| `respaldos` | Copias automáticas de la base |
| `Documentos` | Constancias y listas generadas |
| `plantillas_usuario` | Modelos de Word que subiste |
| `config.json` | Rutas (ver más abajo) |

### config.json
Es un archivo de texto con las carpetas que usa el programa. Lo más importante es `carpeta_firmas`: la ruta de la carpeta donde están las imágenes de firmas y sellos. Se escribe con barras dobles, por ejemplo `\\\\Servidor\\Carpeta\\Firmas y Sellos`. Si cambiás algo, cerrá y volvé a abrir el programa.

## Si algo falla

| Qué pasa | Qué hacer |
|---|---|
| «La app está abierta en otra PC» | Pedile a esa persona que la cierre con **Cerrar la app**. Si esa PC se apagó, esperá 10 minutos. |
| «La base de docentes está en uso» | Otra persona o programa la está usando justo ahora. No se tocó nada: probá de nuevo en unos minutos. |
| «No se pudo leer config.json» | Revisá las rutas: cada barra `\` se escribe doble `\\`, y los textos van entre comillas. |
| «La base de docentes está dañada» | No se tocó nada. Abrí la carpeta `respaldos`, copiá el archivo más reciente a la carpeta `BaseDocentes` y renombralo `docentes.db` (antes guardá el dañado aparte). |
| Una constancia no se crea | Seguramente el archivo está abierto en Word. Cerralo y emití de nuevo. |
| No aparecen las firmas | Revisá `carpeta_firmas` en `config.json` y que tengas acceso a esa carpeta de red. |
| El PDF no se genera | Hace falta Microsoft Word instalado en esa PC. Usá la opción «Word» y convertí a PDF desde Word. |

## Pasar la app a otra persona

1. Mostrale esta ayuda (menú **Ayuda**) y hacé juntos una vez: agregar un docente, dar una baja y emitir una constancia.
2. Verificá que tenga acceso a la carpeta `BaseDocentes` y a la carpeta de firmas.
3. Dejale anotado dónde están los respaldos y recordale la copia mensual.

Para moverla de lugar, copiá **toda la carpeta** `BaseDocentes` (con `docentes.db` adentro). El programa no necesita instalarse.
