from datetime import date
from uuid import uuid4

import pytest

from tests.ayudas import a_las, crear_agenda, crear_cuenta, dar_rol, texto
from tests.test_sesion import entrar
from turnos.models import Confirmacion, Jornada
from turnos.servicios.jornadas import crear_jornada, responder
from turnos.servicios.links import link_confirmar
from turnos.servicios.turnos import anotar_en_fila, siguiente, tomar_por_app

VENCIDO = "Este link ya no sirve. Entrá con tu DNI."


def test_medico_de_otra_agenda(client, hora, jornada):
    ajeno = crear_cuenta(50)
    dar_rol(ajeno, crear_agenda(), "medico")
    entrar(client, ajeno)
    assert client.post(f"/jornada/{jornada.id}/atiendo", {"respuesta": "no_atiende"}).status_code == 404
    assert client.get(f"/agenda/{jornada.agenda_id}/hoy").status_code == 404


def test_mi_dia(client, hora, medico, agenda, jornada):
    entrar(client, medico)
    hora.poner(12, "12:00")
    ruta = f"/agenda/{agenda.id}/hoy"
    assert "¿Atendés hoy?" in texto(client.get(ruta))
    client.post(f"/jornada/{jornada.id}/atiendo", {"respuesta": "atiende"})
    anotar_en_fila(jornada.id, "Rosa Gómez", uuid4(), a_las(12, "16:10"))
    t = texto(client.get(ruta))
    assert "Dijiste que atendés" in t
    assert "Rosa Gómez" in t


def test_mi_dia_la_noche_anterior(client, hora, medico, agenda, jornada):
    entrar(client, medico)
    hora.poner(11, "18:30")
    assert "¿Atendés mañana?" in texto(client.get(f"/agenda/{agenda.id}/hoy"))


def test_con_dos_dias_seguidos_pregunta_por_el_de_hoy(client, hora, medico, agenda, jornada):
    crear_jornada(agenda, date(2027, 1, 13))
    entrar(client, medico)
    ruta = f"/agenda/{agenda.id}/hoy"
    hora.poner(12, "11:00")
    t = texto(client.get(ruta))
    assert "¿Atendés hoy?" in t
    assert "¿Atendés mañana?" not in t
    hora.poner(12, "18:00")
    assert "¿Atendés mañana?" in texto(client.get(ruta))


def test_mi_dia_sin_nada_marcado(client, hora, medico, agenda):
    entrar(client, medico)
    assert "Todavía no hay días marcados" in texto(client.get(f"/agenda/{agenda.id}/hoy"))


# --- El link que llega por WhatsApp ---


@pytest.fixture
def link(hora, medico, jornada):
    hora.poner(11, "18:05")
    return link_confirmar(jornada, medico).removeprefix("http://localhost:8000")


def test_abrir_el_link_no_responde_nada(client, link):
    t = texto(client.get(link))
    assert "¿Atendés mañana?" in t
    assert Confirmacion.objects.count() == 0


def test_responder_desde_el_link_sin_ingresar(client, link, jornada, medico):
    r = client.post(link, {"respuesta": "atiende"}, follow=True)
    assert "Dijiste que atendés" in texto(r)
    c = Confirmacion.objects.get()
    assert (c.respuesta, c.cuenta, c.ronda) == ("atiende", medico, "vispera")


def test_no_atiendo_pide_confirmar(client, link, jornada, cuenta):
    tomar_por_app(jornada.id, cuenta, uuid4(), a_las(10, "12:00"))
    r = client.post(link, {"respuesta": "no_atiende"})
    assert "Se cancela 1 turno" in texto(r)
    jornada.refresh_from_db()
    assert jornada.no_atiende_en is None
    client.post(link, {"respuesta": "no_atiende", "seguro": "1"})
    jornada.refresh_from_db()
    assert jornada.no_atiende_en is not None


def test_el_link_no_abre_sesion(client, link, agenda):
    client.post(link, {"respuesta": "atiende"})
    assert client.get(f"/agenda/{agenda.id}/hoy").status_code == 302


def test_links_que_no_sirven(client, hora, link, jornada, medico, agenda):
    alterado = link[:-3] + ("aaa" if link[-3:] != "aaa" else "bbb")
    for malo in (alterado, "/confirmar/cualquiera", link + "x"):
        r = client.get(malo)
        assert VENCIDO in texto(r)
        assert VENCIDO in texto(client.post(malo, {"respuesta": "atiende"}))
    hora.poner(13, "00:00")
    assert VENCIDO in texto(client.get(link))
    hora.poner(11, "19:00")
    assert VENCIDO not in texto(client.get(link))
    medico.version += 1
    medico.save()
    assert VENCIDO in texto(client.get(link))
    medico.version -= 1
    medico.save()
    medico.membresia_set.all().delete()
    assert VENCIDO in texto(client.get(link))
    assert Confirmacion.objects.count() == 0


def test_el_link_de_un_dia_borrado(client, link):
    Jornada.objects.all().delete()
    assert VENCIDO in texto(client.get(link))


def test_el_link_es_solo_para_su_dia(client, hora, link, agenda, medico):
    otra = crear_jornada(agenda, date(2027, 1, 13))
    client.post(link, {"respuesta": "atiende", "jornada_id": otra.id})
    assert not otra.confirmacion_set.exists()


def test_avisa_desde_mi_dia_que_no_atiende_un_dia_que_viene(client, hora, medico, agenda, jornada):
    entrar(client, medico)
    hora.poner(8, "12:00")
    r = client.get(f"/agenda/{agenda.id}/hoy")
    assert "Martes 12" in texto(r)
    assert f"/jornada/{jornada.id}/atiendo" in r.content.decode()
    assert "calendario" not in r.content.decode()
    r = client.post(f"/jornada/{jornada.id}/atiendo", {"respuesta": "no_atiende", "seguro": "1"}, follow=True)
    assert "No atendés" in texto(r)


# --- Cuando de todo se encarga la secretaria ---


def test_mi_dia_no_le_pregunta_nada_si_se_encarga_la_secretaria(client, hora, medico, agenda, jornada):
    crear_jornada(agenda, date(2027, 1, 13))
    agenda.medico_confirma = False
    agenda.save()
    anotar_en_fila(jornada.id, "Rosa Gómez", uuid4(), a_las(12, "16:10"))
    entrar(client, medico)
    for dia, momento in ((11, "18:30"), (12, "12:00"), (12, "18:30")):
        hora.poner(dia, momento)
        r = client.get(f"/agenda/{agenda.id}/hoy")
        assert "¿Atendés" not in texto(r)
        assert "/atiendo" not in r.content.decode()
        assert "Te vamos a preguntar" not in texto(r)
    t = texto(r)
    assert "Hoy atendés desde las 17:00" in t
    assert "Rosa Gómez" in t


def test_mi_dia_dice_si_la_secretaria_aviso_que_no_atiende(client, hora, medico, agenda, jornada, secretaria):
    agenda.medico_confirma = False
    agenda.save()
    hora.poner(12, "12:00")
    responder(jornada.id, secretaria, "no_atiende", hora.valor)
    entrar(client, medico)
    t = texto(client.get(f"/agenda/{agenda.id}/hoy"))
    assert "Martes 12 de enero: no atiende" in t
    assert "Hoy atendés" not in t


def test_el_link_le_habla_a_la_secretaria(client, hora, jornada, secretaria):
    hora.poner(12, "17:05")
    link = link_confirmar(jornada, secretaria).removeprefix("http://localhost:8000")
    anotar_en_fila(jornada.id, "Ana", uuid4(), hora.valor)
    siguiente(jornada.id, hora.valor)
    t = texto(client.get(link))
    assert "Ya empezó" in t
    assert "Ya empezaste" not in t
