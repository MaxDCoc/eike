"""Días y cupos: lo que lleva la secretaria."""

from uuid import uuid4

import pytest

from tests.ayudas import a_las, crear_agenda, crear_cuenta, dar_rol, texto
from tests.test_sesion import entrar
from turnos.servicios.jornadas import responder
from turnos.servicios.turnos import disponibles, tomar_por_app


@pytest.fixture
def calendario(client, hora, secretaria, agenda):
    hora.poner(10, "12:00")
    entrar(client, secretaria)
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


def test_el_medico_no_marca_dias_ni_cupos(client, hora, medico, agenda, jornada):
    entrar(client, medico)
    ruta = f"/agenda/{agenda.id}/calendario"
    assert client.get(ruta).status_code == 404
    assert marcar(client, ruta, "2027-01-14").status_code == 404
    assert cambiar(client, jornada, 10, 2).status_code == 404
    assert client.post(f"/jornada/{jornada.id}/borrar").status_code == 404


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


def test_el_dia_de_hoy_ofrece_no_atiende_aunque_nadie_tenga_turno(client, hora, calendario, agenda, jornada):
    hora.poner(11, "11:00")
    client.get(calendario)
    hora.poner(12, "10:30")
    r = client.get(calendario, {"mes": "2027-01", "dia": "2027-01-12"})
    t = texto(r)
    assert "Borrar este día" not in t
    assert "atiende hoy? La gente lo ve antes de salir de su casa. Sí, atiende No atiende" in t
    r = client.post(f"/jornada/{jornada.id}/borrar", follow=True)
    assert "marcá que no atiende" in texto(r)
    assert agenda.jornada_set.exists()


def test_un_dia_cancelado_con_gente_no_ofrece_borrarlo(client, calendario, jornada, medico, cuenta):
    tomar_por_app(jornada.id, cuenta, uuid4(), a_las(10, "12:00"))
    responder(jornada.id, medico, "no_atiende", a_las(10, "12:00"))
    t = texto(client.get(calendario, {"mes": "2027-01", "dia": "2027-01-12"}))
    assert "Se avisó que no atiende" in t
    assert "Borrar este día" not in t


def cambiar(client, jornada, total, app, **mas):
    return client.post(f"/jornada/{jornada.id}/cupos", {"total": total, "app": app}, **mas)


def test_cambiar_los_cupos_de_un_dia_marcado(client, calendario, jornada, cuenta):
    tomar_por_app(jornada.id, cuenta, uuid4(), a_las(10, "12:00"))
    r = client.get(calendario, {"mes": "2027-01", "dia": "2027-01-12"})
    assert 'name="total" type="number" min="1" max="60" value="12"' in r.content.decode()
    assert 'name="app" type="number" min="1" max="60" value="4"' in r.content.decode()
    r = cambiar(client, jornada, 14, 6, follow=True)
    t = texto(r)
    assert "Martes 12" in t
    assert "Cupos guardados: 8 para la fila y 6 para la app" in t
    assert disponibles(jornada, a_las(10, "12:00")) == (8, 5)


def test_si_no_se_puede_lo_dice_y_no_pierde_lo_escrito(client, calendario, jornada):
    r = cambiar(client, jornada, 12, 9)
    assert r.status_code == 200
    assert "al menos 6 para la fila" in texto(r)
    assert 'value="9"' in r.content.decode()
    assert disponibles(jornada, a_las(10, "12:00")) == (8, 4)


@pytest.mark.parametrize("total,app", [("", "4"), ("doce", "4"), ("12", "-1"), ("12", "9999")])
def test_cupos_mal_escritos(client, calendario, jornada, total, app):
    assert "Revisá los cupos" in texto(cambiar(client, jornada, total, app))


def test_un_dia_que_no_atiende_no_ofrece_cambiar_los_cupos(client, calendario, jornada, medico):
    responder(jornada.id, medico, "no_atiende", a_las(10, "12:00"))
    r = client.get(calendario, {"mes": "2027-01", "dia": "2027-01-12"})
    assert "Guardar cupos" not in texto(r)
    assert "no atiende ese día" in texto(cambiar(client, jornada, 10, 2))


def test_la_secretaria_avisa_que_no_atiende_un_dia_que_viene(client, calendario, jornada, cuenta):
    tomar_por_app(jornada.id, cuenta, uuid4(), a_las(10, "12:00"))
    ruta = f"/jornada/{jornada.id}/atiendo"
    t = texto(client.post(ruta, {"respuesta": "no_atiende"}))
    assert "¿Seguro que no atiende" in t
    assert "Se cancela 1 turno" in t
    r = client.post(ruta, {"respuesta": "no_atiende", "seguro": "1"}, follow=True)
    assert "Se avisó que no atiende" in texto(r)
    jornada.refresh_from_db()
    assert jornada.no_atiende_en is not None


def test_secretaria_de_otra_agenda(client, hora, jornada):
    ajena = crear_cuenta(50)
    dar_rol(ajena, crear_agenda(), "secretaria")
    entrar(client, ajena)
    assert cambiar(client, jornada, 10, 2).status_code == 404
    assert client.post(f"/jornada/{jornada.id}/borrar").status_code == 404
    assert client.get(f"/agenda/{jornada.agenda_id}/calendario").status_code == 404


# --- Lo que decidía el médico ---


def quien_confirma(client, agenda, medico):
    r = client.post(f"/agenda/{agenda.id}/quien-confirma", {"medico": medico})
    agenda.refresh_from_db()
    return r


def test_la_secretaria_se_encarga_de_todo_y_lo_puede_deshacer(client, calendario, agenda, medico):
    assert "Al médico y a vos les llega un WhatsApp" in texto(client.get(calendario))
    r = quien_confirma(client, agenda, "0")
    assert (r.status_code, agenda.medico_confirma) == (302, False)
    assert "Al médico no le llega ningún mensaje" in texto(client.get(calendario))
    quien_confirma(client, agenda, "1")
    assert agenda.medico_confirma


def test_sin_cuenta_del_medico_no_hay_nada_que_elegir(client, calendario, agenda):
    r = client.get(calendario)
    assert "Al médico no le llega ningún mensaje" in texto(r)
    assert "quien-confirma" not in r.content.decode()


@pytest.mark.parametrize("rol", ["medico", "secretaria"])
def test_quien_confirma_lo_elige_solo_su_secretaria(client, hora, agenda, medico, rol):
    if rol == "medico":
        otro = medico
    else:
        otro = crear_cuenta(60)
        dar_rol(otro, crear_agenda(), "secretaria")
    entrar(client, otro)
    assert quien_confirma(client, agenda, "0").status_code == 404
    assert agenda.medico_confirma


def test_la_secretaria_confirma_el_dia_anterior(client, calendario, hora, jornada):
    ruta = f"{calendario}?mes=2027-01&dia=2027-01-12"
    assert "atiende mañana?" not in texto(client.get(ruta))
    hora.poner(11, "11:30")
    assert "¿Dr. Raúl Benítez atiende mañana?" in texto(client.get(ruta))
    r = client.post(f"/jornada/{jornada.id}/atiendo", {"respuesta": "atiende"})
    t = texto(client.get(r["Location"]))
    assert "Atiende mañana Confirmado a las 11:30" in t
    assert "atiende mañana?" not in t
    assert "No atiende ese día" in t or "Borrar este día" in t


def test_el_mismo_dia_se_vuelve_a_preguntar(client, calendario, hora, jornada, secretaria):
    responder(jornada.id, secretaria, "atiende", a_las(11, "18:00"))
    hora.poner(12, "10:00")
    entrar(client, secretaria)
    ruta = f"{calendario}?mes=2027-01&dia=2027-01-12"
    assert "¿Dr. Raúl Benítez atiende hoy?" in texto(client.get(ruta))
