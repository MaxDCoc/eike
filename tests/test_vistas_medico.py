from datetime import date
from uuid import uuid4

import pytest

from tests.ayudas import a_las, crear_agenda, crear_cuenta, dar_rol, texto
from tests.test_sesion import entrar
from turnos.models import Confirmacion, Jornada
from turnos.servicios.jornadas import crear_jornada, responder
from turnos.servicios.links import link_confirmar
from turnos.servicios.turnos import anotar_en_fila, tomar_por_app

VENCIDO = "Este link ya no sirve. Entrá con tu DNI."


@pytest.fixture
def calendario(client, hora, medico, agenda):
    hora.poner(10, "12:00")
    entrar(client, medico)
    return f"/agenda/{agenda.id}/calendario"


def marcar(client, ruta, *fechas, **cambios):
    datos = {"fechas": fechas, "hora_inicio": "17:00", "cupos_total": "12", "cupos_app": "4"}
    return client.post(ruta + "?mes=2027-01", datos | cambios)


def test_marcar_varios_dias(client, calendario, agenda):
    r = marcar(client, calendario, "2027-01-12", "2027-01-14", "2027-01-19", "2027-01-21")
    assert r.status_code == 302
    assert agenda.jornada_set.count() == 4
    assert "4 días marcados" in texto(client.get(r["Location"]))


def test_si_una_esta_repetida_no_marca_ninguna(client, calendario, agenda, jornada):
    r = marcar(client, calendario, "2027-01-12", "2027-01-14", hora_inicio="18:30")
    assert "El 12/01 ya estaba marcado" in texto(r)
    assert 'value="18:30"' in r.content.decode()
    assert agenda.jornada_set.count() == 1


@pytest.mark.parametrize(
    "fechas,cambios,mensaje",
    [
        ([], {}, "Elegí al menos un día"),
        (["2027-01-09"], {}, "Ese día ya pasó"),
        (["mañana"], {}, "Elegí al menos un día"),
        (["2027-01-14"], {"cupos_app": "9"}, "al menos 6 para la fila"),
        (["2027-01-14"], {"cupos_total": "muchos"}, "Revisá los cupos"),
        (["2027-01-14"], {"hora_inicio": "25:00"}, "Revisá la hora"),
    ],
)
def test_datos_mal_cargados(client, calendario, agenda, fechas, cambios, mensaje):
    r = marcar(client, calendario, *fechas, **cambios)
    assert (r.status_code, mensaje in texto(r)) == (200, True), texto(r)
    assert agenda.jornada_set.count() == 0


@pytest.mark.parametrize("mes", ["", "x", "2027-13", "0000-01", "99999-01", "2027-1"])
def test_mes_raro_muestra_el_actual(client, calendario, mes):
    assert "Enero de 2027" in texto(client.get(calendario, {"mes": mes}))


def test_la_secretaria_no_crea_dias(client, hora, secretaria, agenda):
    entrar(client, secretaria)
    ruta = f"/agenda/{agenda.id}/calendario"
    assert client.get(ruta).status_code == 404
    assert marcar(client, ruta, "2027-01-14").status_code == 404


def test_detalle_y_borrar(client, calendario, agenda, jornada):
    t = texto(client.get(calendario, {"mes": "2027-01", "dia": "2027-01-12"}))
    assert "Martes 12" in t
    assert "Borrar este día" in t
    client.post(f"/jornada/{jornada.id}/borrar")
    assert not agenda.jornada_set.exists()


def test_un_dia_con_turnos_no_se_borra(client, calendario, agenda, jornada, cuenta):
    tomar_por_app(jornada.id, cuenta, uuid4(), a_las(10, "12:00"))
    assert "Borrar este día" not in texto(client.get(calendario, {"mes": "2027-01", "dia": "2027-01-12"}))
    r = client.post(f"/jornada/{jornada.id}/borrar", follow=True)
    assert "ya tiene turnos dados" in texto(r)
    assert agenda.jornada_set.exists()


def test_medico_de_otra_agenda(client, hora, jornada):
    ajeno = crear_cuenta(50)
    dar_rol(ajeno, crear_agenda(), "medico")
    entrar(client, ajeno)
    assert client.post(f"/jornada/{jornada.id}/borrar").status_code == 404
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
    assert "Todavía no marcaste días" in texto(client.get(f"/agenda/{agenda.id}/hoy"))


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


def test_el_dia_de_hoy_ofrece_no_atiendo_aunque_nadie_tenga_turno(client, hora, calendario, agenda, jornada):
    hora.poner(12, "15:00")
    entrar_de_nuevo = agenda.membresia_set.get(rol="medico").cuenta
    entrar(client, entrar_de_nuevo)
    r = client.get(calendario, {"mes": "2027-01", "dia": "2027-01-12"})
    t = texto(r)
    assert "Borrar este día" not in t
    assert 'form="no-atiendo"' in r.content.decode()
    r = client.post(f"/jornada/{jornada.id}/borrar", follow=True)
    assert "marcá No atiendo" in texto(r)
    assert agenda.jornada_set.exists()


def test_un_dia_cancelado_con_gente_no_ofrece_borrarlo(client, calendario, jornada, medico, cuenta):
    tomar_por_app(jornada.id, cuenta, uuid4(), a_las(10, "12:00"))
    responder(jornada.id, medico, "no_atiende", a_las(10, "12:00"))
    t = texto(client.get(calendario, {"mes": "2027-01", "dia": "2027-01-12"}))
    assert "Avisaste que no atendés" in t
    assert "Borrar este día" not in t
