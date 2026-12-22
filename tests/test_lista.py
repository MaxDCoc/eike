from datetime import date
from uuid import uuid4

import pytest

from tests.ayudas import a_las, crear_cuenta
from turnos.errores import ErrorDeNegocio
from turnos.models import Turno
from turnos.servicios import lista as s
from turnos.servicios.cupos import cambiar_cupos
from turnos.servicios.jornadas import crear_jornada, responder
from turnos.servicios.turnos import anotar_en_fila, anotar_en_mostrador, siguiente, tomar_por_app

AHORA = a_las(12, "17:00")
EQUIPO = uuid4()


@pytest.fixture
def hoy(jornada, secretaria):
    responder(jornada.id, secretaria, "atiende", a_las(12, "13:30"))
    s.tomar_lista(jornada.id, EQUIPO, False, AHORA)
    jornada.refresh_from_db()
    return jornada


def anotar(numero, nombre="Rosa", hecha="17:00", id=None):
    return s.Operacion(id or uuid4(), "anotar", numero=numero, nombre=nombre, hecha_en=a_las(12, hecha))


def pasar(numero, hecha="17:00"):
    return s.Operacion(uuid4(), "pasar_a", numero=numero, hecha_en=a_las(12, hecha))


def cancelar(turno_id):
    return s.Operacion(uuid4(), "cancelar", turno_id=str(turno_id), hecha_en=AHORA)


def aplicar(jornada, *operaciones, equipo=EQUIPO, ahora=AHORA):
    return s.aplicar(jornada.id, equipo, list(operaciones), ahora)


def activos():
    return dict(Turno.objects.filter(cancelado_en=None).values_list("cupo__numero", "nombre"))


def en_mostrador(hoy, n=1):
    hoy.refresh_from_db()
    return anotar_en_mostrador(hoy.id, crear_cuenta(n), hoy.codigo_mostrador, uuid4(), AHORA)


def test_foto(hoy):
    tomar_por_app(hoy.id, crear_cuenta(1, "Luis Sosa"), uuid4(), a_las(10, "12:00"))
    aplicar(hoy, anotar(1), pasar(1))
    hoy.refresh_from_db()
    f = s.foto(hoy, AHORA, EQUIPO)
    assert (f["fecha"], f["habilitada"], f["estado"], f["numero_actual"]) == (
        "2027-01-12",
        True,
        "confirmado",
        1,
    )
    assert [(t["numero"], t["nombre"], t["origen"], t["estado"]) for t in f["turnos"]] == [
        (1, "Rosa", "fila", "adentro"),
        (3, "Luis Sosa", "app", "espera"),
    ]
    assert f["libres_fila"] == [2, 4, 5, 6, 7, 8, 9, 10, 11, 12]
    assert (f["codigo_mostrador"], f["lleva"]) == (hoy.codigo_mostrador, "este")


def test_otro_equipo_ve_la_lista_sin_codigo(hoy):
    f = s.foto(hoy, AHORA, uuid4())
    assert (f["lleva"], f["codigo_mostrador"]) == ("otro", "")


def test_tomar_lista_de_otro_equipo(hoy):
    otro = uuid4()
    with pytest.raises(ErrorDeNegocio) as e:
        s.tomar_lista(hoy.id, otro, False, AHORA)
    assert e.value.codigo == "lista_en_otro_equipo"
    s.tomar_lista(hoy.id, otro, True, AHORA)
    hoy.refresh_from_db()
    assert hoy.equipo_lista == otro


def test_solo_se_lleva_la_lista_de_hoy(agenda):
    manana = crear_jornada(agenda, date(2027, 1, 13))
    with pytest.raises(ErrorDeNegocio) as e:
        s.tomar_lista(manana.id, EQUIPO, False, AHORA)
    assert e.value.codigo == "no_es_hoy"


def test_reenviar_no_duplica(hoy):
    ops = [anotar(1), anotar(2, "Juan"), pasar(1), anotar(3, "Ema"), pasar(2)]
    primero = aplicar(hoy, *ops)
    assert aplicar(hoy, *ops) == primero
    assert activos() == {1: "Rosa", 2: "Juan", 3: "Ema"}


def test_envio_por_mitades(hoy):
    ops = [anotar(n, f"V{n}") for n in range(1, 6)]
    aplicar(hoy, *ops[:3])
    aplicar(hoy, *ops)
    assert activos() == {n: f"V{n}" for n in range(1, 6)}


def test_dos_con_el_mismo_nombre(hoy):
    aplicar(hoy, anotar(1, "Ana López"), anotar(2, "Ana López"))
    assert activos() == {1: "Ana López", 2: "Ana López"}


def test_choque_con_el_mostrador(hoy):
    del_mostrador = en_mostrador(hoy)
    assert del_mostrador.numero == 1
    [r] = aplicar(hoy, anotar(1))
    assert (r.estado, r.numero) == ("ok", 1)
    del_mostrador = Turno.objects.select_related("cupo").get(pk=del_mostrador.pk)
    assert (del_mostrador.numero, del_mostrador.numero_anterior) == (2, 1)


def test_choque_entre_dos_equipos(hoy):
    aplicar(hoy, anotar(5, "Primera"))
    [r] = aplicar(hoy, anotar(5, "Segunda"), equipo=uuid4())
    assert (r.estado, r.numero) == ("cambio_numero", 1)
    assert activos() == {5: "Primera", 1: "Segunda"}


def test_sin_lugar(hoy):
    aplicar(hoy, *[anotar(n, f"V{n}") for n in range(1, 13)])
    [r] = aplicar(hoy, anotar(12, "Tarde"))
    assert (r.estado, r.numero) == ("cambio_numero", 13)


def test_choque_con_mostrador_sin_mas_lugar(hoy):
    aplicar(hoy, *[anotar(n, f"V{n}") for n in range(1, 12)])
    t = en_mostrador(hoy)
    assert t.numero == 12
    aplicar(hoy, anotar(12, "Tarde"))
    assert activos()[12] == "Tarde"
    assert activos()[13] == t.nombre


def test_pasar_a_repetido(hoy):
    aplicar(hoy, *[anotar(n) for n in range(1, 6)])
    aplicar(hoy, pasar(4, "18:05"), pasar(4, "18:05"), ahora=a_las(12, "19:00"))
    hoy.refresh_from_db()
    assert (hoy.numero_actual, hoy.llego_en) == (4, a_las(12, "18:05"))


def test_hora_del_equipo_adelantada(hoy):
    aplicar(hoy, anotar(1), pasar(1, "23:00"))
    hoy.refresh_from_db()
    assert hoy.ultimo_movimiento == AHORA


def test_un_equipo_viejo_no_hace_retroceder_la_fila(hoy):
    aplicar(hoy, *[anotar(n) for n in range(1, 9)])
    nuevo = uuid4()
    s.tomar_lista(hoy.id, nuevo, True, AHORA)
    aplicar(hoy, pasar(8, "18:30"), equipo=nuevo, ahora=a_las(12, "18:30"))
    [r] = aplicar(hoy, pasar(4, "18:05"), equipo=EQUIPO, ahora=a_las(12, "18:40"))
    assert r.estado == "ok"
    hoy.refresh_from_db()
    assert hoy.numero_actual == 8


def test_volver_a_cero_borra_la_llegada(hoy):
    aplicar(hoy, anotar(1), pasar(1), pasar(0))
    hoy.refresh_from_db()
    assert (hoy.numero_actual, hoy.llego_en) == (0, None)


def test_dia_cancelado_durante_el_corte(hoy, medico):
    responder(hoy.id, medico, "no_atiende", AHORA)
    [r] = aplicar(hoy, anotar(1))
    assert r.estado == "dia_cancelado"
    t = Turno.objects.get()
    assert (t.nombre, t.motivo, t.cancelado_en) == ("Rosa", "no_atiende", AHORA)


def test_anotar_y_cancelar_en_el_mismo_envio(hoy):
    alta = anotar(1)
    r = aplicar(hoy, alta, cancelar(alta.id))
    assert [x.estado for x in r] == ["ok", "ok"]
    assert activos() == {}
    assert Turno.objects.get().motivo == "secretaria"


def test_cancelar_por_id_del_servidor(hoy):
    [r] = aplicar(hoy, anotar(1))
    aplicar(hoy, cancelar(r.turno_id))
    assert activos() == {}


def test_lo_que_no_se_entiende_se_rechaza_sin_frenar_al_resto(hoy, agenda):
    ajeno = crear_jornada(agenda, date(2027, 1, 13))
    de_otro_dia = tomar_por_app(ajeno.id, crear_cuenta(1), uuid4(), a_las(10, "12:00"))
    r = aplicar(
        hoy,
        cancelar(de_otro_dia.id),
        cancelar("cualquiera"),
        pasar(99),
        anotar(1, "   "),
        anotar(2, "Ema"),
    )
    assert [x.estado for x in r] == ["rechazada"] * 4 + ["ok"]
    de_otro_dia.refresh_from_db()
    assert de_otro_dia.cancelado_en is None


def test_mostrador_sin_internet(hoy):
    s.foto(hoy, AHORA, EQUIPO)
    hoy.refresh_from_db()
    a_tiempo = (hoy.id, crear_cuenta(1), hoy.codigo_mostrador, uuid4(), a_las(12, "17:00:30"))
    assert anotar_en_mostrador(*a_tiempo).numero == 1
    hoy.refresh_from_db()
    tarde = (hoy.id, crear_cuenta(2), hoy.codigo_mostrador, uuid4(), a_las(12, "17:00:31"))
    with pytest.raises(ErrorDeNegocio) as e:
        anotar_en_mostrador(*tarde)
    assert e.value.codigo == "consultorio_sin_internet"


def test_el_que_choca_no_corre_a_los_demas_del_mismo_envio(hoy):
    aplicar(hoy, anotar(1, "Otra"), equipo=uuid4())
    r = aplicar(hoy, anotar(1, "Ana"), anotar(2, "Beto"), anotar(3, "Ciro"), anotar(4, "Dora"))
    assert [(x.estado, x.numero) for x in r] == [("cambio_numero", 5), ("ok", 2), ("ok", 3), ("ok", 4)]
    assert activos() == {1: "Otra", 2: "Beto", 3: "Ciro", 4: "Dora", 5: "Ana"}


def test_el_del_mostrador_se_corre_una_sola_vez(hoy):
    t = en_mostrador(hoy)
    aplicar(hoy, anotar(1, "Ana"), anotar(2, "Beto"))
    t = Turno.objects.select_related("cupo").get(pk=t.pk)
    assert (t.numero, t.numero_anterior) == (3, 1)


def test_si_no_queda_lugar_el_numero_nuevo_no_pisa_a_otro_del_envio(hoy):
    aplicar(hoy, *[anotar(n, f"V{n}") for n in range(1, 12)], equipo=uuid4())
    r = aplicar(hoy, anotar(1, "Ana"), anotar(12, "Beto"))
    assert [(x.estado, x.numero) for x in r] == [("cambio_numero", 13), ("ok", 12)]


def test_avisa_si_la_fila_ya_paso_ese_numero_en_otro_equipo(hoy):
    nuevo = uuid4()
    s.tomar_lista(hoy.id, nuevo, True, AHORA)
    aplicar(hoy, anotar(8, "Otra"), pasar(8, "18:30"), equipo=nuevo, ahora=a_las(12, "18:30"))
    despues = a_las(12, "18:40")
    r = aplicar(
        hoy,
        anotar(5, "Entró", "17:10"),
        pasar(5, "17:20"),
        anotar(6, "Espera", "17:30"),
        anotar(9, "Sigue", "17:31"),
        ahora=despues,
    )
    assert [(x.estado, x.numero) for x in r] == [("ok", 5), ("ok", 8), ("ya_paso", 6), ("ok", 9)]


def test_sin_contestar_la_lista_viaja_igual_por_si_se_corta_internet(jornada):
    tomar_por_app(jornada.id, crear_cuenta(1, "Luis Sosa"), uuid4(), a_las(10, "12:00"))
    s.tomar_lista(jornada.id, EQUIPO, False, a_las(12, "15:00"))
    jornada.refresh_from_db()
    f = s.foto(jornada, a_las(12, "15:00"), EQUIPO)
    assert (f["habilitada"], [t["nombre"] for t in f["turnos"]]) == (False, ["Luis Sosa"])
    assert f["libres_fila"]
    # El código no: mientras no se contesta, nadie se anota desde el mostrador.
    assert f["codigo_mostrador"] == ""


# --- Sumar a alguien cuando ya no quedan números ---


def test_uno_mas_sale_con_el_numero_que_se_le_dijo(hoy):
    aplicar(hoy, *[anotar(n, f"V{n}") for n in range(1, 13)])
    r = aplicar(hoy, anotar(13, "Juan"), anotar(14, "Ema"))
    assert [(x.estado, x.numero) for x in r] == [("ok", 13), ("ok", 14)]
    aplicar(hoy, pasar(13), pasar(14))
    hoy.refresh_from_db()
    assert hoy.numero_actual == 14


def test_el_que_choca_no_pisa_a_uno_que_se_sumo(hoy):
    aplicar(hoy, *[anotar(n, f"V{n}") for n in range(1, 13)], equipo=uuid4())
    r = aplicar(hoy, anotar(12, "Beto"), anotar(13, "Juan"))
    assert [(x.estado, x.numero) for x in r] == [("cambio_numero", 14), ("ok", 13)]


@pytest.mark.parametrize("numero", [0, 999])
def test_un_numero_disparatado_no_se_crea(hoy, numero):
    [r] = aplicar(hoy, anotar(numero, "Juan"))
    assert (r.estado, r.numero) == ("cambio_numero", 1)


def test_si_sacaron_ese_numero_igual_se_respeta_lo_dicho(hoy):
    cambiar_cupos(hoy.id, 5, 0, AHORA)
    [r] = aplicar(hoy, anotar(12, "Juan"))
    assert (r.estado, r.numero) == ("ok", 12)
    [r] = aplicar(hoy, anotar(1, "Ema"))
    assert r.estado == "ok"


def test_la_foto_dice_hasta_que_numero_hay_y_cuantos_tiene_la_app(hoy):
    cambiar_cupos(hoy.id, 14, 3, AHORA)
    hoy.refresh_from_db()
    f = s.foto(hoy, AHORA, EQUIPO)
    assert (f["ultimo"], f["libres_app"], f["libres_fila"]) == (14, 3, list(range(1, 12)))


# --- Acordarse de preguntar por mañana ---


def por_confirmar(jornada, dia, hora):
    jornada.refresh_from_db()
    return s.foto(jornada, a_las(dia, hora))["por_confirmar"]


def test_recuerda_preguntar_por_manana_mientras_el_medico_esta(agenda, jornada, secretaria):
    manana = crear_jornada(agenda, a_las(13, "10:00").date())
    assert por_confirmar(jornada, 12, "17:59") is None
    assert por_confirmar(jornada, 12, "18:00") == "2027-01-13"
    responder(manana.id, secretaria, "atiende", a_las(12, "18:05"))
    assert por_confirmar(jornada, 12, "18:06") is None


def test_si_ya_entro_la_ultima_persona_lo_recuerda_antes(agenda, jornada):
    crear_jornada(agenda, a_las(13, "10:00").date())
    anotar_en_fila(jornada.id, "Ana", uuid4(), a_las(12, "11:00"))
    assert por_confirmar(jornada, 12, "11:30") is None
    siguiente(jornada.id, a_las(12, "11:40"))
    assert por_confirmar(jornada, 12, "11:41") == "2027-01-13"


def test_no_recuerda_nada_si_manana_no_atiende(agenda, jornada, secretaria):
    assert por_confirmar(jornada, 12, "19:00") is None
    manana = crear_jornada(agenda, a_las(13, "10:00").date())
    responder(manana.id, secretaria, "no_atiende", a_las(12, "18:05"))
    assert por_confirmar(jornada, 12, "19:00") is None


def test_un_dia_sin_atencion_tambien_lo_recuerda(agenda, jornada):
    assert s.foto_sin_jornada(agenda, a_las(11, "18:10"))["por_confirmar"] == "2027-01-12"


def test_la_foto_dice_si_el_medico_tambien_contesta(agenda, jornada, medico):
    assert s.foto(jornada, a_las(12, "12:00"))["medico_confirma"] is True
    agenda.membresia_set.all().delete()
    assert s.foto(jornada, a_las(12, "12:00"))["medico_confirma"] is False
