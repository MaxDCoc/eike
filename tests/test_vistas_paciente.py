from uuid import uuid4

import pytest

from tests.ayudas import a_las, crear_cuenta, texto
from tests.test_sesion import entrar
from tests.test_vistas_publica import sacar
from turnos.models import Jornada, Turno
from turnos.servicios.cupos import ofrecer_en_la_app
from turnos.servicios.jornadas import responder
from turnos.servicios.turnos import anotar_en_fila, cancelar, siguiente, tomar_por_app
from turnos.vistas.publica import COOKIE

EL_10 = a_las(10, "12:00")


@pytest.fixture(autouse=True)
def _hora(hora):
    hora.poner(10, "12:00")
    return hora


def pedir(client, jornada, cuenta, **cambios):
    datos = {"cuenta_id": cuenta.id, "clave_envio": uuid4()} | cambios
    return client.post(f"/jornada/{jornada.id}/turno", datos)


def test_sacar_un_turno(client, jornada):
    rosa = crear_cuenta(1, "Rosa Giménez")
    entrar(client, rosa)
    t = texto(client.get(f"/jornada/{jornada.id}/turno"))
    assert "Turno para Rosa Giménez" in t
    r = client.post(
        f"/jornada/{jornada.id}/turno", {"cuenta_id": rosa.id, "clave_envio": uuid4()}, follow=True
    )
    assert "Listo. Sos el número 3" in texto(r)
    assert "Pagás en el consultorio" in texto(r)


def test_doble_envio_saca_uno_solo(client, jornada, cuenta):
    entrar(client, cuenta)
    clave = uuid4()
    a = pedir(client, jornada, cuenta, clave_envio=clave)
    b = pedir(client, jornada, cuenta, clave_envio=clave)
    assert a["Location"] == b["Location"]
    assert Turno.objects.count() == 1


def test_quien_no_ingreso_vuelve_al_mismo_turno(client, jornada, cuenta, mensajes):
    r = client.get(f"/jornada/{jornada.id}/turno")
    assert r["Location"] == f"/ingresar?volver=/jornada/{jornada.id}/turno"
    client.get(r["Location"])
    datos = {"dni": cuenta.dni, "celular": cuenta.celular, "volver": f"/jornada/{jornada.id}/turno"}
    client.post("/ingresar", datos)
    r = client.post("/ingresar/clave", {"clave": mensajes()[-1]["parametros"]["clave"]})
    assert r["Location"] == f"/jornada/{jornada.id}/turno"


def test_el_turno_sale_para_la_cuenta_que_se_mostro(client, jornada):
    uno, dos = crear_cuenta(1), crear_cuenta(2)
    entrar(client, uno)
    entrar(client, dos)
    pedir(client, jornada, uno)
    assert Turno.objects.get().cuenta == uno


def test_no_se_puede_sacar_para_una_cuenta_que_no_abrio(client, jornada, cuenta):
    entrar(client, cuenta)
    r = pedir(client, jornada, crear_cuenta(2))
    assert r.status_code == 302
    assert r["Location"].startswith("/ingresar")
    assert not Turno.objects.exists()


@pytest.mark.parametrize("clave", ["", "x"])
def test_envio_sin_clave_valida(client, jornada, cuenta, clave):
    entrar(client, cuenta)
    r = pedir(client, jornada, cuenta, clave_envio=clave)
    assert "Volvé a abrir la página" in texto(r)
    assert not Turno.objects.exists()


def test_sin_lugar(client, jornada, cuenta):
    for n in range(2, 6):
        tomar_por_app(jornada.id, crear_cuenta(n), uuid4(), EL_10)
    entrar(client, cuenta)
    assert "Se terminaron los turnos de la app" in texto(pedir(client, jornada, cuenta))


def test_ya_tiene(client, hora, jornada, cuenta):
    sacar(client, hora, jornada, cuenta)
    t = texto(client.get(f"/jornada/{jornada.id}/turno"))
    assert "ya tiene turno para ese día" in t


def test_no_ve_ni_cancela_lo_de_otra_cuenta(client, hora, jornada):
    uno = crear_cuenta(1, "Rosa Giménez", "+5493777400100")
    dos = crear_cuenta(2, "Elena Paz", "+5493777400100")
    ajeno = tomar_por_app(jornada.id, dos, uuid4(), EL_10)
    entrar(client, uno)
    assert "Elena" not in texto(client.get("/mis-turnos"))
    assert client.get(f"/turno/{ajeno.id}/listo").status_code == 404
    ruta = f"/mis-turnos/{ajeno.id}/cancelar"
    assert client.post(ruta).status_code == 404
    assert client.post(ruta, {"cuenta_id": dos.id}).status_code == 404
    entrar(client, dos)
    client.post("/cuenta/elegir", {"cuenta_id": uno.id})
    assert client.post(ruta, {"cuenta_id": uno.id}).status_code == 404
    ajeno.refresh_from_db()
    assert ajeno.cancelado_en is None
    client.post("/cuenta/elegir", {"cuenta_id": dos.id})
    client.post(ruta, {"cuenta_id": dos.id})
    ajeno.refresh_from_db()
    assert ajeno.motivo == "paciente"


def test_no_se_cancela_un_turno_que_ya_paso(client, hora, jornada, cuenta):
    turno = sacar(client, hora, jornada, cuenta)
    siguiente(jornada.id, a_las(12, "17:00"))
    hora.poner(12, "17:01")
    entrar(client, cuenta)
    r = client.post(f"/mis-turnos/{turno.id}/cancelar", {"cuenta_id": cuenta.id}, follow=True)
    assert "Ese turno ya pasó" in texto(r)
    turno.refresh_from_db()
    assert turno.cancelado_en is None


def test_tampoco_al_dia_siguiente(client, hora, jornada, cuenta):
    turno = sacar(client, hora, jornada, cuenta)
    hora.poner(13, "10:00")
    entrar(client, cuenta)
    client.post(f"/mis-turnos/{turno.id}/cancelar", {"cuenta_id": cuenta.id})
    turno.refresh_from_db()
    assert turno.cancelado_en is None


def test_cancelado_por_el_medico(client, hora, jornada, cuenta, medico):
    sacar(client, hora, jornada, cuenta)
    responder(jornada.id, medico, "no_atiende", a_las(10, "13:00"))
    assert "El médico no atiende ese día. Sacá otro turno." in texto(client.get("/mis-turnos"))


def test_cancelado_por_el_consultorio(client, hora, jornada, cuenta):
    cancelar(sacar(client, hora, jornada, cuenta).id, EL_10, "secretaria")
    assert "El consultorio canceló este turno" in texto(client.get("/mis-turnos"))


def test_mis_turnos_el_dia(client, hora, jornada, cuenta):
    for i in range(2):
        anotar_en_fila(jornada.id, f"V{i}", uuid4(), EL_10)
    sacar(client, hora, jornada, cuenta)
    siguiente(jornada.id, a_las(12, "17:00"))
    hora.poner(12, "17:01")
    entrar(client, cuenta)
    t = texto(client.get("/mis-turnos"))
    assert "Van por el 1" in t
    assert "Faltan 2" in t


def test_sin_turnos(client, cuenta):
    entrar(client, cuenta)
    assert "Todavía no tenés turnos" in texto(client.get("/mis-turnos"))


# --- Mostrador ---


@pytest.fixture
def abierto(jornada, hora):
    hora.poner(12, "16:10")
    jornada.lista_vista_en = a_las(12, "16:10")
    jornada.save()
    return jornada


def mostrador(client, jornada, cuenta, codigo):
    return client.post(
        f"/jornada/{jornada.id}/mostrador",
        {"cuenta_id": cuenta.id, "clave_envio": uuid4(), "codigo": codigo},
        follow=True,
    )


def test_anotarse_en_el_mostrador(client, abierto, cuenta):
    entrar(client, cuenta)
    assert "código" in texto(client.get(f"/jornada/{abierto.id}/mostrador"))
    r = mostrador(client, abierto, cuenta, abierto.codigo_mostrador)
    assert "Listo. Sos el número 1" in texto(r)
    assert COOKIE in client.cookies


def test_cinco_codigos_mal(client, hora, abierto, cuenta):
    entrar(client, cuenta)
    malo = "0000" if abierto.codigo_mostrador != "0000" else "1111"
    for _ in range(5):
        assert "Ese código no es" in texto(mostrador(client, abierto, cuenta, malo))
    assert "Esperá unos minutos" in texto(mostrador(client, abierto, cuenta, abierto.codigo_mostrador))
    hora.poner(12, "16:20")
    abierto.lista_vista_en = a_las(12, "16:20")
    abierto.save(update_fields=["lista_vista_en"])
    r = mostrador(client, abierto, cuenta, abierto.codigo_mostrador)
    assert "Listo. Sos el número 1" in texto(r)


def test_consultorio_sin_internet(client, hora, abierto, cuenta):
    entrar(client, cuenta)
    hora.poner(12, "16:12")
    r = mostrador(client, abierto, cuenta, abierto.codigo_mostrador)
    assert "El consultorio está sin internet. Anotate con la secretaria." in texto(r)


def test_estoy_en_el_consultorio_solo_el_dia(client, hora, agenda, jornada):
    ruta = f"/c/{agenda.consultorio.slug}"
    assert "Estoy en el consultorio" not in texto(client.get(ruta))
    hora.poner(12, "16:10")
    assert "Estoy en el consultorio" in texto(client.get(ruta))


def test_salir_borra_el_numero_recordado(client, hora, jornada, cuenta):
    sacar(client, hora, jornada, cuenta)
    assert client.cookies[COOKIE].value
    client.post("/salir", {"cuenta_id": cuenta.id})
    assert not client.cookies[COOKIE].value


def test_salir_por_get_no_hace_nada(client, cuenta):
    entrar(client, cuenta)
    assert client.get("/salir").status_code == 405
    assert client.get("/mis-turnos").status_code == 200


VIVO = {"X-Actualizar": "1", "HX-Request": "true"}


def test_la_pantalla_del_numero_se_actualiza_si_cambia(client, hora, abierto, cuenta):
    entrar(client, cuenta)
    r = mostrador(client, abierto, cuenta, abierto.codigo_mostrador)
    ruta = r.request["PATH_INFO"]
    assert f'hx-get="{ruta}"' in r.content.decode()
    turno = abierto.turno_set.get()
    turno.numero_anterior, turno.cupo = 1, abierto.cupo_set.get(numero=2)
    turno.save()
    t = texto(client.get(ruta, headers=VIVO))
    assert "Ahora sos el número 2" in t
    assert "Tu número cambió: antes eras el 1" in t


@pytest.mark.parametrize("motivo", ["cancelado", "sesion"])
def test_una_actualizacion_nunca_deja_la_pantalla_en_blanco(client, hora, jornada, cuenta, motivo):
    turno = sacar(client, hora, jornada, cuenta)
    if motivo == "cancelado":
        cancelar(turno.id, EL_10, "secretaria")
        ruta, destino = f"/turno/{turno.id}/listo", "/mis-turnos"
    else:
        hora.poner(12, "12:00")
        ruta, destino = "/mis-turnos", "/ingresar?volver=/mis-turnos"
    r = client.get(ruta, headers=VIVO)
    assert (r.status_code, r.content, r.get("HX-Redirect")) == (204, b"", destino)


def test_solo_quien_es_secretaria_revisa_la_lista_al_salir(client, cuenta, secretaria):
    entrar(client, cuenta)
    assert "data-salir-de-la-lista" not in client.get("/mis-turnos").content.decode()
    entrar(client, secretaria)
    assert "data-salir-de-la-lista" in client.get("/mis-turnos").content.decode()


def test_sacar_para_hoy_avisa_por_cual_van(client, hora, jornada, cuenta):
    hora.poner(12, "17:30")
    entrar(client, cuenta)
    ofrecer_en_la_app(jornada.id, 3, hora.valor)
    ruta = f"/jornada/{jornada.id}/turno"
    assert "Es para hoy: salí con tiempo." in texto(client.get(ruta))
    for nombre in ("Ana", "Beto"):
        anotar_en_fila(jornada.id, nombre, uuid4(), hora.valor)
    siguiente(jornada.id, hora.valor)
    assert "Ya van por el 1" in texto(client.get(ruta))


def test_sin_numeros_el_codigo_manda_a_hablar_con_la_secretaria(client, hora, jornada, cuenta):
    hora.poner(12, "16:30")
    entrar(client, cuenta)
    for n in range(12):
        anotar_en_fila(jornada.id, f"V{n}", uuid4(), hora.valor)
    Jornada.objects.filter(pk=jornada.pk).update(lista_vista_en=hora.valor)
    datos = {"cuenta_id": cuenta.id, "clave_envio": uuid4(), "codigo": jornada.codigo_mostrador}
    t = texto(client.post(f"/jornada/{jornada.id}/mostrador", datos))
    assert "No quedan números para hoy. Hablá con la secretaria." in t
