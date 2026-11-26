"""Consulta de feriados nacionales (ArgentinaDatos) y lectura de fechas para el libro."""
import datetime
import json
import re
import urllib.error
import urllib.request

URL_API = "https://api.argentinadatos.com/v1/feriados/{anio}"
USER_AGENT = "Mozilla/5.0 BaseDocentes/1.0"
# Fechas escolares habituales en Provincia de Buenos Aires (Día del Maestro y Día del Estudiante)
ESCOLARES_PBA = [
    (9, 11, "Día del Maestro"),
    (9, 21, "Día del Estudiante"),
]

_CACHE: dict[int, list[dict]] = {}


def obtener_feriados(anio: int, incluir_escolares: bool = True,
                     timeout: float = 6.0) -> list[dict]:
    """Devuelve los feriados del año desde api.argentinadatos.com (con caché en memoria)."""
    if anio not in _CACHE:
        req = urllib.request.Request(
            URL_API.format(anio=anio),
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                datos = json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, ValueError, OSError) as e:
            raise RuntimeError(
                f"No se pudieron consultar los feriados de {anio} en ArgentinaDatos "
                f"(¿hay conexión a internet?). Detalle: {e}"
            ) from None
        if not isinstance(datos, list):
            raise RuntimeError(f"Respuesta inesperada al consultar feriados de {anio}.")
        _CACHE[anio] = [
            {
                "fecha": str(it.get("fecha", "")).strip(),
                "nombre": str(it.get("nombre", "")).strip(),
                "tipo": str(it.get("tipo", "")).strip(),
            }
            for it in datos
            if isinstance(it, dict) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(it.get("fecha", "")))
        ]

    lista = list(_CACHE[anio])
    if incluir_escolares:
        existentes = {it["fecha"] for it in lista}
        for mes, dia, nombre in ESCOLARES_PBA:
            iso = f"{anio:04d}-{mes:02d}-{dia:02d}"
            if iso not in existentes:
                lista.append({"fecha": iso, "nombre": nombre, "tipo": "escolar"})
    lista.sort(key=lambda x: x["fecha"])
    return lista


def parsear_fechas(texto: str, anio: int) -> set[tuple[int, int]]:
    """Lee fechas escritas por el usuario (DD/MM, DD/MM/AAAA o AAAA-MM-DD) separadas por
    comas, punto y coma, espacios o saltos de línea. Devuelve pares (mes, dia) válidos."""
    resultado: set[tuple[int, int]] = set()
    if not texto:
        return resultado
    for token in re.split(r"[,;\s]+", texto.strip()):
        if not token:
            continue
        m_iso = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", token)
        m_dmy = re.fullmatch(r"(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?", token)
        if m_iso:
            y, m, d = int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3))
            if y != anio:
                continue
        elif m_dmy:
            d, m = int(m_dmy.group(1)), int(m_dmy.group(2))
            if m_dmy.group(3):
                y = int(m_dmy.group(3))
                if y < 100:
                    y += 2000
                if y != anio:
                    continue
        else:
            continue
        try:
            datetime.date(anio, m, d)
        except ValueError:
            continue
        resultado.add((m, d))
    return resultado


def formatear_fechas(items: list[dict], omitir_enero: bool = True) -> str:
    """Formatea una lista de feriados como 'DD/MM, DD/MM, ...' para el campo editable."""
    partes = []
    for it in items:
        m = re.fullmatch(r"\d{4}-(\d{2})-(\d{2})", it.get("fecha", ""))
        if not m:
            continue
        mes, dia = int(m.group(1)), int(m.group(2))
        if omitir_enero and mes == 1:
            continue
        etiqueta = f"{dia:02d}/{mes:02d}"
        if etiqueta not in partes:
            partes.append(etiqueta)
    return ", ".join(partes)
