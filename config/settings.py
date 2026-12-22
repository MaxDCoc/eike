"""Configuración de Eike. Todo lo que cambia entre equipos sale del entorno o de `.env`."""

import os
import sys
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def leer(nombre: str, defecto: str = "") -> str:
    return os.environ.get(nombre, "").strip() or defecto


def lista(nombre: str) -> list[str]:
    return [v.strip() for v in leer(nombre).split(",") if v.strip()]


ENTORNO = leer("ENTORNO", "desarrollo")
if ENTORNO not in ("desarrollo", "produccion"):
    raise ImproperlyConfigured("ENTORNO tiene que ser desarrollo o produccion")
EN_DESARROLLO = ENTORNO == "desarrollo"
EN_PRUEBAS = "pytest" in sys.modules

NOMBRE_APP = "Eike"
RESPONSABLE_NOMBRE = leer("RESPONSABLE_NOMBRE", "Eike")
RESPONSABLE_CONTACTO = leer("RESPONSABLE_CONTACTO", "")

# Apagado también en desarrollo: así se ven las mismas páginas de error que va a ver la gente.
DEBUG = EN_DESARROLLO and leer("DEBUG", "0") == "1"
SECRET_KEY = leer("SECRET_KEY", "solo-para-desarrollo-no-publicar" if EN_DESARROLLO else "")
ALLOWED_HOSTS = lista("HOSTS") or (["localhost", "127.0.0.1", "[::1]"] if EN_DESARROLLO else [])
CSRF_TRUSTED_ORIGINS = [f"https://{h}" for h in ALLOWED_HOSTS if not EN_DESARROLLO]
SITIO = leer("SITIO", "http://localhost:8000" if EN_DESARROLLO else "").rstrip("/")

# WhatsApp: "simulada" guarda los mensajes y los muestra en /dev/mensajes.
MENSAJERIA = leer("MENSAJERIA", "simulada" if EN_DESARROLLO else "")
# WhatsApp deja escribirle a 250 personas por día hasta que Meta verifica la empresa: sobra lugar para avisar.
CLAVES_POR_DIA = int(leer("CLAVES_POR_DIA", "200"))
# La cabecera donde el hosting pone la dirección real de quien entra. Vacía si no hay nada en el medio.
CABECERA_IP = leer("CABECERA_IP")
WHATSAPP_TOKEN = leer("WHATSAPP_TOKEN")
WHATSAPP_NUMERO_ID = leer("WHATSAPP_NUMERO_ID")
WHATSAPP_VERSION = leer("WHATSAPP_VERSION", "v27.0")
# En modo prueba con WhatsApp de verdad, los únicos celulares a los que se escribe.
WHATSAPP_SOLO_A = lista("WHATSAPP_SOLO_A")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "whitenoise.runserver_nostatic",
    "django.contrib.staticfiles",
    "axes",
    "turnos.apps.TurnosConfig",
]

MIDDLEWARE = [
    "turnos.seguridad.Salud",
    "turnos.seguridad.Visitas",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "turnos.seguridad.PoliticaDeContenido",
    "turnos.seguridad.Actualizaciones",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "axes.middleware.AxesMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        # Acá primero, para que el panel use los colores de Eike y no los de Django.
        "DIRS": [BASE_DIR / "turnos" / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "turnos.contexto.general",
            ],
        },
    },
]

DATABASES = {
    "default": dj_database_url.parse(
        leer("DATABASE_URL", "postgres://eike@127.0.0.1:5433/eike" if EN_DESARROLLO else "sqlite://"),
        conn_max_age=60,
        conn_health_checks=True,
    )
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

AUTHENTICATION_BACKENDS = [
    "axes.backends.AxesStandaloneBackend",
    "django.contrib.auth.backends.ModelBackend",
]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": f"django.contrib.auth.password_validation.{v}"}
    for v in ("MinimumLengthValidator", "CommonPasswordValidator", "NumericPasswordValidator")
]
AXES_FAILURE_LIMIT = 5
AXES_COOLOFF_TIME = 0.25  # 15 minutos
AXES_LOCKOUT_PARAMETERS = [["username", "ip_address"]]
AXES_RESET_ON_SUCCESS = True
AXES_VERBOSE = False
AXES_ENABLE_ADMIN = False
AXES_LOCKOUT_CALLABLE = "turnos.vistas.errores.panel_bloqueado"
AXES_CLIENT_IP_CALLABLE = "turnos.red.direccion"

LANGUAGE_CODE = "es-ar"
TIME_ZONE = "America/Argentina/Cordoba"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
WHITENOISE_USE_FINDERS = WHITENOISE_AUTOREFRESH = EN_DESARROLLO
STATIC_ROOT = BASE_DIR / "estaticos"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
        if EN_DESARROLLO
        else "whitenoise.storage.CompressedManifestStaticFilesStorage"
    },
}

SESSION_COOKIE_AGE = 24 * 60 * 60
SESSION_COOKIE_NAME = "eike_sesion"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_FAILURE_VIEW = "turnos.vistas.errores.formulario_vencido"
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
MESSAGE_STORAGE = "django.contrib.messages.storage.session.SessionStorage"

if not EN_DESARROLLO:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = True
    SECURE_HSTS_SECONDS = 60 * 60 * 24 * 365
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True

    necesarias = ("SECRET_KEY", "HOSTS", "SITIO", "DATABASE_URL", "MENSAJERIA", "CABECERA_IP")
    faltan = [n for n in necesarias if not leer(n)]
    if leer("MENSAJERIA") == "meta":
        faltan += [n for n in ("WHATSAPP_TOKEN", "WHATSAPP_NUMERO_ID") if not leer(n)]
    if leer("RESPONSABLE_CONTACTO") == "":
        faltan.append("RESPONSABLE_CONTACTO")
    if faltan:
        raise ImproperlyConfigured("Faltan variables para publicar: " + ", ".join(faltan))
    if MENSAJERIA != "meta":
        raise ImproperlyConfigured("En produccion los WhatsApp no pueden estar simulados")

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"simple": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"}},
    "handlers": {"consola": {"class": "logging.StreamHandler", "formatter": "simple"}},
    "root": {"handlers": ["consola"], "level": "WARNING"},
    "loggers": {"turnos": {"level": "INFO"}},
}
