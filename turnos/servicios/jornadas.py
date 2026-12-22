import secrets
from collections.abc import Iterable
from datetime import date, datetime, time, timedelta

from django.db import transaction
from django.utils import timezone

from turnos.dominio.confirmacion import ronda_de
from turnos.dominio.lugares import numeros_app
from turnos.errores import ErrorDeNegocio
from turnos.models import Agenda, Confirmacion, Cuenta, Cupo, Jornada, Turno, en_argentina
from turnos.servicios.mensajes import encolar_no_atiende

CUPOS_MAXIMOS = 60


def codigo_nuevo(anterior: str = "") -> str:
    while (codigo := f"{secrets.randbelow(10_000):04d}") == anterior:
        pass
    return codigo


def bloquear(jornada_id: int) -> Jornada:
    """Toda escritura pasa por acá: dos pedidos a la vez sobre el mismo día se atienden de a uno."""
    return Jornada.objects.select_for_update().get(pk=jornada_id)


def _correr(hora: time, minutos: int) -> time:
    total = hora.hour * 60 + hora.minute + minutos
    total = min(max(total, 0), 23 * 60 + 59)
    return time(total // 60, total % 60)


def validar_cupos(agenda: Agenda, total: int, app: int, con_minimo: bool = True) -> None:
    if not 1 <= total <= CUPOS_MAXIMOS or app < 0:
        raise ErrorDeNegocio("cupos_invalidos", f"Los cupos van de 1 a {CUPOS_MAXIMOS}.")
    minimo = agenda.minimo_para_la_fila(total)
    if con_minimo and total - app < minimo:
        raise ErrorDeNegocio(
            "minimo_fila",
            f"Tienen que quedar al menos {minimo} para la fila: con {total} cupos, "
            f"la app puede tener hasta {max(total - minimo, 0)}.",
        )


def crear_jornada(
    agenda: Agenda,
    fecha: date,
    *,
    hora_inicio: time | None = None,
    cupos_total: int | None = None,
    cupos_app: int | None = None,
) -> Jornada:
    total = agenda.cupos_total if cupos_total is None else cupos_total
    app = agenda.cupos_app if cupos_app is None else cupos_app
    inicio = hora_inicio or agenda.hora_inicio
    validar_cupos(agenda, total, app)
    corrido = (inicio.hour * 60 + inicio.minute) - (agenda.hora_inicio.hour * 60 + agenda.hora_inicio.minute)
    with transaction.atomic():
        jornada, nueva = Jornada.objects.get_or_create(
            agenda=agenda,
            fecha=fecha,
            defaults={
                "hora_fila": _correr(agenda.hora_fila, corrido),
                "hora_anotan": _correr(agenda.hora_anotan, corrido),
                "hora_inicio": inicio,
                "abre_app": en_argentina(fecha - timedelta(days=agenda.apertura_app_dias), time(0)),
                "cierra_app": en_argentina(fecha - timedelta(days=1), agenda.cierre_app_hora),
                "codigo_mostrador": codigo_nuevo(),
            },
        )
        if not nueva:
            raise ErrorDeNegocio("fecha_repetida", f"El {fecha:%d/%m} ya estaba marcado.")
        de_la_app = numeros_app(total, app)
        Cupo.objects.bulk_create(
            Cupo(jornada=jornada, numero=n, canal="app" if n in de_la_app else "fila")
            for n in range(1, total + 1)
        )
    return jornada


def crear_jornadas(agenda: Agenda, fechas: Iterable[date], **opciones) -> list[Jornada]:
    """Todas o ninguna."""
    with transaction.atomic():
        return [crear_jornada(agenda, f, **opciones) for f in sorted(set(fechas))]


def por_que_no_se_borra(jornada: Jornada, ahora: datetime) -> ErrorDeNegocio | None:
    """Borrar es para un día marcado por error. Si alguien cuenta con ese día, se avisa que no atiende."""
    if jornada.fecha <= timezone.localdate(ahora):
        return ErrorDeNegocio(
            "ya_empezo", "Ese día ya empezó y no se puede borrar. Si no va a atender, marcá que no atiende."
        )
    if jornada.turno_set.filter(cancelado_en__isnull=True).exists():
        return ErrorDeNegocio(
            "tiene_turnos", "Ese día ya tiene turnos dados. Si no va a atender, marcá que no atiende."
        )
    if jornada.turno_set.filter(motivo=Turno.Motivo.NO_ATIENDE).exists():
        return ErrorDeNegocio(
            "tiene_avisos",
            "Ese día queda en el calendario para que quienes tenían turno vean que no atiende.",
        )
    return None


def borrar_jornada(jornada_id: int, ahora: datetime) -> None:
    with transaction.atomic():
        jornada = bloquear(jornada_id)
        if motivo := por_que_no_se_borra(jornada, ahora):
            raise motivo
        jornada.turno_set.all().delete()
        jornada.delete()


def responder(jornada_id: int, cuenta: Cuenta | None, respuesta: str, ahora: datetime) -> None:
    """Guarda si el médico atiende. Si no atiende, cancela a quienes todavía esperan."""
    if respuesta not in Confirmacion.Respuesta.values:
        raise ErrorDeNegocio("respuesta_invalida", "Elegí una de las respuestas.")
    with transaction.atomic():
        jornada = bloquear(jornada_id)
        if timezone.localdate(ahora) > jornada.fecha:
            raise ErrorDeNegocio("dia_pasado", "Ese día ya pasó.")
        if jornada.no_atiende_en:
            if respuesta == "no_atiende":
                return
            raise ErrorDeNegocio(
                "ya_no_atiende", "Ya se avisó que ese día no atiende y se cancelaron los turnos."
            )
        ronda = ronda_de(jornada, ahora)
        if ronda is None and respuesta != "no_atiende":
            raise ErrorDeNegocio("todavia_no", "Se confirma desde el día anterior.")
        Confirmacion.objects.create(
            jornada=jornada, cuenta=cuenta, ronda=ronda or "", respuesta=respuesta, creada_en=ahora
        )
        if respuesta == "no_atiende":
            jornada.no_atiende_en = ahora
            jornada.save(update_fields=["no_atiende_en"])
            cancelados = Turno.objects.filter(
                jornada=jornada, cancelado_en__isnull=True, cupo__numero__gt=jornada.numero_actual
            )
            encolar_no_atiende(jornada, cancelados.select_related("cuenta"), ahora)
            cancelados.update(cancelado_en=ahora, motivo=Turno.Motivo.NO_ATIENDE)
