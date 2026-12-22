"""Publicado, Eike no arranca a medias: o tiene todo lo que necesita o lo dice y se detiene."""

import os
import subprocess
import sys

import pytest
from django.conf import settings

COMPLETO = {
    "ENTORNO": "produccion",
    "SECRET_KEY": "inventada-larga-y-variada-0123456789-abcdefghijklmnopqrstuvwxyz",
    "HOSTS": "eike.example",
    "SITIO": "https://eike.example",
    "DATABASE_URL": "postgres://nadie@127.0.0.1:1/nada",
    "MENSAJERIA": "meta",
    "WHATSAPP_TOKEN": "inventado",
    "WHATSAPP_NUMERO_ID": "1",
    "RESPONSABLE_CONTACTO": "contacto@eike.example",
    "CABECERA_IP": "CF-Connecting-IP",
}


def arrancar(*orden, **cambios):
    # La segunda la prenden las pruebas de navegador de este mismo proceso.
    ajenas = {*COMPLETO, "DJANGO_ALLOW_ASYNC_UNSAFE"}
    entorno = {k: v for k, v in os.environ.items() if k not in ajenas} | COMPLETO | cambios
    return subprocess.run(
        [sys.executable, "manage.py", *orden],
        cwd=settings.BASE_DIR,
        env=entorno,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
        check=False,
    )


def test_con_todo_completo_pasa_la_revision_de_seguridad_de_django():
    r = arrancar("check", "--deploy", "--fail-level", "WARNING")
    assert r.returncode == 0, r.stderr


@pytest.mark.parametrize(
    "falta", ["SECRET_KEY", "HOSTS", "WHATSAPP_TOKEN", "RESPONSABLE_CONTACTO", "CABECERA_IP"]
)
def test_si_falta_algo_dice_que_falta(falta):
    r = arrancar("check", **{falta: ""})
    assert r.returncode != 0
    assert falta in r.stderr


def test_no_se_publica_con_whatsapp_de_mentira():
    r = arrancar("check", MENSAJERIA="simulada")
    assert r.returncode != 0
    assert "no pueden estar simulados" in r.stderr


def test_el_modo_prueba_no_existe_publicado():
    orden = "from turnos.urls import urlpatterns; print('rutas:', *[str(u.pattern) for u in urlpatterns])"
    r = arrancar("shell", "-c", orden)
    assert "rutas:" in r.stdout and "ingresar" in r.stdout, r.stderr
    assert "dev" not in r.stdout
