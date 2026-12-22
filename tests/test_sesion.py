import pytest

from tests.ayudas import crear_agenda, crear_cuenta, dar_rol


@pytest.fixture
def lista(secretaria, agenda, jornada):
    return f"/agenda/{agenda.id}/lista/foto"


def entrar(client, cuenta):
    r = client.post("/dev/entrar", {"cuenta_id": cuenta.id})
    assert r.status_code == 302


def test_dura_24_horas_desde_el_ultimo_uso(client, hora, secretaria, lista):
    hora.poner(11, "10:00")
    entrar(client, secretaria)
    hora.poner(12, "09:59")
    assert client.get(lista).status_code == 200
    hora.poner(13, "09:58")
    assert client.get(lista).status_code == 200
    hora.poner(14, "09:58")
    assert client.get(lista).status_code == 401


def test_las_actualizaciones_automaticas_no_la_renuevan(client, hora, secretaria, lista):
    hora.poner(12, "10:00")
    entrar(client, secretaria)
    hora.poner(13, "09:00")
    assert client.get(lista, headers={"X-Actualizar": "1"}).status_code == 200
    hora.poner(13, "10:00")
    assert client.get(lista, headers={"X-Actualizar": "1"}).status_code == 401


def test_si_cambia_la_version_se_cierra(client, hora, secretaria, lista):
    entrar(client, secretaria)
    secretaria.version += 1
    secretaria.save()
    assert client.get(lista).status_code == 401


def test_sirve_cualquiera_de_las_cuentas_abiertas_que_tenga_el_rol(client, hora, secretaria, lista):
    entrar(client, secretaria)
    entrar(client, crear_cuenta(5))
    assert client.get(lista).status_code == 200


def test_una_pagina_lleva_a_ingresar_y_vuelve(client, hora, agenda, jornada):
    r = client.get(f"/agenda/{agenda.id}/lista?x=1")
    assert r.status_code == 302
    assert r["Location"] == f"/ingresar?volver=/agenda/{agenda.id}/lista%3Fx%3D1"


def test_el_rol_es_por_agenda(client, hora, secretaria, lista):
    otra = crear_agenda()
    ajena = crear_cuenta(7)
    dar_rol(ajena, otra, "secretaria")
    entrar(client, ajena)
    assert client.get(lista).status_code == 404
