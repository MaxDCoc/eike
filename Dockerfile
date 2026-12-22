# 1. La lista de la secretaria, que se escribe en TypeScript.
FROM node:22-slim AS lista
WORKDIR /app/lista
COPY lista/package.json lista/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY lista/ ./
RUN npm run build

# 2. El servidor.
FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never \
    PATH="/app/.venv/bin:$PATH" ENTORNO=produccion
WORKDIR /app
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev
COPY manage.py arranque.sh ./
COPY config/ config/
COPY turnos/ turnos/
COPY --from=lista /app/turnos/static/turnos/lista/ turnos/static/turnos/lista/
# collectstatic no usa ninguna de estas variables, pero sin ellas la configuración no arranca.
RUN SECRET_KEY=x HOSTS=x SITIO=https://x DATABASE_URL=postgres://x MENSAJERIA=meta WHATSAPP_TOKEN=x \
    WHATSAPP_NUMERO_ID=x RESPONSABLE_CONTACTO=x python manage.py collectstatic --noinput
RUN useradd --system eike
USER eike
EXPOSE 8000
CMD ["bash", "arranque.sh"]
