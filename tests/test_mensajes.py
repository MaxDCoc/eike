from datetime import date, time
from uuid import uuid4

import pytest

from tests.ayudas import a_las, crear_agenda, crear_cuenta, dar_rol
from tests.test_ingreso import Buzon
from turnos.mensajeria.base import EnvioFallido, texto
from turnos.models import Mensaje
from turnos.servicios.jornadas import crear_jornada, responder
from turnos.servicios.mensajes import enviar_pendientes, programar_recordatorios
from turnos.servicios.turnos import anotar_en_fila, siguiente, tomar_por_app


@pytest.fixture
def buzon():
    return Buzon()


@pytest.fixture
def equipo(jornada, medico, secretaria):
    return jornada


def programados(*momentos):
    return [programar_recordatorios(a_las(d, h)) for d, h in momentos]


def test_los_cuatro_si_nadie_responde(equipo):
    r = programados((11, "17:59"), (11, "18:00"), (11, "20:00"), (12, "11:00"), (12, "12:30"))
    assert r == [0, 2, 2, 2, 2]


def test_no_se_repiten(equipo):
    assert programados((11, "18:00"), (11, "18:00"), (11, "18:20"), (11, "18:59")) == [2, 0, 0, 0]


def test_si_uno_responde_no_sale_el_siguiente(equipo, medico):
    assert programados((11, "18:00")) == [2]
    responder(equipo.id, medico, "atiende", a_las(11, "18:10"))
    assert programados((11, "20:00"), (12, "11:00")) == [0, 2]
    responder(equipo.id, medico, "atiende", a_las(12, "11:05"))
    assert programados((12, "12:30")) == [0]


def test_todavia_no_se_no_los_frena(equipo, secretaria):
    responder(equipo.id, secretaria, "no_se", a_las(11, "18:10"))
    assert programados((11, "20:00")) == [2]


def test_no_atiende_los_frena(equipo, medico):
    responder(equipo.id, medico, "no_atiende", a_las(11, "18:10"))
    assert programados((11, "20:00"), (12, "11:00")) == [0, 0]


def test_si_ya_llego_no_se_pregunta(equipo):
    anotar_en_fila(equipo.id, "V", uuid4(), a_las(12, "10:00"))
    siguiente(equipo.id, a_las(12, "10:30"))
    assert programados((12, "11:00")) == [0]


def test_atrasados_no_salen(equipo):
    assert programados((11, "19:00"), (11, "23:00")) == [0, 0]
    assert programados((11, "18:59")) == [2]
    buzon = Buzon()
    assert enviar_pendientes(buzon, a_las(11, "19:01")) == 0
    assert buzon.enviados == []


def test_fila_de_madrugada_solo_la_noche_anterior(db):
    agenda = crear_agenda(hora_fila=time(5), hora_anotan=time(7), hora_inicio=time(8))
    dar_rol(crear_cuenta(1), agenda, "medico")
    crear_jornada(agenda, date(2027, 1, 12))
    r = programados((11, "18:00"), (11, "20:00"), (12, "02:00"), (12, "03:30"))
    assert r == [1, 1, 0, 0]


def test_el_recordatorio_lleva_un_link_que_sirve(client, hora, equipo, medico, buzon):
    hora.poner(11, "18:00")
    programados((11, "18:00"))
    assert enviar_pendientes(buzon, a_las(11, "18:00")) == 2
    para_el_medico = next(p for _, celular, p in buzon.enviados if celular == medico.celular)
    r = client.get(para_el_medico["link"].removeprefix("http://localhost:8000"))
    assert "¿Atendés mañana?" in r.content.decode()


def test_no_atiende_avisa_solo_a_quienes_tienen_cuenta(equipo, medico, buzon):
    con_turno = crear_cuenta(1)
    tomar_por_app(equipo.id, con_turno, uuid4(), a_las(10, "12:00"))
    anotar_en_fila(equipo.id, "Sin cuenta", uuid4(), a_las(10, "12:00"))
    responder(equipo.id, medico, "no_atiende", a_las(11, "18:10"))
    responder(equipo.id, medico, "no_atiende", a_las(11, "18:11"))
    assert enviar_pendientes(buzon, a_las(11, "18:12")) == 1
    [(tipo, celular, parametros)] = buzon.enviados
    assert (tipo, celular) == ("no_atiende", con_turno.celular)
    assert texto(tipo, parametros) == "Se canceló tu turno del martes 12. Entrá para ver los detalles."


def test_ningun_mensaje_lleva_datos_de_mas(equipo, medico, buzon):
    c = crear_cuenta(1)
    tomar_por_app(equipo.id, c, uuid4(), a_las(10, "12:00"))
    programados((11, "18:00"))
    responder(equipo.id, medico, "no_atiende", a_las(11, "18:10"))
    enviar_pendientes(buzon, a_las(11, "18:12"))
    for tipo, _, parametros in buzon.enviados:
        for dato in (c.dni, medico.dni, "Clínica"):
            assert dato not in texto(tipo, parametros)


def test_reintenta_hasta_cinco(equipo, buzon):
    programados((11, "18:00"))
    buzon.falla = EnvioFallido(reintentable=True, detalle="sin red")
    for i in range(4):
        assert enviar_pendientes(buzon, a_las(11, f"18:0{i}")) == 0
    assert set(Mensaje.objects.values_list("estado", "intentos")) == {("pendiente", 4)}
    buzon.falla = None
    assert enviar_pendientes(buzon, a_las(11, "18:05")) == 2
    assert set(Mensaje.objects.values_list("estado", flat=True)) == {"enviado"}


def test_el_quinto_fallo_es_definitivo(equipo, buzon):
    programados((11, "18:00"))
    buzon.falla = EnvioFallido(reintentable=True, detalle="sin red")
    for i in range(5):
        enviar_pendientes(buzon, a_las(11, f"18:0{i}"))
    assert set(Mensaje.objects.values_list("estado", "error")) == {("fallido", "sin red")}


def test_un_fallo_definitivo_no_se_reintenta(equipo, buzon):
    programados((11, "18:00"))
    buzon.falla = EnvioFallido(reintentable=False, detalle="numero invalido")
    enviar_pendientes(buzon, a_las(11, "18:00"))
    assert set(Mensaje.objects.values_list("estado", "intentos")) == {("fallido", 1)}


@pytest.mark.django_db(transaction=True)
def test_dos_mensajeros_a_la_vez_no_mandan_dos_veces():
    from tests.test_turnos_concurrencia import a_la_vez

    agenda = crear_agenda()
    for n in range(3):
        dar_rol(crear_cuenta(n + 1), agenda, "secretaria")
    crear_jornada(agenda, date(2027, 1, 12))
    buzon = Buzon()

    def correr(_):
        programar_recordatorios(a_las(11, "18:00"))
        return enviar_pendientes(buzon, a_las(11, "18:00"))

    a_la_vez(correr, [1, 2, 3])
    assert len(buzon.enviados) == 3


# --- El médico que no quiere saber nada con el celular ---


def a_quienes(jornada):
    return set(
        Mensaje.objects.filter(clave__startswith=f"rec:{jornada.id}:").values_list("celular", flat=True)
    )


def test_si_se_encarga_la_secretaria_al_medico_no_le_llega_nada(equipo, medico, secretaria):
    equipo.agenda.medico_confirma = False
    equipo.agenda.save()
    assert programados((11, "18:00"), (11, "20:00"), (12, "11:00"), (12, "12:30")) == [1, 1, 1, 1]
    assert a_quienes(equipo) == {secretaria.celular}


def test_un_medico_sin_cuenta_no_hace_falta(jornada, secretaria):
    assert programados((11, "18:00")) == [1]
    assert a_quienes(jornada) == {secretaria.celular}


def test_si_no_hay_secretaria_se_le_pregunta_al_medico_igual(jornada, medico):
    jornada.agenda.medico_confirma = False
    jornada.agenda.save()
    assert programados((11, "18:00")) == [1]
    assert a_quienes(jornada) == {medico.celular}
