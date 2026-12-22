import json
from importlib import reload
from uuid import uuid4

import pytest
from django.test import Client
from django.urls import clear_url_caches

from tests.ayudas import crear_agenda, crear_cuenta, dar_rol
from tests.test_sesion import entrar
from turnos.models import Turno

EQUIPO = "0b8f6c1e-6d6a-4c57-9d5e-6f1f0f7f1a01"


def enviar(client, ruta, datos, **extra):
    return client.post(ruta, json.dumps(datos), content_type="application/json", **extra)


@pytest.fixture
def rutas(agenda, jornada):
    return [
        ("get", f"/agenda/{agenda.id}/lista"),
        ("get", f"/agenda/{agenda.id}/lista/foto"),
        ("post", f"/jornada/{jornada.id}/lista/tomar"),
        ("post", f"/jornada/{jornada.id}/lista/aplicar"),
        ("post", f"/jornada/{jornada.id}/respuesta"),
        ("post", f"/jornada/{jornada.id}/lista/cupos"),
    ]


def test_permisos(client, hora, rutas):
    ajena, paciente = crear_cuenta(1), crear_cuenta(2)
    dar_rol(ajena, crear_agenda(), "secretaria")
    for cuenta in (ajena, paciente):
        c = Client()
        entrar(c, cuenta)
        for metodo, ruta in rutas:
            r = c.get(ruta) if metodo == "get" else enviar(c, ruta, {})
            assert r.status_code == 404, ruta
            # La lista solo descarta lo que no puede enviar si esto lo dice Eike, y no un 404 del hosting.
            if ruta != rutas[0][1]:
                assert r.json()["codigo"] == "no_existe"


def test_sin_ingresar_las_rutas_de_datos_dan_401(client, hora, rutas):
    for metodo, ruta in rutas[1:]:
        r = client.get(ruta) if metodo == "get" else enviar(client, ruta, {})
        assert r.status_code == 401, ruta


def test_sin_token_csrf(hora, secretaria, jornada):
    c = Client(enforce_csrf_checks=True)
    assert c.post("/dev/entrar", {"cuenta_id": secretaria.id}).status_code == 403
    assert enviar(c, f"/jornada/{jornada.id}/lista/aplicar", {}).status_code == 403


def test_en_produccion_no_hay_rutas_de_desarrollo(client, db, settings):
    import config.urls
    import turnos.urls

    def recargar():
        clear_url_caches()
        reload(turnos.urls)
        reload(config.urls)

    assert client.get("/dev/").status_code == 200
    settings.EN_DESARROLLO = False
    recargar()
    try:
        for ruta in ("/dev/", "/dev/entrar", "/dev/mensajes", "/dev/reloj"):
            assert client.get(ruta).status_code == 404
            assert client.post(ruta).status_code == 404
    finally:
        settings.EN_DESARROLLO = True
        recargar()


def test_un_dia_de_punta_a_punta(client, hora, secretaria, agenda, jornada):
    entrar(client, secretaria)
    foto = f"/agenda/{agenda.id}/lista/foto?equipo={EQUIPO}"
    assert client.get(foto).json()["habilitada"] is False
    assert enviar(client, f"/jornada/{jornada.id}/respuesta", {"respuesta": "atiende"}).status_code == 200
    r = enviar(client, f"/jornada/{jornada.id}/lista/tomar", {"equipo": EQUIPO, "forzar": False})
    assert r.json()["foto"]["lleva"] == "este"
    alta = str(uuid4())
    operaciones = [
        {
            "id": alta,
            "tipo": "anotar",
            "numero": 1,
            "nombre": "Rosa",
            "hecha_en": "2027-01-12T17:30:00-03:00",
        },
        {"id": str(uuid4()), "tipo": "pasar_a", "numero": 1, "hecha_en": "2027-01-12T20:30:00Z"},
    ]
    r = enviar(
        client, f"/jornada/{jornada.id}/lista/aplicar", {"equipo": EQUIPO, "operaciones": operaciones}
    ).json()
    assert [x["estado"] for x in r["resultados"]] == ["ok", "ok"]
    [t] = r["foto"]["turnos"]
    assert (t["nombre"], t["numero"], t["estado"], t["clave"]) == ("Rosa", 1, "adentro", alta)


def test_tomar_la_de_otro_equipo_avisa(client, hora, secretaria, jornada):
    entrar(client, secretaria)
    ruta = f"/jornada/{jornada.id}/lista/tomar"
    enviar(client, ruta, {"equipo": EQUIPO, "forzar": False})
    r = enviar(client, ruta, {"equipo": str(uuid4()), "forzar": False})
    assert (r.status_code, r.json()["codigo"]) == (409, "lista_en_otro_equipo")


@pytest.mark.parametrize(
    "cuerpo",
    ["no es json", "[]", "{}", '{"equipo": "x"}', json.dumps({"equipo": EQUIPO, "operaciones": "x"})],
)
def test_pedido_mal_formado_da_400(client, hora, secretaria, jornada, cuerpo):
    entrar(client, secretaria)
    r = client.post(f"/jornada/{jornada.id}/lista/aplicar", cuerpo, content_type="application/json")
    assert r.status_code == 400


@pytest.mark.parametrize(
    "operacion",
    [
        "x",
        {"id": "mal"},
        {"id": str(uuid4()), "tipo": "otra"},
        {"id": str(uuid4()), "tipo": "anotar", "numero": "uno", "nombre": "Rosa"},
        {"id": str(uuid4()), "tipo": "anotar", "numero": True, "nombre": "Rosa"},
        {"id": str(uuid4()), "tipo": "anotar", "numero": 99999, "nombre": "Rosa"},
        {"id": str(uuid4()), "tipo": "anotar", "numero": 1, "nombre": "Ro\u0000sa", "hecha_en": "ayer"},
    ],
)
def test_una_operacion_rota_no_traba_la_cola(client, hora, secretaria, jornada, operacion):
    """Si diera error, el equipo la reenviaría para siempre y nunca saldría lo que sigue."""
    entrar(client, secretaria)
    buena = {"id": str(uuid4()), "tipo": "anotar", "numero": 5, "nombre": "Ema"}
    r = enviar(
        client,
        f"/jornada/{jornada.id}/lista/aplicar",
        {"equipo": EQUIPO, "operaciones": [operacion, buena]},
    )
    assert r.status_code == 200
    assert r.json()["resultados"][1]["estado"] == "ok"
    assert Turno.objects.filter(nombre="Ema").exists()


def test_dia_sin_atencion(client, hora, secretaria, agenda, jornada):
    entrar(client, secretaria)
    hora.poner(11, "10:00")
    f = client.get(f"/agenda/{agenda.id}/lista/foto").json()
    assert (f["jornada_id"], f["fecha"], f["dias"]) == (
        None,
        "2027-01-11",
        [{"fecha": "2027-01-12", "turnos": 0}],
    )


def test_respuesta_del_medico_desde_la_lista(client, hora, secretaria, jornada):
    entrar(client, secretaria)
    r = enviar(client, f"/jornada/{jornada.id}/respuesta", {"respuesta": "no_atiende"})
    assert r.json()["foto"]["estado"] == "no_atiende"
    r = enviar(client, f"/jornada/{jornada.id}/respuesta", {"respuesta": "atiende"})
    assert (r.status_code, r.json()["codigo"]) == (409, "ya_no_atiende")


def test_ofrecer_en_la_app_los_que_sobran(client, hora, secretaria, jornada):
    entrar(client, secretaria)
    ruta = f"/jornada/{jornada.id}/lista/cupos"
    f = enviar(client, ruta, {"equipo": EQUIPO, "app": 5}).json()["foto"]
    assert (f["libres_app"], f["libres_fila"]) == (5, [1, 2, 3, 4, 5, 6, 7])
    r = enviar(client, ruta, {"equipo": EQUIPO, "app": 13})
    assert (r.status_code, r.json()["codigo"]) == (409, "no_alcanzan")
    for malo in (None, -1, "5", True, 1000):
        assert enviar(client, ruta, {"equipo": EQUIPO, "app": malo}).status_code == 400
