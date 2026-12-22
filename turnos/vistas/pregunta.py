"""¿Atiende ese día? La misma pregunta sale en el link de WhatsApp, en Mi día y en Días y cupos."""

from datetime import datetime

from django.utils import timezone

from turnos.dominio.confirmacion import confirmada_por
from turnos.dominio.fechas import dia_largo, dia_relativo
from turnos.models import Jornada, Membresia
from turnos.servicios.turnos import activos


def armar_pregunta(jornada: Jornada, ahora: datetime, rol: str) -> dict:
    """Qué hay que preguntar sobre ese día, o qué se contestó."""
    hoy = timezone.localdate(ahora)
    confirmada = confirmada_por(jornada, jornada.confirmaciones())
    es_hoy = jornada.fecha == hoy
    contestado = confirmada is not None and (not es_hoy or confirmada[0] == "dia")
    cuando = dia_relativo(jornada.fecha, hoy)
    es_medico, nombre = rol == Membresia.Rol.MEDICO, jornada.agenda.medico_nombre
    return {
        "jornada": jornada,
        "dia": dia_largo(jornada.fecha),
        "cuando": cuando,
        "pregunta": f"¿Atendés {cuando}?" if es_medico else f"¿{nombre} atiende {cuando}?",
        "respuesta": "Dijiste que atendés" if es_medico else "Dijiste que atiende",
        "si": "Sí, atiendo" if es_medico else "Sí, atiende",
        "no": "No atiendo" if es_medico else "No atiende",
        "empezo": "Ya empezaste" if es_medico else "Ya empezó",
        "contestado": contestado,
        "a_las": timezone.localtime(confirmada[1]) if confirmada else None,
        "anoche": confirmada is not None and not contestado,
        "llego": jornada.llego_en is not None,
        "no_atiende": jornada.no_atiende_en is not None,
        "dados": activos(jornada.id).count(),
    }
