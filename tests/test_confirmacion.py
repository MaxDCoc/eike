from datetime import UTC, date, datetime, time
from uuid import uuid4

import pytest

from tests.ayudas import a_las, crear_agenda, crear_cuenta, dar_rol
from turnos.dominio.confirmacion import estado_publico, hora_limite, lista_habilitada, ronda_de
from turnos.errores import ErrorDeNegocio
from turnos.models import Turno
from turnos.servicios.jornadas import crear_jornada, responder
from turnos.servicios.turnos import anotar_en_fila, siguiente


def estado(j, dia, hora):
    j.refresh_from_db()
    return estado_publico(j, j.confirmaciones(), a_las(dia, hora))


def habilitada(j, dia, hora):
    j.refresh_from_db()
    return lista_habilitada(j, j.confirmaciones(), a_las(dia, hora))


def test_recorrido_del_estado(jornada, medico):
    assert estado(jornada, 11, "17:00") == "sin_confirmar"
    responder(jornada.id, medico, "atiende", a_las(11, "18:10"))
    assert estado(jornada, 11, "18:11") == "confirmado_vispera"
    assert estado(jornada, 12, "12:59") == "confirmado_vispera"
    assert estado(jornada, 12, "13:00") == "no_confirmo"
    responder(jornada.id, medico, "atiende", a_las(12, "13:20"))
    assert estado(jornada, 12, "13:21") == "confirmado"


def test_sin_respuesta_el_mismo_dia(jornada):
    assert estado(jornada, 12, "12:59") == "sin_confirmar"
    assert estado(jornada, 12, "13:00") == "no_confirmo"


def test_fila_de_madrugada(db):
    agenda = crear_agenda(hora_fila=time(5), hora_anotan=time(7), hora_inicio=time(8))
    medico = crear_cuenta(1)
    dar_rol(medico, agenda, "medico")
    j = crear_jornada(agenda, date(2027, 1, 12))
    assert hora_limite(j) == a_las(11, "21:00")
    assert estado(j, 11, "20:59") == "sin_confirmar"
    assert estado(j, 11, "21:00") == "no_confirmo"
    responder(j.id, medico, "atiende", a_las(11, "21:30"))
    assert estado(j, 12, "04:00") == "confirmado"
    assert habilitada(j, 12, "06:30")


def test_hoy_es_el_de_argentina(jornada):
    assert ronda_de(jornada, datetime(2027, 1, 12, 0, 30, tzinfo=UTC)) == "vispera"
    assert ronda_de(jornada, a_las(12, "00:00")) == "mismo_dia"
    assert ronda_de(jornada, a_las(10, "12:00")) is None
    assert ronda_de(jornada, a_las(13, "00:00")) is None


def test_no_se_no_confirma(jornada, secretaria):
    assert not habilitada(jornada, 12, "12:00")
    responder(jornada.id, secretaria, "no_se", a_las(12, "12:00"))
    assert estado(jornada, 12, "12:01") == "sin_confirmar"
    assert habilitada(jornada, 12, "12:14:59")
    assert not habilitada(jornada, 12, "12:15:00")


def test_vale_la_ultima_respuesta(jornada, medico, secretaria):
    responder(jornada.id, medico, "atiende", a_las(12, "10:00"))
    responder(jornada.id, secretaria, "no_se", a_las(12, "11:00"))
    assert estado(jornada, 12, "11:01") == "sin_confirmar"


def test_confirmar_la_vispera_no_alcanza_para_abrir_la_lista(jornada, medico):
    responder(jornada.id, medico, "atiende", a_las(11, "18:10"))
    assert not habilitada(jornada, 12, "12:00")
    responder(jornada.id, medico, "atiende", a_las(12, "12:00"))
    assert habilitada(jornada, 12, "23:00")


def test_si_el_medico_llego_no_se_pregunta_mas(jornada, secretaria):
    responder(jornada.id, secretaria, "no_se", a_las(12, "17:00"))
    anotar_en_fila(jornada.id, "Rosa", uuid4(), a_las(12, "17:01"))
    siguiente(jornada.id, a_las(12, "17:05"))
    assert estado(jornada, 12, "18:00") == "confirmado"
    assert habilitada(jornada, 12, "18:00")


def test_lista_de_otros_dias_no_pregunta(agenda):
    j = crear_jornada(agenda, date(2027, 1, 13))
    assert habilitada(j, 12, "12:00")


def test_no_atiende_cancela_todo(jornada, medico):
    for i in range(3):
        anotar_en_fila(jornada.id, f"V{i}", uuid4(), a_las(10, "12:00"))
    responder(jornada.id, medico, "no_atiende", a_las(10, "13:00"))
    assert estado(jornada, 10, "13:01") == "no_atiende"
    assert set(Turno.objects.values_list("motivo", "cancelado_en")) == {("no_atiende", a_las(10, "13:00"))}


def test_no_atiende_no_cancela_a_quien_ya_entro(jornada, medico):
    turnos = [anotar_en_fila(jornada.id, f"V{i}", uuid4(), a_las(12, "16:00")) for i in range(3)]
    siguiente(jornada.id, a_las(12, "17:00"))
    siguiente(jornada.id, a_las(12, "17:10"))
    responder(jornada.id, medico, "no_atiende", a_las(12, "17:20"))
    cancelados = [Turno.objects.get(pk=t.pk).cancelado_en is not None for t in turnos]
    assert cancelados == [False, False, True]


def test_no_atiende_no_se_deshace(jornada, medico):
    responder(jornada.id, medico, "no_atiende", a_las(11, "13:00"))
    responder(jornada.id, medico, "no_atiende", a_las(11, "13:05"))
    with pytest.raises(ErrorDeNegocio) as e:
        responder(jornada.id, medico, "atiende", a_las(12, "10:00"))
    assert e.value.codigo == "ya_no_atiende"
    jornada.refresh_from_db()
    assert jornada.no_atiende_en == a_las(11, "13:00")


def test_muy_temprano(jornada, medico):
    with pytest.raises(ErrorDeNegocio) as e:
        responder(jornada.id, medico, "atiende", a_las(9, "12:00"))
    assert e.value.codigo == "todavia_no"


def test_despues_del_dia(jornada, medico):
    for respuesta in ("atiende", "no_atiende"):
        with pytest.raises(ErrorDeNegocio) as e:
            responder(jornada.id, medico, respuesta, a_las(13, "00:00"))
        assert e.value.codigo == "dia_pasado"
