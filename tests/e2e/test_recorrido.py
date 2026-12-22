"""El recorrido de la sección 7 del MVP: los 10 pasos, en orden, con un navegador por persona."""

import re
import time
from uuid import uuid4

import pytest
from playwright.sync_api import expect

from tests.ayudas import crear_cuenta
from tests.e2e.conftest import abrir_sesion, lista_para_sin_internet, quedaron_guardados
from turnos.mensajeria import mensajeria
from turnos.models import Jornada, Turno
from turnos.servicios.mensajes import enviar_pendientes, programar_recordatorios
from turnos.servicios.turnos import disponibles, tomar_por_app

CELULAR = "3777 400555"


def numeros(jornada, **filtro) -> list[int]:
    return list(
        Turno.objects.filter(jornada=jornada, cancelado_en=None, **filtro)
        .order_by("cupo__numero")
        .values_list("cupo__numero", flat=True)
    )


def hasta(condicion, pagina, segundos=8):
    """Espera algo del servidor sin frenar el navegador."""
    limite = time.monotonic() + segundos
    while not condicion():
        assert time.monotonic() < limite, "No pasó a tiempo"
        pagina.wait_for_timeout(50)


def esperan_en(pagina):
    return pagina.locator("[data-lista=esperan] .persona")


@pytest.fixture
def salen_los_whatsapp(hora, mensajes):
    """Una vuelta del mensajero. Devuelve los mensajes que salieron en esa vuelta."""

    def vuelta():
        antes = len(mensajes())
        programar_recordatorios(hora.valor)
        enviar_pendientes(mensajeria(), hora.valor)
        return mensajes()[antes:]

    return vuelta


@pytest.fixture
def ingresar(mensajes):
    """Entra como cualquiera: DNI, celular, la clave que llega por WhatsApp y, si es nuevo, el nombre."""

    def con(pagina, dni, nombre):
        pagina.get_by_label("DNI").fill(dni)
        pagina.get_by_label("Celular").fill(CELULAR)
        pagina.get_by_role("button", name="Mandame la clave").click()
        campo = pagina.get_by_label("Clave de 6 números")
        campo.wait_for()
        ultimo = mensajes()[-1]
        assert (ultimo["tipo"], ultimo["celular"]) == ("clave", "+5493777400555")
        campo.fill(ultimo["parametros"]["clave"])
        pagina.get_by_label("Nombre y apellido").fill(nombre)
        pagina.get_by_role("checkbox").check()
        pagina.get_by_role("button", name="Crear mi cuenta").click()

    return con


def test_los_diez_pasos(
    base, agenda, medico, secretaria, hora, otro_equipo, salen_los_whatsapp, ingresar, context, page
):
    publica = f"{base}/c/{agenda.consultorio.slug}"

    # 1. La secretaria marca un día con 12 cupos, 4 para la app. De paso, otros dos días.
    hora.poner(11, "10:00")
    de_la_secretaria = otro_equipo()
    abrir_sesion(de_la_secretaria.context, base, secretaria)
    de_la_secretaria.goto(f"{base}/agenda/{agenda.id}/calendario")
    for dia in ("martes 12", "miércoles 13", "jueves 14"):
        de_la_secretaria.get_by_role("checkbox", name=re.compile(dia)).check()
    de_la_secretaria.get_by_role("spinbutton", name="Cuántos atiende").fill("12")
    de_la_secretaria.get_by_role("spinbutton", name="De esos, por la app").fill("4")
    expect(de_la_secretaria.get_by_text("8 para la fila y 4 para la app")).to_be_visible()
    de_la_secretaria.get_by_role("button", name="Marcar 3 días").click()
    expect(de_la_secretaria.get_by_role("link", name=re.compile("martes 12"))).to_be_visible()
    martes, miercoles, jueves = Jornada.objects.order_by("fecha")
    assert [martes.cupo_set.count(), martes.cupo_set.filter(canal="app").count()] == [12, 4]

    # 2. Rosa saca turno con el DNI de su mamá y su propio celular. Después entra con el suyo.
    de_rosa = otro_equipo()
    de_rosa.goto(publica)
    de_rosa.get_by_role("link", name=re.compile("Sacar turno para el martes 12")).click()
    ingresar(de_rosa, "5.123.456", "Elena Paz")
    expect(de_rosa.get_by_text("Turno para Elena Paz")).to_be_visible()
    de_rosa.get_by_role("button", name="Confirmar turno").click()
    expect(de_rosa.get_by_role("heading", name=re.compile(r"Listo\. Sos el número \d+"))).to_be_visible()
    [de_elena] = numeros(martes)
    de_rosa.goto(f"{base}/ingresar")
    ingresar(de_rosa, "30.123.456", "Rosa Giménez")
    de_rosa.wait_for_url(lambda url: "ingresar" not in url)
    de_rosa.goto(f"{base}/mis-turnos")
    expect(de_rosa.get_by_role("heading", name="Todavía no tenés turnos")).to_be_visible()
    de_rosa.get_by_role("button", name="Elena P.").click()
    expect(de_rosa.locator(".ticket .numero")).to_contain_text(str(de_elena))
    assert Turno.objects.get(jornada=martes).cuenta.nombre == "Elena Paz"

    # 3. Se agotan los 4 cupos de la app. El quinto se rechaza y los 8 de la fila siguen libres.
    quinto = otro_equipo()
    abrir_sesion(quinto.context, base, crear_cuenta(50, "Quinta Persona"))
    quinto.goto(f"{base}/jornada/{martes.id}/turno")
    for n in (51, 52, 53):
        tomar_por_app(martes.id, crear_cuenta(n), uuid4(), hora.valor)
    quinto.get_by_role("button", name="Confirmar turno").click()
    expect(quinto.get_by_role("alert")).to_be_visible()
    quinto.goto(publica)
    expect(quinto.get_by_text("No quedan turnos por la app").first).to_be_visible()
    assert len(numeros(martes)) == 4
    assert disponibles(martes, hora.valor) == (8, 0)

    # 4. La noche anterior llega el WhatsApp y el médico confirma desde el link, sin ingresar.
    hora.poner(11, "18:05")
    al_medico = next(m for m in salen_los_whatsapp() if m["celular"] == medico.celular)
    link = al_medico["parametros"]["link"]
    sin_ingresar = otro_equipo()
    sin_ingresar.goto(base + link[link.index("/confirmar/") :])
    sin_ingresar.get_by_role("button", name=re.compile("Sí, atiendo")).click()
    expect(sin_ingresar.get_by_text("Lo dijiste a las 18:05")).to_be_visible()
    hora.poner(12, "09:00")
    vecino = otro_equipo()
    vecino.goto(publica)
    expect(vecino.get_by_text("Anoche dijo que atiende")).to_be_visible()

    # 5. El mismo día nadie confirma y la página lo dice. Después confirma y se corrige.
    hora.poner(12, "14:05")
    vecino.reload()
    expect(vecino.get_by_text("Hoy no confirmó. Llamá antes de ir")).to_be_visible()
    del_medico = otro_equipo()
    del_medico.goto(f"{base}/agenda/{agenda.id}/hoy")
    # Pasaron más de 24 horas desde que ingresó.
    expect(del_medico.get_by_role("heading", name="Ingresar")).to_be_visible()
    abrir_sesion(del_medico.context, base, medico)
    del_medico.goto(f"{base}/agenda/{agenda.id}/hoy")
    del_medico.get_by_role("button", name="Sí, atiendo").click()
    expect(del_medico.get_by_text("Lo dijiste a las 14:05")).to_be_visible()
    vecino.reload()
    expect(vecino.get_by_text("Confirmado a las 14:05")).to_be_visible()

    # 6. La secretaria anota 8 nombres seguidos usando solo el teclado.
    hora.poner(12, "16:10")
    abrir_sesion(context, base, secretaria)
    page.goto(f"{base}/agenda/{agenda.id}/lista")
    expect(page.get_by_label("Nombre", exact=True)).to_be_focused()
    for nombre in ("Ana", "Beto", "Carla", "Dora", "Emilio", "Fabián", "Gladys", "Hugo"):
        page.keyboard.type(nombre)
        page.keyboard.press("Enter")
        expect(page.locator(".papelito")).to_contain_text(nombre)
    hasta(lambda: len(numeros(martes)) == 12, page)
    assert numeros(martes) == list(range(1, 13))
    de_la_fila = Turno.objects.filter(jornada=martes, origen="fila").order_by("cupo__numero")
    assert [t.nombre for t in de_la_fila] == [
        "Ana",
        "Beto",
        "Carla",
        "Dora",
        "Emilio",
        "Fabián",
        "Gladys",
        "Hugo",
    ]

    # 7. Toca Siguiente y, desde otro celular sin ingresar, se ve avanzar el número en menos de 30 segundos.
    hora.poner(12, "17:05")
    vecino.reload()
    expect(vecino.locator(".van")).to_have_count(0)
    empezo = time.monotonic()
    page.get_by_role("button", name="Siguiente").click()
    expect(vecino.locator(".van .numero")).to_have_text("1", timeout=30_000)
    assert time.monotonic() - empezo < 30
    assert "Ana" not in vecino.content()

    # 8. En otro día, el médico marca que no atiende: la página cambia y a quien sacó turno le llega un WhatsApp.
    tomar_por_app(miercoles.id, crear_cuenta(60, "Zulema Inventada"), uuid4(), hora.valor)
    del_medico.goto(f"{base}/agenda/{agenda.id}/hoy")
    del_medico.get_by_role("button", name="No atiendo el miércoles 13").click()
    del_medico.get_by_role("button", name="Sí, avisar").click()
    expect(del_medico.get_by_role("button", name="Sí, avisar")).to_have_count(0)
    vecino.goto(publica)
    expect(vecino.get_by_text("No atiende ese día")).to_be_visible()
    [aviso] = [m for m in salen_los_whatsapp() if m["tipo"] == "no_atiende"]
    assert aviso["celular"] == "+5493777400060"

    # 9. Una persona en la fila escribe el código del mostrador. El mismo código no sirve dos veces.
    hora.poner(14, "11:00")
    abrir_sesion(del_medico.context, base, medico)
    del_medico.goto(f"{base}/agenda/{agenda.id}/hoy")
    del_medico.get_by_role("button", name="Sí, atiendo").click()
    hora.poner(14, "16:10")
    page.goto(f"{base}/ingresar")
    abrir_sesion(context, base, secretaria)
    page.goto(f"{base}/agenda/{agenda.id}/lista")
    # El reloj saltó dos días de golpe: primero aparece lo guardado del martes y enseguida la lista de hoy.
    jueves.refresh_from_db()
    codigo = jueves.codigo_mostrador
    expect(page.locator("[data-codigo]")).to_have_text(codigo)
    en_la_fila = otro_equipo()
    abrir_sesion(en_la_fila.context, base, crear_cuenta(70, "Norma Inventada"))
    en_la_fila.goto(publica)
    en_la_fila.get_by_role("link", name="Estoy en el consultorio").click()
    en_la_fila.get_by_label("Pedile el código a la secretaria").fill(codigo)
    en_la_fila.get_by_role("button", name="Anotarme").click()
    expect(en_la_fila.get_by_role("heading", name="Listo. Sos el número 1")).to_be_visible()
    otra_persona = otro_equipo()
    abrir_sesion(otra_persona.context, base, crear_cuenta(71, "Oscar Inventado"))
    otra_persona.goto(f"{base}/jornada/{jueves.id}/mostrador")
    otra_persona.get_by_label("Pedile el código a la secretaria").fill(codigo)
    otra_persona.get_by_role("button", name="Anotarme").click()
    expect(otra_persona.get_by_role("alert")).to_be_visible()
    assert numeros(jueves) == [1]

    # 10. Se corta internet: anota 3 nombres, toca Siguiente y cierra y abre la página. Al volver, nada se repite.
    esperan = esperan_en(page)
    expect(esperan).to_have_count(1, timeout=12_000)
    expect(page.locator("[data-codigo]")).not_to_have_text(codigo)
    lista_para_sin_internet(page)
    context.set_offline(True)
    for nombre in ("Irma", "Julio", "Karina"):
        page.get_by_label("Nombre", exact=True).fill(nombre)
        page.keyboard.press("Enter")
        expect(page.locator(".papelito")).to_contain_text(nombre)
    dados = {f.locator(".nombre").inner_text(): int(f.locator("b").inner_text()) for f in esperan.all()}
    page.get_by_role("button", name="Siguiente").click()
    expect(page.get_by_text("3 sin enviar", exact=True)).to_be_visible()
    assert numeros(jueves) == [1]
    ruta = page.url
    quedaron_guardados(page, 4)
    page.close()
    page = context.new_page()
    page.goto(ruta)
    # El navegador de pruebas deja salir un pedido al abrir la página y pierde la respuesta. Sirve: es el peor
    # caso, el servidor ya anotó y la lista no se enteró. Al reenviar, nada tiene que repetirse.
    expect(page.locator(".mando .numero")).to_have_text("1")
    expect(esperan_en(page)).to_have_count(3)
    context.set_offline(False)
    expect(page.get_by_text("Todo guardado")).to_be_visible(timeout=12_000)
    guardados = {t.nombre: t.numero for t in Turno.objects.filter(jornada=jueves)}
    assert guardados == dados
    assert len(set(guardados.values())) == 4
    jueves.refresh_from_db()
    assert jueves.numero_actual == 1
