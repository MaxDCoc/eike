"""Lo que queda escrito en el servidor cada vez que alguien abre una página."""

import logging

import pytest


@pytest.fixture
def visitas(caplog):
    caplog.set_level(logging.INFO, logger="turnos.visitas")
    return lambda: [r.getMessage() for r in caplog.records if r.name == "turnos.visitas"]


def test_dice_que_pagina_fue_y_como_salio(client, db, hora, visitas):
    client.get("/c/no-esta")
    assert visitas()[-1].startswith("GET c/<slug:slug> 404 ")


def test_no_guarda_links_personales_ni_lo_que_se_busca(client, hora, jornada, medico, visitas):
    hora.poner(12, "10:00")
    client.get("/confirmar/un-token-secreto?q=30111222")
    client.get("/admin/turnos/cuenta/?q=30111222")
    client.get("/cualquier/cosa/30111222")
    todo = " ".join(visitas())
    assert len(visitas()) == 3
    assert "secreto" not in todo
    assert "30111222" not in todo


def test_las_actualizaciones_y_los_archivos_no_llenan_el_registro(client, db, hora, visitas):
    client.get("/", headers={"X-Actualizar": "1"})
    client.get("/static/turnos/estilos.css")
    assert visitas() == []
    client.get("/c/no-esta", headers={"X-Actualizar": "1"})
    assert len(visitas()) == 1
