import hashlib
import json
from datetime import date
from pathlib import Path
from uuid import UUID

from django.conf import settings
from django.contrib.staticfiles import finders
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.templatetags.static import static
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST

from turnos import reloj
from turnos.errores import ErrorDeNegocio
from turnos.models import Jornada, Membresia
from turnos.servicios import lista as servicio
from turnos.servicios.cupos import ofrecer_en_la_app
from turnos.servicios.jornadas import CUPOS_MAXIMOS, responder
from turnos.sesion import con_rol, cuentas_abiertas, leer_json

MAXIMO_POR_ENVIO = 200
PARA_SIN_INTERNET = (
    "lista/lista.js",
    "lista/lista.css",
    "estilos.css",
    "eike.js",
    "htmx.min.js",
    "lexend.woff2",
    "marca/eike-palabra-fondo-oscuro.svg",
    "marca/favicon.ico",
    "marca/eike-icono.svg",
)


def _uuid(valor) -> UUID | None:
    try:
        return UUID(valor)
    except (ValueError, TypeError, AttributeError):
        return None


def _mal_formado():
    return JsonResponse({"codigo": "pedido_invalido", "mensaje": "Actualizá la página."}, status=400)


def _con_foto(jornada_id: int, equipo: UUID | None, **datos):
    jornada = Jornada.objects.select_related("agenda").get(pk=jornada_id)
    return JsonResponse(datos | {"foto": servicio.foto(jornada, reloj.ahora(), equipo)})


@require_GET
@never_cache
@ensure_csrf_cookie
@con_rol("secretaria")
def pantalla(request, agenda_id):
    otras = (
        Membresia.objects.filter(cuenta__in=cuentas_abiertas(request, reloj.ahora()), rol="secretaria")
        .exclude(agenda=request.agenda)
        .select_related("agenda")
    )
    datos = [{"id": m.agenda_id, "medico": m.agenda.medico_nombre} for m in otras]
    return render(request, "turnos/lista.html", {"agenda": request.agenda, "otras": datos})


@require_GET
def trabajador(request):
    """El service worker, con los nombres reales de los archivos de esta versión.

    Sale de /agenda/ y no de /static/ porque el navegador solo le deja manejar su propia carpeta.
    """
    codigo = Path(finders.find("turnos/lista/sw.js") or settings.STATIC_ROOT / "turnos/lista/sw.js")
    archivos = [static(f"turnos/{a}") for a in PARA_SIN_INTERNET]
    huella = hashlib.sha256(codigo.read_bytes())
    for a in PARA_SIN_INTERNET:
        ruta = finders.find(f"turnos/{a}") or settings.STATIC_ROOT / f"turnos/{a}"
        huella.update(Path(ruta).read_bytes())
    config = json.dumps({"version": huella.hexdigest()[:12], "archivos": archivos})
    return HttpResponse(
        f"self.EIKE = {config};\n{codigo.read_text(encoding='utf-8')}",
        content_type="text/javascript; charset=utf-8",
        headers={"Cache-Control": "no-cache"},
    )


@require_GET
@never_cache
@ensure_csrf_cookie
@con_rol("secretaria", datos=True)
def foto(request, agenda_id):
    ahora = reloj.ahora()
    try:
        fecha = date.fromisoformat(request.GET["fecha"]) if "fecha" in request.GET else None
    except ValueError:
        return _mal_formado()
    jornada = (
        Jornada.objects.select_related("agenda")
        .filter(agenda_id=agenda_id, fecha=fecha or timezone.localdate(ahora))
        .first()
    )
    if jornada is None:
        return JsonResponse(servicio.foto_sin_jornada(request.agenda, ahora))
    return JsonResponse(servicio.foto(jornada, ahora, _uuid(request.GET.get("equipo"))))


@require_POST
@con_rol("secretaria", datos=True)
def tomar(request, jornada_id):
    cuerpo = leer_json(request)
    equipo = _uuid(cuerpo.get("equipo")) if cuerpo else None
    if equipo is None:
        return _mal_formado()
    try:
        servicio.tomar_lista(jornada_id, equipo, cuerpo.get("forzar") is True, reloj.ahora())
    except ErrorDeNegocio as e:
        return JsonResponse({"codigo": e.codigo, "mensaje": e.mensaje}, status=409)
    return _con_foto(jornada_id, equipo)


def _leer_operacion(cruda, ahora) -> servicio.Operacion | None:
    if not isinstance(cruda, dict):
        return None
    id_, tipo, numero = _uuid(cruda.get("id")), cruda.get("tipo"), cruda.get("numero")
    nombre, turno_id = cruda.get("nombre", ""), cruda.get("turno_id", "")
    if id_ is None or tipo not in ("anotar", "pasar_a", "cancelar"):
        return None
    if tipo != "cancelar" and (type(numero) is not int or not 0 <= numero <= 999):
        return None
    if not isinstance(nombre, str) or not isinstance(turno_id, str):
        return None
    try:
        hecha_en = parse_datetime(cruda.get("hecha_en"))
    except (TypeError, ValueError):
        hecha_en = None
    if hecha_en is None or timezone.is_naive(hecha_en):
        hecha_en = ahora
    return servicio.Operacion(id_, tipo, hecha_en, numero, nombre, turno_id)


@require_POST
@con_rol("secretaria", datos=True)
def aplicar(request, jornada_id):
    """Una operación que no se entiende se rechaza sola: si fallara todo, el equipo quedaría trabado."""
    cuerpo = leer_json(request)
    equipo = _uuid(cuerpo.get("equipo")) if cuerpo else None
    crudas = cuerpo.get("operaciones") if cuerpo else None
    if equipo is None or not isinstance(crudas, list) or len(crudas) > MAXIMO_POR_ENVIO:
        return _mal_formado()
    ahora = reloj.ahora()
    leidas = [_leer_operacion(c, ahora) for c in crudas]
    aplicadas = iter(servicio.aplicar(jornada_id, equipo, [op for op in leidas if op], ahora))
    resultados = [
        vars(next(aplicadas))
        if op
        else {"id": c.get("id") if isinstance(c, dict) else None, "estado": "rechazada"}
        for c, op in zip(crudas, leidas, strict=True)
    ]
    return _con_foto(jornada_id, equipo, resultados=resultados)


@require_POST
@con_rol("secretaria", datos=True)
def respuesta(request, jornada_id):
    cuerpo = leer_json(request)
    if cuerpo is None:
        return _mal_formado()
    try:
        responder(jornada_id, request.cuenta, cuerpo.get("respuesta"), reloj.ahora())
    except ErrorDeNegocio as e:
        return JsonResponse({"codigo": e.codigo, "mensaje": e.mensaje}, status=409)
    return _con_foto(jornada_id, _uuid(cuerpo.get("equipo")))


@require_POST
@con_rol("secretaria", datos=True)
def cupos(request, jornada_id):
    cuerpo = leer_json(request) or {}
    app = cuerpo.get("app")
    if type(app) is not int or not 0 <= app <= CUPOS_MAXIMOS:
        return _mal_formado()
    try:
        ofrecer_en_la_app(jornada_id, app, reloj.ahora())
    except ErrorDeNegocio as e:
        return JsonResponse({"codigo": e.codigo, "mensaje": e.mensaje}, status=409)
    return _con_foto(jornada_id, _uuid(cuerpo.get("equipo")))
