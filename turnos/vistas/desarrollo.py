"""Herramientas para probar sin WhatsApp ni esperar al día siguiente. No existen en la versión publicada."""

from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from turnos import reloj, sesion
from turnos.models import Cuenta


def panel(request):
    return HttpResponse("panel")


@require_POST
def entrar(request):
    cuenta = get_object_or_404(Cuenta, pk=request.POST.get("cuenta_id"))
    sesion.abrir(request, cuenta, reloj.ahora())
    return redirect(sesion.destino_seguro(request, request.POST.get("volver")))
