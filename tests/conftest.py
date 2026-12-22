from datetime import date

import pytest

from tests.ayudas import a_las, crear_agenda, crear_cuenta, dar_rol
from turnos import reloj
from turnos.servicios.jornadas import crear_jornada


@pytest.fixture
def agenda(db):
    return crear_agenda()


@pytest.fixture
def jornada(agenda):
    return crear_jornada(agenda, date(2027, 1, 12))


@pytest.fixture
def cuenta(db):
    return crear_cuenta(1)


@pytest.fixture
def medico(agenda):
    c = crear_cuenta(901, "Raúl Benítez")
    dar_rol(c, agenda, "medico")
    return c


@pytest.fixture
def secretaria(agenda):
    c = crear_cuenta(902, "Marta Sosa")
    dar_rol(c, agenda, "secretaria")
    return c


class RelojDePrueba:
    def __init__(self):
        self.poner(12, "17:30")

    def poner(self, dia: int, hora: str):
        self.valor = a_las(dia, hora)
        return self.valor


@pytest.fixture
def hora(monkeypatch):
    """`hora.poner(12, "17:30")` cambia la hora que ven las vistas y el mensajero."""
    r = RelojDePrueba()
    monkeypatch.setattr(reloj, "ahora", lambda: r.valor)
    return r


@pytest.fixture(autouse=True)
def mensajes(tmp_path, monkeypatch):
    """Los WhatsApp simulados de cada prueba. Devuelve una función que los lee."""
    from turnos.mensajeria import simulada

    monkeypatch.setattr(simulada, "ARCHIVO", tmp_path / "mensajes.jsonl")
    return simulada.leer


@pytest.fixture(autouse=True)
def sin_reloj_simulado(tmp_path, monkeypatch):
    monkeypatch.setattr(reloj, "ARCHIVO", tmp_path / "reloj.json")
