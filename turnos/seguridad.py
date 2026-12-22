import logging
from time import perf_counter

from django.http import HttpResponse

visitas = logging.getLogger("turnos.visitas")


class Salud:
    """Contesta si Eike anda antes de mirar el dominio: el hosting pregunta por su red interna, sin HTTPS."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path == "/salud":
            return HttpResponse("ok", content_type="text/plain")
        return self.get_response(request)


class Visitas:
    """Una línea por página abierta. Dice qué página es, no a cuál se entró ni qué se buscó: hay links
    personales que abren sin clave, y en el panel se busca por DNI."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        inicio = perf_counter()
        response = self.get_response(request)
        cual = request.resolver_match
        # Los archivos y las actualizaciones automáticas, solo si algo salió mal.
        if response.status_code < 400 and (cual is None or request.headers.get("X-Actualizar")):
            return response
        donde = cual.route if cual else "(otra)"
        visitas.info(
            "%s %s %s %d ms", request.method, donde, response.status_code, (perf_counter() - inicio) * 1000
        )
        return response


class Actualizaciones:
    """Las partes que se actualizan solas reemplazan un pedazo de la página. Si en vez de ese pedazo la
    respuesta es ir a otro lado (la sesión venció, el turno se canceló), va la página entera."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.headers.get("HX-Request") and 300 <= response.status_code < 400:
            nueva = HttpResponse(status=204, headers={"HX-Redirect": response["Location"]})
            nueva.cookies = response.cookies
            return nueva
        return response


class PoliticaDeContenido:
    """El navegador solo ejecuta y muestra lo que sale de este mismo sitio."""

    REGLAS = "; ".join(
        [
            "default-src 'self'",
            "img-src 'self' data:",
            "style-src 'self' 'unsafe-inline'",
            "script-src 'self'",
            "object-src 'none'",
            "base-uri 'self'",
            "form-action 'self'",
            "frame-ancestors 'none'",
        ]
    )

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response.headers.setdefault("Content-Security-Policy", self.REGLAS)
        return response
