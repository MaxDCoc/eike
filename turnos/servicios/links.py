"""El link que le llega al médico y a la secretaria para confirmar con un toque, sin ingresar."""

from datetime import datetime

from django.conf import settings
from django.core import signing
from django.utils import timezone

from turnos.models import Cuenta, Jornada, Membresia

SAL = "eike.confirmar"


def link_confirmar(jornada: Jornada, cuenta: Cuenta) -> str:
    token = signing.dumps([jornada.id, cuenta.id, cuenta.version], salt=SAL)
    return f"{settings.SITIO}/confirmar/{token}"


def leer_link(token: str, ahora: datetime) -> tuple[Jornada, Membresia] | None:
    """Sirve hasta que termina el día, para ese solo día y mientras la persona siga en el equipo."""
    try:
        jornada_id, cuenta_id, version = signing.loads(token, salt=SAL)
    except (signing.BadSignature, ValueError, TypeError):
        return None
    jornada = Jornada.objects.select_related("agenda__consultorio").filter(pk=jornada_id).first()
    if jornada is None or timezone.localdate(ahora) > jornada.fecha:
        return None
    membresia = (
        Membresia.objects.select_related("cuenta")
        .filter(agenda_id=jornada.agenda_id, cuenta_id=cuenta_id, cuenta__version=version)
        .first()
    )
    return (jornada, membresia) if membresia else None
