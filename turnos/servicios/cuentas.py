"""Cuidar y borrar los datos de las personas."""

from datetime import datetime, timedelta

from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from turnos.models import CodigoErrado, Cuenta, IntentoIngreso, Mensaje, OperacionAplicada, Turno

DIAS_CON_NOMBRE = 30


def cambiar_celular(cuenta: Cuenta, celular: str) -> None:
    """Cierra las sesiones y anula los links: el celular viejo puede ser ahora de otra persona."""
    if cuenta.celular != celular:
        cuenta.celular = celular
        cuenta.version += 1


@transaction.atomic
def borrar_cuenta(cuenta: Cuenta, ahora: datetime) -> None:
    """Se van la persona y su nombre. Los números que ya pasaron quedan, sin saber de quién eran."""
    turnos = Turno.objects.filter(cuenta=cuenta)
    hoy = timezone.localdate(ahora)
    por_venir = Q(jornada__fecha__gt=hoy) | Q(
        jornada__fecha=hoy, cupo__numero__gt=F("jornada__numero_actual")
    )
    turnos.filter(por_venir, cancelado_en=None).update(cancelado_en=ahora, motivo=Turno.Motivo.PACIENTE)
    turnos.update(nombre="", cuenta=None)
    IntentoIngreso.objects.filter(dni=cuenta.dni).delete()
    # Un celular puede ser de varios de la familia: los mensajes se van con la última cuenta.
    if not Cuenta.objects.filter(celular=cuenta.celular).exclude(pk=cuenta.pk).exists():
        Mensaje.objects.filter(celular=cuenta.celular).delete()
    cuenta.delete()


def borrar_datos_viejos(ahora: datetime) -> None:
    hoy = timezone.localdate(ahora)
    hace_un_dia = ahora - timedelta(days=1)
    vencidos = {"jornada__fecha__lt": hoy - timedelta(days=DIAS_CON_NOMBRE)}
    Turno.objects.filter(**vencidos).exclude(nombre="", cuenta=None).update(nombre="", cuenta=None)
    OperacionAplicada.objects.filter(**vencidos).delete()
    Mensaje.objects.filter(creado_en__lt=ahora - timedelta(days=DIAS_CON_NOMBRE)).delete()
    IntentoIngreso.objects.filter(creado_en__lt=hace_un_dia).delete()
    CodigoErrado.objects.filter(creado_en__lt=hace_un_dia).delete()
