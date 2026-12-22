"""La única puerta a la hora. En desarrollo se puede adelantar para probar otros momentos del día."""

import json
from datetime import datetime, timedelta
from pathlib import Path

from django.conf import settings
from django.utils import timezone

ARCHIVO = Path(settings.BASE_DIR) / ".datos" / "reloj.json"


def _desfase() -> timedelta:
    if not settings.EN_DESARROLLO:
        return timedelta()
    try:
        return timedelta(seconds=float(json.loads(ARCHIVO.read_text())["segundos"]))
    except (OSError, ValueError, KeyError, TypeError):
        return timedelta()


def ahora() -> datetime:
    return timezone.localtime(timezone.now() + _desfase())


def simular(momento: datetime | None) -> None:
    """Hace que ahora sea `momento`. Con None vuelve a la hora real. Solo en desarrollo."""
    if not settings.EN_DESARROLLO:
        raise RuntimeError("El reloj solo se cambia en desarrollo")
    if momento is None:
        ARCHIVO.unlink(missing_ok=True)
        return
    ARCHIVO.parent.mkdir(exist_ok=True)
    ARCHIVO.write_text(json.dumps({"segundos": (momento - timezone.now()).total_seconds()}))


def esta_simulado() -> bool:
    return bool(_desfase())
