"""Herramientas para probar sin WhatsApp ni esperar al día siguiente. No existen en la versión publicada."""

from datetime import datetime, timedelta

from django.core.management import call_command
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from turnos import reloj, sesion
from turnos.demo import pasos
from turnos.dominio.identidad import mostrar_celular
from turnos.mensajeria import mensajeria, simulada
from turnos.mensajeria.base import texto
from turnos.models import Cuenta, Membresia
from turnos.servicios.mensajes import enviar_pendientes, programar_recordatorios


def _vuelta_de_mensajes() -> None:
    """Lo mismo que hace `manage.py mensajero`, para no tener que dejarlo corriendo."""
    ahora = reloj.ahora()
    programar_recordatorios(ahora)
    enviar_pendientes(mensajeria(), ahora)


@never_cache
@require_GET
def panel(request):
    datos = {
        "pasos": pasos(),
        "equipo": Membresia.objects.select_related("cuenta", "agenda").order_by("agenda_id", "rol"),
        "pacientes": Cuenta.objects.filter(membresia=None).order_by("nombre")[:20],
        "ahora": reloj.ahora(),
        "simulado": reloj.esta_simulado(),
    }
    return render(request, "turnos/dev_panel.html", datos)


def _leer_momento(valor: str | None) -> datetime | None:
    try:
        momento = parse_datetime(valor or "")
    except ValueError:
        return None
    if momento is None:
        return None
    return timezone.make_aware(momento) if timezone.is_naive(momento) else momento


@require_POST
def entrar(request):
    momento = _leer_momento(request.POST.get("momento"))
    if momento:
        reloj.simular(momento)
        _vuelta_de_mensajes()
    if request.POST.get("cuenta_id"):
        cuenta = get_object_or_404(Cuenta, pk=request.POST["cuenta_id"])
        sesion.abrir(request, cuenta, reloj.ahora())
    return redirect(sesion.destino_seguro(request, request.POST.get("volver")))


@require_POST
def cambiar_reloj(request):
    accion = request.POST.get("accion")
    if accion == "empezar":
        reloj.simular(None)
        simulada.borrar()
        request.session.flush()
        call_command("datos_de_prueba", limpiar=True, verbosity=0)
    elif accion == "real":
        reloj.simular(None)
    elif accion == "adelantar":
        reloj.simular(reloj.ahora() + timedelta(minutes=15))
        _vuelta_de_mensajes()
    elif momento := _leer_momento(request.POST.get("momento")):
        reloj.simular(momento)
        _vuelta_de_mensajes()
    return redirect("dev")


@never_cache
@require_GET
def mensajes(request):
    _vuelta_de_mensajes()
    duenos = {}
    for c in Cuenta.objects.all():
        duenos.setdefault(c.celular, []).append(c.nombre)
    lista = [
        {
            "para": ", ".join(duenos.get(m["celular"], [])) or "Celular sin cuenta",
            "celular": mostrar_celular(m["celular"]),
            "texto": texto(m["tipo"], m["parametros"] | {"link": ""}).rstrip(": "),
            "link": m["parametros"].get("link"),
            "en": datetime.fromisoformat(m["en"]),
        }
        for m in reversed(simulada.leer())
    ]
    return render(request, "turnos/dev_mensajes.html", {"mensajes": lista[:40]})
