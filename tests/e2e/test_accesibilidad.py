"""Que se pueda usar con lector de pantalla, con teclado y en el celular más angosto."""

import gzip
import re
from pathlib import Path
from uuid import uuid4

import pytest
from django.conf import settings
from playwright.sync_api import expect

from tests.ayudas import a_las, crear_cuenta
from tests.e2e.conftest import abrir_sesion, lista_para_sin_internet, quedaron_guardados
from turnos.models import Turno
from turnos.servicios.jornadas import crear_jornada, responder
from turnos.servicios.turnos import anotar_en_fila, mover, tomar_por_app

AXE = Path(settings.BASE_DIR, "lista/node_modules/axe-core/axe.min.js")

PANTALLAS = [
    "/",
    "/ingresar",
    "/c/{slug}",
    "/jornada/{otra}/turno",
    "/jornada/{hoy}/mostrador",
    "/mis-turnos",
    "/turno/{turno}/listo",
    "/agenda/{agenda}/hoy",
    "/agenda/{agenda}/calendario?mes=2027-01&dia=2027-01-13",
    "/agenda/{agenda}/lista",
    "/dev/",
    "/no-existe",
]


@pytest.fixture
def abrir(page, base, entrar, agenda, jornada, medico, secretaria, tarde):
    """Un día empezado, con turnos en los dos canales, visto por alguien que tiene los tres roles abiertos."""
    otra = crear_jornada(agenda, a_las(13, "10:00").date())
    rosa = crear_cuenta(5, "María de los Ángeles Fernández de Sotomayor")
    turno = tomar_por_app(jornada.id, rosa, uuid4(), a_las(11, "15:00"))
    tomar_por_app(otra.id, crear_cuenta(6), uuid4(), a_las(11, "15:00"))
    responder(jornada.id, medico, "atiende", a_las(12, "11:00"))
    mover(jornada, 1, a_las(12, "16:05"))
    entrar(medico, secretaria, rosa)
    datos = {
        "slug": agenda.consultorio.slug,
        "otra": otra.id,
        "hoy": jornada.id,
        "agenda": agenda.id,
        "turno": turno.id,
    }

    def ir(ruta):
        page.goto(base + ruta.format(**datos))
        if "/lista" in ruta:
            expect(page.get_by_label("Nombre", exact=True)).to_be_enabled()
        return page

    return ir


@pytest.mark.parametrize("ruta", PANTALLAS)
@pytest.mark.parametrize("ancho", [320, 1280])
def test_sin_barreras_ni_desborde(abrir, page, ruta, ancho):
    page.set_viewport_size({"width": ancho, "height": 760})
    abrir(ruta)
    revisar(page, ancho)


def revisar(page, ancho):
    assert page.evaluate("document.documentElement.scrollWidth") <= ancho
    page.evaluate(AXE.read_text(encoding="utf-8"))
    problemas = page.evaluate(
        """async () => (await axe.run(document, { runOnly: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'] }))
            .violations.map(v => `${v.impact} ${v.id}: ${v.nodes.slice(0, 3).map(n => n.target.join(' ')).join(' | ')}`)"""
    )
    assert problemas == []


@pytest.mark.parametrize("ancho", [320, 1280])
def test_lo_que_se_ve_cuando_algo_cambia(page, base, entrar, agenda, jornada, medico, hora, ancho):
    """Los avisos aparecen pocas veces, pero son lo más importante que Eike tiene para decir."""
    page.set_viewport_size({"width": ancho, "height": 760})
    publica = f"{base}/c/{agenda.consultorio.slug}"
    hora.poner(11, "10:00")
    rosa, elena = crear_cuenta(5, "Rosa Giménez"), crear_cuenta(6, "Elena Paz")
    for cuenta in (rosa, elena):
        entrar(cuenta)
        page.goto(f"{base}/jornada/{jornada.id}/turno")
        page.get_by_role("button", name="Confirmar turno").click()
        page.get_by_role("heading", name=re.compile("Listo")).wait_for()
    page.goto(publica)
    expect(page.get_by_role("link", name="Sacar para otra persona")).to_be_visible()
    revisar(page, ancho)

    hora.poner(12, "14:10")
    page.goto(publica)
    expect(page.get_by_role("link", name=re.compile("Llamar al"))).to_be_visible()
    revisar(page, ancho)

    mia = Turno.objects.get(cuenta=elena)
    Turno.objects.filter(pk=mia.pk).update(cupo=jornada.cupo_set.get(numero=12), numero_anterior=6)
    entrar(elena)
    for ruta in (publica, f"{base}/turno/{mia.id}/listo", f"{base}/mis-turnos"):
        page.goto(ruta)
        revisar(page, ancho)

    responder(jornada.id, medico, "no_atiende", a_las(12, "14:15"))
    for ruta in (publica, f"{base}/mis-turnos"):
        page.goto(ruta)
        revisar(page, ancho)

    entrar(medico)
    for ruta in ("hoy", "calendario?dia=2027-01-12"):
        page.goto(f"{base}/agenda/{agenda.id}/{ruta}")
        revisar(page, ancho)


@pytest.mark.parametrize("ancho", [320, 1280])
def test_la_lista_cuando_algo_anda_mal(
    page, base, context, entrar, agenda, jornada, secretaria, tarde, ancho
):
    page.set_viewport_size({"width": ancho, "height": 760})
    entrar(secretaria)
    page.goto(f"{base}/agenda/{agenda.id}/lista")
    expect(page.get_by_role("heading", name="¿El doctor atiende hoy?")).to_be_visible()
    revisar(page, ancho)
    lista_para_sin_internet(page)
    context.set_offline(True)
    for nombre in ("María de los Ángeles Fernández de Sotomayor", "Beto", "Carla"):
        page.get_by_label("Nombre", exact=True).fill(nombre)
        page.keyboard.press("Enter")
    expect(page.get_by_text("3 sin enviar", exact=True)).to_be_visible()
    revisar(page, ancho)
    anotar_en_fila(jornada.id, "Otra persona", uuid4(), a_las(12, "16:10"))
    context.set_offline(False)
    expect(page.get_by_text(re.compile("pasa del 1 al"))).to_be_visible(timeout=12_000)
    revisar(page, ancho)

    # Con algo sin enviar, desde otra página no se puede salir.
    context.set_offline(True)
    page.get_by_role("button", name="Todavía no sé").or_(
        page.get_by_label("Nombre", exact=True)
    ).first.wait_for()
    page.get_by_label("Nombre", exact=True).fill("Dora")
    page.keyboard.press("Enter")
    expect(page.get_by_text("1 sin enviar", exact=True)).to_be_visible()
    otra = context.new_page()
    quedaron_guardados(page, 1)
    page.close()
    context.set_offline(False)
    otra.set_viewport_size({"width": ancho, "height": 760})
    otra.goto(f"{base}/mis-turnos")
    otra.locator(".menu summary").click()
    otra.get_by_role("button", name="Salir").click()
    expect(otra.get_by_role("heading", name="Todavía no se puede salir")).to_be_visible()
    revisar(otra, ancho)


@pytest.mark.parametrize("ancho", [320, 1280])
def test_cambiar_cupos_y_sumar(page, base, entrar, agenda, jornada, secretaria, tarde, ancho):
    page.set_viewport_size({"width": ancho, "height": 760})
    responder(jornada.id, secretaria, "atiende", a_las(12, "13:30"))
    entrar(secretaria)
    page.goto(f"{base}/agenda/{agenda.id}/calendario?dia=2027-01-12")
    page.get_by_role("spinbutton", name="De esos, por la app").first.fill("40")
    page.get_by_role("button", name="Guardar cupos").click()
    expect(page.get_by_role("alert")).to_be_visible()
    revisar(page, ancho)

    for n in range(10):
        anotar_en_fila(jornada.id, f"Vecina {n}", uuid4(), a_las(12, "16:05"))
    page.goto(f"{base}/agenda/{agenda.id}/lista")
    page.get_by_role("button", name="Pasar a la app").click()
    page.get_by_role("button", name=re.compile("Uno más")).click()
    revisar(page, ancho)
    page.get_by_role("button", name="Guardar").click()
    expect(page.get_by_text("Quedan 2 en la app y ninguno para la fila")).to_be_visible()
    revisar(page, ancho)
    page.get_by_role("button", name="Cambiar", exact=True).click()
    revisar(page, ancho)
    page.get_by_role("button", name="Cancelar", exact=True).click()
    page.get_by_label("Nombre", exact=True).fill("María de los Ángeles Fernández de Sotomayor")
    page.keyboard.press("Enter")
    expect(page.get_by_role("button", name="Darle uno de la app")).to_be_visible()
    revisar(page, ancho)

    page.goto(f"{base}/c/{agenda.consultorio.slug}")
    page.get_by_role("link", name="Sacar turno para hoy").wait_for()
    revisar(page, ancho)
    page.get_by_role("link", name="Sacar turno para hoy").click()
    revisar(page, ancho)


def test_la_pagina_publica_pesa_menos_de_100_kb(abrir, page, base):
    pesos = {}

    def anotar(respuesta):
        if respuesta.ok and respuesta.url.startswith(base):
            cuerpo = respuesta.body()
            es_texto = re.search("text|javascript|json|svg", respuesta.headers.get("content-type", ""))
            pesos[respuesta.url] = len(gzip.compress(cuerpo)) if es_texto else len(cuerpo)

    page.on("response", anotar)
    abrir("/c/{slug}")
    page.wait_for_load_state("networkidle")
    assert len(pesos) > 4
    assert sum(pesos.values()) < 100_000, pesos


def test_se_puede_sacar_un_turno_sin_javascript(otro_equipo, base, agenda, jornada, hora):
    hora.poner(11, "10:00")
    pagina = otro_equipo(java_script_enabled=False)
    abrir_sesion(pagina.context, base, crear_cuenta(5, "Elena Paz"))
    pagina.goto(f"{base}/c/{agenda.consultorio.slug}")
    pagina.get_by_role("link", name=re.compile("Sacar turno para")).click()
    pagina.get_by_role("button", name="Confirmar turno").click()
    expect(pagina.get_by_role("heading", name=re.compile("Listo. Sos el número"))).to_be_visible()


def test_con_menos_movimiento_nada_se_mueve(abrir, page):
    """Con «reducir movimiento» activado, los cambios aparecen de una, sin un cuadro intermedio."""
    abrir("/agenda/{agenda}/lista")
    en_marcha = page.evaluate(
        """() => { const c = document.querySelector('.conexion'); c.style.fontSize = '3rem'; c.offsetWidth
            c.style.fontSize = '4rem'; c.offsetWidth; return c.getAnimations().length }"""
    )
    assert en_marcha == 0
