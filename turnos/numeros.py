"""Los números que este navegador recuerda, para mostrar "Sos el 6" sin ingresar. Nunca lleva nombres."""

from datetime import time, timedelta

from django.conf import settings
from django.core import signing

from turnos.models import Turno, en_argentina

COOKIE = "mis_numeros"
SAL = "eike.mis-numeros"
MAXIMO = 10


def _leer(request) -> dict[int, int]:
    try:
        return {int(id_): int(n) for id_, n in signing.loads(request.COOKIES.get(COOKIE, ""), salt=SAL)}
    except (signing.BadSignature, ValueError, TypeError):
        return {}


def recordados(request) -> list[tuple[Turno, int]]:
    guardados = _leer(request)
    if not guardados:
        return []
    turnos = Turno.objects.filter(pk__in=guardados).select_related("cupo", "jornada").order_by("cupo__numero")
    return [(t, guardados[t.id]) for t in turnos]


def _guardar(response, turnos: list[tuple[Turno, int]]) -> None:
    if not turnos:
        response.delete_cookie(COOKIE, samesite="Lax")
        return
    hasta = max(t.jornada.fecha for t, _ in turnos)
    response.set_cookie(
        COOKIE,
        signing.dumps([[t.id, n] for t, n in turnos], salt=SAL, compress=True),
        expires=en_argentina(hasta + timedelta(days=1), time(0)),
        httponly=True,
        samesite="Lax",
        secure=not settings.EN_DESARROLLO,
    )


def recordar_numero(request, response, turno: Turno) -> None:
    otros = [(t, n) for t, n in recordados(request) if t.id != turno.id]
    _guardar(response, [*otros[-(MAXIMO - 1) :], (turno, turno.numero)])


def olvidar_numeros(request, response, cuenta_id: int | None = None) -> None:
    """Los de esa cuenta, o todos."""
    quedan = [(t, n) for t, n in recordados(request) if cuenta_id and t.cuenta_id != cuenta_id]
    _guardar(response, quedan)
