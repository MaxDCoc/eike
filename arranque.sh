#!/usr/bin/env bash
# Un solo contenedor con dos programas: la página y el que manda los WhatsApp.
# Si cualquiera de los dos termina, termina todo y el hosting lo levanta de nuevo.
set -euo pipefail
python manage.py migrate --noinput
python manage.py mensajero &
gunicorn config.wsgi --bind "0.0.0.0:${PORT:-8000}" --workers "${WEB_CONCURRENCY:-2}" --threads 4 --access-logfile - &
trap 'kill $(jobs -p) 2>/dev/null || true' EXIT
trap 'kill $(jobs -p) 2>/dev/null; wait; exit 0' TERM INT
wait -n
echo "Se detuvo uno de los programas" >&2
exit 1
