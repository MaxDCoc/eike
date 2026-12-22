from datetime import time

from django.contrib import messages
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from turnos import reloj
from turnos.dominio.confirmacion import confirmada_por, ronda_de
from turnos.dominio.fechas import dia_largo, dia_relativo
from turnos.errores import ErrorDeNegocio
from turnos.models import Jornada, Membresia
from turnos.servicios.jornadas import responder
from turnos.servicios.links import leer_link
from turnos.servicios.publico import contar
from turnos.servicios.turnos import activos
from turnos.sesion import con_rol
from turnos.vistas.calendario import ruta_del_dia

PREGUNTA_POR_MANANA = time(18)
DIAS_A_LA_VISTA = 8


# --- Mi día ---


def _pregunta(jornada: Jornada, ahora, rol: str) -> dict:
    """Qué hay que preguntar sobre ese día, o qué se contestó."""
    hoy = timezone.localdate(ahora)
    confirmada = confirmada_por(jornada, jornada.confirmaciones())
    es_hoy = jornada.fecha == hoy
    contestado = confirmada is not None and (not es_hoy or confirmada[0] == "dia")
    cuando = dia_relativo(jornada.fecha, hoy)
    es_medico, nombre = rol == Membresia.Rol.MEDICO, jornada.agenda.medico_nombre
    return {
        "jornada": jornada,
        "dia": dia_largo(jornada.fecha),
        "cuando": cuando,
        "pregunta": f"¿Atendés {cuando}?" if es_medico else f"¿{nombre} atiende {cuando}?",
        "respuesta": "Dijiste que atendés" if es_medico else "Dijiste que atiende",
        "si": "Sí, atiendo" if es_medico else "Sí, atiende",
        "no": "No atiendo" if es_medico else "No atiende",
        "contestado": contestado,
        "a_las": timezone.localtime(confirmada[1]) if confirmada else None,
        "anoche": confirmada is not None and not contestado,
        "llego": jornada.llego_en is not None,
        "no_atiende": jornada.no_atiende_en is not None,
        "dados": activos(jornada.id).count(),
    }


def _toca_preguntar(jornada: Jornada, del_dia: Jornada | None, ahora) -> bool:
    """Por hoy siempre. Por mañana, recién a la tarde, para no mezclar las dos preguntas."""
    ronda = ronda_de(jornada, ahora)
    if ronda == "vispera":
        return del_dia is None or timezone.localtime(ahora).time() >= PREGUNTA_POR_MANANA
    return ronda is not None


def _seguro(request, jornada: Jornada, rol: str, accion: str, volver: str):
    """No atender cancela turnos: se confirma en una pantalla aparte que dice cuántos."""
    turnos = activos(jornada.id).filter(cupo__numero__gt=jornada.numero_actual)
    n, con_cuenta = turnos.count(), turnos.filter(cuenta__isnull=False).count()
    datos = {
        "titulo": "¿Seguro que no atendés" if rol == Membresia.Rol.MEDICO else "¿Seguro que no atiende",
        "cuando": dia_relativo(jornada.fecha, timezone.localdate(reloj.ahora())),
        "cancela": f"Se cancela{'n' if n != 1 else ''} {contar(n, 'turno', 'turnos')}" if n else "",
        "avisa": con_cuenta,
        "accion": accion,
        "volver": volver,
    }
    return render(request, "turnos/no_atiende.html", datos)


def _contestar(request, jornada: Jornada, cuenta, rol: str, volver: str):
    respuesta = request.POST.get("respuesta")
    if respuesta == "no_atiende" and request.POST.get("seguro") != "1" and not jornada.no_atiende_en:
        return _seguro(request, jornada, rol, request.path, volver)
    try:
        responder(jornada.id, cuenta, respuesta, reloj.ahora())
    except ErrorDeNegocio as e:
        messages.error(request, e.mensaje)
    return redirect(volver)


@never_cache
@require_GET
@con_rol("medico")
def hoy(request, agenda_id):
    ahora = reloj.ahora()
    fecha = timezone.localdate(ahora)
    proximas = list(
        Jornada.objects.filter(agenda=request.agenda, fecha__gte=fecha)
        .select_related("agenda")
        .order_by("fecha")[: DIAS_A_LA_VISTA + 1]
    )
    del_dia = proximas[0] if proximas and proximas[0].fecha == fecha else None
    datos = {
        "agenda": request.agenda,
        "ahora": ahora,
        "del_dia": del_dia,
        "preguntas": [
            _pregunta(j, ahora, request.rol) for j in proximas if _toca_preguntar(j, del_dia, ahora)
        ],
        "proximas": [
            {"jornada": j, "dia": dia_largo(j.fecha), "dados": activos(j.id).count()}
            for j in proximas
            if j != del_dia
        ],
        "turnos": list(activos(del_dia.id).order_by("cupo__numero")) if del_dia else [],
    }
    return render(request, "turnos/medico_hoy.html", datos)


@require_POST
@con_rol("medico", "secretaria")
def atiendo(request, jornada_id):
    """El médico, desde Mi día. La secretaria, desde el calendario, si él le avisó a ella."""
    jornada = Jornada.objects.select_related("agenda").get(pk=jornada_id)
    es_medico = request.rol == Membresia.Rol.MEDICO
    volver = reverse("medico_hoy", args=[jornada.agenda_id]) if es_medico else ruta_del_dia(jornada)
    return _contestar(request, jornada, request.cuenta, request.rol, volver)


# --- El link de WhatsApp ---


@never_cache
@require_http_methods(["GET", "POST"])
def confirmar(request, token):
    ahora = reloj.ahora()
    leido = leer_link(token, ahora)
    if leido is None:
        return render(request, "turnos/confirmar.html", {"vencido": True})
    jornada, membresia = leido
    if request.method == "POST":
        return _contestar(request, jornada, membresia.cuenta, membresia.rol, request.path)
    return render(
        request,
        "turnos/confirmar.html",
        {"p": _pregunta(jornada, ahora, membresia.rol), "agenda": jornada.agenda},
    )
