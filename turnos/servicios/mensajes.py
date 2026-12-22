"""Los WhatsApp que salen solos: recordatorios para confirmar y avisos de que no atiende."""

import logging
from collections.abc import Iterable
from datetime import datetime, time, timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from turnos.dominio.confirmacion import confirmada_por, es_de_madrugada
from turnos.dominio.fechas import dia_corto
from turnos.mensajeria.base import EnvioFallido, Mensajeria
from turnos.models import Agenda, Jornada, Membresia, Mensaje, Turno
from turnos.servicios.links import link_confirmar

log = logging.getLogger(__name__)

SIRVE_POR = timedelta(minutes=60)
INTENTOS = 5
ENTRE_INTENTOS = timedelta(minutes=1)


def _momentos(j: Jornada) -> list[tuple[str, datetime]]:
    vispera = [("vispera", j.momento(time(h), dias=-1)) for h in (18, 20)]
    if es_de_madrugada(j):
        return vispera
    fila = j.momento(j.hora_fila)
    return [*vispera, ("dia", fila - timedelta(hours=3)), ("dia", fila - timedelta(minutes=90))]


def _falta_confirmar(j: Jornada, para: str) -> bool:
    confirmada = confirmada_por(j, j.confirmaciones())
    return confirmada is None or (para == "dia" and confirmada[0] != "dia")


def _a_quienes(agenda: Agenda) -> list[Membresia]:
    """Al médico no, si lo delegó. Pero si no hay secretaria, alguien tiene que contestar."""
    equipo = list(agenda.membresia_set.select_related("cuenta"))
    if agenda.medico_confirma:
        return equipo
    return [m for m in equipo if m.rol == Membresia.Rol.SECRETARIA] or equipo


def programar_recordatorios(ahora: datetime) -> int:
    hoy = timezone.localdate(ahora)
    nuevos = 0
    jornadas = Jornada.objects.filter(
        fecha__in=(hoy, hoy + timedelta(days=1)), no_atiende_en=None, llego_en=None
    ).select_related("agenda")
    for j in jornadas:
        for para, momento in _momentos(j):
            if not momento <= ahora < momento + SIRVE_POR or not _falta_confirmar(j, para):
                continue
            for m in _a_quienes(j.agenda):
                _, nuevo = Mensaje.objects.get_or_create(
                    clave=f"rec:{j.id}:{m.cuenta_id}:{timezone.localtime(momento):%d%H%M}",
                    defaults={
                        "tipo": "recordatorio",
                        "celular": m.cuenta.celular,
                        "parametros": {"fecha": dia_corto(j.fecha), "link": link_confirmar(j, m.cuenta)},
                        "creado_en": ahora,
                        "vence_en": momento + SIRVE_POR,
                    },
                )
                nuevos += nuevo
    return nuevos


def encolar_no_atiende(jornada: Jornada, turnos: Iterable[Turno], ahora: datetime) -> int:
    """Solo a quienes sacaron turno con su cuenta. A quienes están en la fila les avisa la secretaria."""
    mensajes = [
        Mensaje(
            clave=f"noatiende:{t.id}",
            tipo="no_atiende",
            celular=t.cuenta.celular,
            parametros={"fecha": dia_corto(jornada.fecha)},
            creado_en=ahora,
            vence_en=jornada.momento(time(0), dias=1),
        )
        for t in turnos
        if t.cuenta
    ]
    return len(Mensaje.objects.bulk_create(mensajes, ignore_conflicts=True))


def enviar_pendientes(mensajeria: Mensajeria, ahora: datetime) -> int:
    pendientes = Mensaje.objects.filter(estado=Mensaje.Estado.PENDIENTE)
    pendientes.filter(vence_en__lte=ahora).update(estado=Mensaje.Estado.FALLIDO, error="venció sin salir")
    enviados = 0
    while True:
        with transaction.atomic():
            # Cada mensaje se toma y se suelta solo: si hay dos mensajeros, el otro saltea el que tiene este.
            m = (
                pendientes.filter(Q(intentar_desde=None) | Q(intentar_desde__lte=ahora))
                .select_for_update(skip_locked=True)
                .order_by("id")
                .first()
            )
            if m is None:
                return enviados
            m.intentos += 1
            try:
                mensajeria.enviar(m.tipo, m.celular, m.parametros)
            except EnvioFallido as e:
                m.error = e.detalle[:200]
                if not e.reintentable or m.intentos >= INTENTOS:
                    m.estado = Mensaje.Estado.FALLIDO
                m.intentar_desde = ahora + ENTRE_INTENTOS
                log.warning("No salió el mensaje %s (intento %s): %s", m.id, m.intentos, m.error)
            else:
                m.estado, m.enviado_en, m.error = Mensaje.Estado.ENVIADO, ahora, ""
                enviados += 1
            m.save()
