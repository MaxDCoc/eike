"""Lo que se le manda a WhatsApp, sin mandarlo: Meta está simulado."""

import json

import httpx
import pytest

from turnos.mensajeria import mensajeria
from turnos.mensajeria.base import EnvioFallido
from turnos.mensajeria.meta import MensajeriaMeta

TOKEN = "token-inventado"


class Meta:
    def __init__(self):
        self.pedidos = []
        self.respuesta = httpx.Response(200, json={"messages": [{"id": "wamid.1"}]})

    def __call__(self, pedido: httpx.Request) -> httpx.Response:
        self.pedidos.append(pedido)
        if isinstance(self.respuesta, Exception):
            raise self.respuesta
        return self.respuesta

    @property
    def cuerpo(self) -> dict:
        return json.loads(self.pedidos[-1].content)

    def falla(self, estado: int, codigo: int | None = None):
        datos = {"error": {"code": codigo, "message": f"algo con {TOKEN}"}} if codigo is not None else {}
        self.respuesta = httpx.Response(estado, json=datos)


@pytest.fixture
def meta(settings):
    settings.WHATSAPP_TOKEN = TOKEN
    settings.WHATSAPP_NUMERO_ID = "1055"
    settings.WHATSAPP_VERSION = "v27.0"
    settings.SITIO = "https://eike.example"
    settings.EN_DESARROLLO = False
    return Meta()


@pytest.fixture
def canal(meta):
    return MensajeriaMeta(httpx.MockTransport(meta))


def test_la_clave_va_en_el_texto_y_en_el_boton_de_copiar(meta, canal):
    canal.enviar("clave", "+5493777400101", {"clave": "012345"})
    pedido = meta.pedidos[0]
    assert str(pedido.url) == "https://graph.facebook.com/v27.0/1055/messages"
    assert pedido.headers["authorization"] == f"Bearer {TOKEN}"
    clave = [{"type": "text", "text": "012345"}]
    assert meta.cuerpo == {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": "+5493777400101",
        "type": "template",
        "template": {
            "name": "eike_clave",
            "language": {"code": "es_AR"},
            "components": [
                {"type": "body", "parameters": clave},
                {"type": "button", "sub_type": "url", "index": "0", "parameters": clave},
            ],
        },
    }


def test_el_recordatorio_lleva_el_final_del_link_en_el_boton(meta, canal):
    canal.enviar(
        "recordatorio",
        "+5493777400201",
        {"fecha": "miércoles 23", "link": "https://eike.example/confirmar/a:b/c"},
    )
    plantilla = meta.cuerpo["template"]
    assert plantilla["name"] == "eike_recordatorio"
    assert plantilla["components"] == [
        {"type": "body", "parameters": [{"type": "text", "text": "miércoles 23"}]},
        {
            "type": "button",
            "sub_type": "url",
            "index": "0",
            "parameters": [{"type": "text", "text": "a%3Ab%2Fc"}],
        },
    ]


def test_el_aviso_de_que_no_atiende_lleva_solo_la_fecha(meta, canal):
    canal.enviar("no_atiende", "+5493777400101", {"fecha": "miércoles 23"})
    plantilla = meta.cuerpo["template"]
    assert plantilla["name"] == "eike_no_atiende"
    assert plantilla["components"] == [
        {"type": "body", "parameters": [{"type": "text", "text": "miércoles 23"}]}
    ]


@pytest.mark.parametrize(
    ("estado", "codigo", "reintentable"),
    [
        (429, None, True),
        (500, None, True),
        (503, 131016, True),
        (400, 130429, True),
        (400, 131056, True),
        (400, 131000, True),
        (400, 131026, False),
        (404, 132001, False),
        (401, 190, False),
        (400, None, False),
    ],
)
def test_que_errores_vale_la_pena_reintentar(meta, canal, estado, codigo, reintentable):
    meta.falla(estado, codigo)
    with pytest.raises(EnvioFallido) as e:
        canal.enviar("no_atiende", "+5493777400101", {"fecha": "miércoles 23"})
    assert e.value.reintentable is reintentable
    assert str(codigo or estado) in e.value.detalle


def test_los_errores_no_muestran_ni_el_token_ni_el_celular_ni_la_clave(meta, canal):
    meta.falla(400, 131026)
    with pytest.raises(EnvioFallido) as e:
        canal.enviar("clave", "+5493777400101", {"clave": "012345"})
    for secreto in (TOKEN, "3777400101", "012345"):
        assert secreto not in repr(e.value) + str(e.value) + e.value.detalle
    assert "no tiene WhatsApp" in e.value.detalle


@pytest.mark.parametrize("corte", [httpx.ConnectError("x"), httpx.ReadTimeout("x")])
def test_sin_conexion_con_meta_se_reintenta(meta, canal, corte):
    meta.respuesta = corte
    with pytest.raises(EnvioFallido) as e:
        canal.enviar("no_atiende", "+5493777400101", {"fecha": "miércoles 23"})
    assert e.value.reintentable
    assert e.value.__cause__ is None and e.value.__suppress_context__


def test_una_respuesta_rara_de_meta_no_rompe_nada(meta, canal):
    meta.respuesta = httpx.Response(502, text="<html>Bad gateway</html>")
    with pytest.raises(EnvioFallido) as e:
        canal.enviar("no_atiende", "+5493777400101", {"fecha": "miércoles 23"})
    assert e.value.reintentable


def test_se_elige_por_configuracion(settings, meta):
    settings.MENSAJERIA = "meta"
    assert isinstance(mensajeria(), MensajeriaMeta)


def test_en_modo_prueba_solo_escribe_a_los_celulares_permitidos(meta, canal, settings):
    """Los celulares de los datos inventados pueden ser de alguien de verdad."""
    settings.EN_DESARROLLO = True
    settings.WHATSAPP_SOLO_A = ["3777 400999"]
    with pytest.raises(EnvioFallido) as e:
        canal.enviar("clave", "+5493777400101", {"clave": "012345"})
    assert not e.value.reintentable
    assert meta.pedidos == []
    canal.enviar("clave", "+5493777400999", {"clave": "012345"})
    assert len(meta.pedidos) == 1
