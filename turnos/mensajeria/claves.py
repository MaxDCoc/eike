import hmac
import secrets
from typing import Protocol

from django.utils.crypto import salted_hmac

from turnos.mensajeria.base import Mensajeria
from turnos.models import IntentoIngreso


class Claves(Protocol):
    """Quién genera y comprueba la clave. El vencimiento, los intentos y los límites son de `ingreso`."""

    def emitir(self, intento: IntentoIngreso) -> None: ...
    def comprobar(self, intento: IntentoIngreso, clave: str) -> bool: ...


class ClavesPropias:
    def __init__(self, mensajeria: Mensajeria):
        self.mensajeria = mensajeria

    def emitir(self, intento: IntentoIngreso) -> None:
        clave = f"{secrets.randbelow(1_000_000):06d}"
        intento.clave_hash = self._huella(intento, clave)
        intento.save(update_fields=["clave_hash"])
        self.mensajeria.enviar("clave", intento.celular, {"clave": clave})

    def comprobar(self, intento: IntentoIngreso, clave: str) -> bool:
        return bool(intento.clave_hash) and hmac.compare_digest(
            intento.clave_hash, self._huella(intento, clave)
        )

    @staticmethod
    def _huella(intento: IntentoIngreso, clave: str) -> str:
        return salted_hmac("eike.clave", f"{intento.id}:{clave}", algorithm="sha256").hexdigest()
