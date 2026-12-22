from datetime import date, timedelta

DIAS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
MESES = (
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
)


def dia_corto(fecha: date) -> str:
    return f"{DIAS[fecha.weekday()]} {fecha.day}"


def dia_largo(fecha: date) -> str:
    return f"{dia_corto(fecha)} de {MESES[fecha.month - 1]}"


def dia_relativo(fecha: date, hoy: date) -> str:
    if fecha == hoy:
        return "hoy"
    if fecha == hoy + timedelta(days=1):
        return "mañana"
    return f"el {dia_corto(fecha)}"
