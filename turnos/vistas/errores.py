from django.shortcuts import render


def no_existe(request, exception=None):
    return render(request, "turnos/error.html", {"codigo": 404}, status=404)


def fallo(request):
    return render(request, "turnos/error.html", {"codigo": 500}, status=500)


def formulario_vencido(request, reason=""):
    return render(request, "turnos/error.html", {"codigo": 403}, status=403)


def panel_bloqueado(request, credentials=None, *args, **kwargs):
    """Cinco contraseñas mal en el panel."""
    return render(request, "turnos/error.html", {"codigo": 429}, status=429)
