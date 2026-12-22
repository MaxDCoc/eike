from django.conf import settings
from django.urls import path

from turnos.vistas import calendario, ingreso, medico, paciente, publica, secretaria

urlpatterns = [
    # Sin ingresar
    path("", publica.inicio, name="inicio"),
    path("c/<slug:slug>", publica.consultorio, name="consultorio"),
    path("c/<slug:slug>/estado", publica.estado, name="estado"),
    path("confirmar/<str:token>", medico.confirmar, name="confirmar"),
    # Ingreso
    path("ingresar", ingreso.ingresar, name="ingresar"),
    path("ingresar/clave", ingreso.clave, name="clave"),
    path("ingresar/nombre", ingreso.nombre, name="nombre"),
    path("salir", ingreso.salir, name="salir"),
    path("cuenta/elegir", ingreso.elegir_cuenta, name="elegir_cuenta"),
    # Paciente
    path("jornada/<int:jornada_id>/turno", paciente.sacar_turno, name="sacar_turno"),
    path("jornada/<int:jornada_id>/mostrador", paciente.mostrador, name="mostrador"),
    path("turno/<int:turno_id>/listo", paciente.listo, name="turno_listo"),
    path("mis-turnos", paciente.mis_turnos, name="mis_turnos"),
    path("mis-turnos/<int:turno_id>/cancelar", paciente.cancelar_turno, name="cancelar_turno"),
    # Médico
    path("agenda/<int:agenda_id>/hoy", medico.hoy, name="medico_hoy"),
    path("agenda/<int:agenda_id>/calendario", calendario.calendario, name="calendario"),
    path("agenda/<int:agenda_id>/quien-confirma", calendario.quien_confirma, name="quien_confirma"),
    path("jornada/<int:jornada_id>/cupos", calendario.cupos, name="cupos"),
    path("jornada/<int:jornada_id>/borrar", calendario.borrar, name="borrar_jornada"),
    path("jornada/<int:jornada_id>/atiendo", medico.atiendo, name="atiendo"),
    # Secretaria
    path("agenda/sw.js", secretaria.trabajador, name="trabajador"),
    path("agenda/<int:agenda_id>/lista", secretaria.pantalla, name="lista"),
    path("agenda/<int:agenda_id>/lista/foto", secretaria.foto, name="lista_foto"),
    path("jornada/<int:jornada_id>/lista/tomar", secretaria.tomar, name="lista_tomar"),
    path("jornada/<int:jornada_id>/lista/aplicar", secretaria.aplicar, name="lista_aplicar"),
    path("jornada/<int:jornada_id>/lista/cupos", secretaria.cupos, name="lista_cupos"),
    path("jornada/<int:jornada_id>/respuesta", secretaria.respuesta, name="respuesta"),
]

if settings.EN_DESARROLLO:
    from turnos.vistas import desarrollo

    urlpatterns += [
        path("dev/", desarrollo.panel, name="dev"),
        path("dev/entrar", desarrollo.entrar, name="dev_entrar"),
        path("dev/reloj", desarrollo.cambiar_reloj, name="dev_reloj"),
        path("dev/mensajes", desarrollo.mensajes, name="dev_mensajes"),
    ]
