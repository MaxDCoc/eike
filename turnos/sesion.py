"""Qué cuentas están abiertas en este navegador. Puede haber varias: la propia y la de un familiar."""

import json
from datetime import datetime, timedelta
from functools import wraps
from urllib.parse import quote

from django.http import Http404, JsonResponse
from django.shortcuts import redirect
from django.utils.http import url_has_allowed_host_and_scheme

from turnos import reloj
from turnos.models import Cuenta, Jornada, Membresia

DURA = timedelta(hours=24)
ABIERTAS = "cuentas"
ACTIVA = "activa"


def abrir(request, cuenta: Cuenta, ahora: datetime) -> None:
    request.session.cycle_key()
    cuentas = request.session.get(ABIERTAS, {})
    cuentas[str(cuenta.id)] = [cuenta.version, (ahora + DURA).isoformat()]
    request.session[ABIERTAS] = cuentas
    request.session[ACTIVA] = cuenta.id


def cerrar(request, cuenta_id: int) -> None:
    cuentas = request.session.get(ABIERTAS, {})
    cuentas.pop(str(cuenta_id), None)
    request.session[ABIERTAS] = cuentas
    if request.session.get(ACTIVA) == cuenta_id:
        request.session.pop(ACTIVA)


def cuentas_abiertas(request, ahora: datetime) -> list[Cuenta]:
    guardadas = request.session.get(ABIERTAS, {})
    vigentes = {int(k): v for k, (v, vence) in guardadas.items() if datetime.fromisoformat(vence) > ahora}
    if not vigentes:
        return []
    cuentas = Cuenta.objects.filter(pk__in=vigentes).order_by("nombre", "id")
    return [c for c in cuentas if c.version == vigentes[c.id]]


def activa(request, ahora: datetime) -> Cuenta | None:
    abiertas = cuentas_abiertas(request, ahora)
    elegida = request.session.get(ACTIVA)
    return next((c for c in abiertas if c.id == elegida), abiertas[0] if abiertas else None)


def elegir(request, cuenta_id: int, ahora: datetime) -> Cuenta | None:
    cuenta = next((c for c in cuentas_abiertas(request, ahora) if c.id == cuenta_id), None)
    if cuenta:
        request.session[ACTIVA] = cuenta.id
    return cuenta


def renovar(request, cuenta: Cuenta, ahora: datetime) -> None:
    """Cada uso estira la sesión. Las actualizaciones solas no: así una PC olvidada se cierra."""
    if request.headers.get("X-Actualizar"):
        return
    cuentas = request.session[ABIERTAS]
    cuentas[str(cuenta.id)] = [cuenta.version, (ahora + DURA).isoformat()]
    request.session[ABIERTAS] = cuentas


def destino_seguro(request, volver: str | None, defecto: str = "/") -> str:
    """Solo se vuelve a páginas de este mismo sitio."""
    if volver and url_has_allowed_host_and_scheme(
        volver, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return volver
    return defecto


def ir_a_ingresar(request, volver: str | None = None):
    volver = volver or (request.get_full_path() if request.method == "GET" else "/")
    return redirect(f"/ingresar?volver={quote(volver)}")


def _sin_cuenta(request, datos: bool):
    if datos:
        return JsonResponse({"codigo": "sin_ingresar", "mensaje": "Ingresá de nuevo."}, status=401)
    return ir_a_ingresar(request)


def con_cuenta(vista):
    @wraps(vista)
    def envuelta(request, *args, **kwargs):
        ahora = reloj.ahora()
        cuenta = activa(request, ahora)
        if cuenta is None:
            return _sin_cuenta(request, datos=False)
        renovar(request, cuenta, ahora)
        request.cuenta = cuenta
        return vista(request, *args, **kwargs)

    return envuelta


def con_rol(*roles: str, datos: bool = False):
    """Deja pasar a quien es del equipo de esa agenda. A los demás no les dice ni que existe.

    Sirve cualquiera de las cuentas abiertas: si la secretaria también abrió la de su mamá, no tiene
    que acordarse de cambiar.
    """

    def decorar(vista):
        @wraps(vista)
        def envuelta(request, *args, **kwargs):
            ahora = reloj.ahora()
            abiertas = cuentas_abiertas(request, ahora)
            if not abiertas:
                return _sin_cuenta(request, datos)
            if "jornada_id" in kwargs:
                jornada = Jornada.objects.filter(pk=kwargs["jornada_id"]).only("agenda_id").first()
                agenda_id = jornada.agenda_id if jornada else None
            else:
                agenda_id = kwargs["agenda_id"]
            membresia = (
                Membresia.objects.select_related("cuenta", "agenda__consultorio")
                .filter(cuenta__in=abiertas, agenda_id=agenda_id, rol__in=roles)
                .first()
            )
            if membresia is None:
                if datos:
                    return JsonResponse({"codigo": "no_existe", "mensaje": "Ese día no está."}, status=404)
                raise Http404
            renovar(request, membresia.cuenta, ahora)
            request.cuenta = membresia.cuenta
            request.agenda = membresia.agenda
            request.rol = membresia.rol
            return vista(request, *args, **kwargs)

        return envuelta

    return decorar


def leer_json(request) -> dict | None:
    try:
        cuerpo = json.loads(request.body)
    except ValueError:
        return None
    return cuerpo if isinstance(cuerpo, dict) else None
