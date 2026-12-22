from django.urls import path

from turnos.vistas import errores

urlpatterns = [
    path("salud", errores.salud),
]
