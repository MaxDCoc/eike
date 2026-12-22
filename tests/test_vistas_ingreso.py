import logging
import re

import pytest

from tests.ayudas import crear_cuenta, texto
from turnos.models import IntentoIngreso

DATOS = {"dni": "12.345.678", "celular": "3777 15 400123"}


@pytest.fixture(autouse=True)
def _hora(hora, db):
    return hora


def ultima_clave(mensajes):
    return mensajes()[-1]["parametros"]["clave"]


def test_recorrido_completo_y_vuelve(client, mensajes):
    r = client.get("/ingresar?volver=/mis-turnos")
    assert r.status_code == 200
    r = client.post("/ingresar", DATOS | {"volver": "/mis-turnos"})
    assert r["Location"] == "/ingresar/clave"
    assert "Si los datos coinciden, te llega una clave por WhatsApp" in texto(client.get("/ingresar/clave"))
    r = client.post("/ingresar/clave", {"clave": ultima_clave(mensajes)})
    assert r["Location"] == "/ingresar/nombre"
    t = texto(client.get("/ingresar/nombre"))
    assert "Guardamos tu nombre, DNI y celular solo para darte turnos y avisarte por WhatsApp" in t
    r = client.post("/ingresar/nombre", {"nombre": "Rosa Giménez", "acepta": "1"})
    assert r["Location"] == "/mis-turnos"
    assert "Rosa G." in texto(client.get("/mis-turnos"))


@pytest.mark.parametrize("malo", ["https://otro.com/x", "//otro.com", "/\\otro.com", "javascript:alert(1)"])
def test_volver_a_otro_sitio_se_ignora(client, mensajes, cuenta, malo):
    client.post("/ingresar", {"dni": cuenta.dni, "celular": cuenta.celular, "volver": malo})
    r = client.post("/ingresar/clave", {"clave": ultima_clave(mensajes)})
    assert r["Location"] == "/"


def test_dos_cuentas_en_el_mismo_navegador(client, mensajes):
    uno, dos = crear_cuenta(1), crear_cuenta(2)
    for c in (uno, dos):
        client.post("/ingresar", {"dni": c.dni, "celular": c.celular})
        client.post("/ingresar/clave", {"clave": ultima_clave(mensajes)})
    assert set(client.session["cuentas"]) == {str(uno.id), str(dos.id)}
    client.post("/cuenta/elegir", {"cuenta_id": uno.id})
    assert client.session["activa"] == uno.id
    client.post("/salir", {"cuenta_id": uno.id})
    assert client.session["activa"] == dos.id if "activa" in client.session else True
    assert set(client.session["cuentas"]) == {str(dos.id)}


def test_dni_de_otro_se_ve_igual_que_uno_nuevo(client, mensajes, cuenta):
    nuevo = client.post("/ingresar", DATOS)
    pagina_nuevo = texto(client.get("/ingresar/clave"))
    antes = len(mensajes())
    ajeno = client.post("/ingresar", {"dni": cuenta.dni, "celular": DATOS["celular"]})
    assert len(mensajes()) == antes
    pagina_ajeno = texto(client.get("/ingresar/clave"))
    quitar = lambda t: re.sub(r"Modo prueba.*", "", t)  # noqa: E731
    assert (nuevo.status_code, nuevo["Location"]) == (ajeno.status_code, ajeno["Location"])
    assert quitar(pagina_nuevo) == quitar(pagina_ajeno)


def test_errores_conservan_lo_escrito(client):
    r = client.post("/ingresar", {"dni": "123", "celular": "3777 400123"})
    assert "Revisá el DNI" in texto(r)
    assert 'value="123"' in r.content.decode()
    assert 'value="3777 400123"' in r.content.decode()
    r = client.post("/ingresar", {"dni": "12345678", "celular": "400123"})
    assert "código de área" in texto(r)


def test_clave_incorrecta(client):
    client.post("/ingresar", DATOS)
    r = client.post("/ingresar/clave", {"clave": "1"})
    assert "Esa clave no sirve" in texto(r)


@pytest.mark.parametrize("ruta", ["/ingresar/clave", "/ingresar/nombre"])
def test_entrar_a_un_paso_del_medio_vuelve_al_principio(client, ruta):
    assert client.get(ruta)["Location"] == "/ingresar"
    assert client.post(ruta, {"clave": "1", "nombre": "x", "acepta": "1"})["Location"] == "/ingresar"


def test_falta_aceptar(client, mensajes):
    client.post("/ingresar", DATOS)
    client.post("/ingresar/clave", {"clave": ultima_clave(mensajes)})
    r = client.post("/ingresar/nombre", {"nombre": "Rosa Giménez"})
    assert "Para crear la cuenta hay que aceptar" in texto(r)
    assert 'value="Rosa Giménez"' in r.content.decode()


def test_cambia_la_sesion_al_ingresar(client, mensajes, cuenta):
    client.post("/ingresar", {"dni": cuenta.dni, "celular": cuenta.celular})
    antes = client.cookies["eike_sesion"].value
    client.post("/ingresar/clave", {"clave": ultima_clave(mensajes)})
    assert client.cookies["eike_sesion"].value != antes


def test_registros_limpios(client, mensajes, caplog):
    caplog.set_level(logging.DEBUG)
    test_recorrido_completo_y_vuelve(client, mensajes)
    clave = ultima_clave(mensajes)
    lineas = [r.getMessage() for r in caplog.records if not r.name.startswith("django.db")]
    for dato in (clave, "12345678", "12.345.678", "3777400123", "400123"):
        assert not any(dato in linea for linea in lineas)


def test_una_ip_rara_no_rompe(client, mensajes):
    r = client.post("/ingresar", DATOS, headers={"X-Forwarded-For": "no-es-una-ip, 10.0.0.1"})
    assert r.status_code == 302


def ip_guardada(client, **cabeceras):
    IntentoIngreso.objects.all().delete()
    assert client.post("/ingresar", DATOS, headers=cabeceras).status_code == 302
    return IntentoIngreso.objects.get().ip


def test_nadie_puede_inventar_su_direccion(client, mensajes, settings):
    """Sin una cabecera de confianza configurada, no se le cree a ninguna."""
    settings.CABECERA_IP = ""
    assert ip_guardada(client, X_Forwarded_For="8.8.8.8") == "127.0.0.1"
    settings.CABECERA_IP = "CF-Connecting-IP"
    assert ip_guardada(client, X_Forwarded_For="8.8.8.8", CF_Connecting_IP="200.45.1.2") == "200.45.1.2"


def test_si_el_hosting_no_dice_la_direccion_no_se_culpa_a_todos_por_igual(client, mensajes, settings):
    """La única dirección a la vista sería la del intermediario, que es la misma para todo el mundo."""
    settings.CABECERA_IP = "CF-Connecting-IP"
    assert ip_guardada(client) is None
    assert ip_guardada(client, CF_Connecting_IP="cualquiera") is None


def test_si_ya_se_mando_una_clave_hay_por_donde_seguir(client, mensajes):
    client.post("/ingresar", DATOS)
    r = client.post("/ingresar", DATOS)
    assert "Ya te mandamos una clave" in texto(r)
    assert "Ya tengo la clave" in texto(r)
    assert 'href="/ingresar/clave"' in r.content.decode()


def test_sin_haber_pedido_ninguna_no_se_ofrece(client, mensajes):
    assert "Ya tengo la clave" not in texto(client.get("/ingresar"))
