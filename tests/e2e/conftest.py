"""Pruebas en un navegador de verdad, contra el servidor de verdad."""

import os
import re
import sys

import pytest
from django.conf import settings
from django.contrib.sessions.backends.db import SessionStore
from django.contrib.staticfiles import finders
from django.test import RequestFactory, override_settings

from tests.ayudas import a_las
from turnos import reloj, sesion

# Playwright deja un bucle de asyncio andando y Django, por las dudas, no dejaría usar la base.
os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"


def pytest_collection_modifyitems(items):
    for item in items:
        if "e2e" in item.path.parts:
            item.add_marker(pytest.mark.navegador)
            item.add_marker(pytest.mark.django_db(transaction=True))


@pytest.fixture(scope="session", autouse=True)
def lista_construida():
    if not finders.find("turnos/lista/lista.js"):
        pytest.fail("Falta construir la lista: en la carpeta lista/, npm run build")


@pytest.fixture(scope="session", autouse=True)
def sin_archivos_subidos():
    """Eike no recibe archivos. Sin esto, el servidor de pruebas busca cada dirección como si fuera un archivo
    y en Windows falla con las que llevan dos puntos, como el link de confirmar."""
    with override_settings(MEDIA_URL="/archivos-que-no-hay/"):
        yield


@pytest.fixture(scope="session")
def browser_type_launch_args(browser_type_launch_args):
    # En Windows ya está Edge: no hace falta bajar otro navegador.
    if sys.platform == "win32" and "channel" not in browser_type_launch_args:
        return browser_type_launch_args | {"channel": "msedge"}
    return browser_type_launch_args


@pytest.fixture
def browser_context_args(browser_context_args):
    return browser_context_args | {
        "locale": "es-AR",
        "timezone_id": "America/Argentina/Cordoba",
        "viewport": {"width": 1280, "height": 800},
        "reduced_motion": "reduce",
    }


@pytest.fixture
def base(live_server):
    return live_server.url


@pytest.fixture
def errores_vistos():
    return []


def vigilar(contexto, vistos: list[str]):
    contexto.set_default_timeout(6_000)

    def mirar(pagina):
        pagina.on("pageerror", lambda e: vistos.append(f"{pagina.url}: {e}"))
        pagina.on(
            "console",
            lambda m: (
                vistos.append(f"{pagina.url}: {m.text}")
                if "Content Security Policy" in m.text or "Content-Security-Policy" in m.text
                else None
            ),
        )

    contexto.on("page", mirar)


@pytest.fixture(autouse=True)
def sin_errores_de_javascript(context, errores_vistos):
    """Cualquier error de JavaScript o de seguridad del navegador hace fallar la prueba."""
    vigilar(context, errores_vistos)
    yield
    assert not errores_vistos, "\n".join(errores_vistos)


@pytest.fixture
def otro_equipo(browser, browser_context_args, errores_vistos):
    """`otro_equipo()` es el navegador de otra persona: no comparte la sesión con nadie. Viene en tamaño celular."""
    abiertos = []

    def abrir(**cambios):
        contexto = browser.new_context(
            **(browser_context_args | {"viewport": {"width": 390, "height": 780}} | cambios)
        )
        abiertos.append(contexto)
        vigilar(contexto, errores_vistos)
        return contexto.new_page()

    yield abrir
    for contexto in abiertos:
        contexto.close()


def abrir_sesion(contexto, base, *cuentas):
    pedido = RequestFactory().get("/")
    pedido.session = SessionStore()
    for cuenta in cuentas:
        sesion.abrir(pedido, cuenta, reloj.ahora())
    pedido.session.save()
    contexto.add_cookies(
        [{"name": settings.SESSION_COOKIE_NAME, "value": pedido.session.session_key, "url": base}]
    )
    return pedido.session


@pytest.fixture
def entrar(context, base):
    """`entrar(rosa, elena)` deja esas cuentas abiertas en el navegador, sin pasar por la clave."""
    return lambda *cuentas: abrir_sesion(context, base, *cuentas)


@pytest.fixture
def ve(page):
    """`ve("Hoy atiende")`: espera a que ese texto se vea en la página."""

    def esperar(texto, pagina=page):
        pagina.get_by_text(re.compile(re.escape(texto))).locator("visible=true").first.wait_for()

    return esperar


@pytest.fixture
def tarde(hora):
    """El martes a las 16:10: la secretaria ya anota y el médico todavía no llegó."""
    hora.valor = a_las(12, "16:10")
    return hora


def lista_para_sin_internet(p):
    """Espera a que el navegador haya guardado la pantalla.

    `wait_for_function` no sirve: con una función asíncrona sigue de largo sin mirar qué contestó.
    """
    for _ in range(200):
        if p.evaluate(
            """async () => {
                for (const n of await caches.keys())
                    if (await (await caches.open(n)).match(location.pathname)) return !!navigator.serviceWorker.controller
                return false
            }"""
        ):
            return
        p.wait_for_timeout(50)
    raise AssertionError("La pantalla no quedó guardada")


def se_corta_internet(context, p):
    """Corta recién cuando la página terminó de instalarse: antes, el navegador de pruebas deja escapar pedidos."""
    lista_para_sin_internet(p)
    context.set_offline(True)


def quedaron_guardados(p, cuantos):
    """Espera a que lo hecho sin internet esté escrito en el equipo. Tarda milésimas, y una prueba cierra antes."""
    leer = """() => new Promise((si, no) => {
        const abrir = indexedDB.open('eike')
        abrir.onerror = no
        abrir.onsuccess = () => {
            const base = abrir.result
            const pedido = base.transaction('pendientes').objectStore('pendientes').count()
            pedido.onerror = no
            pedido.onsuccess = () => { base.close(); si(pedido.result) }
        }
    })"""
    for _ in range(100):
        if (hay := p.evaluate(leer)) == cuantos:
            return
        p.wait_for_timeout(50)
    raise AssertionError(f"Se esperaban {cuantos} guardados y hay {hay}")
