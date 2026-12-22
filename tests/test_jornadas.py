from datetime import date, time

import pytest

from tests.ayudas import a_las, crear_agenda
from turnos.errores import ErrorDeNegocio
from turnos.servicios.jornadas import borrar_jornada, crear_jornada, crear_jornadas, responder
from turnos.servicios.turnos import anotar_en_fila, tomar_por_app


def test_salud(client, db):
    r = client.get("/salud")
    assert (r.status_code, r.content) == (200, b"ok")


def test_crear_jornada(agenda):
    j = crear_jornada(agenda, date(2027, 1, 12))
    app = j.cupo_set.filter(canal="app").order_by("numero")
    assert [c.numero for c in app] == [3, 6, 9, 12]
    assert j.cupo_set.count() == 12
    assert j.cierra_app == a_las(11, "20:00")
    assert j.abre_app == a_las(5, "00:00")
    assert len(j.codigo_mostrador) == 4


def test_no_deja_a_la_fila_sin_su_minimo(agenda):
    with pytest.raises(ErrorDeNegocio) as e:
        crear_jornada(agenda, date(2027, 1, 12), cupos_total=12, cupos_app=7)
    assert e.value.codigo == "minimo_fila"


def test_el_minimo_redondea_para_arriba(agenda):
    crear_jornada(agenda, date(2027, 1, 12), cupos_total=11, cupos_app=5)
    with pytest.raises(ErrorDeNegocio) as e:
        crear_jornada(agenda, date(2027, 1, 13), cupos_total=11, cupos_app=6)
    assert e.value.codigo == "minimo_fila"


def test_minimo_propio_de_la_agenda(db):
    agenda = crear_agenda(minimo_fila=10)
    with pytest.raises(ErrorDeNegocio):
        crear_jornada(agenda, date(2027, 1, 12), cupos_total=12, cupos_app=3)


@pytest.mark.parametrize("total", [0, 61])
def test_cupos_fuera_de_rango(agenda, total):
    with pytest.raises(ErrorDeNegocio) as e:
        crear_jornada(agenda, date(2027, 1, 12), cupos_total=total, cupos_app=0)
    assert e.value.codigo == "cupos_invalidos"


def test_no_repite_fecha(agenda, jornada):
    with pytest.raises(ErrorDeNegocio) as e:
        crear_jornada(agenda, jornada.fecha)
    assert e.value.codigo == "fecha_repetida"


def test_si_cambia_la_hora_de_inicio_se_corre_la_fila(agenda):
    j = crear_jornada(agenda, date(2027, 1, 12), hora_inicio=time(9, 30))
    assert (j.hora_fila, j.hora_anotan, j.hora_inicio) == (time(6, 30), time(8, 30), time(9, 30))


def test_la_fila_nunca_empieza_el_dia_anterior(agenda):
    j = crear_jornada(agenda, date(2027, 1, 12), hora_inicio=time(2))
    assert j.hora_fila == time(0)


def test_varias_fechas_o_ninguna(agenda, jornada):
    with pytest.raises(ErrorDeNegocio) as e:
        crear_jornadas(agenda, [date(2027, 1, 13), jornada.fecha, date(2027, 1, 14)])
    assert e.value.codigo == "fecha_repetida"
    assert agenda.jornada_set.count() == 1


def test_borrar_solo_sin_turnos(jornada):
    from uuid import uuid4

    t = anotar_en_fila(jornada.id, "Rosa", uuid4(), a_las(12, "16:00"))
    with pytest.raises(ErrorDeNegocio) as e:
        borrar_jornada(jornada.id, a_las(11, "10:00"))
    assert e.value.codigo == "tiene_turnos"
    t.refresh_from_db()
    assert t.cancelado_en is None


def test_borrar_un_dia_vacio(agenda, jornada):
    borrar_jornada(jornada.id, a_las(11, "23:59"))
    assert not agenda.jornada_set.exists()


@pytest.mark.parametrize("dia", [12, 13])
def test_el_dia_de_hoy_no_se_borra(jornada, dia):
    """La secretaria puede tener anotados sin enviar: borrarlo los dejaría sin lugar a donde ir."""
    with pytest.raises(ErrorDeNegocio) as e:
        borrar_jornada(jornada.id, a_las(dia, "09:00"))
    assert e.value.codigo == "ya_empezo"


def test_un_dia_cancelado_con_gente_no_se_borra(jornada, medico, cuenta):
    from uuid import uuid4

    t = tomar_por_app(jornada.id, cuenta, uuid4(), a_las(10, "12:00"))
    responder(jornada.id, medico, "no_atiende", a_las(10, "13:00"))
    with pytest.raises(ErrorDeNegocio) as e:
        borrar_jornada(jornada.id, a_las(10, "14:00"))
    assert e.value.codigo == "tiene_avisos"
    t.refresh_from_db()
    assert t.motivo == "no_atiende"


def test_un_dia_cancelado_sin_gente_si_se_borra(agenda, jornada, medico):
    responder(jornada.id, medico, "no_atiende", a_las(10, "13:00"))
    borrar_jornada(jornada.id, a_las(10, "14:00"))
    assert not agenda.jornada_set.exists()
