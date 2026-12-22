"""Cambiar los cupos de un día que ya está marcado."""

from uuid import uuid4

import pytest

from tests.ayudas import a_las, crear_cuenta
from turnos.errores import ErrorDeNegocio
from turnos.servicios.cupos import cambiar_cupos, ofrecer_en_la_app, reparto
from turnos.servicios.jornadas import responder
from turnos.servicios.turnos import (
    anotar_en_fila,
    cancelar,
    disponibles,
    libres_fila,
    mover,
    tomar_por_app,
)

ANTES = a_las(10, "12:00")
YA_CERRO = a_las(11, "21:00")
HOY = a_las(12, "16:30")


def por_app(jornada, n=1, ahora=ANTES):
    return tomar_por_app(jornada.id, crear_cuenta(n), uuid4(), ahora)


def en_fila(jornada, cuantos, ahora=HOY):
    return [anotar_en_fila(jornada.id, f"V{n}", uuid4(), ahora) for n in range(cuantos)]


def cambiar(jornada, total, app, ahora=ANTES):
    r = cambiar_cupos(jornada.id, total, app, ahora)
    jornada.refresh_from_db()
    return r


def numeros(jornada, canal):
    return list(jornada.cupo_set.filter(canal=canal).values_list("numero", flat=True))


def rechaza(jornada, total, app, ahora=ANTES) -> str:
    antes = list(jornada.cupo_set.values_list("numero", "canal"))
    with pytest.raises(ErrorDeNegocio) as e:
        cambiar_cupos(jornada.id, total, app, ahora)
    assert list(jornada.cupo_set.values_list("numero", "canal")) == antes
    return e.value.mensaje


# --- Hasta el día anterior ---


def test_sin_turnos_queda_como_recien_marcado(jornada):
    cambiar(jornada, 10, 5)
    assert numeros(jornada, "app") == [2, 4, 6, 8, 10]
    assert disponibles(jornada, ANTES) == (5, 5)


def test_mas_para_la_app_no_toca_los_turnos_dados(jornada):
    turno = por_app(jornada)
    cambiar(jornada, 12, 6)
    turno.refresh_from_db()
    assert turno.numero == 3
    assert numeros(jornada, "app") == [3, 6, 9, 10, 11, 12]
    assert disponibles(jornada, ANTES) == (6, 5)


def test_menos_para_la_app(jornada):
    por_app(jornada)
    cambiar(jornada, 12, 2)
    assert numeros(jornada, "app") == [3, 6]
    assert disponibles(jornada, ANTES) == (10, 1)


def test_no_se_sacan_los_que_ya_estan_dados(jornada):
    por_app(jornada, 1)
    por_app(jornada, 2)
    assert "ya hay 2 turnos dados" in rechaza(jornada, 12, 1)


def test_atender_a_mas_gente(jornada):
    por_app(jornada)
    cambiar(jornada, 15, 4)
    assert disponibles(jornada, ANTES) == (11, 3)
    assert reparto(jornada, ANTES).total == 15


def test_atender_a_menos_gente_saca_los_ultimos_libres(jornada):
    for n in range(1, 5):
        por_app(jornada, n)
    cambiar(jornada, 10, 4)
    assert list(libres_fila(jornada, ANTES).values_list("numero", flat=True)) == [1, 2, 4, 5, 7, 8]
    assert reparto(jornada, ANTES).total == 10


def test_no_puede_atender_a_menos_de_los_que_ya_tienen_turno(jornada):
    por_app(jornada, 1)
    por_app(jornada, 2)
    assert "Ya hay 2 turnos dados" in rechaza(jornada, 1, 0)


def test_un_numero_con_un_turno_cancelado_tambien_se_puede_sacar_y_volver_a_poner(jornada):
    turno = por_app(jornada)
    cancelar(turno.id, ANTES, "paciente")
    cambiar(jornada, 1, 0)
    assert disponibles(jornada, ANTES) == (1, 0)
    cambiar(jornada, 12, 4)
    assert disponibles(jornada, ANTES) == (8, 4)
    assert jornada.cupo_set.count() == 12


def test_hasta_el_dia_anterior_la_mitad_es_de_la_fila(jornada):
    assert "al menos 6 para la fila" in rechaza(jornada, 12, 7)
    assert "al menos 6 para la fila" in rechaza(jornada, 12, 7, YA_CERRO)


@pytest.mark.parametrize("total,app", [(0, 0), (61, 4), (12, -1)])
def test_cupos_imposibles(jornada, total, app):
    assert "van de 1 a 60" in rechaza(jornada, total, app)


# --- Cuando la app ya cerró ---


def test_despues_del_cierre_lo_que_sobro_es_de_la_fila(jornada):
    por_app(jornada)
    r = reparto(jornada, YA_CERRO)
    assert (r.total, r.app, r.libres_app, r.libres_fila) == (12, 1, 0, 11)


def test_el_mismo_dia_se_ofrecen_los_ultimos_numeros(jornada):
    en_fila(jornada, 3)
    with pytest.raises(ErrorDeNegocio):
        por_app(jornada, 2, HOY)
    cambiar(jornada, 12, 5, HOY)
    assert disponibles(jornada, HOY) == (4, 5)
    assert por_app(jornada, 1, HOY).numero == 8
    assert en_fila(jornada, 1)[0].numero == 4


def test_el_mismo_dia_se_pueden_ofrecer_todos_los_que_sobran(jornada):
    en_fila(jornada, 2)
    cambiar(jornada, 12, 10, HOY)
    assert disponibles(jornada, HOY) == (0, 10)
    assert "Quedan 10 números libres" in rechaza(jornada, 12, 11, HOY)


def test_traerlos_de_vuelta_a_la_fila(jornada):
    en_fila(jornada, 2)
    cambiar(jornada, 12, 6, HOY)
    turno = por_app(jornada, 1, HOY)
    cambiar(jornada, 12, 1, HOY)
    assert disponibles(jornada, HOY) == (9, 0)
    # Si después cancela, ese número también es de la fila.
    cancelar(turno.id, HOY, "paciente")
    assert disponibles(jornada, HOY) == (10, 0)


def test_traer_solo_algunos_deja_los_ultimos_en_la_app(jornada):
    cambiar(jornada, 12, 4, HOY)
    cambiar(jornada, 12, 2, HOY)
    assert list(libres_fila(jornada, HOY).values_list("numero", flat=True)) == list(range(1, 11))


def test_los_numeros_que_ya_pasaron_no_se_ofrecen(jornada):
    en_fila(jornada, 12)
    mover(jornada, 11, HOY)
    assert "No quedan números libres" in rechaza(jornada, 12, 1, HOY)
    cambiar(jornada, 14, 2, HOY)
    assert por_app(jornada, 1, HOY).numero == 13


def test_la_noche_anterior_tambien_se_puede_volver_a_abrir(jornada):
    cambiar(jornada, 12, 4, YA_CERRO)
    assert disponibles(jornada, YA_CERRO) == (8, 4)
    assert disponibles(jornada, HOY) == (8, 4)


def test_un_dia_que_no_atiende_o_que_ya_paso_no_se_cambia(jornada, medico):
    assert "ya pasó" in rechaza(jornada, 12, 2, a_las(13, "09:00"))
    responder(jornada.id, medico, "no_atiende", ANTES)
    assert "no atiende" in rechaza(jornada, 12, 2)


# --- Desde la lista: cuántos de los que quedan se ofrecen en la app ---


def test_ofrecer_se_cuenta_sobre_los_que_quedan(jornada):
    por_app(jornada)
    en_fila(jornada, 2)
    ofrecer_en_la_app(jornada.id, 4, HOY)
    jornada.refresh_from_db()
    assert disponibles(jornada, HOY) == (5, 4)
    por_app(jornada, 2, HOY)
    ofrecer_en_la_app(jornada.id, 0, HOY)
    jornada.refresh_from_db()
    assert disponibles(jornada, HOY) == (8, 0)
    assert reparto(jornada, HOY).total == 12


def test_cuando_entra_la_ultima_persona_la_app_deja_de_dar_turnos(jornada):
    """Si la secretaria se olvida de traerlos, nadie sale de su casa cuando el médico se está yendo."""
    en_fila(jornada, 2)
    ofrecer_en_la_app(jornada.id, 5, HOY)
    jornada.refresh_from_db()
    mover(jornada, 1, HOY)
    assert disponibles(jornada, HOY).app == 5
    mover(jornada, 2, HOY)
    assert disponibles(jornada, HOY).app == 0
    with pytest.raises(ErrorDeNegocio) as e:
        por_app(jornada, 1, HOY)
    assert "está por terminar" in e.value.mensaje
    # Si anota a alguien más, la atención sigue y la app también.
    en_fila(jornada, 1)
    assert disponibles(jornada, HOY).app == 5
