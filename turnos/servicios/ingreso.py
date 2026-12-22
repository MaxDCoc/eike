"""Entrar con DNI, celular y una clave que llega por WhatsApp."""

import logging
import re
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from django.conf import settings
from django.db import IntegrityError, connection, transaction

from turnos.dominio.identidad import normalizar_celular, normalizar_dni
from turnos.errores import ErrorDeNegocio
from turnos.mensajeria.base import EnvioFallido
from turnos.mensajeria.claves import Claves
from turnos.models import Cuenta, IntentoIngreso
from turnos.servicios.turnos import limpiar_nombre

log = logging.getLogger(__name__)

CLAVE_DURA = timedelta(minutes=5)
ERRORES_PERMITIDOS = 5
ENTRE_PEDIDOS = timedelta(seconds=60)
POR_CELULAR = 10
# Un wifi de consultorio lo comparten muchos, pero ninguna conexión puede gastar las claves de todos.
POR_CONEXION = 40
POR_CONEXION_AL_DIA = 80
PARA_CREAR_LA_CUENTA = timedelta(minutes=15)
CUENTAS_POR_CELULAR = 5


def _espera(mensaje: str) -> ErrorDeNegocio:
    return ErrorDeNegocio("espera_un_poco", mensaje)


def _de_a_uno(celular: str) -> None:
    """Dos toques seguidos no pueden mandar dos claves. Se suelta solo al terminar la transacción."""
    with connection.cursor() as c:
        c.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", [f"eike:{celular}"])


def _comprobar_limites(dni: str, celular: str, ip: str | None, ahora: datetime) -> None:
    recientes = IntentoIngreso.objects.filter(creado_en__gt=ahora - timedelta(hours=1))
    # DNI y celular juntos: si fuera solo el DNI, cualquiera podría trabarle el ingreso a otro.
    if recientes.filter(dni=dni, celular=celular, creado_en__gt=ahora - ENTRE_PEDIDOS).exists():
        raise _espera("Ya te mandamos una clave. Esperá un minuto para pedir otra.")
    cuenta = Cuenta.objects.filter(dni=dni, celular=celular).first()
    # Quien ya tiene cuenta se cuenta aparte: si no, bastaría con pedir claves para su celular.
    al_celular = recientes.filter(celular=celular)
    if (al_celular.filter(dni=dni) if cuenta else al_celular).count() >= POR_CELULAR:
        raise _espera("Se pidieron muchas claves para ese celular. Probá en una hora.")
    del_dia = IntentoIngreso.objects.filter(creado_en__gt=ahora - timedelta(days=1))
    if ip and (
        recientes.filter(ip=ip).count() >= POR_CONEXION
        or del_dia.filter(ip=ip).count() >= POR_CONEXION_AL_DIA
    ):
        raise _espera("Se pidieron muchas claves desde esta conexión. Probá más tarde.")
    # Cada clave cuesta plata: este tope corta un ataque que cambie de celular y de conexión. Los que no
    # tienen cuenta no lo pueden llenar, y el equipo del consultorio entra siempre.
    if cuenta and cuenta.membresia_set.exists():
        return
    tope = settings.CLAVES_POR_DIA if cuenta else settings.CLAVES_POR_DIA * 3 // 5
    if del_dia.exclude(clave_hash="").count() >= tope:
        log.error("Se llegó al tope de claves por día")
        raise _espera("Hay muchos pedidos en este momento. Probá más tarde o anotate en el consultorio.")


def solicitar_clave(claves: Claves, dni: str, celular: str, ip: str | None, ahora: datetime) -> UUID:
    dni, celular = normalizar_dni(dni), normalizar_celular(celular)
    with transaction.atomic():
        _de_a_uno(celular)
        _comprobar_limites(dni, celular, ip, ahora)
        intento = IntentoIngreso.objects.create(
            id=uuid4(), dni=dni, celular=celular, ip=ip, vence_en=ahora + CLAVE_DURA, creado_en=ahora
        )
    # Si el DNI ya es de otro celular no sale nada, y la pantalla que sigue es la misma.
    if Cuenta.objects.filter(dni=dni).exclude(celular=celular).exists():
        return intento.id
    try:
        claves.emitir(intento)
    except EnvioFallido as e:
        intento.delete()
        log.warning("No salió una clave: %s", e.detalle)
        raise ErrorDeNegocio(
            "no_salio", "No pudimos mandar el WhatsApp. Revisá el celular y probá de nuevo."
        ) from None
    return intento.id


def verificar_clave(claves: Claves, intento_id: UUID, clave: str, ahora: datetime) -> Cuenta | None:
    """La cuenta, o None si la clave está bien pero falta crear la cuenta o aceptar el aviso."""
    clave = re.sub(r"\s", "", clave)
    with transaction.atomic():
        intento = IntentoIngreso.objects.select_for_update().filter(pk=intento_id).first()
        sirve = (
            intento is not None
            and intento.verificado_en is None
            and ahora < intento.vence_en
            and intento.intentos < ERRORES_PERMITIDOS
        )
        if sirve and claves.comprobar(intento, clave):
            intento.verificado_en = ahora
            cuenta = Cuenta.objects.filter(
                dni=intento.dni, celular=intento.celular, acepto_en__isnull=False
            ).first()
            if cuenta:
                intento.usado_en = ahora
            intento.save(update_fields=["verificado_en", "usado_en"])
            return cuenta
        if sirve:
            intento.intentos += 1
            intento.save(update_fields=["intentos"])
    # Afuera de la transacción: si se lanzara adentro, el error no quedaría contado.
    raise ErrorDeNegocio("clave_invalida", "Esa clave no sirve. Revisala o pedí otra.")


def crear_cuenta(intento_id: UUID, nombre: str, acepta: bool, ahora: datetime) -> Cuenta:
    vencido = ErrorDeNegocio("ingreso_vencido", "Pasó mucho tiempo. Pedí otra clave.")
    nombre = limpiar_nombre(nombre)
    if not acepta:
        raise ErrorDeNegocio("falta_aceptar", "Para crear la cuenta hay que aceptar.")
    with transaction.atomic():
        intento = IntentoIngreso.objects.select_for_update().filter(pk=intento_id).first()
        if (
            intento is None
            or intento.verificado_en is None
            or intento.usado_en is not None
            or ahora >= intento.verificado_en + PARA_CREAR_LA_CUENTA
        ):
            raise vencido
        _de_a_uno(intento.celular)
        cuenta = Cuenta.objects.select_for_update().filter(dni=intento.dni).first()
        if cuenta and cuenta.celular != intento.celular:
            raise vencido
        if cuenta is None:
            if Cuenta.objects.filter(celular=intento.celular).count() >= CUENTAS_POR_CELULAR:
                raise ErrorDeNegocio(
                    "muchas_cuentas",
                    f"Ese celular ya tiene {CUENTAS_POR_CELULAR} cuentas. Pedí ayuda en el consultorio.",
                )
            cuenta = Cuenta(dni=intento.dni, celular=intento.celular)
        cuenta.nombre, cuenta.acepto_en = nombre, ahora
        try:
            with transaction.atomic():
                cuenta.save()
        except IntegrityError:
            raise vencido from None
        intento.usado_en = ahora
        intento.save(update_fields=["usado_en"])
        return cuenta
