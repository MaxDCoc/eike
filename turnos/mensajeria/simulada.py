"""WhatsApp de mentira: los mensajes quedan en un archivo y se ven en /dev/mensajes."""

import json
from pathlib import Path

from django.conf import settings

from turnos import reloj

ARCHIVO = Path(settings.BASE_DIR) / ".datos" / "mensajes.jsonl"
GUARDA = 200


class MensajeriaSimulada:
    def enviar(self, tipo: str, celular: str, parametros: dict[str, str]) -> None:
        ARCHIVO.parent.mkdir(exist_ok=True)
        linea = {"tipo": tipo, "celular": celular, "parametros": parametros, "en": reloj.ahora().isoformat()}
        with ARCHIVO.open("a", encoding="utf-8") as f:
            f.write(json.dumps(linea, ensure_ascii=False) + "\n")


def leer() -> list[dict]:
    """Del más viejo al más nuevo."""
    try:
        lineas = ARCHIVO.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    return [json.loads(x) for x in lineas[-GUARDA:]]


def borrar() -> None:
    ARCHIVO.unlink(missing_ok=True)
