"""Cuántos lugares hay en un día y cómo se reparten entre la fila y la app.

Se puede cambiar aunque el día ya tenga turnos: a quien ya sacó, su número no se le toca.
"""

from dataclasses import dataclass
from datetime import datetime, time, timedelta

from django.db import transaction
from django.utils import timezone

from turnos.dominio.lugares import numeros_app
from turnos.errores import ErrorDeNegocio
from turnos.models import Cupo, Jornada, Turno, en_argentina
from turnos.servicios.jornadas import bloquear, validar_cupos
from turnos.servicios.turnos import activos


@dataclass(frozen=True)
class Reparto:
    total: int
    dados_fila: int
    dados_app: int
    libres_fila: int
    libres_app: int

    @property
    def app(self) -> int:
        """Los de la app: los que ya se sacaron más los que se ofrecen ahora."""
        return self.dados_app + self.libres_app

    @property
    def dados(self) -> int:
        return self.dados_fila + self.dados_app


def reparto(jornada: Jornada, ahora: datetime) -> Reparto:
    dados = dict(activos(jornada.id).values_list("cupo_id", "origen"))
    cupos = list(jornada.cupo_set.exclude(canal=Cupo.Canal.BAJA))
    libres = [c for c in cupos if c.id not in dados and c.numero > jornada.numero_actual]
    app_abierta = ahora < jornada.cierra_app
    libres_app = sum(app_abierta and c.canal == Cupo.Canal.APP for c in libres)
    dados_app = sum(origen == Turno.Origen.APP for origen in dados.values())
    return Reparto(
        total=len(cupos),
        dados_fila=len(dados) - dados_app,
        dados_app=dados_app,
        libres_fila=len(libres) - libres_app,
        libres_app=libres_app,
    )


def _ajustar_total(jornada: Jornada, total: int, dados: dict) -> None:
    """Agrega números al final o saca los últimos que nadie tiene.

    Los que se sacan no se borran: puede haber un turno cancelado que los nombre.
    """
    todos = list(jornada.cupo_set.order_by("numero"))
    usados = [c for c in todos if c.canal != Cupo.Canal.BAJA]
    faltan = total - len(usados)
    if faltan > 0:
        vuelven = [c for c in todos if c.canal == Cupo.Canal.BAJA and c.numero > jornada.numero_actual]
        vuelven = vuelven[:faltan]
        Cupo.objects.filter(pk__in=[c.pk for c in vuelven]).update(canal=Cupo.Canal.FILA)
        desde = max((c.numero for c in todos), default=0) + 1
        Cupo.objects.bulk_create(
            Cupo(jornada=jornada, numero=n, canal=Cupo.Canal.FILA)
            for n in range(desde, desde + faltan - len(vuelven))
        )
    elif faltan < 0:
        se_pueden = [c for c in usados if c.id not in dados]
        if len(se_pueden) < -faltan:
            n = len(dados)
            raise ErrorDeNegocio(
                "ya_dados",
                f"Ya hay {n} turno{'s' if n != 1 else ''} dado{'s' if n != 1 else ''}: "
                "no puede atender a menos.",
            )
        salen = [c.pk for c in se_pueden[faltan:]]
        Cupo.objects.filter(pk__in=salen).update(canal=Cupo.Canal.BAJA)


def _cuales_a_la_app(jornada: Jornada, cuantos: int, libres: list[Cupo], es_hoy: bool, nuevo: bool, ahora):
    if nuevo:
        en_orden = numeros_app(len(libres), cuantos)
        return {c.pk for i, c in enumerate(libres, start=1) if i in en_orden}
    if es_hoy:
        # Los últimos: quien ya está parado en la fila no pierde su lugar por alguien que está en su casa.
        return {c.pk for c in libres[len(libres) - cuantos :]}
    abierta = ahora < jornada.cierra_app
    siguen = [c for c in libres if abierta and c.canal == Cupo.Canal.APP][:cuantos]
    otros = [c for c in libres if c not in siguen]
    return {c.pk for c in siguen + otros[len(otros) - (cuantos - len(siguen)) :]}


def cambiar_cupos(jornada_id: int, total: int, app: int, ahora: datetime) -> Reparto:
    """Deja el día con `total` lugares, `app` de ellos para la app contando los que ya se sacaron.

    Si la app ya había cerrado y se le dan números, vuelve a abrir hasta que se los saquen.
    """
    with transaction.atomic():
        jornada = bloquear(jornada_id)
        hoy = timezone.localdate(ahora)
        if jornada.fecha < hoy:
            raise ErrorDeNegocio("dia_pasado", "Ese día ya pasó.")
        if jornada.no_atiende_en:
            raise ErrorDeNegocio("no_atiende", "El médico no atiende ese día.")
        es_hoy = jornada.fecha == hoy
        # El mismo día la secretaria ve cuánta gente hay en la fila: puede ofrecer todos los que sobran.
        validar_cupos(jornada.agenda, total, app, con_minimo=not es_hoy)
        dados = dict(activos(jornada.id).values_list("cupo_id", "origen"))
        _ajustar_total(jornada, total, dados)
        dados_app = sum(origen == Turno.Origen.APP for origen in dados.values())
        if app < dados_app:
            raise ErrorDeNegocio(
                "ya_dados_app",
                f"Por la app ya hay {dados_app} turno{'s' if dados_app != 1 else ''} "
                f"dado{'s' if dados_app != 1 else ''}: no puede haber menos.",
            )
        cupos = list(jornada.cupo_set.exclude(canal=Cupo.Canal.BAJA).order_by("numero"))
        libres = [c for c in cupos if c.id not in dados and c.numero > jornada.numero_actual]
        cuantos = app - dados_app
        if cuantos > len(libres):
            quedan = f"Quedan {len(libres)} números libres" if len(libres) > 1 else "Queda 1 número libre"
            raise ErrorDeNegocio(
                "no_alcanzan",
                f"{quedan}: no se pueden ofrecer {cuantos} por la app."
                if libres
                else "No quedan números libres para ofrecer por la app.",
            )
        nuevo = not dados and jornada.numero_actual == 0 and not es_hoy
        a_la_app = _cuales_a_la_app(jornada, cuantos, libres, es_hoy, nuevo, ahora)
        for c in cupos:
            de_la_app = c.pk in a_la_app or dados.get(c.id) == Turno.Origen.APP
            c.canal = Cupo.Canal.APP if de_la_app else Cupo.Canal.FILA
        Cupo.objects.bulk_update(cupos, ["canal"])
        _abrir_o_cerrar_la_app(jornada, cuantos, ahora)
        return reparto(jornada, ahora)


def _abrir_o_cerrar_la_app(jornada: Jornada, cuantos: int, ahora: datetime) -> None:
    cierre_de_siempre = jornada.momento(jornada.agenda.cierre_app_hora, dias=-1)
    if cuantos and ahora >= jornada.cierra_app:
        jornada.cierra_app = en_argentina(jornada.fecha + timedelta(days=1), time(0))
    elif not cuantos and cierre_de_siempre <= ahora < jornada.cierra_app:
        jornada.cierra_app = ahora
    else:
        return
    jornada.save(update_fields=["cierra_app"])


def ofrecer_en_la_app(jornada_id: int, cuantos: int, ahora: datetime) -> Reparto:
    """De los números que quedan, `cuantos` se ofrecen en la app y los demás son de la fila."""
    with transaction.atomic():
        r = reparto(bloquear(jornada_id), ahora)
        return cambiar_cupos(jornada_id, r.total, r.dados_app + cuantos, ahora)
