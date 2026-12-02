# Instrucciones para agentes y bots (Orca, Gugel, Antigravity, etc.)

Este repositorio (`prueba-antigravity`, rama `nanorui86/prueba-antigravity`) es la versión de trabajo de **Base de docentes** (Python 3.13, Flask, SQLite, PyInstaller).

## Regla obligatoria al hacer cambios o correcciones

El usuario prueba la aplicación ejecutando **`dist\BaseDocentes.exe`** (copiándolo a su carpeta de prueba separada). **Editar archivos `.py`, `.html` o `.css` NO se refleja en el `.exe` hasta recompilarlo.**

Por lo tanto, cada vez que hagas una corrección, ajuste visual o función nueva en este repositorio:

1. **Actualizá la versión y el registro de cambios** en `basedocentes/version.py` (`VERSION`, `FECHA_VERSION` y `HISTORIAL_VERSIONES`) y sincronizá `#define AppVersion` en `BaseDocentes.iss` para que la app y el instalador siempre coincidan.
2. **Corré las pruebas** usando el entorno virtual local `.venv`:
   ```powershell
   .venv\Scripts\python -m pytest -q
   ```
   *(Si el cambio fue muy puntual, corré al menos los archivos de test del módulo afectado y no entregues con pruebas rotas).*
3. **Recompilá `dist\BaseDocentes.exe`** SIEMPRE al terminar los cambios:
   ```powershell
   .venv\Scripts\python -m PyInstaller --noconfirm BaseDocentes.spec
   ```
   *(Y si corresponde generar también el instalador para otras PCs, compilá `BaseDocentes.iss` con Inno Setup: `& "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" BaseDocentes.iss`, que genera `dist\Instalar_BaseDocentes.exe`).*
4. **Verificá** que `dist\BaseDocentes.exe` se haya actualizado (fecha y hora recientes) y que `git status -s` no incluya datos personales reales.
5. **Avisale al usuario** en español con la ruta del ejecutable actualizado (`dist\BaseDocentes.exe`) recordándole cerrar la app anterior antes de reemplazar el `.exe` en su carpeta de prueba.

> Nota de PowerShell 5.1: no uses `&&` para encadenar comandos; usá líneas separadas con `if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }`.

## Límites de alcance y privacidad (estrictos)

- **Nunca modificar** el repositorio/carpeta de Claude (`leaffish`), ni `C:\Users\User\Desktop\BaseDocentes prueba`, ni la base real `docentes.db` de Secretaría.
- **Nunca subir ni escribir datos personales reales** (nombres de docentes reales, DNIs, horas reales, archivos `.db`, `.xlsx`, `.pdf` o `.docx` generados con datos reales) en archivos versionados, tests, comentarios ni documentos Markdown. Usar siempre nombres ficticios en tests.
- Mantener 100% compatibilidad hacia atrás con el esquema de `docentes.db` (cualquier columna nueva debe agregarse en `basedocentes/db.py` tanto en `ESQUEMA` como en `_actualizar_esquema()`).
- Toda la interfaz, mensajes de error, comentarios y documentación deben estar en **español claro** para usuarios no técnicos.
