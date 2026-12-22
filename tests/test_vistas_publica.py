from datetime import date
from uuid import uuid4

import pytest

from tests.ayudas import a_las, crear_agenda, crear_cuenta, texto
from tests.test_sesion import entrar
from turnos.servicios.cupos import ofrecer_en_la_app
from turnos.servicios.jornadas import crear_jornada, responder
from turnos.servicios.turnos import anotar_en_fila, cancelar, siguiente, tomar_por_app
from turnos.vistas.publica import COOKIE


@pytest.fixture
def pagina(client, hora, agenda):
    """Lee la página completa y el fragmento: los dos tienen que decir lo mismo."""

    def leer(dia, momento):
        hora.poner(dia, momento)
        ruta = f"/c/{agenda.consultorio.slug}"
        completa, parte = texto(client.get(ruta)), texto(client.get(ruta + "/estado"))
        assert parte in completa
        return completa

    return leer


def sacar(client, hora, jornada, cuenta, dia=10, momento="12:00"):
    hora.poner(dia, momento)
    entrar(client, cuenta)
    r = client.post(f"/jornada/{jornada.id}/turno", {"cuenta_id": cuenta.id, "clave_envio": uuid4()})
    assert r.status_code == 302, texto(r)
    return jornada.turno_set.get(cuenta=cuenta, cancelado_en=None)


def test_inicio(client, hora, jornada):
    t = texto(client.get("/"))
    assert "Consultorio San Martín" in t


def test_no_existe(client, db):
    r = client.get("/c/otro")
    assert r.status_code == 404
    assert "Esta página no está" in texto(r)


def test_estados(pagina, jornada, medico):
    assert "Todavía no confirmó" in pagina(12, "10:00")
    responder(jornada.id, medico, "atiende", a_las(11, "19:00"))
    t = pagina(12, "10:00")
    assert "Anoche dijo que atiende" in t
    assert "Falta que confirme hoy" in t
    assert "Hoy no confirmó. Llamá antes de ir" in pagina(12, "13:00")
    responder(jornada.id, medico, "atiende", a_las(12, "13:20"))
    t = pagina(12, "13:21")
    assert "Hoy atiende" in t
    assert "Confirmado a las 13:20" in t
    assert "El médico todavía no llegó" in t


def test_si_no_confirmo_se_puede_llamar(client, hora, agenda, jornada):
    hora.poner(12, "13:00")
    assert 'href="tel:3777400000"' in client.get(f"/c/{agenda.consultorio.slug}").content.decode()


def test_no_atiende(pagina, jornada, medico):
    responder(jornada.id, medico, "no_atiende", a_las(12, "10:00"))
    t = pagina(12, "10:01")
    assert "Hoy no atiende" in t
    assert "todavía no llegó" not in t


def test_se_fue_antes(pagina, jornada, medico):
    anotar_en_fila(jornada.id, "V", uuid4(), a_las(12, "16:00"))
    siguiente(jornada.id, a_las(12, "17:00"))
    responder(jornada.id, medico, "no_atiende", a_las(12, "17:30"))
    assert "Hoy ya no atiende más" in pagina(12, "17:31")


def test_sin_jornada_hoy(pagina, jornada):
    assert "Hoy no es día de atención" in pagina(10, "10:00")


def test_por_que_numero_van(pagina, jornada):
    for i in range(3):
        anotar_en_fila(jornada.id, f"V{i}", uuid4(), a_las(12, "16:00"))
    siguiente(jornada.id, a_las(12, "17:05"))
    siguiente(jornada.id, a_las(12, "18:40"))
    t = pagina(12, "18:41")
    assert "Van por el número 2" in t
    assert "Visto a las 18:40" in t


def test_no_muestra_datos_de_nadie(client, hora, agenda, jornada):
    c = crear_cuenta(1, "Zulema Quiroga")
    tomar_por_app(jornada.id, c, uuid4(), a_las(10, "12:00"))
    anotar_en_fila(jornada.id, "Hermenegildo", uuid4(), a_las(12, "16:00"))
    siguiente(jornada.id, a_las(12, "17:05"))
    for sufijo in ("", "/estado"):
        html = client.get(f"/c/{agenda.consultorio.slug}{sufijo}").content.decode()
        for dato in ("Zulema", "Quiroga", "Hermenegildo", c.dni, c.celular, c.celular[-6:]):
            assert dato not in html


def test_mi_numero_sin_ingresar(client, hora, pagina, jornada, cuenta):
    for i in range(5):
        anotar_en_fila(jornada.id, f"V{i}", uuid4(), a_las(10, "11:00"))
    turno = sacar(client, hora, jornada, cuenta)
    assert turno.numero == 3
    client.cookies.pop("eike_sesion")
    siguiente(jornada.id, a_las(12, "17:00"))
    t = pagina(12, "17:01")
    assert "Sos el 3" in t
    assert "Faltan 2" in t
    assert cuenta.nombre.split()[0] not in t


def test_cuando_me_toca(client, hora, pagina, jornada, cuenta):
    anotar_en_fila(jornada.id, "V", uuid4(), a_las(10, "11:00"))
    sacar(client, hora, jornada, cuenta)
    siguiente(jornada.id, a_las(12, "17:00"))
    assert "Sos el próximo" in pagina(12, "17:01")
    siguiente(jornada.id, a_las(12, "17:10"))
    assert "Te toca a vos" in pagina(12, "17:11")


def test_mi_turno_se_cancelo(client, hora, pagina, jornada, cuenta):
    turno = sacar(client, hora, jornada, cuenta)
    cancelar(turno.id, a_las(12, "10:00"), "secretaria")
    t = pagina(12, "10:01")
    assert "Tu turno se canceló" in t
    assert "Estoy en el consultorio" in t


def test_mi_numero_cambio(client, hora, pagina, jornada, cuenta):
    turno = sacar(client, hora, jornada, cuenta)
    turno.cupo = jornada.cupo_set.get(numero=7)
    turno.save()
    t = pagina(12, "10:00")
    assert "Tu número cambió" in t
    assert "Ahora sos el 7" in t


def test_cookie_alterada(client, hora, pagina, jornada, cuenta):
    sacar(client, hora, jornada, cuenta)
    client.cookies.pop("eike_sesion")
    client.cookies[COOKIE] = client.cookies[COOKIE].value.replace(":", "x:", 1)
    t = pagina(12, "10:00")
    assert "Sos el" not in t


def test_la_cookie_dura_hasta_que_termina_el_dia(client, hora, jornada, cuenta):
    sacar(client, hora, jornada, cuenta)
    galleta = client.cookies[COOKIE]
    assert galleta["httponly"]
    assert "13 Jan 2027 03:00:00" in galleta["expires"]


def test_fechas_con_lugar(pagina, agenda, jornada):
    crear_jornada(agenda, date(2027, 1, 25))
    t = pagina(10, "12:00")
    assert "Quedan 4 turnos por la app" in t
    assert "Se puede sacar desde el lunes 18" in t
    for n in range(1, 5):
        tomar_por_app(jornada.id, crear_cuenta(n), uuid4(), a_las(10, "12:00"))
    assert "No quedan turnos por la app" in pagina(10, "12:01")
    assert "La app ya cerró" in pagina(11, "20:00")


def test_dos_medicos(client, hora, agenda, jornada):
    crear_agenda(consultorio=agenda.consultorio, medico_nombre="Dra. Inés Vera")
    t = texto(client.get(f"/c/{agenda.consultorio.slug}"))
    assert "Dr. Raúl Benítez" in t
    assert "Dra. Inés Vera" in t


def test_abrir_la_pagina_no_estira_la_sesion(client, hora, agenda, jornada, cuenta):
    entrar(client, cuenta)
    antes = dict(client.session["cuentas"])
    hora.poner(12, "20:00")
    client.get(f"/c/{agenda.consultorio.slug}/estado", headers={"X-Actualizar": "1"})
    assert client.session["cuentas"] == antes


def test_el_hosting_puede_preguntar_si_anda_por_su_red_interna(client):
    r = client.get("/salud", headers={"host": "10.0.0.7:8000"})
    assert (r.status_code, r.content) == (200, b"ok")


def test_con_un_turno_se_puede_sacar_otro_para_un_familiar(client, hora, pagina, jornada, cuenta):
    sacar(client, hora, jornada, cuenta)
    t = pagina(10, "12:01")
    assert "Sos el 3" in t
    assert "Sacar para otra persona" in t
    assert (
        f"/jornada/{jornada.id}/turno" in client.get(f"/c/{jornada.agenda.consultorio.slug}").content.decode()
    )
    mama = crear_cuenta(2, "Elena Paz")
    sacar(client, hora, jornada, mama)
    t = pagina(10, "12:02")
    assert "Tenés el 3 y el 6" in t


def test_sin_lugares_no_ofrece_sacar_para_otra_persona(client, hora, pagina, jornada, cuenta):
    sacar(client, hora, jornada, cuenta)
    for n in range(2, 5):
        tomar_por_app(jornada.id, crear_cuenta(n), uuid4(), a_las(10, "12:00"))
    t = pagina(10, "12:01")
    assert "Sos el 3" in t
    assert "Sacar para otra persona" not in t


def test_en_el_consultorio_se_puede_anotar_a_otra_persona(client, hora, pagina, jornada, cuenta):
    sacar(client, hora, jornada, cuenta)
    t = pagina(12, "16:10")
    assert "Anotar a otra persona" in t
    assert "Estoy en el consultorio" not in t


def test_si_la_secretaria_ofrece_los_que_sobran_se_saca_para_hoy(
    client, hora, pagina, jornada, medico, cuenta
):
    responder(jornada.id, medico, "atiende", a_las(12, "13:20"))
    assert "Sacar turno para hoy" not in pagina(12, "16:20")
    ofrecer_en_la_app(jornada.id, 2, a_las(12, "16:20"))
    t = pagina(12, "16:21")
    assert "Quedan 2 turnos por la app para hoy" in t
    assert "Sacar turno para hoy" in t
    turno = sacar(client, hora, jornada, cuenta, 12, "16:25")
    assert turno.cupo.numero == 11
    t = pagina(12, "16:26")
    assert "Queda 1 turno por la app para hoy" in t
    assert "Sacar para otra persona" in t


def test_si_hoy_no_atiende_no_ofrece_turnos(pagina, jornada, medico):
    ofrecer_en_la_app(jornada.id, 2, a_las(12, "13:00"))
    responder(jornada.id, medico, "no_atiende", a_las(12, "13:20"))
    assert "por la app para hoy" not in pagina(12, "13:21")
