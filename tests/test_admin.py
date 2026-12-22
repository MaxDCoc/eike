"""El panel de Max: carga consultorios, médicos y quién trabaja en cada uno."""

import pytest
from django.contrib.admin.models import LogEntry
from django.contrib.auth.models import User
from django.contrib.sessions.backends.db import SessionStore

from tests.ayudas import a_las, crear_cuenta, texto
from turnos import sesion
from turnos.models import Agenda, Consultorio, Cuenta, Membresia, Mensaje


@pytest.fixture
def panel(client, db):
    client.force_login(User.objects.create_superuser("max", password="una-larga-inventada"))
    return client


def test_no_muestra_los_turnos(panel, jornada):
    t = texto(panel.get("/admin/"))
    assert "Consultorio" in t and "Agendas de médicos" in t
    assert "Turno" not in t and "Jornada" not in t
    assert panel.get("/admin/turnos/turno/").status_code == 404


def test_cargar_un_consultorio_y_un_medico(panel):
    r = panel.post(
        "/admin/turnos/consultorio/add/",
        {
            "slug": "belgrano",
            "nombre": "Consultorio Belgrano",
            "direccion": "Belgrano 100",
            "telefono": "3777 400000",
        },
    )
    assert r.status_code == 302
    datos = {
        "consultorio": Consultorio.objects.get(slug="belgrano").id,
        "medico_nombre": "Dra. Ana Ruiz",
        "especialidad": "Pediatría",
        "cupos_total": 10,
        "cupos_app": 3,
        "minimo_fila": "",
        "apertura_app_dias": 7,
        "cierre_app_hora": "20:00",
        "hora_fila": "07:00",
        "hora_anotan": "08:00",
        "hora_inicio": "09:00",
    }
    assert panel.post("/admin/turnos/agenda/add/", datos).status_code == 302
    assert Agenda.objects.get().medico_nombre == "Dra. Ana Ruiz"
    # Con 10 cupos y mitad para la fila, la app puede tener 5 como mucho.
    r = panel.post("/admin/turnos/agenda/add/", datos | {"cupos_app": 6})
    assert "la app puede tener hasta 5" in texto(r)
    r = panel.post("/admin/turnos/agenda/add/", datos | {"hora_anotan": "06:00"})
    assert "Primero la fila, después se anota y después atiende" in texto(r)


def test_la_cuenta_se_guarda_con_el_celular_y_el_dni_prolijos(panel):
    r = panel.post(
        "/admin/turnos/cuenta/add/",
        {"dni": "20.111.222", "nombre": " Raúl  Benítez ", "celular": "3777 15 400201"},
    )
    assert r.status_code == 302, texto(r)
    c = Cuenta.objects.get()
    assert (c.dni, c.nombre, c.celular) == ("20111222", "Raúl Benítez", "+5493777400201")
    r = panel.post("/admin/turnos/cuenta/add/", {"dni": "12", "nombre": "X", "celular": "3777"})
    assert "Revisá el DNI" in texto(r)


def test_cambiar_el_celular_cierra_las_sesiones(panel, cuenta, rf):
    ruta = f"/admin/turnos/cuenta/{cuenta.id}/change/"
    datos = {"dni": cuenta.dni, "nombre": "Otro Nombre", "celular": cuenta.celular}
    panel.post(ruta, datos)
    cuenta.refresh_from_db()
    assert (cuenta.nombre, cuenta.version) == ("Otro Nombre", 1)
    pedido = rf.get("/")
    pedido.session = SessionStore()
    sesion.abrir(pedido, cuenta, a_las(12, "10:00"))
    assert sesion.cuentas_abiertas(pedido, a_las(12, "10:01")) == [cuenta]
    panel.post(ruta, datos | {"celular": "3777 409999"})
    cuenta.refresh_from_db()
    assert (cuenta.celular, cuenta.version) == ("+5493777409999", 2)
    assert sesion.cuentas_abiertas(pedido, a_las(12, "10:01")) == []


def test_un_rol_pide_dni_y_celular_de_la_misma_cuenta(panel, agenda):
    c = crear_cuenta(1)
    otra = crear_cuenta(2)
    ruta = "/admin/turnos/membresia/add/"
    datos = {"dni": c.dni, "celular": "3777 400001", "agenda": agenda.id, "rol": "secretaria"}
    r = panel.post(ruta, datos | {"celular": otra.celular})
    assert "No hay una cuenta con ese DNI y ese celular" in texto(r)
    assert not Membresia.objects.exists()
    c.celular = "+5493777400001"
    c.save()
    assert panel.post(ruta, datos).status_code == 302
    assert Membresia.objects.get().cuenta == c
    assert "ya trabaja" in texto(panel.post(ruta, datos))


def test_quitar_un_rol_no_borra_la_cuenta(panel, medico):
    m = Membresia.objects.get()
    assert panel.post(f"/admin/turnos/membresia/{m.id}/delete/", {"post": "yes"}).status_code == 302
    assert Cuenta.objects.filter(pk=medico.pk).exists()


@pytest.mark.parametrize("en_grupo", [False, True])
def test_borrar_una_cuenta_no_deja_su_nombre_en_ningun_lado(panel, cuenta, hora, en_grupo):
    nombre = cuenta.nombre
    if en_grupo:
        panel.post(
            "/admin/turnos/cuenta/",
            {"action": "delete_selected", "_selected_action": cuenta.id, "post": "yes"},
        )
    else:
        panel.post(f"/admin/turnos/cuenta/{cuenta.id}/delete/", {"post": "yes"})
    assert not Cuenta.objects.exists()
    assert LogEntry.objects.exists()
    assert not LogEntry.objects.filter(object_repr__contains=nombre).exists()


def test_los_whatsapp_que_fallaron_se_ven_sin_el_celular(panel, db):
    m = Mensaje.objects.create(
        tipo="recordatorio",
        celular="+5493777400201",
        clave="x",
        estado="fallido",
        error="código 190: venció el token",
        creado_en=a_las(12, "10:00"),
        parametros={"link": "https://x/confirmar/secreto"},
    )
    for ruta in ("/admin/turnos/mensaje/", f"/admin/turnos/mensaje/{m.id}/change/"):
        t = texto(panel.get(ruta))
        assert "venció el token" in t
        assert "3777400201" not in t and "secreto" not in t
    assert panel.get("/admin/turnos/mensaje/add/").status_code == 403


def test_cinco_contrasenas_mal_bloquean_el_panel(client, db):
    User.objects.create_superuser("max", password="una-larga-inventada")
    for _ in range(5):
        r = client.post("/admin/login/", {"username": "max", "password": "no-es"})
    assert r.status_code == 429
    r = client.post("/admin/login/", {"username": "max", "password": "una-larga-inventada"})
    assert r.status_code == 429
    assert "15 minutos" in texto(r)


def test_el_bloqueo_usa_la_misma_direccion_que_el_resto(client, db, settings):
    settings.CABECERA_IP = "CF-Connecting-IP"
    User.objects.create_superuser("max", password="una-larga-inventada")
    for n in range(5):
        r = client.post(
            "/admin/login/",
            {"username": "max", "password": "no-es"},
            headers={"CF-Connecting-IP": "200.45.1.2", "X-Forwarded-For": f"8.8.8.{n}"},
        )
    assert r.status_code == 429
    # Max, desde su casa, entra igual.
    bien = {"username": "max", "password": "una-larga-inventada"}
    r = client.post("/admin/login/", bien, headers={"CF-Connecting-IP": "200.45.9.9"})
    assert r.status_code == 302
