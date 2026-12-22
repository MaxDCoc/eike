from dataclasses import dataclass
from functools import cached_property

from django.conf import settings

from turnos import reloj
from turnos import sesion as s
from turnos.models import Cuenta, Membresia


@dataclass
class Sesion:
    """Lo que la cabecera necesita saber de quien está mirando. Solo consulta si se usa."""

    request: object

    @cached_property
    def abiertas(self) -> list[Cuenta]:
        return s.cuentas_abiertas(self.request, reloj.ahora()) if hasattr(self.request, "session") else []

    @cached_property
    def activa(self) -> Cuenta | None:
        return s.activa(self.request, reloj.ahora()) if self.abiertas else None

    @cached_property
    def otras(self) -> list[Cuenta]:
        return [c for c in self.abiertas if c != self.activa]

    @cached_property
    def equipo(self) -> list[Membresia]:
        if not self.abiertas:
            return []
        return list(
            Membresia.objects.filter(cuenta__in=self.abiertas)
            .select_related("agenda__consultorio")
            .order_by("agenda_id", "rol")
        )

    @cached_property
    def es_secretaria(self) -> bool:
        """La cuenta que se cierra con Salir: si llevó la lista, en este equipo quedaron nombres."""
        return any(m.cuenta_id == self.activa.id and m.rol == Membresia.Rol.SECRETARIA for m in self.equipo)


def general(request):
    datos = {
        "NOMBRE_APP": settings.NOMBRE_APP,
        "EN_DESARROLLO": settings.EN_DESARROLLO,
        "sesion": Sesion(request),
    }
    if settings.EN_DESARROLLO and reloj.esta_simulado():
        datos["reloj_simulado"] = reloj.ahora()
    return datos
