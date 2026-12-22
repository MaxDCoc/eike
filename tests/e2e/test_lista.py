"""La lista de la secretaria, con y sin internet, como la va a usar ella."""

import re
from uuid import uuid4

import pytest
from playwright.sync_api import expect

from tests.ayudas import a_las, crear_cuenta
from tests.e2e.conftest import lista_para_sin_internet, quedaron_guardados, se_corta_internet
from turnos.models import Turno
from turnos.servicios.jornadas import crear_jornada, responder
from turnos.servicios.lista import tomar_lista
from turnos.servicios.turnos import tomar_por_app


@pytest.fixture
def lista(page, base, entrar, agenda, jornada, medico, secretaria, tarde):
    """La lista de hoy abierta, con el médico confirmado."""
    responder(jornada.id, medico, "atiende", a_las(12, "11:00"))
    entrar(secretaria)
    page.goto(f"{base}/agenda/{agenda.id}/lista")
    expect(campo(page)).to_be_enabled()
    return page


def campo(p):
    return p.get_by_label("Nombre", exact=True)


def anotar(p, nombre):
    campo(p).fill(nombre)
    campo(p).press("Enter")


def filas(p):
    return p.locator("[data-lista=esperan] .persona")


def se_ve(p) -> list[tuple[int, str]]:
    return [(int(f.locator("b").inner_text()), f.locator(".nombre").inner_text()) for f in filas(p).all()]


def en_el_servidor(jornada) -> list[tuple[int, str]]:
    return list(
        Turno.objects.filter(jornada=jornada, cancelado_en=None)
        .order_by("cupo__numero")
        .values_list("cupo__numero", "nombre")
    )


def llego_al_servidor(p, jornada, cuantos: int):
    for _ in range(240):
        if len(en_el_servidor(jornada)) == cuantos:
            return
        p.wait_for_timeout(50)
    raise AssertionError(f"El servidor tiene {en_el_servidor(jornada)}")


def test_anotar_con_enter_deja_todo_listo_para_el_siguiente(lista, jornada):
    anotar(lista, "Rosa")
    expect(filas(lista)).to_have_count(1)
    expect(campo(lista)).to_have_value("")
    expect(campo(lista)).to_be_focused()
    expect(lista.locator(".papelito")).to_contain_text("Rosa")
    llego_al_servidor(lista, jornada, 1)
    assert en_el_servidor(jornada) == [(1, "Rosa")]
    expect(lista.get_by_text("Todo guardado")).to_be_visible()


def test_dos_enter_seguidos_anotan_una_sola_vez(lista, jornada):
    campo(lista).fill("Rosa")
    lista.keyboard.press("Enter")
    lista.keyboard.press("Enter")
    llego_al_servidor(lista, jornada, 1)
    lista.wait_for_timeout(400)
    assert se_ve(lista) == en_el_servidor(jornada) == [(1, "Rosa")]


def test_un_corte_de_internet_no_pierde_ni_repite_nada(lista, context, jornada, base):
    lista_para_sin_internet(lista)
    expect(lista.locator("[data-codigo]")).to_be_visible()
    context.set_offline(True)
    for nombre in ("Ana", "Beto", "Carla"):
        anotar(lista, nombre)
    expect(lista.get_by_text("Sin internet. Seguí anotando: se envía solo cuando vuelva.")).to_be_visible()
    expect(lista.get_by_text("3 sin enviar", exact=True)).to_be_visible()
    expect(lista.locator("[data-codigo]")).to_have_count(0)
    lista.get_by_role("button", name="Siguiente").click()
    expect(lista.locator(".mando .numero")).to_have_text("1")
    antes = se_ve(lista)
    assert en_el_servidor(jornada) == []

    # Se cierra la página y se abre de nuevo, todavía sin internet.
    ruta = lista.url
    quedaron_guardados(lista, 4)
    lista.close()
    otra = context.new_page()
    otra.goto(ruta)
    expect(filas(otra)).to_have_count(2)
    assert se_ve(otra) == antes
    expect(otra.locator(".mando .numero")).to_have_text("1")
    expect(otra.get_by_text("3 sin enviar", exact=True)).to_be_visible()

    context.set_offline(False)
    expect(otra.get_by_text("Todo guardado")).to_be_visible(timeout=12_000)
    jornada.refresh_from_db()
    assert jornada.numero_actual == 1
    assert [n for _, n in en_el_servidor(jornada)] == ["Ana", "Beto", "Carla"]
    assert en_el_servidor(jornada)[1:] == antes
    expect(otra.locator("[data-codigo]")).to_be_visible()


def test_si_el_numero_cambio_mientras_no_habia_internet_avisa(lista, context, jornada, medico):
    se_corta_internet(context, lista)
    anotar(lista, "Juan M.")
    expect(lista.get_by_text("1 sin enviar", exact=True)).to_be_visible()
    # Mientras tanto, otro equipo le dio ese número a otra persona.
    Turno.objects.create(
        jornada=jornada,
        cupo=jornada.cupo_set.get(numero=1),
        origen="fila",
        nombre="Otra Persona",
        clave_envio=uuid4(),
        creado_en=a_las(12, "16:11"),
    )
    context.set_offline(False)
    aviso = lista.get_by_text(re.compile(r"Juan M\. pasa del 1 al \d+\. Avisale\."))
    expect(aviso).to_be_visible(timeout=12_000)
    lista.reload()
    expect(aviso).to_be_visible()
    lista.get_by_role("button", name="Listo").click()
    expect(aviso).to_have_count(0)


def test_si_el_medico_aviso_que_no_atiende_dice_a_quienes_avisar(lista, context, jornada, medico):
    se_corta_internet(context, lista)
    anotar(lista, "Ana")
    anotar(lista, "Beto")
    responder(jornada.id, medico, "no_atiende", a_las(12, "16:15"))
    context.set_offline(False)
    aviso = lista.locator(".aviso", has_text="El médico no atiende hoy. Avisales a:")
    expect(aviso).to_contain_text("Ana, Beto", timeout=12_000)


def test_sesion_vencida_no_pierde_lo_anotado(lista, context, jornada, base, entrar, secretaria):
    se_corta_internet(context, lista)
    for nombre in ("Ana", "Beto", "Carla"):
        anotar(lista, nombre)
    context.clear_cookies(name="eike_sesion")
    context.set_offline(False)
    expect(lista.get_by_text("Ingresá de nuevo para enviar 3 anotados.")).to_be_visible(timeout=12_000)
    lista.get_by_text("Opciones").click()
    lista.get_by_role("button", name="Salir").click()
    expect(lista.get_by_role("heading", name="Todavía no se puede salir")).to_be_visible()
    lista.get_by_role("button", name="Entendido").click()
    entrar(secretaria)
    lista.reload()
    expect(lista.get_by_text("Todo guardado")).to_be_visible(timeout=12_000)
    assert [n for _, n in en_el_servidor(jornada)] == ["Ana", "Beto", "Carla"]


def test_salir_borra_los_nombres_de_este_equipo(lista, base, jornada):
    anotar(lista, "Ana")
    llego_al_servidor(lista, jornada, 1)
    expect(lista.get_by_text("Todo guardado")).to_be_visible()
    lista.get_by_text("Opciones").click()
    lista.get_by_role("button", name="Salir").click()
    lista.locator("dialog").get_by_role("button", name="Salir").click()
    lista.wait_for_url(f"{base}/")
    assert "Ana" not in lista.evaluate(TODO_LO_GUARDADO)


def test_sin_haberla_abierto_hoy_con_internet_manda_al_cuaderno(
    page, base, context, entrar, agenda, jornada, medico, secretaria, hora
):
    crear_jornada(agenda, a_las(13, "10:00").date())
    hora.poner(12, "16:10")
    responder(jornada.id, medico, "atiende", a_las(12, "11:00"))
    entrar(secretaria)
    page.goto(f"{base}/agenda/{agenda.id}/lista")
    expect(campo(page)).to_be_enabled()
    anotar(page, "Ana de Ayer")
    llego_al_servidor(page, jornada, 1)
    expect(page.get_by_text("Todo guardado")).to_be_visible()
    lista_para_sin_internet(page)
    # Al día siguiente, sin internet. El navegador se entera de la fecha por su propio reloj.
    page.evaluate(PASAR_UN_DIA)
    context.set_offline(True)
    page.reload()
    expect(page.get_by_role("heading", name="Para empezar hace falta internet.")).to_be_visible()
    expect(page.get_by_text("Mientras tanto, usá el cuaderno.")).to_be_visible()
    assert "Ana de Ayer" not in page.evaluate(TODO_LO_GUARDADO)


def test_no_atiende_necesita_internet(lista, context, jornada):
    anotar(lista, "Ana")
    llego_al_servidor(lista, jornada, 1)
    se_corta_internet(context, lista)
    anotar(lista, "Beto")
    expect(lista.get_by_text("1 sin enviar", exact=True)).to_be_visible()
    lista.get_by_text("Opciones").click()
    lista.get_by_role("button", name="El doctor no atiende hoy").click()
    expect(
        lista.get_by_text(
            "Para avisar que no atiende hace falta internet. Usá el link de WhatsApp desde un celular con datos."
        )
    ).to_be_visible()
    lista.get_by_role("button", name="Entendido").click()
    context.set_offline(False)
    llego_al_servidor(lista, jornada, 2)
    expect(lista.get_by_text("Todo guardado")).to_be_visible(timeout=12_000)
    lista.get_by_text("Opciones").click()
    lista.get_by_role("button", name="El doctor no atiende hoy").click()
    expect(lista.get_by_role("heading", name="¿Seguro? Se cancelan todos los turnos de hoy.")).to_be_visible()
    lista.get_by_role("button", name="Sí, no atiende").click()
    expect(lista.get_by_role("heading", name="Hoy no atiende")).to_be_visible()
    assert en_el_servidor(jornada) == []


def test_pregunta_si_atiende_sin_tapar_lo_que_estaba_escribiendo(
    page, base, entrar, agenda, jornada, secretaria, tarde
):
    entrar(secretaria)
    page.goto(f"{base}/agenda/{agenda.id}/lista")
    pregunta = page.get_by_role("heading", name="¿El doctor atiende hoy?")
    expect(pregunta).to_be_visible()
    page.get_by_role("button", name="Todavía no sé").click()
    expect(campo(page)).to_be_enabled()
    campo(page).fill("Rosa Gim")
    tarde.poner(12, "16:26")
    expect(pregunta).to_be_visible(timeout=9_000)
    page.get_by_role("button", name="Sí", exact=True).click()
    expect(campo(page)).to_have_value("Rosa Gim")


def test_los_que_no_pagaron_en_la_fila_dicen_cobrar(lista, jornada):
    tomar_por_app(jornada.id, crear_cuenta(5, "Elena Paz"), uuid4(), a_las(11, "15:00"))
    fila = filas(lista).filter(has_text="Elena Paz")
    expect(fila).to_contain_text("cobrar", timeout=9_000)
    anotar(lista, "Rosa")
    expect(filas(lista).filter(has_text="Rosa")).not_to_contain_text("cobrar")


def test_deshacer_y_cancelar(lista, jornada):
    anotar(lista, "Rosa")
    lista.get_by_role("button", name="Deshacer").click()
    expect(filas(lista)).to_have_count(0)
    anotar(lista, "Ana")
    lista.get_by_role("button", name="Cancelar el turno de Ana").click()
    lista.get_by_role("button", name="Dejarlo").click()
    expect(filas(lista)).to_have_count(1)
    lista.get_by_role("button", name="Cancelar el turno de Ana").click()
    lista.get_by_role("button", name="Cancelar turno", exact=True).click()
    expect(filas(lista)).to_have_count(0)
    llego_al_servidor(lista, jornada, 0)


def test_el_primer_toque_vale_aunque_la_pagina_recien_se_abra(lista):
    anotar(lista, "Ana")
    expect(lista.get_by_text("Todo guardado")).to_be_visible()
    lista.add_init_script("performance.now = () => 100")
    lista.reload()
    lista.get_by_role("button", name="Siguiente").click()
    expect(lista.locator(".mando .numero")).to_have_text("1")


def test_un_doble_toque_en_siguiente_no_saltea_a_nadie(lista):
    for nombre in ("Ana", "Beto", "Carla"):
        anotar(lista, nombre)
    expect(filas(lista)).to_have_count(3)
    lista.get_by_role("button", name="Siguiente").dblclick()
    expect(lista.locator(".mando .numero")).to_have_text("1")
    lista.wait_for_timeout(700)
    expect(lista.locator(".mando .numero")).to_have_text("1")
    lista.get_by_role("button", name="Volver").click()
    expect(lista.locator(".mando .numero")).to_have_text("–")


def test_en_otra_pestana_avisa_y_sigue_sola_si_se_cierra_la_primera(lista, context):
    otra = context.new_page()
    otra.goto(lista.url)
    expect(otra.get_by_text("La lista está abierta en otra pestaña.")).to_be_visible()
    lista.close()
    expect(campo(otra)).to_be_enabled()


def test_otro_equipo_pide_permiso_para_seguir(page, base, entrar, agenda, jornada, medico, secretaria, tarde):
    responder(jornada.id, medico, "atiende", a_las(12, "11:00"))
    tomar_lista(jornada.id, uuid4(), False, a_las(12, "16:00"))
    entrar(secretaria)
    page.goto(f"{base}/agenda/{agenda.id}/lista")
    expect(campo(page)).to_be_disabled()
    page.get_by_role("button", name="Seguir acá").click()
    expect(campo(page)).to_be_enabled()


def test_otros_dias(lista, agenda):
    jornada = crear_jornada(agenda, a_las(14, "10:00").date())
    tomar_por_app(jornada.id, crear_cuenta(5, "Elena Paz"), uuid4(), a_las(12, "15:00"))
    lista.get_by_role("button", name="Jueves 14").click()
    expect(lista.get_by_text("1 turno para el jueves 14")).to_be_visible()
    expect(lista.get_by_text("Elena Paz")).to_be_visible()
    lista.get_by_role("button", name="Hoy").click()
    expect(campo(lista)).to_be_enabled()


def test_si_se_corta_antes_de_contestar_igual_se_puede_anotar(
    page, base, context, entrar, agenda, jornada, secretaria, tarde
):
    """La respuesta puede esperar; la gente de la fila, no."""
    tomar_por_app(jornada.id, crear_cuenta(5, "Elena Paz"), uuid4(), a_las(11, "15:00"))
    entrar(secretaria)
    page.goto(f"{base}/agenda/{agenda.id}/lista")
    pregunta = page.get_by_role("heading", name="¿El doctor atiende hoy?")
    expect(pregunta).to_be_visible()
    lista_para_sin_internet(page)
    context.set_offline(True)
    page.reload()
    expect(campo(page)).to_be_enabled()
    expect(pregunta).to_have_count(0)
    expect(filas(page)).to_contain_text(["Elena Paz"])
    anotar(page, "Ana")
    expect(page.get_by_text("Sin internet. Seguí anotando: se envía solo cuando vuelva.")).to_be_visible()
    context.set_offline(False)
    expect(pregunta).to_be_visible(timeout=12_000)
    llego_al_servidor(page, jornada, 2)


def test_salir_desde_cualquier_pagina_tambien_borra_los_nombres(lista, base, context, jornada):
    anotar(lista, "Ana")
    llego_al_servidor(lista, jornada, 1)
    expect(lista.get_by_text("Todo guardado")).to_be_visible()
    otra = context.new_page()
    otra.goto(f"{base}/mis-turnos")
    assert "Ana" in otra.evaluate(TODO_LO_GUARDADO)
    otra.get_by_text("Marta S.", exact=True).click()
    otra.get_by_role("button", name="Salir").click()
    expect(otra.get_by_role("link", name="Ingresar")).to_be_visible()
    assert "Ana" not in otra.evaluate(TODO_LO_GUARDADO)
    # La lista que había quedado abierta en otra pestaña tampoco sigue a la vista.
    lista.wait_for_url(f"{base}/")


def test_salir_desde_otra_pagina_espera_a_lo_que_falta_enviar(lista, base, context, agenda, jornada):
    lista_para_sin_internet(lista)
    context.set_offline(True)
    anotar(lista, "Ana")
    expect(lista.get_by_text("1 sin enviar", exact=True)).to_be_visible()
    quedaron_guardados(lista, 1)
    lista.close()
    context.set_offline(False)
    otra = context.new_page()
    otra.goto(f"{base}/mis-turnos")
    otra.get_by_text("Marta S.", exact=True).click()
    otra.get_by_role("button", name="Salir").click()
    expect(otra.get_by_role("heading", name="Todavía no se puede salir")).to_be_visible()
    otra.get_by_role("link", name="Abrir la lista").click()
    expect(otra.get_by_text("Todo guardado")).to_be_visible(timeout=12_000)
    assert [n for _, n in en_el_servidor(jornada)] == ["Ana"]


def test_salir_en_un_equipo_que_nunca_abrio_la_lista(page, base, entrar, secretaria, jornada, tarde):
    entrar(secretaria)
    page.goto(f"{base}/mis-turnos")
    page.get_by_text("Marta S.", exact=True).click()
    page.get_by_role("button", name="Salir").click()
    expect(page.get_by_role("link", name="Ingresar")).to_be_visible()
    assert page.evaluate("async () => (await indexedDB.databases()).length") == 0


def test_si_le_sacan_el_dia_dice_a_quienes_avisar(lista, context, jornada):
    se_corta_internet(context, lista)
    anotar(lista, "Ana")
    anotar(lista, "Beto")
    expect(lista.get_by_text("2 sin enviar", exact=True)).to_be_visible()
    jornada.delete()
    context.set_offline(False)
    aviso = lista.locator(".aviso", has_text="Este día ya no está en el calendario. Avisales a:")
    expect(aviso).to_contain_text("Ana, Beto", timeout=12_000)
    expect(lista.get_by_role("heading", name="Hoy no es día de atención")).to_be_visible()


def test_si_su_numero_ya_paso_en_otro_equipo_lo_dice(lista, context, jornada, medico):
    se_corta_internet(context, lista)
    anotar(lista, "Juan M.")
    expect(lista.get_by_text("1 sin enviar", exact=True)).to_be_visible()
    tomar_lista(jornada.id, uuid4(), True, a_las(12, "16:12"))
    jornada.refresh_from_db()
    jornada.numero_actual = 4
    jornada.save()
    context.set_offline(False)
    aviso = lista.get_by_text("Juan M. tiene el 1 y ya van por el 4. Fijate si entró.")
    expect(aviso).to_be_visible(timeout=12_000)


TODO_LO_GUARDADO = """async () => {
    const todo = []
    for (const { name } of await indexedDB.databases()) {
        const db = await new Promise((ok, mal) => { const p = indexedDB.open(name); p.onsuccess = () => ok(p.result); p.onerror = mal })
        for (const tienda of db.objectStoreNames) {
            todo.push(await new Promise((ok) => { const p = db.transaction(tienda).objectStore(tienda).getAll(); p.onsuccess = () => ok(p.result) }))
        }
        db.close()
    }
    return JSON.stringify(todo)
}"""

# La fecha se calcula con el reloj del equipo más la diferencia con el servidor: se corre esa diferencia.
PASAR_UN_DIA = """async () => {
    for (const { name } of await indexedDB.databases()) {
        const db = await new Promise((ok) => { const p = indexedDB.open(name); p.onsuccess = () => ok(p.result) })
        for (const tienda of db.objectStoreNames) {
            const t = db.transaction(tienda, 'readwrite').objectStore(tienda)
            const claves = await new Promise((ok) => { const p = t.getAllKeys(); p.onsuccess = () => ok(p.result) })
            for (const c of claves) if (c === 'desfase') {
                const v = await new Promise((ok) => { const p = t.get(c); p.onsuccess = () => ok(p.result) })
                t.put(v + 864e5, c)
            }
        }
        db.close()
    }
}"""
