"""Datos inventados para las pruebas. Todo pasa en enero de 2027, hora argentina."""

import re
from datetime import datetime, time
from html import unescape
from uuid import uuid4
from zoneinfo import ZoneInfo

from turnos.models import Agenda, Consultorio, Cuenta, Membresia

ARG = ZoneInfo("America/Argentina/Cordoba")


def a_las(dia: int, hora: str) -> datetime:
    partes = [int(p) for p in hora.split(":")]
    return datetime(2027, 1, dia, *partes, tzinfo=ARG)


def crear_agenda(**cambios) -> Agenda:
    consultorio = cambios.pop("consultorio", None) or Consultorio.objects.create(
        slug=f"consultorio-{uuid4().hex[:6]}",
        nombre="Consultorio San Martín",
        direccion="San Martín 450",
        telefono="3777 400000",
    )
    datos = {
        "medico_nombre": "Dr. Raúl Benítez",
        "especialidad": "Clínica médica",
        "cupos_total": 12,
        "cupos_app": 4,
        "hora_fila": time(14),
        "hora_anotan": time(16),
        "hora_inicio": time(17),
    }
    return Agenda.objects.create(consultorio=consultorio, **(datos | cambios))


def crear_cuenta(n: int = 1, nombre: str | None = None, celular: str | None = None) -> Cuenta:
    return Cuenta.objects.create(
        dni=str(30_000_000 + n),
        nombre=nombre or f"Persona Inventada {n}",
        celular=celular or f"+549377740{n:04d}",
        acepto_en=a_las(1, "10:00"),
    )


def dar_rol(cuenta: Cuenta, agenda: Agenda, rol: str) -> Membresia:
    return Membresia.objects.create(cuenta=cuenta, agenda=agenda, rol=rol)


def texto(respuesta) -> str:
    """Lo que se lee en la página: sin etiquetas y con espacios simples."""
    html = respuesta.content.decode()
    html = re.sub(r"<(script|style)\b.*?</\1>", " ", html, flags=re.S)
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", html)).split())
