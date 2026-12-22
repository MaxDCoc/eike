from datetime import time, timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from turnos.demo import DNI
from turnos.models import (
    Agenda,
    CodigoErrado,
    Confirmacion,
    Consultorio,
    Cuenta,
    IntentoIngreso,
    Jornada,
    Membresia,
    Mensaje,
    OperacionAplicada,
    Turno,
)
from turnos.servicios.jornadas import crear_jornada

PERSONAS = [
    # Rosa y su mamá Elena comparten el celular.
    (DNI["rosa"], "Rosa Giménez", "+5493777400101"),
    (DNI["elena"], "Elena Paz", "+5493777400101"),
    ("28456789", "Carlos Ledesma", "+5493777400102"),
    ("33987654", "Julieta Romero", "+5493777400103"),
]
DIAS_POR_DELANTE = 7


class Command(BaseCommand):
    help = "Carga un consultorio inventado para probar. No toca nada si ya está cargado."

    def add_arguments(self, parser):
        parser.add_argument("--limpiar", action="store_true", help="Borra todo y empieza de nuevo.")

    @transaction.atomic
    def handle(self, *args, limpiar=False, **opciones):
        if not settings.EN_DESARROLLO:
            raise CommandError("Los datos de prueba son solo para desarrollo")
        if limpiar:
            for modelo in (
                OperacionAplicada,
                Confirmacion,
                Turno,
                Jornada,
                CodigoErrado,
                Membresia,
                Cuenta,
                Agenda,
                Consultorio,
                IntentoIngreso,
                Mensaje,
            ):
                modelo.objects.all().delete()
        # Siempre con la hora real: el recorrido simulado parte de hoy.
        hoy, ahora = timezone.localdate(), timezone.now()
        consultorio, _ = Consultorio.objects.get_or_create(
            slug="san-martin",
            defaults={
                "nombre": "Consultorio San Martín",
                "direccion": "San Martín 450, Goya",
                "telefono": "3777 400000",
            },
        )
        agenda, _ = Agenda.objects.get_or_create(
            consultorio=consultorio,
            medico_nombre="Dr. Raúl Benítez",
            defaults={
                "especialidad": "Clínica médica",
                "hora_fila": time(14),
                "hora_anotan": time(16),
                "hora_inicio": time(17),
            },
        )

        def cuenta(dni, nombre, celular):
            return Cuenta.objects.get_or_create(
                dni=dni, defaults={"nombre": nombre, "celular": celular, "acepto_en": ahora}
            )[0]

        medico = cuenta(DNI["medico"], "Raúl Benítez", "+5493777400201")
        secretaria = cuenta(DNI["secretaria"], "Marta Sosa", "+5493777400202")
        Membresia.objects.get_or_create(cuenta=medico, agenda=agenda, defaults={"rol": "medico"})
        Membresia.objects.get_or_create(cuenta=secretaria, agenda=agenda, defaults={"rol": "secretaria"})
        for persona in PERSONAS:
            cuenta(*persona)
        for n in range(DIAS_POR_DELANTE + 1):
            fecha = hoy + timedelta(days=n)
            # Hoy y mañana siempre, para poder probar cualquier día. Después, sin fines de semana.
            if n > 1 and fecha.weekday() >= 5:
                continue
            if not agenda.jornada_set.filter(fecha=fecha).exists():
                crear_jornada(agenda, fecha)
        if opciones["verbosity"]:
            self.stdout.write("Datos de prueba listos")
