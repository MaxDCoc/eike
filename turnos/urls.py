from django.conf import settings
from django.urls import path

from turnos.vistas import errores, secretaria

urlpatterns = [
    path("salud", errores.salud),
    path("agenda/<int:agenda_id>/lista", secretaria.pantalla, name="lista"),
    path("agenda/<int:agenda_id>/lista/foto", secretaria.foto, name="lista_foto"),
    path("jornada/<int:jornada_id>/lista/tomar", secretaria.tomar, name="lista_tomar"),
    path("jornada/<int:jornada_id>/lista/aplicar", secretaria.aplicar, name="lista_aplicar"),
    path("jornada/<int:jornada_id>/respuesta", secretaria.respuesta, name="respuesta"),
]

if settings.EN_DESARROLLO:
    from turnos.vistas import desarrollo

    urlpatterns += [
        path("dev/", desarrollo.panel, name="dev"),
        path("dev/entrar", desarrollo.entrar, name="dev_entrar"),
    ]
