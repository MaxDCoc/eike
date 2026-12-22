from datetime import date
from uuid import uuid4

import pytest

from tests.ayudas import a_las, crear_cuenta
from turnos.errores import ErrorDeNegocio
from turnos.models import Turno
from turnos.servicios import turnos as s
from turnos.servicios.jornadas import crear_jornada

EL_10 = a_las(10, "12:00")
EL_DIA = a_las(12, "16:30")


def anotar(jornada, n, ahora=EL_10):
    return [s.anotar_en_fila(jornada.id, f"Vecina {i}", uuid4(), ahora).numero for i in range(n)]


def por_app(jornada, n, ahora=EL_10):
    return s.tomar_por_app(jornada.id, crear_cuenta(n), uuid4(), ahora)


def con_lista_abierta(jornada, ahora):
    jornada.lista_vista_en = ahora
    jornada.save()


def codigo_de(funcion, *args):
    with pytest.raises(ErrorDeNegocio) as e:
        funcion(*args)
    return e.value.codigo


def test_la_fila_saltea_los_lugares_de_la_app(jornada):
    assert anotar(jornada, 4) == [1, 2, 4, 5]


def test_la_app_no_toma_lugares_de_la_fila(jornada):
    assert [por_app(jornada, n).numero for n in range(1, 5)] == [3, 6, 9, 12]
    assert codigo_de(por_app, jornada, 5) == "sin_cupos_app"
    assert s.disponibles(jornada, EL_10) == s.Disponibles(fila=8, app=0)


def test_al_cierre_lo_que_sobra_pasa_a_la_fila(jornada):
    assert por_app(jornada, 1, a_las(11, "19:59:59")).numero == 3
    assert codigo_de(por_app, jornada, 2, a_las(11, "20:00:00")) == "app_cerrada"
    assert anotar(jornada, 5, a_las(11, "20:00:00")) == [1, 2, 4, 5, 6]


def test_antes_de_abrir(jornada):
    assert codigo_de(por_app, jornada, 1, a_las(4, "23:59")) == "app_todavia_no_abre"


def test_un_turno_por_persona_y_dia(jornada):
    t = por_app(jornada, 1)
    assert codigo_de(s.tomar_por_app, jornada.id, t.cuenta, uuid4(), EL_10) == "ya_tiene_turno"
    con_lista_abierta(jornada, EL_DIA)
    assert (
        codigo_de(s.anotar_en_mostrador, jornada.id, t.cuenta, jornada.codigo_mostrador, uuid4(), EL_DIA)
        == "ya_tiene_turno"
    )


def test_mismo_envio_repetido(jornada):
    clave = uuid4()
    a = s.anotar_en_fila(jornada.id, "Ana López", clave, EL_10)
    b = s.anotar_en_fila(jornada.id, "Ana López", clave, EL_10)
    c = s.anotar_en_fila(jornada.id, "Ana López", uuid4(), EL_10)
    assert a.pk == b.pk != c.pk
    assert Turno.objects.count() == 2


def test_mismo_envio_repetido_por_app(jornada, cuenta):
    clave = uuid4()
    a = s.tomar_por_app(jornada.id, cuenta, clave, EL_10)
    assert s.tomar_por_app(jornada.id, cuenta, clave, EL_10).pk == a.pk


def test_la_clave_de_envio_de_otra_persona_no_devuelve_su_turno(jornada, cuenta):
    clave = uuid4()
    s.tomar_por_app(jornada.id, cuenta, clave, EL_10)
    assert codigo_de(s.tomar_por_app, jornada.id, crear_cuenta(2), clave, EL_10) == "envio_repetido"


def test_nombre_vacio(jornada):
    assert codigo_de(s.anotar_en_fila, jornada.id, "   ", uuid4(), EL_10) == "falta_nombre"
    t = s.anotar_en_fila(jornada.id, "  Ñandú   Pérez ", uuid4(), EL_10)
    assert t.nombre == "Ñandú Pérez"


def test_nombre_muy_largo_se_recorta(jornada):
    t = s.anotar_en_fila(jornada.id, "x" * 300, uuid4(), EL_10)
    assert len(t.nombre) == 80


def test_cancelar_libera(jornada):
    a = por_app(jornada, 1)
    s.cancelar(a.id, EL_10, "paciente")
    assert por_app(jornada, 2).numero == 3


def test_cancelar_dos_veces_conserva_la_primera(jornada):
    a = por_app(jornada, 1)
    s.cancelar(a.id, EL_10, "paciente")
    s.cancelar(a.id, EL_DIA, "secretaria")
    a.refresh_from_db()
    assert (a.motivo, a.cancelado_en) == ("paciente", EL_10)


def test_cancelar_un_numero_que_ya_paso(jornada):
    turnos = [s.anotar_en_fila(jornada.id, f"V{i}", uuid4(), EL_DIA) for i in range(9)]
    for _ in range(8):
        s.siguiente(jornada.id, EL_DIA)
    s.cancelar(turnos[2].id, EL_DIA, "secretaria")
    assert s.anotar_en_fila(jornada.id, "Nueva", uuid4(), EL_DIA).numero == 10


def test_siguiente_saltea_cancelados(jornada):
    turnos = [s.anotar_en_fila(jornada.id, f"V{i}", uuid4(), EL_10) for i in range(3)]
    s.cancelar(turnos[1].id, EL_10, "secretaria")
    assert [s.siguiente(jornada.id, EL_DIA), s.siguiente(jornada.id, EL_DIA)] == [1, 4]
    assert codigo_de(s.siguiente, jornada.id, EL_DIA) == "no_hay_mas"
    jornada.refresh_from_db()
    assert jornada.numero_actual == 4


def test_el_primer_siguiente_marca_la_llegada(jornada):
    anotar(jornada, 2)
    s.siguiente(jornada.id, a_las(12, "17:05"))
    s.siguiente(jornada.id, a_las(12, "17:20"))
    jornada.refresh_from_db()
    assert (jornada.llego_en, jornada.ultimo_movimiento) == (a_las(12, "17:05"), a_las(12, "17:20"))
    assert s.volver(jornada.id, a_las(12, "17:21")) == 1
    assert s.volver(jornada.id, a_las(12, "17:22")) == 0
    jornada.refresh_from_db()
    assert jornada.llego_en is None


def test_personas_antes(jornada):
    turnos = [s.anotar_en_fila(jornada.id, f"V{i}", uuid4(), a_las(11, "21:00")) for i in range(7)]
    for _ in range(4):
        s.siguiente(jornada.id, EL_DIA)
    assert s.personas_antes(turnos[6]) == 3


def test_personas_antes_si_ya_esta_adentro(jornada):
    t = s.anotar_en_fila(jornada.id, "V", uuid4(), EL_DIA)
    s.siguiente(jornada.id, EL_DIA)
    assert s.personas_antes(t) == 0


def test_codigo_del_mostrador(agenda, jornada):
    con_lista_abierta(jornada, EL_DIA)
    codigo = jornada.codigo_mostrador
    t = s.anotar_en_mostrador(jornada.id, crear_cuenta(1), codigo, uuid4(), EL_DIA)
    assert (t.numero, t.origen, t.nombre) == (1, "mostrador", "Persona Inventada 1")
    jornada.refresh_from_db()
    assert jornada.codigo_mostrador != codigo
    dos = crear_cuenta(2)
    assert codigo_de(s.anotar_en_mostrador, jornada.id, dos, codigo, uuid4(), EL_DIA) == "codigo_incorrecto"
    nuevo = jornada.codigo_mostrador
    assert (
        codigo_de(s.anotar_en_mostrador, jornada.id, dos, nuevo, uuid4(), a_las(11, "16:30"))
        == "solo_en_el_dia"
    )


def test_fila_completa(jornada):
    anotar(jornada, 12, EL_DIA)
    assert codigo_de(s.anotar_en_fila, jornada.id, "Tarde", uuid4(), EL_DIA) == "sin_lugar"


def test_no_atiende_no_da_turnos(jornada, cuenta):
    jornada.no_atiende_en = EL_10
    con_lista_abierta(jornada, EL_DIA)
    assert codigo_de(s.anotar_en_fila, jornada.id, "Rosa", uuid4(), EL_10) == "no_atiende"
    assert codigo_de(s.tomar_por_app, jornada.id, cuenta, uuid4(), EL_10) == "no_atiende"
    args = (jornada.id, cuenta, jornada.codigo_mostrador, uuid4(), EL_DIA)
    assert codigo_de(s.anotar_en_mostrador, *args) == "no_atiende"
    assert s.disponibles(jornada, EL_10) == s.Disponibles(fila=0, app=0)


def test_otro_dia_es_otro_turno(agenda, jornada, cuenta):
    otra = crear_jornada(agenda, date(2027, 1, 13))
    s.tomar_por_app(jornada.id, cuenta, uuid4(), EL_10)
    assert s.tomar_por_app(otra.id, cuenta, uuid4(), EL_10).numero == 3
