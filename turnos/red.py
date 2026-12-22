"""Desde qué conexión llega un pedido."""

from ipaddress import ip_address

from django.conf import settings


def direccion(request) -> str | None:
    """La dirección de internet de quien entra, o None si no se puede saber con certeza.

    Publicado, todo llega a través del hosting. Las cabeceras las puede escribir cualquiera, así que solo
    se le cree a la que el hosting pisa siempre (`CABECERA_IP`). Si no viene, es mejor no saber que usar
    la del hosting: es la misma para todos y un límite por conexión los frenaría juntos.
    """
    cabecera = settings.CABECERA_IP
    valor = request.headers.get(cabecera, "") if cabecera else request.META.get("REMOTE_ADDR", "")
    try:
        return str(ip_address(valor.strip()))
    except ValueError:
        return None
