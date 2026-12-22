from datetime import timedelta
from uuid import uuid4

import pytest
from django.core.management import call_command

from tests.ayudas import a_las, crear_cuenta
from turnos import reloj
from turnos.models import CodigoErrado, Cuenta, IntentoIngreso, Jornada, Mensaje, Turno
from turnos.servicios.cuentas import borrar_cuenta
from turnos.servicios.turnos import anotar_en_fila, tomar_por_app


@pytest.fixture
def pasan_los_dias(monkeypatch):
    def pasar(desde, dias):
        monkeypatch.setattr(reloj, "ahora", lambda: desde + timedelta(days=dias))
        call_command("borrar_datos_viejos", verbosity=0)

    return pasar


def test_a_los_30_dias_el_turno_queda_sin_nombre_ni_cuenta(jornada, cuenta, pasan_los_dias):
    dia = a_las(12, "18:00")
    de_app = tomar_por_app(jornada.id, cuenta, uuid4(), a_las(11, "10:00"))
    de_fila = anotar_en_fila(jornada.id, "Rosa", uuid4(), a_las(12, "16:05"))
    pasan_los_dias(dia, 30)
    de_app.refresh_from_db()
    assert (de_app.cuenta, de_app.nombre) == (cuenta, cuenta.nombre)
    pasan_los_dias(dia, 31)
    for t in (de_app, de_fila):
        numero = t.numero
        t.refresh_from_db()
        assert (t.cuenta, t.nombre, t.numero) == (None, "", numero)
    assert Cuenta.objects.filter(pk=cuenta.pk).exists()


def _intento(cuando):
    return IntentoIngreso.objects.create(
        id=uuid4(), dni="30000001", celular="+5493777400001", vence_en=cuando, creado_en=cuando
    )


def test_los_intentos_de_ingreso_duran_un_dia_y_los_mensajes_30(db, cuenta, pasan_los_dias):
    ahora = a_las(12, "10:00")
    _intento(ahora - timedelta(hours=25))
    reciente = _intento(ahora - timedelta(hours=23))
    CodigoErrado.objects.create(cuenta=cuenta, creado_en=ahora - timedelta(hours=25))
    for dias in (31, 29):
        Mensaje.objects.create(
            tipo="no_atiende", celular="+549377", clave=str(dias), creado_en=ahora - timedelta(days=dias)
        )
    pasan_los_dias(ahora, 0)
    assert list(IntentoIngreso.objects.all()) == [reciente]
    assert not CodigoErrado.objects.exists()
    assert [m.clave for m in Mensaje.objects.all()] == ["29"]


def test_borrar_una_cuenta_la_saca_de_sus_turnos_y_libera_los_que_vienen(jornada, cuenta):
    vecina = crear_cuenta(2, "Elena Paz", celular=cuenta.celular)
    suyo = tomar_por_app(jornada.id, cuenta, uuid4(), a_las(11, "10:00"))
    ajeno = tomar_por_app(jornada.id, vecina, uuid4(), a_las(11, "10:01"))
    borrar_cuenta(cuenta, a_las(11, "11:00"))
    suyo.refresh_from_db()
    ajeno.refresh_from_db()
    assert (suyo.cuenta, suyo.nombre, suyo.motivo) == (None, "", Turno.Motivo.PACIENTE)
    assert suyo.cancelado_en
    assert (ajeno.cuenta, ajeno.nombre, ajeno.cancelado_en) == (vecina, "Elena Paz", None)
    assert not Cuenta.objects.filter(dni=cuenta.dni).exists()


def test_borrar_una_cuenta_no_cancela_los_turnos_que_ya_pasaron(jornada, cuenta):
    turno = tomar_por_app(jornada.id, cuenta, uuid4(), a_las(11, "10:00"))
    borrar_cuenta(cuenta, a_las(13, "11:00"))
    turno.refresh_from_db()
    assert (turno.cuenta, turno.nombre, turno.cancelado_en) == (None, "", None)


def test_si_ya_la_atendieron_hoy_el_numero_no_se_libera(jornada, cuenta):
    turno = tomar_por_app(jornada.id, cuenta, uuid4(), a_las(11, "10:00"))
    Jornada.objects.filter(pk=jornada.pk).update(numero_actual=turno.numero)
    borrar_cuenta(cuenta, a_las(12, "18:00"))
    turno.refresh_from_db()
    assert (turno.nombre, turno.cancelado_en) == ("", None)


def test_borrar_una_cuenta_borra_sus_whatsapp_salvo_que_otro_use_ese_celular(cuenta):
    vecina = crear_cuenta(2, "Elena Paz", celular=cuenta.celular)
    Mensaje.objects.create(tipo="no_atiende", celular=cuenta.celular, clave="a", creado_en=a_las(10, "10:00"))
    borrar_cuenta(cuenta, a_las(11, "11:00"))
    assert Mensaje.objects.count() == 1
    borrar_cuenta(vecina, a_las(11, "11:01"))
    assert Mensaje.objects.count() == 0
