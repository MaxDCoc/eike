"""Los cupos, desde el navegador: cambiarlos, ofrecer los que sobran y sumar a alguien cuando ya no quedan."""

import re
from uuid import uuid4

import pytest
from playwright.sync_api import expect

from tests.ayudas import a_las, crear_cuenta
from tests.e2e.conftest import abrir_sesion, quedaron_guardados, se_corta_internet
from turnos.models import Turno
from turnos.servicios.cupos import reparto
from turnos.servicios.jornadas import crear_jornada, responder
from turnos.servicios.turnos import anotar_en_fila, tomar_por_app


@pytest.fixture
def lista(page, base, entrar, agenda, jornada, secretaria, tarde):
    responder(jornada.id, secretaria, "atiende", a_las(12, "13:30"))
    entrar(secretaria)
    page.goto(f"{base}/agenda/{agenda.id}/lista")
    expect(page.get_by_label("Nombre", exact=True)).to_be_enabled()
    return page


def llenar(jornada, cuantos):
    for n in range(1, cuantos + 1):
        anotar_en_fila(jornada.id, f"Vecina {n}", uuid4(), a_las(12, "16:05"))


def anotar(p, nombre):
    p.get_by_label("Nombre", exact=True).fill(nombre)
    p.keyboard.press("Enter")


def dados(jornada):
    return dict(
        Turno.objects.filter(jornada=jornada, cancelado_en=None).values_list("nombre", "cupo__numero")
    )


def test_cambiar_los_cupos_desde_el_calendario(page, base, entrar, agenda, jornada, secretaria, hora):
    hora.poner(10, "12:00")
    tomar_por_app(jornada.id, crear_cuenta(1, "Luis Sosa"), uuid4(), hora.valor)
    entrar(secretaria)
    page.goto(f"{base}/agenda/{agenda.id}/calendario")
    page.get_by_role("link", name=re.compile("martes 12")).click()
    detalle = page.locator("#detalle")
    expect(detalle.get_by_text("8 para la fila y 4 para la app")).to_be_visible()
    detalle.get_by_role("button", name="Uno más, cuántos atiende").click(click_count=2)
    detalle.get_by_role("button", name="Uno menos, de esos, por la app").click()
    expect(detalle.get_by_text("11 para la fila y 3 para la app")).to_be_visible()
    detalle.get_by_role("button", name="Guardar cupos").click()
    expect(page.get_by_text("Cupos guardados: 11 para la fila y 3 para la app")).to_be_visible()
    r = reparto(jornada, hora.valor)
    assert (r.total, r.app, r.dados) == (14, 3, 1)
    assert dados(jornada) == {"Luis Sosa": 3}


def test_sin_numeros_avisa_y_pide_confirmar(lista, jornada):
    llenar(jornada, 12)
    expect(lista.get_by_text("No quedan números. Si anotás a alguien más")).to_be_visible(timeout=12_000)
    anotar(lista, "Juan Pérez")
    dialogo = lista.get_by_role("dialog")
    expect(dialogo.get_by_role("heading", name="No quedan números para hoy")).to_be_visible()
    expect(dialogo).to_contain_text("Si sumás a Juan Pérez, va al final con el 13")

    dialogo.get_by_role("button", name="No sumar").click()
    expect(dialogo).to_have_count(0)
    # Lo escrito sigue ahí, y nadie quedó anotado.
    expect(lista.get_by_label("Nombre", exact=True)).to_have_value("Juan Pérez")
    assert "Juan Pérez" not in dados(jornada)

    lista.get_by_role("button", name="Sumar", exact=True).click()
    dialogo.get_by_role("button", name="Sí, sumar con el 13").click()
    expect(lista.locator(".papelito")).to_contain_text("Juan Pérez")
    expect(lista.get_by_label("Nombre", exact=True)).to_have_value("")
    expect(lista.get_by_text("Todo guardado")).to_be_visible()
    lista.wait_for_timeout(300)
    assert dados(jornada)["Juan Pérez"] == 13


def test_un_enter_de_mas_no_suma_a_nadie(lista, jornada):
    llenar(jornada, 12)
    expect(lista.get_by_text("No quedan números. Si anotás a alguien más")).to_be_visible(timeout=12_000)
    anotar(lista, "Juan Pérez")
    expect(lista.get_by_role("dialog")).to_be_visible()
    lista.keyboard.press("Enter")
    lista.keyboard.press("Enter")
    lista.wait_for_timeout(500)
    expect(lista.get_by_role("dialog")).to_be_visible()
    assert "Juan Pérez" not in dados(jornada)
    # Con el teclado, el primer Tab llega al botón.
    lista.keyboard.press("Tab")
    expect(lista.get_by_role("button", name="Sí, sumar con el 13")).to_be_focused()


def test_sumar_sin_internet(lista, context, jornada):
    llenar(jornada, 12)
    expect(lista.get_by_text("No quedan números. Si anotás a alguien más")).to_be_visible(timeout=12_000)
    se_corta_internet(context, lista)
    for numero, nombre in ((13, "Juan"), (14, "Ema")):
        anotar(lista, nombre)
        lista.get_by_role("button", name=f"Sí, sumar con el {numero}").click()
        expect(lista.locator(".papelito")).to_contain_text(nombre)
    quedaron_guardados(lista, 2)
    context.set_offline(False)
    expect(lista.get_by_text("Todo guardado")).to_be_visible(timeout=12_000)
    hay = dados(jornada)
    assert (hay["Juan"], hay["Ema"]) == (13, 14)


def test_los_que_sobran_se_ofrecen_en_la_app_y_vuelven(lista, base, agenda, jornada, otro_equipo):
    llenar(jornada, 2)
    vecino = otro_equipo()
    abrir_sesion(vecino.context, base, crear_cuenta(1, "Luis Sosa"))
    publica = f"{base}/c/{agenda.consultorio.slug}"
    vecino.goto(publica)
    expect(vecino.get_by_role("link", name="Sacar turno para hoy")).to_have_count(0)

    expect(lista.get_by_text("Quedan 10 números")).to_be_visible(timeout=12_000)
    lista.get_by_role("button", name="Pasar a la app").click()
    dialogo = lista.get_by_role("dialog")
    expect(dialogo.get_by_text("5 para la fila y 5 en la app")).to_be_visible()
    dialogo.get_by_role("button", name=re.compile("Uno menos")).click(click_count=2)
    dialogo.get_by_role("button", name="Guardar").click()
    expect(lista.get_by_text("Quedan 7 para la fila y 3 en la app")).to_be_visible()

    vecino.reload()
    vecino.get_by_role("link", name="Sacar turno para hoy").click()
    expect(vecino.get_by_text("Es para hoy: salí con tiempo.")).to_be_visible()
    vecino.get_by_role("button", name="Confirmar turno").click()
    expect(vecino.get_by_role("heading", name="Listo. Sos el número 10")).to_be_visible()

    expect(lista.get_by_text("Quedan 7 para la fila y 2 en la app")).to_be_visible(timeout=12_000)
    lista.get_by_role("button", name="Cambiar", exact=True).click()
    dialogo.get_by_role("button", name="Traer todos a la fila").click()
    expect(lista.get_by_text("Quedan 9 números")).to_be_visible()
    vecino.goto(publica)
    expect(vecino.get_by_role("link", name=re.compile("Sacar para otra persona"))).to_have_count(0)
    anotar(lista, "Ana")
    expect(lista.locator(".papelito")).to_contain_text("3")


def test_si_se_llena_la_fila_puede_dar_uno_de_la_app(lista, jornada):
    llenar(jornada, 10)
    expect(lista.get_by_text("Quedan 2 números")).to_be_visible(timeout=12_000)
    lista.get_by_role("button", name="Pasar a la app").click()
    lista.get_by_role("spinbutton", name="Cuántos, de los 2 que quedan").fill("2")
    lista.get_by_role("button", name="Guardar").click()
    expect(lista.get_by_text("Quedan 2 en la app y ninguno para la fila")).to_be_visible()
    anotar(lista, "Juan")
    dialogo = lista.get_by_role("dialog")
    expect(dialogo.get_by_role("heading", name="No quedan números para la fila")).to_be_visible()
    dialogo.get_by_role("button", name="Darle uno de la app").click()
    expect(lista.locator(".papelito")).to_contain_text("Juan")
    expect(lista.get_by_text("Queda 1 en la app y ninguno para la fila")).to_be_visible()
    lista.wait_for_timeout(300)
    assert dados(jornada)["Juan"] == 11


def test_la_lista_dice_que_la_app_ya_no_da_turnos(lista, jornada):
    llenar(jornada, 1)
    expect(lista.get_by_text("Quedan 11 números")).to_be_visible(timeout=12_000)
    lista.get_by_role("button", name="Pasar a la app").click()
    lista.get_by_role("button", name="Guardar").click()
    expect(lista.get_by_text("Quedan 5 para la fila y 6 en la app")).to_be_visible()
    lista.get_by_role("button", name="Siguiente").click()
    expect(lista.get_by_text("Entró la última persona: la app ya no da turnos.")).to_be_visible()


def test_desde_otro_dia_de_la_lista_se_llega_a_sus_cupos(lista, agenda):
    crear_jornada(agenda, a_las(13, "10:00").date())
    lista.reload()
    lista.get_by_role("button", name="Miércoles 13").click()
    lista.get_by_role("link", name="Cambiar los cupos de este día").click()
    expect(lista.get_by_role("heading", name="Miércoles 13 de enero")).to_be_visible()
    lista.get_by_role("link", name="Lista de hoy").click()
    expect(lista.get_by_label("Nombre", exact=True)).to_be_enabled()
