from datetime import timedelta
from ipaddress import ip_address
from uuid import UUID

from django.conf import settings
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from turnos import reloj
from turnos import sesion as s
from turnos.dominio.identidad import mostrar_celular
from turnos.errores import ErrorDeNegocio
from turnos.mensajeria import generador_de_claves, simulada
from turnos.models import Cuenta, IntentoIngreso, Membresia
from turnos.numeros import olvidar_numeros
from turnos.servicios.ingreso import crear_cuenta, solicitar_clave, verificar_clave

PASO = "ingreso"
SE_RECUERDA = timedelta(minutes=10)


def _ip(request) -> str | None:
    # En producción el pedido llega por un intermediario que agrega la dirección real.
    reenviada = request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
    for valor in (reenviada, request.META.get("REMOTE_ADDR", "")):
        try:
            return str(ip_address(valor))
        except ValueError:
            continue
    return None


def _texto(request, campo: str) -> str:
    return request.POST.get(campo, "").replace("\x00", "")[:200]


def _intento(request) -> IntentoIngreso | None:
    paso = request.session.get(PASO) or {}
    try:
        return IntentoIngreso.objects.filter(pk=UUID(paso["intento"])).first()
    except (KeyError, ValueError):
        return None


def _para_corregir(request) -> dict:
    """Si vuelve porque no le llegó la clave, no tiene que escribir todo de nuevo."""
    intento = _intento(request)
    if intento is None or intento.verificado_en or reloj.ahora() > intento.creado_en + SE_RECUERDA:
        return {}
    return {"dni": intento.dni, "celular": mostrar_celular(intento.celular)}


def _pantalla_de(cuenta: Cuenta) -> str:
    """Quien trabaja en un solo consultorio va directo a su pantalla."""
    roles = list(Membresia.objects.filter(cuenta=cuenta)[:2])
    if len(roles) != 1:
        return "/"
    nombre = "lista" if roles[0].rol == Membresia.Rol.SECRETARIA else "medico_hoy"
    return reverse(nombre, args=[roles[0].agenda_id])


def _entrar(request, cuenta: Cuenta):
    volver = (request.session.pop(PASO, None) or {}).get("volver", "/")
    s.abrir(request, cuenta, reloj.ahora())
    return redirect(volver if volver != "/" else _pantalla_de(cuenta))


@never_cache
@require_http_methods(["GET", "POST"])
def ingresar(request):
    a_medias = (request.session.get(PASO) or {}).get("volver")
    volver = s.destino_seguro(request, request.GET.get("volver") or a_medias)
    datos = _para_corregir(request) | {"volver": volver}
    if request.method == "POST":
        datos = {
            "dni": _texto(request, "dni"),
            "celular": _texto(request, "celular"),
            "volver": s.destino_seguro(request, request.POST.get("volver")),
        }
        try:
            intento = solicitar_clave(
                generador_de_claves(), datos["dni"], datos["celular"], _ip(request), reloj.ahora()
            )
        except ErrorDeNegocio as e:
            datos |= {"error": e.mensaje, "codigo": e.codigo}
        else:
            request.session[PASO] = {"intento": str(intento), "volver": datos["volver"]}
            return redirect("clave")
    return render(request, "turnos/ingresar.html", datos)


@never_cache
@require_http_methods(["GET", "POST"])
def clave(request):
    intento = _intento(request)
    if intento is None:
        return redirect("ingresar")
    datos = {"celular": mostrar_celular(intento.celular)}
    if request.method == "POST":
        try:
            cuenta = verificar_clave(
                generador_de_claves(), intento.id, _texto(request, "clave"), reloj.ahora()
            )
        except ErrorDeNegocio as e:
            datos["error"] = e.mensaje
        else:
            return _entrar(request, cuenta) if cuenta else redirect("nombre")
    if settings.MENSAJERIA == "simulada" and intento.clave_hash:
        datos["clave_de_prueba"] = next(
            (
                m["parametros"]["clave"]
                for m in reversed(simulada.leer())
                if m["tipo"] == "clave" and m["celular"] == intento.celular
            ),
            None,
        )
    return render(request, "turnos/clave.html", datos)


@never_cache
@require_http_methods(["GET", "POST"])
def nombre(request):
    intento = _intento(request)
    if intento is None or intento.verificado_en is None:
        return redirect("ingresar")
    conocida = Cuenta.objects.filter(dni=intento.dni, celular=intento.celular).first()
    datos = {
        "nombre": conocida.nombre if conocida else "",
        "responsable": settings.RESPONSABLE_NOMBRE,
        "contacto": settings.RESPONSABLE_CONTACTO,
    }
    if request.method == "POST":
        datos["nombre"] = _texto(request, "nombre")
        try:
            cuenta = crear_cuenta(
                intento.id, datos["nombre"], request.POST.get("acepta") == "1", reloj.ahora()
            )
        except ErrorDeNegocio as e:
            datos |= {"error": e.mensaje, "codigo": e.codigo}
        else:
            return _entrar(request, cuenta)
    return render(request, "turnos/nombre.html", datos)


def _cuenta_pedida(request) -> int | None:
    valor = request.POST.get("cuenta_id", "")
    return int(valor) if valor.isdecimal() and len(valor) < 19 else None


@require_POST
def salir(request):
    respuesta = redirect("/")
    cuenta_id = _cuenta_pedida(request)
    if cuenta_id is None:
        request.session.flush()
        olvidar_numeros(request, respuesta)
    else:
        s.cerrar(request, cuenta_id)
        olvidar_numeros(request, respuesta, cuenta_id)
    return respuesta


@require_POST
def elegir_cuenta(request):
    cuenta_id = _cuenta_pedida(request)
    if cuenta_id is None or s.elegir(request, cuenta_id, reloj.ahora()) is None:
        return redirect("ingresar")
    return redirect(s.destino_seguro(request, request.POST.get("volver"), "/mis-turnos"))
