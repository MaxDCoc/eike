from concurrent.futures import ThreadPoolExecutor
from datetime import date
from threading import Barrier
from time import sleep
from uuid import uuid4

import pytest
from django.db import connection

from tests.ayudas import a_las, crear_agenda, crear_cuenta
from turnos.errores import ErrorDeNegocio
from turnos.models import Turno
from turnos.servicios import turnos
from turnos.servicios.cupos import cambiar_cupos
from turnos.servicios.jornadas import crear_jornada
from turnos.servicios.turnos import anotar_en_fila, tomar_por_app

pytestmark = pytest.mark.django_db(transaction=True)


def a_la_vez(funcion, argumentos):
    barrera = Barrier(len(argumentos))

    def correr(arg):
        try:
            connection.ensure_connection()
            barrera.wait()
            return funcion(arg)
        except ErrorDeNegocio as e:
            return e.codigo
        finally:
            connection.close()

    with ThreadPoolExecutor(len(argumentos)) as ex:
        return list(ex.map(correr, argumentos))


@pytest.fixture(autouse=True)
def entre_buscar_y_dar_pasa_un_rato(monkeypatch):
    """Sin esto los pedidos casi nunca se cruzan y la prueba pasa aunque falte el bloqueo."""
    dar = turnos._dar

    def dar_despacio(*args, **kwargs):
        sleep(0.05)
        return dar(*args, **kwargs)

    monkeypatch.setattr(turnos, "_dar", dar_despacio)


@pytest.fixture
def una(db):
    return crear_jornada(crear_agenda(), date(2027, 1, 12))


def test_ultimo_lugar_para_dos(una):
    for n in range(3):
        tomar_por_app(una.id, crear_cuenta(10 + n), uuid4(), a_las(10, "12:00"))
    dos = [crear_cuenta(1), crear_cuenta(2)]
    r = a_la_vez(lambda c: tomar_por_app(una.id, c, uuid4(), a_las(10, "12:00")).numero, dos)
    assert sorted(map(str, r)) == ["12", "sin_cupos_app"]


def test_doble_toque_simultaneo(una):
    clave = uuid4()
    r = a_la_vez(lambda _: anotar_en_fila(una.id, "Rosa", clave, a_las(12, "16:00")).numero, [1, 2, 3])
    assert r == [1, 1, 1]
    assert Turno.objects.count() == 1


def test_ocho_a_la_vez_reciben_numeros_distintos(una):
    r = a_la_vez(
        lambda n: anotar_en_fila(una.id, f"V{n}", uuid4(), a_las(12, "16:00")).numero, list(range(8))
    )
    assert sorted(r) == [1, 2, 3, 4, 5, 6, 7, 8]


def test_sacan_un_turno_justo_cuando_la_secretaria_quita_ese_lugar(una):
    def hacer(que):
        if que == "sacar":
            return tomar_por_app(una.id, crear_cuenta(1), uuid4(), a_las(10, "12:00")).numero
        return cambiar_cupos(una.id, 12, 0, a_las(10, "12:00")).app

    sacar, quitar = a_la_vez(hacer, ["sacar", "quitar"])
    # Gana el que llega primero, y el otro se entera. Nunca queda un turno sin lugar.
    assert (sacar, quitar) in [(3, "ya_dados_app"), ("sin_cupos_app", 0)]
