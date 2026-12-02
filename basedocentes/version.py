"""Versión actual de la aplicación y registro de cambios (fuente única de verdad)."""

VERSION = "2.3.0"
FECHA_VERSION = "02/12/2026"

HISTORIAL_VERSIONES = [
    {
        "version": "2.3.0",
        "fecha": "02/12/2026",
        "titulo": "Apertura en Google Chrome y registro de versiones",
        "cambios": [
            "Al ejecutar Base de Docentes ahora se abre automáticamente en Google Chrome; si esa PC no tiene Chrome instalado, usa el navegador predeterminado de Windows sin errores.",
            "Se agregó el número de versión visible al pie de la barra lateral con acceso directo al historial de novedades.",
            "Se incorporó la sección «Versión actual y registro de cambios» en Ayuda y manual, sincronizada con el instalador de Windows.",
        ],
    },
    {
        "version": "2.2.0",
        "fecha": "01/12/2026",
        "titulo": "Fichas docentes: unificar/eliminar duplicados, períodos y filtros",
        "cambios": [
            "Nueva herramienta «¿Ficha duplicada? Unificar o eliminar» para fusionar fichas repetidas en una sola sin perder períodos, jornadas ni filas de Horas planta, o eliminar fichas erróneas de forma segura.",
            "Prevención automática de períodos duplicados al cambiar de estado y botón «Quitar» en 1 clic para corregir duplicados heredados.",
            "El «Historial de períodos» ahora se muestra arriba de «Cambiar estado» para consultarlo sin desplazarse al final de la ficha.",
            "Al abrir fichas desde un filtro (Sin DNI, Fecha pendiente, Sin escuela, Bajas o búsqueda) y volver, el filtro se mantiene activo, con botón «Guardar y volver».",
        ],
    },
    {
        "version": "2.1.0",
        "fecha": "01/12/2026",
        "titulo": "Centro único de Constancias, membretes editables y formato visual",
        "cambios": [
            "Nuevo centro único «Constancias» con 3 pestañas: De jornadas (masivas), De un docente (laboral) y Generales / Familias, con vista previa A4 en vivo e historial reutilizable.",
            "«Plantillas y firmas» pasó a Configuración con gestión de «Membretes y encabezados» editables (subida por imagen PNG/JPG o archivo Word .docx) sincronizados con todas las vistas previas.",
            "Editor de formato y posición vertical (tipografía, tamaño, interlineado, alineación, bajada debajo del membrete y estilos negrita/cursiva/subrayado) más ajuste rápido opcional al emitir.",
            "Botón «Deshacer» integrado en los formularios de emisión de constancias laborales y generales.",
        ],
    },
    {
        "version": "2.0.0",
        "fecha": "26/11/2026",
        "titulo": "Diseño cálido, mejoras en Horas planta y libros combinados",
        "cambios": [
            "Nueva interfaz en tema claro cálido con selector de apariencia (Cálido, Sistema y Oscuro) en la barra lateral.",
            "Mejoras en «Horas planta»: navegación a años anteriores, paneles inferiores reorganizados y gestión más clara de filas sin ficha.",
            "Editor visual de plantillas en español sin código, libros de asistencia combinados y selector de calendario.",
        ],
    },
]
