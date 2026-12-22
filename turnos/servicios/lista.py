"""La lista del día vista desde el equipo de la secretaria.

El equipo anota aunque no haya internet y manda después lo que hizo. Acá se aplica en orden, sin
repetir nada y respetando los números que ya le dijo a la gente.
"""

from dataclasses import dataclass, replace
from datetime import datetime, time, timedelta
from uuid import UUID

from django.db import transaction
from django.db.models import Count, Max, Q
from django.utils import timezone

from turnos.dominio.confirmacion import (
    PREGUNTA_POR_MANANA,
    confirmada_por,
    estado_publico,
    lista_habilitada,
)
from turnos.errores import ErrorDeNegocio
from turnos.models import Agenda, Cupo, Jornada, OperacionAplicada, Turno, en_argentina
from turnos.servicios.cupos import reparto
from turnos.servicios.jornadas import CUPOS_MAXIMOS, bloquear
from turnos.servicios.turnos import activos, entro_la_ultima, libres_fila, limpiar_nombre, mover


@dataclass(frozen=True)
class Operacion:
    id: UUID
    tipo: str
    hecha_en: datetime
    numero: int | None = None
    nombre: str = ""
    turno_id: str = ""


@dataclass(frozen=True)
class Resultado:
    id: str
    estado: str
    numero: int | None = None
    turno_id: int | None = None


def _estado_turno(numero: int, actual: int) -> str:
    return "paso" if numero < actual else "adentro" if numero == actual else "espera"


def _por_confirmar(agenda: Agenda, ahora: datetime) -> str | None:
    """Mañana, si falta decir si atiende y es momento de preguntarle.

    Es decir, a la tarde o apenas entra la última persona: después el médico se va.
    """
    hoy = timezone.localdate(ahora)
    manana = agenda.jornada_set.filter(fecha=hoy + timedelta(days=1), no_atiende_en=None).first()
    if manana is None or confirmada_por(manana, manana.confirmaciones()):
        return None
    if timezone.localtime(ahora).time() < PREGUNTA_POR_MANANA:
        del_dia = agenda.jornada_set.filter(fecha=hoy).first()
        if del_dia is None or not entro_la_ultima(del_dia):
            return None
    return manana.fecha.isoformat()


def foto_sin_jornada(agenda: Agenda, ahora: datetime) -> dict:
    hoy = timezone.localdate(ahora)
    dias = (
        Jornada.objects.filter(agenda=agenda, fecha__gte=hoy, no_atiende_en=None)
        .annotate(dados=Count("turno", filter=Q(turno__cancelado_en=None)))
        .order_by("fecha")[:8]
    )
    return {
        "jornada_id": None,
        "agenda_id": agenda.id,
        "medico": agenda.medico_nombre,
        "ahora": timezone.localtime(ahora).isoformat(),
        "fecha": hoy.isoformat(),
        "dias": [{"fecha": d.fecha.isoformat(), "turnos": d.dados} for d in dias],
        "medico_confirma": agenda.al_medico_se_le_pregunta(),
        "por_confirmar": _por_confirmar(agenda, ahora),
    }


def foto(jornada: Jornada, ahora: datetime, equipo: UUID | None = None) -> dict:
    confirmaciones = jornada.confirmaciones()
    habilitada = lista_habilitada(jornada, confirmaciones, ahora)
    es_hoy = timezone.localdate(ahora) == jornada.fecha
    la_lleva = equipo is not None and jornada.equipo_lista == equipo
    if la_lleva and es_hoy:
        Jornada.objects.filter(pk=jornada.pk).update(lista_vista_en=ahora)
    datos = foto_sin_jornada(jornada.agenda, ahora) | {
        "jornada_id": jornada.id,
        "fecha": jornada.fecha.isoformat(),
        "hora_anotan": f"{jornada.hora_anotan:%H:%M}",
        "hora_inicio": f"{jornada.hora_inicio:%H:%M}",
        # Sin contestar si atiende, la pantalla pregunta. Los turnos viajan igual: si justo se corta
        # internet, la secretaria tiene que poder anotar.
        "habilitada": habilitada,
        "estado": estado_publico(jornada, confirmaciones, ahora),
        "numero_actual": jornada.numero_actual,
        "llego_en": jornada.llego_en and timezone.localtime(jornada.llego_en).isoformat(),
        "lleva": "este" if la_lleva else "otro" if jornada.equipo_lista else "nadie",
        "codigo_mostrador": "",
        "turnos": [
            {
                "id": str(t.id),
                "clave": str(t.clave_envio),
                "numero": t.numero,
                "nombre": t.nombre,
                "origen": t.origen,
                "estado": _estado_turno(t.numero, jornada.numero_actual),
            }
            for t in activos(jornada.id).order_by("cupo__numero")
        ],
        "libres_fila": [],
        # Para sumar a alguien al final, y para que la lista muestre cuántos se están ofreciendo en la app.
        "ultimo": jornada.cupo_set.exclude(canal=Cupo.Canal.BAJA).aggregate(n=Max("numero"))["n"] or 0,
        "libres_app": 0,
    }
    if not jornada.no_atiende_en:
        datos["libres_fila"] = list(libres_fila(jornada, ahora).values_list("numero", flat=True))
        datos["libres_app"] = reparto(jornada, ahora).libres_app
        if habilitada and la_lleva and es_hoy:
            datos["codigo_mostrador"] = jornada.codigo_mostrador
    return datos


def tomar_lista(jornada_id: int, equipo: UUID, forzar: bool, ahora: datetime) -> None:
    with transaction.atomic():
        jornada = bloquear(jornada_id)
        if timezone.localdate(ahora) != jornada.fecha:
            raise ErrorDeNegocio("no_es_hoy", "Solo se lleva la lista de hoy.")
        if jornada.equipo_lista not in (None, equipo) and not forzar:
            raise ErrorDeNegocio("lista_en_otro_equipo", "La lista está abierta en otro equipo.")
        jornada.equipo_lista = equipo
        jornada.lista_vista_en = ahora
        jornada.save(update_fields=["equipo_lista", "lista_vista_en"])


def _otro_lugar(jornada: Jornada, ahora: datetime, ya_dichos: set[int]) -> Cupo:
    """El siguiente libre y, si no queda, uno más al final: a esa persona ya se le dijo que tiene turno.

    `ya_dichos` son los números de los demás que vienen en el mismo envío. Si se usara uno de esos, un
    solo choque correría a toda la fila.
    """
    if cupo := libres_fila(jornada, ahora).exclude(numero__in=ya_dichos).first():
        return cupo
    return Cupo.objects.create(
        jornada=jornada, numero=max(ultimo_numero(jornada), *ya_dichos, 0) + 1, canal=Cupo.Canal.FILA
    )


def ultimo_numero(jornada: Jornada) -> int:
    return jornada.cupo_set.aggregate(n=Max("numero"))["n"] or 0


def _pedido(jornada: Jornada, numero: int) -> Cupo | None:
    """El lugar con el número que la secretaria ya le dijo a la persona.

    Si no está, es uno que ella sumó al final, o uno que se sacó mientras no había internet: se crea.
    """
    if cupo := jornada.cupo_set.filter(numero=numero).first():
        if cupo.canal == Cupo.Canal.BAJA:
            cupo.canal = Cupo.Canal.FILA
            cupo.save(update_fields=["canal"])
        return cupo
    if 1 <= numero <= ultimo_numero(jornada) + CUPOS_MAXIMOS:
        return Cupo.objects.create(jornada=jornada, numero=numero, canal=Cupo.Canal.FILA)
    return None


def _anotar(jornada: Jornada, op: Operacion, ahora: datetime, ya_dichos: set[int]) -> Resultado:
    nombre = limpiar_nombre(op.nombre)
    pedido = _pedido(jornada, op.numero)
    estado, cambio = "ok", {}
    if jornada.no_atiende_en:
        cupo = pedido or _otro_lugar(jornada, ahora, ya_dichos)
        estado = "dia_cancelado"
        cambio = {"cancelado_en": ahora, "motivo": Turno.Motivo.NO_ATIENDE}
    else:
        ocupa = activos(jornada.id).filter(cupo=pedido).first() if pedido else None
        if pedido is None or (ocupa and ocupa.origen != Turno.Origen.MOSTRADOR):
            cupo = _otro_lugar(jornada, ahora, ya_dichos)
            estado = "cambio_numero"
        else:
            cupo = pedido
            if ocupa:
                ocupa.numero_anterior = ocupa.numero
                ocupa.cupo = _otro_lugar(jornada, ahora, ya_dichos)
                ocupa.save(update_fields=["cupo", "numero_anterior"])
    turno = Turno.objects.create(
        jornada=jornada,
        cupo=cupo,
        origen=Turno.Origen.FILA,
        nombre=nombre,
        clave_envio=op.id,
        creado_en=op.hecha_en,
        **cambio,
    )
    return Resultado(str(op.id), estado, cupo.numero, turno.id)


def _pasar_a(jornada: Jornada, op: Operacion, equipo: UUID) -> Resultado:
    if op.numero != 0 and not jornada.cupo_set.filter(numero=op.numero).exists():
        return Resultado(str(op.id), "rechazada")
    es_viejo = (
        jornada.equipo_lista != equipo
        and jornada.ultimo_movimiento is not None
        and op.hecha_en <= jornada.ultimo_movimiento
    )
    if not es_viejo:
        mover(jornada, op.numero, op.hecha_en)
    return Resultado(str(op.id), "ok", jornada.numero_actual)


def _cancelar(jornada: Jornada, op: Operacion, ahora: datetime) -> Resultado:
    turnos = Turno.objects.filter(jornada=jornada)
    if op.turno_id.isdecimal() and len(op.turno_id) < 19:
        turno = turnos.filter(pk=int(op.turno_id)).first()
    else:
        try:
            turno = turnos.filter(clave_envio=UUID(op.turno_id)).first()
        except ValueError:
            turno = None
    if turno is None:
        return Resultado(str(op.id), "rechazada")
    if turno.cancelado_en is None:
        turno.cancelado_en = ahora
        turno.motivo = Turno.Motivo.SECRETARIA
        turno.save(update_fields=["cancelado_en", "motivo"])
    return Resultado(str(op.id), "ok", turno_id=turno.id)


def aplicar(jornada_id: int, equipo: UUID, operaciones: list[Operacion], ahora: datetime) -> list[Resultado]:
    resultados = []
    with transaction.atomic():
        jornada = bloquear(jornada_id)
        inicio_del_dia = en_argentina(jornada.fecha, time(0))
        ya = OperacionAplicada.objects.filter(jornada=jornada).in_bulk([op.id for op in operaciones])
        ya_dichos = {op.numero for op in operaciones if op.tipo == "anotar" and op.id not in ya}
        # Hasta dónde hizo pasar este equipo: esos ya entraron aunque otro equipo no los haya visto.
        entraron = max((op.numero for op in operaciones if op.tipo == "pasar_a"), default=0)
        for op in operaciones:
            if guardada := ya.get(op.id):
                resultados.append(Resultado(**guardada.resultado))
                continue
            hecha_en = min(max(op.hecha_en, inicio_del_dia), ahora)
            op = Operacion(op.id, op.tipo, hecha_en, op.numero, op.nombre, op.turno_id)
            try:
                if op.tipo == "anotar":
                    r = _anotar(jornada, op, ahora, ya_dichos)
                    if r.estado == "ok" and entraron < r.numero <= jornada.numero_actual:
                        r = replace(r, estado="ya_paso")
                elif op.tipo == "pasar_a":
                    r = _pasar_a(jornada, op, equipo)
                else:
                    r = _cancelar(jornada, op, ahora)
            except ErrorDeNegocio:
                r = Resultado(str(op.id), "rechazada")
            ya[op.id] = OperacionAplicada.objects.create(
                id=op.id, jornada=jornada, resultado=vars(r), aplicada_en=ahora
            )
            resultados.append(r)
        if jornada.equipo_lista == equipo:
            jornada.lista_vista_en = ahora
            jornada.save(update_fields=["lista_vista_en"])
    return resultados
