from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("turnos.urls")),
]

handler404 = "turnos.vistas.errores.no_existe"
handler500 = "turnos.vistas.errores.fallo"
