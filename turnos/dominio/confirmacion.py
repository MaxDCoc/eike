"""Hasta cuándo se puede confirmar, y qué se le muestra a la gente mientras tanto."""

from collections.abc import Sequence
from datetime import datetime, time, timedelta
from typing import Literal

from django.utils import timezone

from turnos.models import Confirmacion, Jornada

Estado = Literal["no_atiende", "confirmado", "confirmado_vispera", "sin_confirmar", "no_confirmo"]

MADRUGADA = time(9)
VALE_NO_SE = timedelta(minutes=15)
PREGUNTA_POR_MANANA = time(18)


def es_de_madrugada(j: Jornada) -> bool:
    """Con fila tan temprano nadie puede confirmar esa mañana: alcanza con la noche anterior."""
    return j.hora_fila < MADRUGADA


def hora_limite(j: Jornada) -> datetime:
    if es_de_madrugada(j):
        return j.momento(time(21), dias=-1)
    return j.momento(j.hora_fila) - timedelta(hours=1)


def ronda_de(j: Jornada, ahora: datetime) -> Literal["vispera", "mismo_dia"] | None:
    hoy = timezone.localdate(ahora)
    if hoy == j.fecha:
        return "mismo_dia"
    if hoy == j.fecha - timedelta(days=1):
        return "vispera"
    return None


def confirmada_por(
    j: Jornada, confirmaciones: Sequence[Confirmacion]
) -> tuple[Literal["dia", "vispera"], datetime] | None:
    """Quién manda: que el médico ya haya llegado, o la última respuesta."""
    if j.llego_en:
        return "dia", j.llego_en
    ultima = confirmaciones[-1] if confirmaciones else None
    if ultima is None or ultima.respuesta != "atiende":
        return None
    alcanza = ultima.ronda == "mismo_dia" or es_de_madrugada(j)
    return ("dia" if alcanza else "vispera"), ultima.creada_en


def estado_publico(j: Jornada, confirmaciones: Sequence[Confirmacion], ahora: datetime) -> Estado:
    if j.no_atiende_en:
        return "no_atiende"
    confirmada = confirmada_por(j, confirmaciones)
    if confirmada and confirmada[0] == "dia":
        return "confirmado"
    if ahora >= hora_limite(j):
        return "no_confirmo"
    return "confirmado_vispera" if confirmada else "sin_confirmar"


def lista_habilitada(j: Jornada, confirmaciones: Sequence[Confirmacion], ahora: datetime) -> bool:
    if ronda_de(j, ahora) != "mismo_dia" or j.no_atiende_en:
        return True
    confirmada = confirmada_por(j, confirmaciones)
    if confirmada and confirmada[0] == "dia":
        return True
    ultima = confirmaciones[-1] if confirmaciones else None
    return bool(
        ultima
        and ultima.respuesta == "no_se"
        and ultima.ronda == "mismo_dia"
        and ahora < ultima.creada_en + VALE_NO_SE
    )
