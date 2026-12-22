"""Las pantallas del paciente que se actualizan solas mientras las está mirando."""

import re
from uuid import uuid4

import pytest
from playwright.sync_api import expect

from tests.ayudas import a_las, crear_cuenta
from turnos.models import Turno
from turnos.servicios.turnos import cancelar, tomar_por_app

ACTUALIZAR = "() => document.querySelectorAll('[data-vivo]').forEach((n) => htmx.trigger(n, 'volvio'))"


@pytest.fixture
def turno(page, base, entrar, jornada, medico, hora):
    """Rosa mirando su turno del martes, el lunes al mediodía."""
    hora.poner(11, "12:00")
    rosa = crear_cuenta(1, "Rosa Giménez")
    entrar(rosa)
    return tomar_por_app(jornada.id, rosa, uuid4(), hora.valor)


def actualizar(page):
    with page.expect_response(lambda r: r.request.headers.get("hx-request") == "true"):
        page.evaluate(ACTUALIZAR)
    page.wait_for_timeout(150)


def test_no_puedo_ir_no_se_cierra_solo(page, base, turno):
    page.goto(f"{base}/mis-turnos")
    page.get_by_text("No puedo ir").click()
    boton = page.get_by_role("button", name="Cancelar turno")
    expect(boton).to_be_visible()
    actualizar(page)
    expect(boton).to_be_visible()
    page.get_by_text("No puedo ir").click()
    cancelar(turno.id, a_las(11, "12:01"), "secretaria")
    actualizar(page)
    expect(page.get_by_text("El consultorio canceló este turno.")).to_be_visible()


def test_si_la_sesion_vence_lleva_a_ingresar_y_no_queda_en_blanco(page, base, context, turno):
    page.goto(f"{base}/mis-turnos")
    expect(page.get_by_text("Dr. Raúl Benítez")).to_be_visible()
    context.clear_cookies(name="eike_sesion")
    page.evaluate(ACTUALIZAR)
    page.wait_for_url(re.compile(r"/ingresar\?volver=/mis-turnos"))


def test_el_numero_cambia_solo_en_la_pantalla_de_listo(page, base, turno, jornada):
    page.goto(f"{base}/turno/{turno.id}/listo")
    expect(page.get_by_role("heading", name="Listo. Sos el número 3")).to_be_visible()
    Turno.objects.filter(pk=turno.pk).update(cupo=jornada.cupo_set.get(numero=6), numero_anterior=3)
    actualizar(page)
    expect(page.get_by_role("heading", name="Ahora sos el número 6")).to_be_visible()
    expect(page.get_by_text("Tu número cambió: antes eras el 3.")).to_be_visible()


def test_si_se_cancela_mirando_listo_va_a_mis_turnos(page, base, turno):
    page.goto(f"{base}/turno/{turno.id}/listo")
    cancelar(turno.id, a_las(11, "12:01"), "secretaria")
    page.evaluate(ACTUALIZAR)
    page.wait_for_url(f"{base}/mis-turnos")
    expect(page.get_by_text("El consultorio canceló este turno.")).to_be_visible()


def test_sacar_para_la_mama_con_un_turno_ya_sacado(page, base, entrar, agenda, jornada, medico, hora):
    hora.poner(11, "12:00")
    rosa, elena = crear_cuenta(1, "Rosa Giménez"), crear_cuenta(2, "Elena Paz")
    entrar(rosa, elena)
    page.goto(f"{base}/jornada/{jornada.id}/turno")
    page.get_by_role("button", name="Confirmar turno").click()
    page.get_by_role("link", name="Ver el consultorio").click()
    page.get_by_role("link", name="Sacar para otra persona").click()
    ya = page.get_by_text(re.compile("ya tiene turno para ese día"))
    expect(ya).to_be_visible()
    page.get_by_text("Es para otra persona").click()
    de_quien = Turno.objects.get().cuenta
    otra = elena if de_quien == rosa else rosa
    page.get_by_role("button", name=otra.nombre).click()
    page.get_by_role("button", name="Confirmar turno").click()
    page.get_by_role("link", name="Ver el consultorio").click()
    expect(page.get_by_role("link", name="Tenés el 3 y el 6")).to_be_visible()
    assert {t.cuenta for t in Turno.objects.all()} == {rosa, elena}
