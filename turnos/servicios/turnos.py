"""Dar, cancelar y hacer pasar turnos.

Toda función que escribe bloquea primero la jornada y recién después busca lugar en otra consulta:
así dos pedidos simultáneos nunca ven el mismo lugar libre.
"""

from datetime import datetime, timedelta
from hmac import compare_digest
from typing import NamedTuple
from uuid import UUID

from django.db import transaction
from django.db.models import Q, QuerySet
from django.utils import timezone

from turnos.errores import ErrorDeNegocio
from turnos.models import Cuenta, Cupo, Jornada, Turno
from turnos.servicios.jornadas import bloquear, codigo_nuevo

# Si la lista no se vio en este rato, el consultorio está sin internet y podría estar dando ese número.
LISTA_VISTA_HACE = timedelta(seconds=30)


class Disponibles(NamedTuple):
    fila: int
    app: int


def limpiar_nombre(nombre: str) -> str:
    visible = "".join(c for c in nombre if c.isprintable() or c.isspace())
    limpio = " ".join(visible.split())[:80].strip()
    if not limpio:
        raise ErrorDeNegocio("falta_nombre", "Escribí un nombre.")
    return limpio


def activos(jornada_id: int) -> QuerySet[Turno]:
    return Turno.objects.filter(jornada_id=jornada_id, cancelado_en__isnull=True).select_related("cupo")


def libres(jornada: Jornada) -> QuerySet[Cupo]:
    """Lugares sin dar que todavía no pasaron, de cualquier canal."""
    ocupados = activos(jornada.id).values("cupo_id")
    cupos = jornada.cupo_set.filter(numero__gt=jornada.numero_actual).exclude(canal=Cupo.Canal.BAJA)
    return cupos.exclude(pk__in=ocupados)


def libres_fila(jornada: Jornada, ahora: datetime) -> QuerySet[Cupo]:
    cupos = libres(jornada)
    return cupos if ahora >= jornada.cierra_app else cupos.filter(canal=Cupo.Canal.FILA)


def entro_la_ultima(jornada: Jornada) -> bool:
    """Ya no espera nadie: el médico está por irse y no conviene que alguien salga de su casa."""
    n = jornada.numero_actual
    return n > 0 and not activos(jornada.id).filter(cupo__numero__gt=n).exists()


def disponibles(jornada: Jornada, ahora: datetime) -> Disponibles:
    if jornada.no_atiende_en:
        return Disponibles(0, 0)
    app_abierta = jornada.abre_app <= ahora < jornada.cierra_app and not entro_la_ultima(jornada)
    return Disponibles(
        fila=libres_fila(jornada, ahora).count(),
        app=libres(jornada).filter(canal=Cupo.Canal.APP).count() if app_abierta else 0,
    )


def _abierta(jornada_id: int) -> Jornada:
    jornada = bloquear(jornada_id)
    if jornada.no_atiende_en:
        raise ErrorDeNegocio("no_atiende", "El médico no atiende ese día.")
    return jornada


def _repetido(jornada: Jornada, clave_envio: UUID, cuenta: Cuenta | None) -> Turno | None:
    turno = Turno.objects.select_related("cupo").filter(clave_envio=clave_envio).first()
    if turno and (turno.jornada_id != jornada.id or turno.cuenta_id != (cuenta.id if cuenta else None)):
        raise ErrorDeNegocio("envio_repetido", "Volvé a abrir la página y probá de nuevo.")
    return turno


def _un_turno_por_persona(jornada: Jornada, cuenta: Cuenta) -> None:
    if activos(jornada.id).filter(cuenta=cuenta).exists():
        raise ErrorDeNegocio("ya_tiene_turno", f"{cuenta.nombre_corto} ya tiene turno para ese día.")


def _dar(jornada, cupo, origen, nombre, clave_envio, ahora, cuenta=None) -> Turno:
    return Turno.objects.create(
        jornada=jornada,
        cupo=cupo,
        origen=origen,
        cuenta=cuenta,
        nombre=nombre,
        clave_envio=clave_envio,
        creado_en=ahora,
    )


def anotar_en_fila(jornada_id: int, nombre: str, clave_envio: UUID, ahora: datetime) -> Turno:
    nombre = limpiar_nombre(nombre)
    with transaction.atomic():
        jornada = _abierta(jornada_id)
        if turno := _repetido(jornada, clave_envio, None):
            return turno
        cupo = libres_fila(jornada, ahora).first()
        if cupo is None:
            raise ErrorDeNegocio("sin_lugar", "No quedan números para hoy.")
        return _dar(jornada, cupo, Turno.Origen.FILA, nombre, clave_envio, ahora)


def tomar_por_app(jornada_id: int, cuenta: Cuenta, clave_envio: UUID, ahora: datetime) -> Turno:
    with transaction.atomic():
        jornada = _abierta(jornada_id)
        if turno := _repetido(jornada, clave_envio, cuenta):
            return turno
        _un_turno_por_persona(jornada, cuenta)
        if ahora < jornada.abre_app:
            abre = timezone.localtime(jornada.abre_app)
            raise ErrorDeNegocio("app_todavia_no_abre", f"Se puede sacar desde el {abre:%d/%m}.")
        if ahora >= jornada.cierra_app:
            raise ErrorDeNegocio(
                "app_cerrada", "La app ya cerró para ese día. Quedan los números de la fila."
            )
        if entro_la_ultima(jornada):
            raise ErrorDeNegocio(
                "por_terminar", "La app ya no da turnos para hoy: la atención está por terminar."
            )
        cupo = libres(jornada).filter(canal=Cupo.Canal.APP).first()
        if cupo is None:
            raise ErrorDeNegocio(
                "sin_cupos_app", "Se terminaron los turnos de la app para ese día. Quedan los de la fila."
            )
        return _dar(jornada, cupo, Turno.Origen.APP, cuenta.nombre, clave_envio, ahora, cuenta)


def anotar_en_mostrador(
    jornada_id: int, cuenta: Cuenta, codigo: str, clave_envio: UUID, ahora: datetime
) -> Turno:
    with transaction.atomic():
        jornada = _abierta(jornada_id)
        if turno := _repetido(jornada, clave_envio, cuenta):
            return turno
        if timezone.localdate(ahora) != jornada.fecha:
            raise ErrorDeNegocio("solo_en_el_dia", "El código sirve solo el día de atención.")
        if jornada.lista_vista_en is None or ahora - jornada.lista_vista_en > LISTA_VISTA_HACE:
            raise ErrorDeNegocio(
                "consultorio_sin_internet", "El consultorio está sin internet. Anotate con la secretaria."
            )
        _un_turno_por_persona(jornada, cuenta)
        if not compare_digest(codigo.strip().encode(), jornada.codigo_mostrador.encode()):
            raise ErrorDeNegocio(
                "codigo_incorrecto", "Ese código no es. Miralo de nuevo en la pantalla del consultorio."
            )
        cupo = libres_fila(jornada, ahora).first()
        if cupo is None:
            raise ErrorDeNegocio("sin_lugar", "No quedan números para hoy. Hablá con la secretaria.")
        jornada.codigo_mostrador = codigo_nuevo(jornada.codigo_mostrador)
        jornada.save(update_fields=["codigo_mostrador"])
        return _dar(jornada, cupo, Turno.Origen.MOSTRADOR, cuenta.nombre, clave_envio, ahora, cuenta)


def cancelar(turno_id: int, ahora: datetime, motivo: str) -> None:
    jornada_id = Turno.objects.values_list("jornada_id", flat=True).get(pk=turno_id)
    with transaction.atomic():
        bloquear(jornada_id)
        Turno.objects.filter(pk=turno_id, cancelado_en__isnull=True).update(cancelado_en=ahora, motivo=motivo)


def mover(jornada: Jornada, numero: int, momento: datetime) -> None:
    """Deja `numero` adentro. El primero del día marca que el médico llegó."""
    jornada.numero_actual = numero
    jornada.ultimo_movimiento = momento
    if numero == 0:
        jornada.llego_en = None
    elif jornada.llego_en is None:
        jornada.llego_en = momento
    jornada.save(update_fields=["numero_actual", "ultimo_movimiento", "llego_en"])


def siguiente(jornada_id: int, ahora: datetime) -> int:
    with transaction.atomic():
        jornada = _abierta(jornada_id)
        proximo = (
            activos(jornada.id)
            .filter(cupo__numero__gt=jornada.numero_actual)
            .order_by("cupo__numero")
            .first()
        )
        if proximo is None:
            raise ErrorDeNegocio("no_hay_mas", "No hay más anotados.")
        mover(jornada, proximo.numero, ahora)
        return jornada.numero_actual


def volver(jornada_id: int, ahora: datetime) -> int:
    with transaction.atomic():
        jornada = _abierta(jornada_id)
        previo = (
            activos(jornada.id)
            .filter(cupo__numero__lt=jornada.numero_actual)
            .order_by("-cupo__numero")
            .first()
        )
        mover(jornada, previo.numero if previo else 0, ahora)
        return jornada.numero_actual


def personas_antes(turno: Turno) -> int:
    """Cuántos faltan hasta que entre, contando a quien está adentro."""
    actual = Jornada.objects.values_list("numero_actual", flat=True).get(pk=turno.jornada_id)
    return (
        activos(turno.jornada_id)
        .filter(Q(cupo__numero__gte=actual) & Q(cupo__numero__lt=turno.numero))
        .count()
    )
