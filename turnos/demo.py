"""El recorrido guiado para probar Eike: cada paso pone la hora, entra como quien toca y abre su pantalla."""

from datetime import time, timedelta

from django.utils import timezone

from turnos.models import Agenda, Cuenta, Jornada, en_argentina

DNI = {"medico": "20111222", "secretaria": "25333444", "rosa": "30123456", "elena": "5123456"}


def pasos() -> list[dict]:
    agenda = Agenda.objects.select_related("consultorio").order_by("id").first()
    cuentas = {k: Cuenta.objects.filter(dni=dni).first() for k, dni in DNI.items()}
    if agenda is None or not all(cuentas.values()):
        return []
    # El día que se recorre es el primero que está abierto desde ayer: así se ve también la noche anterior.
    hoy = timezone.localdate(timezone.now())
    jornada = Jornada.objects.filter(agenda=agenda, fecha__gt=hoy).order_by("fecha").first()
    if jornada is None:
        return []
    dia = jornada.fecha
    antes, publica = dia - timedelta(days=1), f"/c/{agenda.consultorio.slug}"

    def paso(titulo, que, fecha, hora, quien, ruta, boton):
        return {
            "titulo": titulo,
            "que": que,
            "momento": en_argentina(fecha, hora).isoformat(),
            "cuando": en_argentina(fecha, hora),
            "cuenta": cuentas.get(quien),
            "ruta": ruta,
            "boton": boton,
        }

    lista = f"/agenda/{agenda.id}/lista"
    return [
        paso(
            "La secretaria marca los días",
            "Tocá varios días del calendario, cambiá los cupos si querés y tocá Marcar. Después tocá un día ya marcado: ahí se cambian sus cupos.",
            antes,
            time(10),
            "secretaria",
            f"/agenda/{agenda.id}/calendario",
            "Entrar como secretaria",
        ),
        paso(
            "Rosa saca turno desde su casa",
            "Tocá Sacar turno en el primer día, fijate para quién es y confirmá. Sale el papel con el número.",
            antes,
            time(12),
            "rosa",
            publica,
            "Entrar como Rosa",
        ),
        paso(
            "La noche anterior llega el recordatorio",
            "Al médico y a la secretaria les llega un WhatsApp con un link. Abrilo y tocá Sí, atiendo.",
            antes,
            time(18, 5),
            None,
            "/dev/mensajes",
            "Ver los WhatsApp",
        ),
        paso(
            "El mismo día, el médico confirma",
            "Tocá Sí, atiendo. La página pública pasa a decir Hoy atiende.",
            dia,
            time(11, 5),
            "medico",
            f"/agenda/{agenda.id}/hoy",
            "Entrar como médico",
        ),
        paso(
            "La secretaria anota la fila",
            "Escribí nombres y apretá Enter: cada uno sale con su número. Después cortá internet solo en esa pestaña (F12, Red, Sin conexión) y seguí anotando.",
            dia,
            time(16, 5),
            "secretaria",
            lista,
            "Entrar como secretaria",
        ),
        paso(
            "Elena se anota con el código",
            "Dejá abierta la lista de la secretaria en otra pestaña: ahí está el código de 4 números.",
            dia,
            time(16, 20),
            "elena",
            f"/jornada/{jornada.id}/mostrador",
            "Entrar como Elena",
        ),
        paso(
            "Sobran números y van a la app",
            "Tocá Pasar a la app, elegí cuántos y guardá: en la página del consultorio aparece Sacar turno para hoy. Con Cambiar los traés de vuelta.",
            dia,
            time(16, 40),
            "secretaria",
            lista,
            "Entrar como secretaria",
        ),
        paso(
            "Empieza la atención",
            "Tocá Siguiente con cada persona que entra.",
            dia,
            time(17, 5),
            "secretaria",
            lista,
            "Entrar como secretaria",
        ),
        paso(
            "Rosa mira por qué número van",
            "Abrila en otra pestaña y tocá Siguiente en la lista: el número cambia solo en menos de 20 segundos.",
            dia,
            time(17, 10),
            "rosa",
            publica,
            "Entrar como Rosa",
        ),
    ]
