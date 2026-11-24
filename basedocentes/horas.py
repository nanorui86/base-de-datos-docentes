"""Horas planta: lectura de lo que se escribe en cada celda, total por docente y comparación
entre un año y el siguiente. Reemplaza las fórmulas de la planilla de Excel.

Una celda puede tener horas sueltas («6»), sumas («3+6+1»), códigos («C», «P», «LIC»,
«JEFA PR») o mezclas («C+9»). Las horas se suman; los códigos no suman pero se comparan.
Una llamada a nota («12+3*», «*2») no cambia las horas: solo marca que hay una anotación."""
import re
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal

_NUMERO = re.compile(r"^\d+(?:[.,]\d+)?$")
_CODIGO = re.compile(r"^[A-Za-zÁÉÍÓÚÜÑáéíóúüñ.\s]{1,14}$")
_LLAMADA = re.compile(r"^(.*?)\s*\*+\d*\s*$")
_LICENCIA = re.compile(r"\blic", re.IGNORECASE)      # LIC, Lic 1ºD..., licencia


@dataclass
class Celda:
    horas: Decimal = Decimal(0)
    codigos: list[str] = field(default_factory=list)   # tal como se escribieron
    llamadas: bool = False                              # tiene «*» o «*2»
    dudosos: list[str] = field(default_factory=list)   # lo que no se pudo interpretar


def _decimal(texto: str) -> Decimal:
    return Decimal(texto.replace(",", "."))


def leer(valor) -> Celda:
    """Interpreta lo escrito en una celda. Nada se descarta: lo que no es un número ni un
    código reconocible queda en `dudosos` (y también en `codigos`) para que alguien lo revise."""
    c = Celda()
    if valor is None:
        return c
    if isinstance(valor, (int, float, Decimal)) and not isinstance(valor, bool):
        c.horas = Decimal(str(valor))
        return c
    for crudo in str(valor).split("+"):
        t = crudo.strip()
        llamada = _LLAMADA.match(t)
        if llamada:
            c.llamadas, t = True, llamada.group(1).strip()
        if not t or t == "-":
            continue
        if _NUMERO.match(t):
            c.horas += _decimal(t)
        else:
            c.codigos.append(t)
            if not _CODIGO.match(t):
                c.dudosos.append(t)
    return c


def formatear(horas: Decimal) -> str:
    """19 -> «19»; 1.5 -> «1,5»."""
    h = horas.normalize() if horas != 0 else Decimal(0)
    texto = format(h, "f")
    return texto.replace(".", ",")


def _vacio(v) -> bool:
    return v is None or str(v).strip() == ""


def total(celdas: list) -> str:
    """Total de una fila a partir de sus columnas: suma las horas y deja los códigos delante
    («C+9»). Fila sin nada: texto vacío."""
    if all(_vacio(v) for v in celdas):
        return ""
    suma, codigos = Decimal(0), []
    for v in celdas:
        c = leer(v)
        suma += c.horas
        codigos += c.codigos
    if not codigos:
        return formatear(suma)
    unidos = "+".join(codigos)
    return unidos if suma == 0 else f"{unidos}+{formatear(suma)}"


def dudosos(celdas: list) -> list[str]:
    return [d for v in celdas for d in leer(v).dudosos]


@dataclass
class Comparacion:
    horas_antes: Decimal
    horas_ahora: Decimal
    diferencia: Decimal
    texto: str


def comparar(antes, ahora, nota: str = "") -> Comparacion:
    """«Igual», «Sube 8 hs» o «BAJA 6 hs», más «Cambia: +X, -Y» si cambian los códigos
    (cargos, preceptor, licencia...). Si no hay nada en ninguno de los dos años: vacío.
    Quien se quedó sin horas pero tiene la nota «LIC» está de licencia, no de baja."""
    a, b = leer(antes), leer(ahora)
    dif = b.horas - a.horas
    if _vacio(antes) and _vacio(ahora):
        return Comparacion(a.horas, b.horas, dif, "")
    if dif > 0:
        texto = f"Sube {formatear(dif)} hs"
    elif dif < 0 and b.horas == 0 and _LICENCIA.search(nota or ""):
        texto = f"En licencia · antes {formatear(-dif)} hs"
    elif dif < 0:
        texto = f"BAJA {formatear(-dif)} hs"
    else:
        texto = "Igual"
    ca = Counter(x.upper() for x in a.codigos)
    cb = Counter(x.upper() for x in b.codigos)
    cambios = [f"+{x}" for x in sorted((cb - ca).elements())]
    cambios += [f"-{x}" for x in sorted((ca - cb).elements())]
    if cambios:
        texto += " · Cambia: " + ", ".join(cambios)
    return Comparacion(a.horas, b.horas, dif, texto)
