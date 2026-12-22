from django.core.management import call_command
from django.core.management.base import BaseCommand

from turnos import reloj
from turnos.servicios.cuentas import DIAS_CON_NOMBRE, borrar_datos_viejos


class Command(BaseCommand):
    help = f"Saca nombre y cuenta de los turnos de más de {DIAS_CON_NOMBRE} días. Corre solo una vez por día."

    def handle(self, *args, verbosity=1, **opciones):
        borrar_datos_viejos(reloj.ahora())
        call_command("clearsessions")
        # Los ingresos al panel guardan la conexión desde donde se entró.
        call_command("axes_reset_logs", age=DIAS_CON_NOMBRE, verbosity=0)
        if verbosity:
            self.stdout.write("Listo.")
