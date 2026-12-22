from datetime import timedelta
from uuid import UUID, uuid4

from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from turnos import reloj
from turnos.dominio.fechas import dia_largo
from turnos.errores import ErrorDeNegocio
from turnos.models import CodigoErrado, Cuenta, Jornada, Turno
from turnos.numeros import recordar_numero
from turnos.servicios.publico import lugar_de
from turnos.servicios.turnos import activos, anotar_en_mostrador, cancelar, disponibles, tomar_por_app
from turnos.sesion import con_cuenta, cuentas_abiertas, ir_a_ingresar

CODIGOS_ERRADOS = 5
EN_ESTE_RATO = timedelta(minutes=10)


def _cuenta_del_formulario(request) -> Cuenta | None:
    """La que se mostró en la página, aunque en otra pestaña se haya elegido otra."""
    pedida = request.POST.get("cuenta_id")
    return next((c for c in cuentas_abiertas(request, reloj.ahora()) if str(c.id) == pedida), None)


def _clave_envio(request) -> UUID:
    try:
        return UUID(request.POST.get("clave_envio", ""))
    except ValueError:
        raise ErrorDeNegocio("envio_invalido", "Volvé a abrir la página y probá de nuevo.") from None


def _jornada(jornada_id: int) -> Jornada:
    return get_object_or_404(Jornada.objects.select_related("agenda__consultorio"), pk=jornada_id)


def _pedir(request, jornada_id: int, plantilla: str, dar):
    """Muestra para quién es el turno y, al confirmar, lo saca con `dar(cuenta, clave_envio, ahora)`."""
    jornada, ahora, cuenta = _jornada(jornada_id), reloj.ahora(), request.cuenta
    datos = {"jornada": jornada, "dia": dia_largo(jornada.fecha), "es_hoy": _es_hoy(jornada, ahora)}
    if request.method == "POST":
        cuenta = _cuenta_del_formulario(request)
        if cuenta is None:
            return ir_a_ingresar(request, request.path)
        try:
            turno = dar(cuenta, _clave_envio(request), ahora)
        except ErrorDeNegocio as e:
            datos |= {"error": e.mensaje, "codigo_error": e.codigo}
        else:
            respuesta = redirect("turno_listo", turno.id)
            recordar_numero(request, respuesta, turno)
            return respuesta
    ya = activos(jornada.id).filter(cuenta=cuenta).first()
    datos |= {
        "cuenta": cuenta,
        "otras": [c for c in cuentas_abiertas(request, ahora) if c != cuenta],
        "clave_envio": uuid4(),
        "ya_tiene": ya,
        "lugares": disponibles(jornada, ahora),
    }
    return render(request, plantilla, datos)


def _es_hoy(jornada: Jornada, ahora) -> bool:
    return timezone.localdate(ahora) == jornada.fecha


@never_cache
@require_http_methods(["GET", "POST"])
@con_cuenta
def sacar_turno(request, jornada_id):
    return _pedir(
        request,
        jornada_id,
        "turnos/sacar_turno.html",
        lambda cuenta, clave, ahora: tomar_por_app(jornada_id, cuenta, clave, ahora),
    )


@never_cache
@require_http_methods(["GET", "POST"])
@con_cuenta
def mostrador(request, jornada_id):
    def dar(cuenta, clave, ahora):
        errados = CodigoErrado.objects.filter(cuenta=cuenta, creado_en__gt=ahora - EN_ESTE_RATO)
        if errados.count() >= CODIGOS_ERRADOS:
            raise ErrorDeNegocio("espera_un_poco", "Esperá unos minutos o anotate con la secretaria.")
        try:
            return anotar_en_mostrador(jornada_id, cuenta, request.POST.get("codigo", ""), clave, ahora)
        except ErrorDeNegocio as e:
            if e.codigo == "codigo_incorrecto":
                CodigoErrado.objects.create(cuenta=cuenta, creado_en=ahora)
            raise

    return _pedir(request, jornada_id, "turnos/mostrador.html", dar)


def _turno_propio(request, turno_id: int) -> Turno:
    return get_object_or_404(
        Turno.objects.select_related("cupo", "jornada__agenda__consultorio", "cuenta"),
        pk=turno_id,
        cuenta__in=cuentas_abiertas(request, reloj.ahora()),
    )


@never_cache
@require_GET
@con_cuenta
def listo(request, turno_id):
    turno = _turno_propio(request, turno_id)
    if turno.cancelado_en:
        return redirect("mis_turnos")
    datos = {
        "turno": turno,
        "jornada": turno.jornada,
        "dia": dia_largo(turno.jornada.fecha),
        "es_hoy": _es_hoy(turno.jornada, reloj.ahora()),
    }
    return render(request, "turnos/listo.html", datos)


@never_cache
@require_GET
@con_cuenta
def mis_turnos(request):
    ahora = reloj.ahora()
    turnos = (
        Turno.objects.filter(cuenta=request.cuenta, jornada__fecha__gte=timezone.localdate(ahora))
        .exclude(motivo=Turno.Motivo.PACIENTE)
        .select_related("cupo", "jornada__agenda__consultorio")
        .order_by("jornada__fecha", "id")
    )
    vigentes = {t.jornada_id for t in turnos if t.cancelado_en is None}
    tarjetas = [
        {
            "turno": t,
            "jornada": t.jornada,
            "dia": dia_largo(t.jornada.fecha),
            "es_hoy": _es_hoy(t.jornada, ahora),
            "lugar": lugar_de(t, t.jornada),
            "se_puede_cancelar": t.cancelado_en is None and t.numero > t.jornada.numero_actual,
        }
        for t in turnos
        # Si ya sacó otro para el mismo día, el cancelado no le dice nada.
        if t.cancelado_en is None or t.jornada_id not in vigentes
    ]
    return render(request, "turnos/mis_turnos.html", {"tarjetas": tarjetas, "ahora": ahora})


@require_POST
@con_cuenta
def cancelar_turno(request, turno_id):
    cuenta, ahora = _cuenta_del_formulario(request), reloj.ahora()
    if cuenta is None:
        raise Http404
    turno = get_object_or_404(Turno.objects.select_related("jornada", "cupo"), pk=turno_id, cuenta=cuenta)
    j = turno.jornada
    if j.fecha < timezone.localdate(ahora) or turno.numero <= j.numero_actual:
        messages.error(request, "Ese turno ya pasó.")
    else:
        cancelar(turno.id, ahora, Turno.Motivo.PACIENTE)
        messages.success(request, "Turno cancelado. Gracias por avisar: ese lugar queda para otra persona.")
    return redirect("mis_turnos")
