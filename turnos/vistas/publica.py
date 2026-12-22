import re

from django.shortcuts import get_object_or_404, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from turnos import reloj
from turnos.models import Consultorio
from turnos.numeros import COOKIE, recordados
from turnos.servicios.publico import ver_agenda

__all__ = ["COOKIE", "consultorio", "estado", "inicio"]


@require_GET
@never_cache
def inicio(request):
    ahora = reloj.ahora()
    consultorios = [
        (c, [ver_agenda(a, [], ahora) for a in c.agenda_set.order_by("id")])
        for c in Consultorio.objects.prefetch_related("agenda_set").order_by("nombre")
    ]
    return render(request, "turnos/inicio.html", {"consultorios": consultorios})


def _mostrar(request, slug: str, plantilla: str):
    ahora = reloj.ahora()
    donde = get_object_or_404(Consultorio, slug=slug)
    mios = recordados(request)
    agendas = [ver_agenda(a, mios, ahora) for a in donde.agenda_set.order_by("id")]
    telefono = re.sub(r"[^0-9+]", "", donde.telefono)
    datos = {"consultorio": donde, "telefono": telefono, "agendas": agendas, "ahora": ahora}
    return render(request, plantilla, datos)


@require_GET
@never_cache
def consultorio(request, slug):
    return _mostrar(request, slug, "turnos/consultorio.html")


@require_GET
@never_cache
def estado(request, slug):
    return _mostrar(request, slug, "turnos/_estado.html")
