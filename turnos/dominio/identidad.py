"""DNI y celular en un solo formato, los escriba como los escriba la gente."""

import re

import phonenumbers

from turnos.errores import ErrorDeNegocio


def normalizar_dni(texto: str) -> str:
    limpio = re.sub(r"[.\s-]", "", texto).lstrip("0")
    if not re.fullmatch(r"[0-9]{7,8}", limpio):
        raise ErrorDeNegocio("dni_invalido", "Revisá el DNI: son 7 u 8 números.")
    return limpio


def normalizar_celular(texto: str) -> str:
    """Devuelve +549 y los 10 números, que es como lo usa WhatsApp."""
    invalido = ErrorDeNegocio(
        "celular_invalido", "Revisá el celular. Va con el código de área: 3777 400123, por ejemplo."
    )
    if not re.fullmatch(r"[0-9+()\s.-]{8,25}", texto.strip()):
        raise invalido
    try:
        numero = phonenumbers.parse(texto, "AR")
    except phonenumbers.NumberParseException:
        raise invalido from None
    nacional = str(numero.national_number)
    if numero.country_code != 54:
        raise invalido
    if len(nacional) == 10:
        numero.national_number = int(f"9{nacional}")
    if len(str(numero.national_number)) != 11 or not phonenumbers.is_valid_number(numero):
        raise invalido
    return phonenumbers.format_number(numero, phonenumbers.PhoneNumberFormat.E164)


def mostrar_celular(celular: str) -> str:
    """+5493777400123 se lee 3777 400123."""
    nacional = celular.removeprefix("+549")
    area = 2 if nacional.startswith("11") else 4 if nacional.startswith("3777") else 3
    return f"{nacional[:area]} {nacional[area:]}"
