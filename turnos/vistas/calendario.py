"""Días y cupos: qué días se atiende, a cuánta gente y cuántos por la app. Lo lleva la secretaria."""

import calendar
import re
from datetime import date, time, timedelta

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from turnos import reloj
from turnos.dominio.confirmacion import ronda_de
from turnos.dominio.fechas import MESES, dia_largo
from turnos.errores import ErrorDeNegocio
from turnos.models import Jornada, Membresia
from turnos.servicios.cupos import cambiar_cupos, reparto
from turnos.servicios.jornadas import CUPOS_MAXIMOS, borrar_jornada, crear_jornadas, por_que_no_se_borra
from turnos.servicios.turnos import activos
from turnos.sesion import con_rol
from turnos.vistas.pregunta import armar_pregunta

HASTA = timedelta(days=366)


def _leer_mes(valor: str, hoy: date) -> date:
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}", valor or ""):
        try:
            mes = date.fromisoformat(f"{valor}-01")
        except ValueError:
            return hoy.replace(day=1)
        if abs(mes.year - hoy.year) <= 3:
            return mes
    return hoy.replace(day=1)


def _leer_fecha(valor: str) -> date | None:
    try:
        return date.fromisoformat(valor)
    except (ValueError, TypeError):
        return None


def _leer_formulario(post, hoy: date) -> tuple[list[date], dict]:
    fechas = [f for f in map(_leer_fecha, post.getlist("fechas")) if f]
    if not fechas:
        raise ErrorDeNegocio("sin_fechas", "Elegí al menos un día en el calendario.")
    if min(fechas) < hoy:
        raise ErrorDeNegocio("dia_pasado", "Ese día ya pasó.")
    if max(fechas) > hoy + HASTA:
        raise ErrorDeNegocio("muy_lejos", "Elegí días de acá a un año.")
    try:
        hora = time.fromisoformat(post.get("hora_inicio", ""))
    except ValueError:
        raise ErrorDeNegocio("hora_invalida", "Revisá la hora en que empieza.") from None
    total, app = _leer_cupos(post, "cupos_total", "cupos_app")
    return fechas, {"hora_inicio": hora, "cupos_total": total, "cupos_app": app}


def _leer_cupos(post, *campos: str) -> list[int]:
    cupos = [post.get(c, "") for c in campos]
    if not all(re.fullmatch(r"[0-9]{1,3}", c) for c in cupos):
        raise ErrorDeNegocio("cupos_invalidos", "Revisá los cupos: van en números.")
    return [int(c) for c in cupos]


def _semanas(mes: date, jornadas: dict, elegidas: list[str], ahora) -> list[list[dict | None]]:
    hoy = timezone.localdate(ahora)
    semanas = []
    for semana in calendar.Calendar().monthdatescalendar(mes.year, mes.month):
        fila = []
        for d in semana:
            j = jornadas.get(d)
            fila.append(
                None
                if d.month != mes.month
                else {
                    "fecha": d,
                    "nombre": dia_largo(d),
                    "jornada": j,
                    "dados": getattr(j, "dados", 0),
                    "pasado": d < hoy,
                    "hoy": d == hoy,
                    "elegido": d.isoformat() in elegidas,
                }
            )
        semanas.append(fila)
    return semanas


def ruta_del_dia(jornada: Jornada) -> str:
    ruta = reverse("calendario", args=[jornada.agenda_id])
    return f"{ruta}?mes={jornada.fecha:%Y-%m}&dia={jornada.fecha.isoformat()}"


def _detalle(jornada: Jornada, ahora, escrito: dict) -> dict:
    """El día que se tocó en el calendario, con sus cupos listos para cambiar."""
    hoy, r = timezone.localdate(ahora), reparto(jornada, ahora)
    es_hoy = jornada.fecha == hoy
    abierto = jornada.fecha >= hoy and not jornada.no_atiende_en
    se_confirma = abierto and ronda_de(jornada, ahora) is not None
    return {
        "jornada": jornada,
        "dia": dia_largo(jornada.fecha).capitalize(),
        "reparto": r,
        "total": escrito.get("total", r.total),
        "app": escrito.get("app", r.app),
        "minimo_total": max(r.dados, 1),
        "maximo": CUPOS_MAXIMOS,
        "es_hoy": es_hoy,
        "p": armar_pregunta(jornada, ahora, Membresia.Rol.SECRETARIA) if se_confirma else None,
        "la_app_cerro": ahora >= jornada.cierra_app,
        "se_cambia": abierto,
        "se_borra": por_que_no_se_borra(jornada, ahora) is None,
        "se_avisa": abierto,
    }


def _pantalla(request, agenda, mes: date, dia: date | None, **datos):
    ahora = reloj.ahora()
    siguiente = (mes + timedelta(days=32)).replace(day=1)
    jornadas = {j.fecha: j for j in agenda.jornada_set.filter(fecha__gte=mes, fecha__lt=siguiente)}
    for j in jornadas.values():
        j.dados = activos(j.id).count()
    detalle = jornadas.get(dia)
    valores = {
        "hora_inicio": f"{agenda.hora_inicio:%H:%M}",
        "cupos_total": agenda.cupos_total,
        "cupos_app": agenda.cupos_app,
    }
    datos = {
        "agenda": agenda,
        "hay_medico": agenda.membresia_set.filter(rol=Membresia.Rol.MEDICO).exists(),
        "titulo_mes": f"{MESES[mes.month - 1].capitalize()} de {mes.year}",
        "mes": f"{mes:%Y-%m}",
        "anterior": f"{mes - timedelta(days=1):%Y-%m}",
        "siguiente": f"{siguiente:%Y-%m}",
        "semanas": _semanas(mes, jornadas, datos.get("elegidas", []), ahora),
        "valores": valores,
        "maximo": CUPOS_MAXIMOS,
        "detalle": detalle and _detalle(detalle, ahora, datos.get("escrito", {})),
    } | datos
    return render(request, "turnos/calendario.html", datos)


@never_cache
@require_http_methods(["GET", "POST"])
@con_rol("secretaria")
def calendario(request, agenda_id):
    agenda, hoy = request.agenda, timezone.localdate(reloj.ahora())
    mes = _leer_mes(request.GET.get("mes"), hoy)
    dia = _leer_fecha(request.GET.get("dia"))
    if request.method == "GET":
        return _pantalla(request, agenda, mes, dia)
    try:
        fechas, opciones = _leer_formulario(request.POST, hoy)
        n = len(crear_jornadas(agenda, fechas, **opciones))
    except ErrorDeNegocio as e:
        campos = ("hora_inicio", "cupos_total", "cupos_app")
        valores = {k: request.POST.get(k, "")[:10] for k in campos}
        elegidas = request.POST.getlist("fechas")
        return _pantalla(request, agenda, mes, dia, error=e.mensaje, valores=valores, elegidas=elegidas)
    messages.success(request, "1 día marcado" if n == 1 else f"{n} días marcados")
    return redirect(f"{request.path}?mes={mes:%Y-%m}")


@require_POST
@con_rol("secretaria")
def cupos(request, jornada_id):
    jornada = get_object_or_404(Jornada, pk=jornada_id)
    try:
        total, app = _leer_cupos(request.POST, "total", "app")
        r = cambiar_cupos(jornada_id, total, app, reloj.ahora())
    except ErrorDeNegocio as e:
        escrito = {k: request.POST.get(k, "")[:10] for k in ("total", "app")}
        mes = jornada.fecha.replace(day=1)
        return _pantalla(request, request.agenda, mes, jornada.fecha, error_cupos=e.mensaje, escrito=escrito)
    messages.success(request, f"Cupos guardados: {r.total - r.app} para la fila y {r.app} para la app")
    return redirect(ruta_del_dia(jornada))


@require_POST
@con_rol("secretaria")
def quien_confirma(request, agenda_id):
    """Para el médico que no quiere saber nada con el celular: de todo se encarga la secretaria."""
    agenda = request.agenda
    agenda.medico_confirma = request.POST.get("medico") == "1"
    agenda.save(update_fields=["medico_confirma"])
    messages.success(
        request,
        "También se le pregunta al médico"
        if agenda.medico_confirma
        else "Listo: al médico no le llega nada más",
    )
    return redirect(reverse("calendario", args=[agenda.id]))


@require_POST
@con_rol("secretaria")
def borrar(request, jornada_id):
    jornada = get_object_or_404(Jornada, pk=jornada_id)
    try:
        borrar_jornada(jornada_id, reloj.ahora())
    except ErrorDeNegocio as e:
        messages.error(request, e.mensaje)
        return redirect(ruta_del_dia(jornada))
    messages.success(request, f"Borraste el {dia_largo(jornada.fecha)}")
    return redirect(ruta_del_dia(jornada).split("&")[0])
