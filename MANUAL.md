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
Buscá a la persona: la lista se va filtrando mientras escribís (por apellido, nombre o DNI; no importan las tildes ni las mayúsculas). Tocá su nombre, cambiá lo que haga falta y **Guardar cambios**.

La **cohorte** es texto libre: escribí, por ejemplo, `SEGUNDA COHORTE`.

### Jubilados y bajas
Son dos cosas distintas:

- **Jubilado:** la persona se jubiló, pero **puede seguir trabajando**. Sigue figurando en las listas y en las constancias.
- **Baja:** dejó de trabajar en la escuela. Desde la fecha de la baja ya no figura en las listas de los años siguientes, pero **sigue en la base** con todo su historial.

Para cambiarlo:
1. Abrí la ficha del docente.
2. En **Cambiar estado**, elegí *Jubilado* o *Baja*, poné desde qué día y, si querés, el motivo.
3. Tocá **Cambiar estado**.

Si un jubilado deja de trabajar más adelante, pasalo a *Baja* con la fecha. Si alguien vuelve, cambiale el estado a *Activo* con la fecha de regreso.

**Si no tenés la fecha:** dejala vacía. El estado se guarda igual y en la lista aparece una marca amarilla «Fecha pendiente». Cuando consigas la fecha, abrí su ficha, escribila en el aviso amarillo y tocá **Cargar la fecha**. Para una *Baja* sin fecha, mientras tanto la persona figura en los años anteriores y no en el actual.

### Ver quién trabajó en un año
En **Lista por año** elegí el año con las flechas. Podés bajarla en Word o en Excel.

### Libro de asistencia de cada docente
En **Lista por año**, tocá **Generar el libro de asistencia de cada docente**. Se crea un Word por cada docente en actividad ese año, en la carpeta `Documentos\Planillas AAAA`, con el nombre `APELLIDO, Nombre.docx`. Si un archivo estaba abierto en Word, la pantalla lo avisa: cerralo y generá de nuevo.

## Constancias de una jornada

1. Entrá a **Jornadas y constancias** y creá la jornada (nombre, fecha y carga horaria). Ejemplo de nombre: `Primera jornada de noviembre`.
2. En la jornada, marcá quiénes estuvieron presentes y tocá **Guardar presentes**.
3. Elegí si la constancia lleva **firma y sello** (de la carpeta de firmas), el **formato** (solo Word, solo PDF, o los dos) y el **turno**. Si escribís un turno sale el mismo en todas; si lo dejás vacío sale el que cada docente tiene cargado en su ficha.
4. Tocá **Emitir constancias**. Se crea una por cada presente en la carpeta `Documentos\Constancias AAAA\<nombre de la jornada>`.

Si algún archivo estaba abierto en Word, la pantalla lo avisa: cerralo y volvé a emitir.

## Usarla desde varias PCs

La app se puede abrir desde cualquier PC de la escuela, pero la base de datos es **una sola**. Para eso:

1. Dejá la carpeta `BaseDocentes` (con `BaseDocentes.exe`, `docentes.db` y `config.json`) en **una PC que esté siempre encendida y compartida**, por ejemplo `\\SECRETARIA\...\Docentes\BaseDocentes`.
2. En las otras PCs (SECRETARIA2, SECRETARIA3, etc.) no se copia nada: se abre `BaseDocentes.exe` desde esa carpeta de red.
3. Todas las rutas que se cargan en **Carpetas** tienen que servir desde cualquier PC: usá rutas de red (`\\SECRETARIA\...`) o un nombre suelto, que se crea junto al programa. Evitá `C:\` y letras de unidad (`Z:`): cada PC tiene las suyas, y la app avisa si ve una.
4. Los **respaldos** conviene guardarlos en otra PC o en el Drive, no en el mismo disco que la base.
5. Solo una persona a la vez: la segunda recibe un aviso.

Si Windows pregunta algo al abrir el programa desde la red, elegí «Más información» y «Ejecutar de todas formas».

## Escuelas
En **Escuelas** se cargan las escuelas del establecimiento (nombre, CUE, DIEGEP, distrito, región, nivel). Cada docente tiene su escuela en la ficha, y su constancia sale con los datos de esa escuela. Un docente sin escuela asignada sale con la primera de la lista. Al emitir constancias o libros también se puede elegir que todos salgan con una escuela puntual.

## Carpetas
En **Carpetas** se elige dónde se guarda lo que emite la app: constancias y libros, listas de personal, plantillas, respaldos y la carpeta de firmas y sellos. Puede ser una carpeta de esta PC o de la red. Los cambios valen al instante y quedan escritos en `config.json`. En las pantallas que dicen «Guardadas en…», tocar la ruta abre esa carpeta.

## Plantillas nuevas
Una plantilla es un Word con «huecos» que la app completa con los datos de cada docente. Para sumar otro modelo (por ejemplo, una constancia de curso):

1. En **Plantillas** tocá **Bajar para editarla** (o abrí una constancia tuya y guardala como `.docx`).
2. En el Word, reemplazá cada dato que cambia por un marcador entre llaves dobles, por ejemplo `{{ nombre_completo }}` o `{{ dni }}`. Escribilo de corrido, sin cambiar la letra a la mitad.
3. Subí el archivo en **Subir un modelo nuevo**. A la derecha está la lista completa de marcadores.
4. Al emitir constancias de una jornada, elegí ese modelo en «Modelo de constancia». Probá primero con una sola persona.

## Importar listas viejas
En **Importar listas** subí una lista de personal de un año anterior (Word o Excel) y el año. **No pisa los datos actuales**: no cambia nada de nadie ni crea docentes. Primero el programa muestra qué encontró y qué faltaría cargar. Recién cuando tocás **Aplicar** se anota ese año en el historial de cada docente que ya está en la base. Los que no están hay que cargarlos a mano. La lista original queda guardada en la carpeta de listas (una subcarpeta por año), y se ve al final de la pantalla. Si el Excel tiene **una hoja por año** (por ejemplo, «Hs Planta 2021», «Hs Planta 2022»…), la app lo detecta y anota todos esos años de una vez; el año que escribas en ese caso se ignora.

En **Lista por año** el botón **Guardar en la carpeta de listas** deja el Word y el Excel de ese año en la misma carpeta, así no hace falta bajarlos cada vez.

## Campos extra
Si necesitás guardar un dato que la ficha no tiene (por ejemplo, título habilitante), agregalo una vez en **Campos extra**. Aparece como una casilla más en la ficha de todos los docentes. Por ahora ese dato queda en la ficha y no sale en las constancias.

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
