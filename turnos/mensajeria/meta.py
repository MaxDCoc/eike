"""WhatsApp de verdad, por la API de Meta. Las plantillas y los pasos están en docs/whatsapp.md."""

from urllib.parse import quote

import httpx
from django.conf import settings

from turnos.dominio.identidad import normalizar_celular
from turnos.mensajeria.base import EnvioFallido

IDIOMA = "es_AR"
PACIENCIA = httpx.Timeout(10)

# Códigos de Meta que se arreglan solos esperando un poco.
PASAJEROS = {2, 4, 80007, 130429, 131000, 131016, 131056, 131057, 133004, 2494100}
QUE_PASO = {
    0: "Meta no aceptó el token",
    190: "venció el token",
    131026: "ese celular no tiene WhatsApp",
    131030: "el número de prueba de Meta solo escribe a los celulares cargados en su panel",
    131042: "hay un problema con el pago en Meta",
    131048: "Meta frenó los envíos por quejas",
    132000: "la plantilla no lleva esos datos",
    132001: "la plantilla no existe o falta que Meta la apruebe",
    132015: "Meta pausó la plantilla",
    132016: "Meta dio de baja la plantilla",
    133010: "el número no está registrado en Meta",
}


def _texto(valor: str) -> list[dict]:
    return [{"type": "text", "text": valor}]


def _cuerpo(valor: str) -> dict:
    return {"type": "body", "parameters": _texto(valor)}


def _boton(valor: str) -> dict:
    return {"type": "button", "sub_type": "url", "index": "0", "parameters": _texto(valor)}


def _componentes(tipo: str, parametros: dict[str, str]) -> list[dict]:
    if tipo == "clave":
        return [_cuerpo(parametros["clave"]), _boton(parametros["clave"])]
    if tipo == "recordatorio":
        # La plantilla ya tiene el principio del link: Meta solo deja cambiar el final.
        token = parametros["link"].removeprefix(f"{settings.SITIO}/confirmar/")
        return [_cuerpo(parametros["fecha"]), _boton(quote(token, safe=""))]
    return [_cuerpo(parametros["fecha"])]


class MensajeriaMeta:
    def __init__(self, transporte: httpx.BaseTransport | None = None):
        self._cliente = httpx.Client(
            base_url=f"https://graph.facebook.com/{settings.WHATSAPP_VERSION}/{settings.WHATSAPP_NUMERO_ID}/",
            headers={"Authorization": f"Bearer {settings.WHATSAPP_TOKEN}"},
            timeout=PACIENCIA,
            transport=transporte,
        )

    def enviar(self, tipo: str, celular: str, parametros: dict[str, str]) -> None:
        # Los celulares de los datos inventados pueden ser de alguien de verdad.
        if settings.EN_DESARROLLO and celular not in map(normalizar_celular, settings.WHATSAPP_SOLO_A):
            raise EnvioFallido(False, "en modo prueba solo se escribe a los celulares de WHATSAPP_SOLO_A")
        pedido = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": celular,
            "type": "template",
            "template": {
                "name": f"eike_{tipo}",
                "language": {"code": IDIOMA},
                "components": _componentes(tipo, parametros),
            },
        }
        try:
            r = self._cliente.post("messages", json=pedido)
        except httpx.HTTPError as e:
            # `from None`: el error original lleva el pedido entero, con el celular y el token.
            raise EnvioFallido(True, f"sin conexión con Meta ({type(e).__name__})") from None
        if not r.is_success:
            raise _falla(r)


def _falla(r: httpx.Response) -> EnvioFallido:
    try:
        codigo = r.json()["error"]["code"]
    except (ValueError, KeyError, TypeError):
        codigo = None
    pasajero = r.status_code == 429 or r.status_code >= 500 or codigo in PASAJEROS
    detalle = f"Meta respondió {r.status_code}"
    if isinstance(codigo, int):
        detalle += f", código {codigo}"
        if codigo in QUE_PASO:
            detalle += f": {QUE_PASO[codigo]}"
    return EnvioFallido(pasajero, detalle)
