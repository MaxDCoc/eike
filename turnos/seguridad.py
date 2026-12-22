from django.http import HttpResponse


class Salud:
    """Contesta si Eike anda antes de mirar el dominio: el hosting pregunta por su red interna, sin HTTPS."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path == "/salud":
            return HttpResponse("ok", content_type="text/plain")
        return self.get_response(request)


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
