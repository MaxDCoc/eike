import pytest

from turnos.dominio.identidad import normalizar_celular, normalizar_dni
from turnos.errores import ErrorDeNegocio


@pytest.mark.parametrize(
    "texto",
    [
        "3777 15-400123",
        "03777 15 400123",
        "3777400123",
        "+54 9 3777 400123",
        "543777400123",
        "+5493777400123",
        "(03777) 15-40-0123",
        "9 3777 400123",
    ],
)
def test_mismo_celular(texto):
    assert normalizar_celular(texto) == "+5493777400123"


def test_celular_de_otro_lado_del_pais():
    assert normalizar_celular("11 5555-1234") == "+5491155551234"
    assert normalizar_celular("011 15 5555-1234") == "+5491155551234"


@pytest.mark.parametrize("texto", ["", "400123", "abc", "+1 212 555 0100", "15400123", "3777 40012345678"])
def test_celular_invalido(texto):
    with pytest.raises(ErrorDeNegocio) as e:
        normalizar_celular(texto)
    assert e.value.codigo == "celular_invalido"


@pytest.mark.parametrize("texto", ["12.345.678", " 12345678 ", "12 345 678", "012345678"])
def test_dni(texto):
    assert normalizar_dni(texto) == "12345678"


def test_dni_de_siete():
    assert normalizar_dni("6.543.210") == "6543210"


@pytest.mark.parametrize("texto", ["", "123", "1234567a", "DNI", "123456789", "١٢٣٤٥٦٧٨", "00000000"])
def test_dni_invalido(texto):
    with pytest.raises(ErrorDeNegocio) as e:
        normalizar_dni(texto)
    assert e.value.codigo == "dni_invalido"
