import calendar
import re
from datetime import date, time, timedelta

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from turnos import reloj
from turnos.dominio.confirmacion import confirmada_por, ronda_de
from turnos.dominio.fechas import MESES, dia_largo, dia_relativo
from turnos.errores import ErrorDeNegocio
from turnos.models import Jornada, Membresia
from turnos.servicios.jornadas import borrar_jornada, crear_jornadas, por_que_no_se_borra, responder
from turnos.servicios.links import leer_link
from turnos.servicios.publico import contar
from turnos.servicios.turnos import activos
from turnos.sesion import con_rol

HASTA = timedelta(days=366)
PREGUNTA_POR_MANANA = time(18)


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
        .order_by("fecha")[:4]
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
@con_rol("medico")
def atiendo(request, jornada_id):
    jornada = Jornada.objects.select_related("agenda").get(pk=jornada_id)
    volver = reverse("medico_hoy", args=[jornada.agenda_id])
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


# --- Calendario ---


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
        raise ErrorDeNegocio("hora_invalida", "Revisá la hora en que empezás.") from None
    cupos = [post.get("cupos_total", ""), post.get("cupos_app", "")]
    if not all(re.fullmatch(r"[0-9]{1,3}", c) for c in cupos):
        raise ErrorDeNegocio("cupos_invalidos", "Revisá los cupos: van en números.")
    return fechas, {"hora_inicio": hora, "cupos_total": int(cupos[0]), "cupos_app": int(cupos[1])}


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


@never_cache
@require_http_methods(["GET", "POST"])
@con_rol("medico")
def calendario(request, agenda_id):
    agenda, ahora = request.agenda, reloj.ahora()
    hoy = timezone.localdate(ahora)
    mes = _leer_mes(request.GET.get("mes"), hoy)
    ruta = f"{request.path}?mes={mes:%Y-%m}"
    valores = {
        "hora_inicio": f"{agenda.hora_inicio:%H:%M}",
        "cupos_total": agenda.cupos_total,
        "cupos_app": agenda.cupos_app,
    }
    error, elegidas = "", []
    if request.method == "POST":
        try:
            fechas, opciones = _leer_formulario(request.POST, hoy)
            creadas = crear_jornadas(agenda, fechas, **opciones)
        except ErrorDeNegocio as e:
            error, elegidas = e.mensaje, request.POST.getlist("fechas")
            valores = {k: request.POST.get(k, "")[:10] for k in valores}
        else:
            n = len(creadas)
            messages.success(request, "1 día marcado" if n == 1 else f"{n} días marcados")
            return redirect(ruta)
    siguiente = (mes + timedelta(days=32)).replace(day=1)
    jornadas = {j.fecha: j for j in agenda.jornada_set.filter(fecha__gte=mes, fecha__lt=siguiente)}
    for j in jornadas.values():
        j.dados = activos(j.id).count()
    detalle = jornadas.get(_leer_fecha(request.GET.get("dia")))
    datos = {
        "agenda": agenda,
        "titulo_mes": f"{MESES[mes.month - 1].capitalize()} de {mes.year}",
        "mes": f"{mes:%Y-%m}",
        "anterior": f"{mes - timedelta(days=1):%Y-%m}",
        "siguiente": f"{siguiente:%Y-%m}",
        "semanas": _semanas(mes, jornadas, elegidas, ahora),
        "valores": valores,
        "error": error,
        "minimo": agenda.minimo_para_la_fila(agenda.cupos_total),
        "detalle": detalle,
        "detalle_dia": dia_largo(detalle.fecha).capitalize() if detalle else "",
        "se_puede_borrar": detalle is not None and por_que_no_se_borra(detalle, ahora) is None,
        "se_puede_avisar": detalle is not None and detalle.fecha >= hoy and not detalle.no_atiende_en,
    }
    return render(request, "turnos/calendario.html", datos)


@require_POST
@con_rol("medico")
def borrar(request, jornada_id):
    jornada = get_object_or_404(Jornada, pk=jornada_id)
    ruta = f"{reverse('calendario', args=[jornada.agenda_id])}?mes={jornada.fecha:%Y-%m}"
    try:
        borrar_jornada(jornada_id, reloj.ahora())
    except ErrorDeNegocio as e:
        messages.error(request, e.mensaje)
        return redirect(f"{ruta}&dia={jornada.fecha.isoformat()}")
    messages.success(request, f"Borraste el {dia_largo(jornada.fecha)}")
    return redirect(ruta)
