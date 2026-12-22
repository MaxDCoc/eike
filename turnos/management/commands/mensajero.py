import logging
import time
from datetime import date

from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import close_old_connections
from django.utils import timezone

from turnos import reloj
from turnos.mensajeria import mensajeria
from turnos.servicios.mensajes import enviar_pendientes, programar_recordatorios

log = logging.getLogger(__name__)
CADA = 20


class Command(BaseCommand):
    help = "Manda los WhatsApp pendientes. Queda corriendo."

    def add_arguments(self, parser):
        parser.add_argument("--una-vez", action="store_true")

    def handle(self, *args, una_vez=False, **opciones):
        canal, borrado_el = mensajeria(), None
        while True:
            borrado_el = self._vuelta(canal, borrado_el)
            if una_vez:
                return
            time.sleep(CADA)

    def _vuelta(self, canal, borrado_el: date | None) -> date | None:
        """Si algo falla se anota y se sigue: un error no puede dejar a todos sin avisos."""
        try:
            close_old_connections()
            ahora = reloj.ahora()
            programar_recordatorios(ahora)
            enviar_pendientes(canal, ahora)
            hoy = timezone.localdate(ahora)
            if borrado_el != hoy:
                call_command("borrar_datos_viejos", verbosity=0)
            return hoy
        except Exception:
            log.exception("Falló una vuelta del mensajero")
            return borrado_el
