"""Que se pueda usar con lector de pantalla, con teclado y en el celular más angosto."""

import gzip
import re
from pathlib import Path
from uuid import uuid4

import pytest
from django.conf import settings
from playwright.sync_api import expect

from tests.ayudas import a_las, crear_cuenta
from tests.e2e.conftest import abrir_sesion
from turnos.servicios.jornadas import crear_jornada, responder
from turnos.servicios.turnos import mover, tomar_por_app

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
    assert page.evaluate("document.documentElement.scrollWidth") <= ancho
    page.evaluate(AXE.read_text(encoding="utf-8"))
    problemas = page.evaluate(
        """async () => (await axe.run(document, { runOnly: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'] }))
            .violations.map(v => `${v.impact} ${v.id}: ${v.nodes.slice(0, 3).map(n => n.target.join(' ')).join(' | ')}`)"""
    )
    assert problemas == []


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
