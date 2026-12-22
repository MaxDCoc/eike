from django.http import HttpResponse
from django.shortcuts import render


def salud(request):
    return HttpResponse("ok", content_type="text/plain")


def no_existe(request, exception=None):
    return render(request, "turnos/error.html", {"codigo": 404}, status=404)


def fallo(request):
    return render(request, "turnos/error.html", {"codigo": 500}, status=500)


def formulario_vencido(request, reason=""):
    return render(request, "turnos/error.html", {"codigo": 403}, status=403)
