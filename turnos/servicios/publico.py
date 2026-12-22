"""Lo que se puede mostrar sin ingresar: estados, números y lugares. Nunca un nombre."""

from dataclasses import dataclass, field
from datetime import datetime

from django.utils import timezone

from turnos.dominio.confirmacion import confirmada_por, estado_publico
from turnos.dominio.fechas import DIAS, MESES, dia_corto, dia_largo
from turnos.models import Agenda, Jornada, Turno
from turnos.servicios.turnos import Disponibles, activos, disponibles, personas_antes

FECHAS_A_LA_VISTA = 8


@dataclass
class Lugar:
    """Dónde está parada una persona en la fila."""

    numero: int
    titulo: str
    detalle: str = ""
    aviso: bool = False
    toca: bool = False


@dataclass
class Dia:
    jornada: Jornada
    nombre: str
    semana: str
    mes: str
    detalle: str
    se_puede_sacar: bool = False
    lugares: list[Lugar] = field(default_factory=list)

    @property
    def tengo(self) -> str:
        return decir_numeros(self.lugares)


@dataclass
class Hoy:
    clase: str
    titulo: str
    detalle: str = ""
    jornada: Jornada | None = None
    llamar: bool = False
    adentro: int = 0
    llegada: str = ""
    lugares: list[Lugar] = field(default_factory=list)
    abierto: bool = False
    por_la_app: str = ""

    @property
    def tengo(self) -> str:
        return decir_numeros(self.lugares)


@dataclass
class VistaAgenda:
    agenda: Agenda
    hoy: Hoy
    dias: list[Dia]


def _hora(momento: datetime) -> str:
    return f"{timezone.localtime(momento):%H:%M}"


def contar(n: int, uno: str, varios: str) -> str:
    return f"{n} {uno if n == 1 else varios}"


def quedan_turnos(n: int) -> str:
    return f"Queda{'n' if n > 1 else ''} {contar(n, 'turno', 'turnos')}"


def decir_numeros(lugares: list[Lugar]) -> str:
    """Los de este navegador que siguen en pie: "Sos el 3", o "Tenés el 3 y el 6" si son de la familia."""
    numeros = [f"el {x.numero}" for x in lugares if not x.aviso]
    if len(numeros) < 2:
        return f"Sos {numeros[0]}" if numeros else ""
    return f"Tenés {', '.join(numeros[:-1])} y {numeros[-1]}"


def lugar_de(turno: Turno, jornada: Jornada, numero_recordado: int | None = None) -> Lugar:
    if turno.cancelado_en:
        if turno.motivo == Turno.Motivo.NO_ATIENDE:
            return Lugar(turno.numero, "Tu turno se canceló", "El médico no atiende ese día.", aviso=True)
        return Lugar(turno.numero, "Tu turno se canceló", aviso=True)
    numero, actual = turno.numero, jornada.numero_actual
    anterior = numero_recordado or turno.numero_anterior
    cambio = anterior not in (None, numero)
    titulo = f"Ahora sos el {numero}" if cambio else f"Sos el {numero}"
    if actual == numero:
        lugar = Lugar(numero, "Te toca a vos", f"Sos el {numero}. Pasá.", toca=True)
    elif actual > numero:
        lugar = Lugar(numero, "Tu número ya pasó", "Avisale a la secretaria que estás.", aviso=True)
    else:
        antes = personas_antes(turno)
        hay_alguien = actual > 0 and activos(jornada.id).filter(cupo__numero=actual).exists()
        if antes == 0:
            detalle = "Sos el próximo" if actual else "Sos el primero"
        elif antes == 1 and hay_alguien:
            detalle = "Sos el próximo"
        else:
            detalle = f"Falta{'n' if antes > 1 else ''} {antes}"
        lugar = Lugar(numero, titulo, detalle)
    if cambio:
        lugar.detalle = f"Tu número cambió. {lugar.detalle}".strip()
    return lugar


def _hoy(jornada: Jornada | None, mios: list[Lugar], ahora: datetime) -> Hoy:
    if jornada is None:
        return Hoy("sin_dia", "Hoy no es día de atención")
    confirmaciones = jornada.confirmaciones()
    estado = estado_publico(jornada, confirmaciones, ahora)
    hoy = Hoy(estado, "", jornada=jornada, adentro=jornada.numero_actual, lugares=mios)
    if estado == "no_atiende":
        hoy.titulo = "Hoy ya no atiende más" if jornada.llego_en else "Hoy no atiende"
        hoy.detalle = f"Avisó a las {_hora(jornada.no_atiende_en)}"
        hoy.adentro = 0
        return hoy
    hoy.abierto = True
    # Solo si la secretaria ofreció los números que sobran: por sí sola, la app cierra el día anterior.
    if quedan := disponibles(jornada, ahora).app:
        hoy.por_la_app = f"{quedan_turnos(quedan)} por la app para hoy"
    confirmada = confirmada_por(jornada, confirmaciones)
    if estado == "confirmado":
        hoy.titulo = "Hoy atiende"
        if jornada.llego_en:
            hoy.detalle = f"Llegó a las {_hora(jornada.llego_en)}"
        else:
            hoy.detalle = f"Confirmado a las {_hora(confirmada[1])}"
            hoy.llegada = f"El médico todavía no llegó. Empieza a las {jornada.hora_inicio:%H:%M}."
    elif estado == "confirmado_vispera":
        hoy.titulo, hoy.detalle = "Anoche dijo que atiende", "Falta que confirme hoy"
    elif estado == "sin_confirmar":
        hoy.titulo, hoy.detalle = "Todavía no confirmó", "Mirá de nuevo antes de salir de tu casa"
    else:
        hoy.titulo, hoy.llamar = "Hoy no confirmó. Llamá antes de ir", True
    return hoy


def _dia(jornada: Jornada, mios: list[Lugar], ahora: datetime) -> Dia:
    lugares: Disponibles = disponibles(jornada, ahora)
    abre, fecha = timezone.localtime(jornada.abre_app), jornada.fecha
    if jornada.no_atiende_en:
        detalle = "No atiende ese día"
    elif not jornada.cupo_set.filter(canal="app").exists():
        detalle = f"Solo por fila, desde las {jornada.hora_fila:%H:%M}"
    elif ahora < jornada.abre_app:
        detalle = f"Se puede sacar desde el {dia_corto(abre.date())}"
    elif ahora >= jornada.cierra_app:
        detalle = f"La app ya cerró. Quedan {lugares.fila} por fila"
        if lugares.fila == 0:
            detalle = "La app ya cerró y no quedan lugares"
        elif lugares.fila == 1:
            detalle = "La app ya cerró. Queda 1 por fila"
    elif lugares.app:
        detalle = f"{quedan_turnos(lugares.app)} por la app"
    else:
        detalle = f"No quedan turnos por la app. Fila desde las {jornada.hora_fila:%H:%M}"
    return Dia(
        jornada,
        dia_largo(fecha),
        DIAS[fecha.weekday()],
        MESES[fecha.month - 1],
        detalle,
        se_puede_sacar=lugares.app > 0,
        lugares=mios,
    )


def ver_agenda(agenda: Agenda, mios: list[tuple[Turno, int | None]], ahora: datetime) -> VistaAgenda:
    """`mios` son los turnos que este navegador recuerda, con el número que se le había dicho."""
    fecha = timezone.localdate(ahora)
    jornadas = list(agenda.jornada_set.filter(fecha__gte=fecha).order_by("fecha")[: FECHAS_A_LA_VISTA + 1])
    por_jornada: dict[int, list[Lugar]] = {}
    for turno, recordado in mios:
        jornada = next((j for j in jornadas if j.id == turno.jornada_id), None)
        if jornada:
            por_jornada.setdefault(jornada.id, []).append(lugar_de(turno, jornada, recordado))
    de_hoy = next((j for j in jornadas if j.fecha == fecha), None)
    siguientes = [j for j in jornadas if j.fecha > fecha][:FECHAS_A_LA_VISTA]
    return VistaAgenda(
        agenda,
        _hoy(de_hoy, por_jornada.get(de_hoy.id, []) if de_hoy else [], ahora),
        [_dia(j, por_jornada.get(j.id, []), ahora) for j in siguientes],
    )
