"""El médico que solo quiere atender: de todo lo demás se encarga la secretaria."""

import re
from uuid import uuid4

import pytest
from playwright.sync_api import expect

from tests.ayudas import a_las
from tests.e2e.conftest import abrir_sesion
from tests.e2e.test_accesibilidad import revisar
from turnos.servicios.jornadas import crear_jornada, responder
from turnos.servicios.turnos import anotar_en_fila


@pytest.mark.parametrize("ancho", [320, 1280])
def test_la_secretaria_se_encarga_de_todo(
    page, base, entrar, agenda, jornada, medico, secretaria, hora, otro_equipo, ancho
):
    page.set_viewport_size({"width": ancho, "height": 760})
    crear_jornada(agenda, a_las(13, "10:00").date())
    hora.poner(12, "15:50")
    entrar(secretaria)

    # Un toque, y al médico no le llega nada más.
    page.goto(f"{base}/agenda/{agenda.id}/calendario")
    page.get_by_role("button", name="Me encargo yo").click()
    expect(page.get_by_text("Al médico no le llega ningún mensaje: solo atiende.")).to_be_visible()
    expect(page.get_by_role("button", name="Preguntarle también al médico")).to_be_visible()
    revisar(page, ancho)

    # En la lista ya no dice que él puede contestar.
    page.goto(f"{base}/agenda/{agenda.id}/lista")
    expect(page.get_by_role("heading", name="¿El doctor atiende hoy?")).to_be_visible()
    expect(page.get_by_text("también puede contestar")).to_have_count(0)
    page.get_by_role("button", name="Sí", exact=True).click()
    page.get_by_label("Nombre", exact=True).fill("Rosa")
    page.keyboard.press("Enter")
    expect(page.locator(".papelito")).to_contain_text("Rosa")
    expect(page.get_by_text("atiende mañana?")).to_have_count(0)

    # Entra la última persona: es el momento de preguntarle por mañana.
    page.get_by_role("button", name="Siguiente").click()
    expect(page.get_by_text("¿Dr. Raúl Benítez atiende mañana?")).to_be_visible(timeout=12_000)
    revisar(page, ancho)
    page.get_by_role("link", name="Contestar").click()
    expect(page.get_by_role("heading", name="Miércoles 13 de enero")).to_be_in_viewport()
    revisar(page, ancho)
    page.get_by_role("button", name="Sí, atiende").click()
    expect(page.get_by_text("Confirmado a las 15:50")).to_be_in_viewport()
    revisar(page, ancho)
    page.get_by_role("link", name="Lista de hoy").click()
    expect(page.get_by_label("Nombre", exact=True)).to_be_enabled()
    expect(page.get_by_text("atiende mañana?")).to_have_count(0)

    # Si el médico igual entra, ve a su gente y nada que contestar.
    del_medico = otro_equipo()
    del_medico.set_viewport_size({"width": ancho, "height": 760})
    abrir_sesion(del_medico.context, base, medico)
    del_medico.goto(f"{base}/agenda/{agenda.id}/hoy")
    expect(del_medico.get_by_text("Rosa")).to_be_visible()
    expect(del_medico.get_by_role("button", name=re.compile("atiendo", re.I))).to_have_count(0)
    revisar(del_medico, ancho)


def test_avisar_que_no_atiende_manana_desde_el_recordatorio(
    page, base, entrar, agenda, jornada, secretaria, hora
):
    manana = crear_jornada(agenda, a_las(13, "10:00").date())
    anotar_en_fila(jornada.id, "Ana", uuid4(), a_las(12, "16:05"))
    responder(jornada.id, secretaria, "atiende", a_las(12, "13:30"))
    hora.poner(12, "18:10")
    entrar(secretaria)
    page.goto(f"{base}/agenda/{agenda.id}/lista")
    page.get_by_role("link", name="Contestar").click()
    page.locator(".por-confirmar").get_by_role("button", name="No atiende").click()
    page.get_by_role("button", name=re.compile("^Sí")).click()
    expect(page.get_by_text("Se avisó que no atiende.")).to_be_visible()
    manana.refresh_from_db()
    assert manana.no_atiende_en is not None
