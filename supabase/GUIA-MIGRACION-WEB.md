# Guía de puesta en marcha — Base de Docentes Web (Supabase + Cloudflare Workers)

Esta guía resume los **3 pasos** para dejar funcionando **Base de datos Docentes (`docentes-hoelters.secundaria.workers.dev`)** conectado al mismo Supabase institucional (`flkrrpiiigwtzpowqxjr`) pero totalmente aislado en su propio esquema `docentes` con lista blanca estricta.

---

## Paso 1 — Crear el esquema `docentes` en Supabase (2 minutos)

1. Abrí el **SQL Editor** en tu proyecto de Supabase (`flkrrpiiigwtzpowqxjr`).
2. Copiá y ejecutá el contenido completo de `supabase/01_schema_docentes.sql`.
   - Crea el esquema `docentes` (15 tablas), los RPCs (`mi_acceso`, `unificar_docentes`, `sync_sequences`), el bucket privado `docentes-assets` y las políticas RLS de lista blanca estricta.
   - Deja precargada tu cuenta `secundaria@hoelters.edu.ar` como `admin`.
3. **Exponer el esquema `docentes` en la API de Supabase:**
   - Entrá a **Project Settings → Data API → Exposed schemas**.
   - Agregá `docentes` a la lista (dejando intactos los que ya están, ej. `public, trayectorias, titulos, docentes`).
   - Hacé clic en **Save**.

> **Seguridad:** A diferencia de otras apps del colegio, `docentes` **nunca** está abierto al dominio `@hoelters.edu.ar`. Solo pueden ingresar los correos habilitados en `Configuración → Acceso y seguridad` (`docentes.usuarios_habilitados`).

---

## Paso 2 — Migrar tus datos reales desde `docentes.db` (opcional, 1 minuto)

Desde la PC donde tenés tu archivo `docentes.db` (en modo solo lectura, no modifica ni borra tu base actual):

```powershell
# Reemplazá <CLAVE_SECRET> por la Secret Key (sb_secret_... o service_role) de Supabase
$env:SUPABASE_URL = "https://flkrrpiiigwtzpowqxjr.supabase.co"
$env:SUPABASE_SERVICE_ROLE_KEY = "<CLAVE_SECRET>"

python scripts/migrar_a_supabase.py --db "RUTA\A\TU\docentes.db"
```

El script es **idempotente** (si lo volvés a correr actualiza sin duplicar), sube docentes, períodos, instituciones, eventos, asistencias, horas planta, constancias, modelos y también tus membretes/sellos/firmas locales al bucket privado `docentes-assets`.

---

## Paso 3 — Conectar Cloudflare Workers (3 minutos)

1. En **Cloudflare Dashboard → Workers & Pages → Create → Workers → Connect to Git**.
2. Elegí el repositorio `nanorui86/base-de-datos-docentes` y la rama **`migracion-supabase`**.
3. Configurá:
   - **Project name:** `docentes-hoelters`
   - **Build command:** `npm --prefix web ci && npm --prefix web run build`
   - **Deploy command:** `npx wrangler deploy`
   - *(No hace falta cargar variables de compilación: `VITE_SUPABASE_URL` y la clave pública ya vienen configuradas por defecto, y `wrangler.jsonc` incluye `"keep_vars": true`.)*
4. Al terminar el deploy, tu sistema queda disponible en:
   `https://docentes-hoelters.secundaria.workers.dev`
5. En **Supabase → Authentication → URL Configuration → Redirect URLs**, sumá:
   `https://docentes-hoelters.secundaria.workers.dev/**`

---

## Qué incluye esta versión (`v3.0.0`)

- **Personal docente + Ficha 360°:** KPIs clicables, filtros rápidos, búsqueda global (`Ctrl+K`), drawer con 4 pestañas (*Datos*, *Historial y períodos*, *Horas Planta*, *Duplicados / Unificar*) y navegación `‹ X de Y ›`.
- **Horas Planta (11 columnas exactas):** aritmética entera sin errores decimales, guardado automático por fila (multi-PC seguro con Realtime), navegación con `Enter`, exportación a Excel oficial con colores RR.HH. e importación desde Excel.
- **Constancias y Certificados:** *De un docente*, *De jornadas* y *Generales* con vista previa A4 en vivo, impresión A4 exacta, descarga `.docx` directa en el navegador e historial web.
- **Editor visual de modelos, membretes, sellos y firmas:** 3 pasos guiados sin código, miniaturas de membretes, extracción automática de encabezado + pie desde un Word `.docx` en el navegador, botones en español para insertar datos en el cursor y vista previa A4 en tiempo real.
- **Listas por año y Libros de asistencia:** feriados nacionales traídos automáticamente desde la API de **ArgentinaDatos** (`/api/feriados/:anio`) + feriados escolares PBA editables como chips, y generación de libros `.docx` (combinado o `.zip` individual) con tachado diagonal nativo de Word.
