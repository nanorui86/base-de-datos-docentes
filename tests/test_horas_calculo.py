"""Horas planta: cómo se leen las celdas, cómo se totaliza y cómo se compara un año con otro."""
from decimal import Decimal

import pytest

from basedocentes import horas


# ---------- leer una celda ----------
@pytest.mark.parametrize("texto, hs, codigos", [
    ("3+6+1", "10", []),
    ("C+9", "9", ["C"]),
    ("P+4,5", "4.5", ["P"]),
    ("JEFA PR+3", "3", ["JEFA PR"]),
    ("C+C", "0", ["C", "C"]),
    ("10+T", "10", ["T"]),
    ("6+1,5+1,5", "9", []),
    ("-", "0", []),
    ("", "0", []),
    (None, "0", []),
    (4.5, "4.5", []),
    (19, "19", []),
    ("  3 + 6 ", "9", []),
])
def test_leer_celda(texto, hs, codigos):
    c = horas.leer(texto)
    assert c.horas == Decimal(hs) and c.codigos == codigos and not c.dudosos


def test_la_llamada_con_asterisco_cuenta_las_horas():
    c = horas.leer("12+3*")
    assert c.horas == 15 and c.llamadas and not c.dudosos
    assert horas.leer("3*2").horas == 3          # llamada numerada
    assert horas.leer("*").horas == 0 and horas.leer("*").llamadas


@pytest.mark.parametrize("texto", ["3hs", "1ºD", "6 hs libres", "LIC 1D y 3C hoy mas largo"])
def test_lo_que_no_se_entiende_se_marca_como_dudoso(texto):
    assert horas.leer(texto).dudosos


# ---------- total de una fila ----------
@pytest.mark.parametrize("celdas, esperado", [
    ([3, 3, 3, "-", "3+6+1"], "19"),
    ([3, 6, None, None, "C"], "C+9"),
    ([None, None, None, None, None], ""),
    (["P", None, None, None, None], "P"),
    (["12+3", 6, 4.5, None, 0.5], "26"),
    ([None, None, "9+6", None, 7], "22"),
    ([None, None, None, None, 1.5], "1,5"),
    ([None, 4, "-", None, "JEFA PR+3"], "JEFA PR+7"),
    (["-", "-", None, None, None], "0"),
])
def test_total_de_la_fila(celdas, esperado):
    assert horas.total(celdas) == esperado


# ---------- comparar un año con otro ----------
@pytest.mark.parametrize("antes, ahora, texto", [
    ("19", "19", "Igual"),
    ("12+3*", "12", "BAJA 3 hs"),                      # la fórmula vieja decía «Igual»
    ("P+1,5", "JEFA PR+3", "Sube 1,5 hs · Cambia: +JEFA PR, -P"),
    ("6", "BIBLIO+6", "Igual · Cambia: +BIBLIO"),
    ("-", "P", "Igual · Cambia: +P"),
    ("", "", ""),
    ("C+C", "C", "Igual · Cambia: -C"),
    ("", "9", "Sube 9 hs"),
    ("9", "", "BAJA 9 hs"),
    ("28", "22", "BAJA 6 hs"),
    ("c+9", "C+9", "Igual"),                           # mayúsculas no cuentan
    ("0,1+0,2", "0,3", "Igual"),                       # sin errores de coma flotante
])
def test_comparar(antes, ahora, texto):
    assert horas.comparar(antes, ahora).texto == texto


def test_comparar_da_las_horas_de_cada_lado():
    c = horas.comparar("12+3*", "12")
    assert (c.horas_antes, c.horas_ahora, c.diferencia) == (15, 12, -3)


def test_formato_de_horas_con_coma():
    assert horas.formatear(Decimal("1.5")) == "1,5"
    assert horas.formatear(Decimal("19")) == "19"
    assert horas.formatear(Decimal("19.0")) == "19"
