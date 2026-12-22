"""Por dónde salen los WhatsApp. El resto del sistema no sabe si son de verdad."""

from django.conf import settings


def mensajeria():
    if settings.MENSAJERIA == "meta":
        from turnos.mensajeria.meta import MensajeriaMeta

        return MensajeriaMeta()
    from turnos.mensajeria.simulada import MensajeriaSimulada

    return MensajeriaSimulada()


def generador_de_claves():
    from turnos.mensajeria.claves import ClavesPropias

    return ClavesPropias(mensajeria())
