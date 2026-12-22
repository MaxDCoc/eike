# Eike

Turnos y fila para consultorios chicos. La gente puede sacar un número desde su casa o hacer la fila como siempre: Eike **no reemplaza la fila**, la ordena y deja ver por qué número van.

![Eike](marca/final/eike-palabra.svg)

| Quién | Qué hace | Dónde |
|---|---|---|
| Cualquiera | Ve si hoy atiende y por qué número van, sin ingresar | `/c/nombre-del-consultorio` |
| Paciente | Saca turno con DNI, celular y una clave por WhatsApp | `/ingresar`, `/mis-turnos` |
| Secretaria | Marca los días y los cupos, anota la fila y llama al siguiente, **también sin internet** | `/agenda/N/lista`, `/agenda/N/calendario` |
| Médico | Confirma que atiende con un toque y ve quién viene. Si prefiere solo atender, lo hace todo la secretaria | `/agenda/N/hoy` |
| Administrador | Carga consultorios, médicos y equipo | `/admin/` |

## Probarlo en esta compu

Con Windows, doble clic en `iniciar.cmd`. La primera vez prepara todo; después abre en segundos. Hacen falta [uv](https://docs.astral.sh/uv/), [Node.js](https://nodejs.org) y [PostgreSQL](https://www.postgresql.org).

Se abre el **modo prueba** (`/dev/`), con un consultorio inventado, un recorrido guiado y un reloj que se puede adelantar. Los WhatsApp no salen: se ven en `/dev/mensajes`.

La guía completa, rol por rol, está en [docs/guia-de-uso.md](docs/guia-de-uso.md).

## Cómo está hecho

- **Django 5.2 + PostgreSQL 18.** Las páginas se arman en el servidor y se actualizan solas con HTMX. Sacar turno funciona aunque falle JavaScript.
- **`lista/`** es la pantalla de la secretaria, en React y TypeScript. Guarda cada cambio en el navegador y lo manda cuando hay internet, sin repetir números.
- **`turnos/dominio/`** tiene las reglas puras, **`turnos/servicios/`** las que tocan la base y **`turnos/vistas/`** las pantallas.
- De cada persona se guarda **nombre, DNI y celular**. A los 30 días se borran el nombre y la cuenta de cada turno.

## Pruebas

Con Eike abierto (usan la misma base, en tablas aparte):

```powershell
uv run pytest --ignore=tests/e2e -n 6
uv run pytest tests/e2e -n 6
npm --prefix lista test
```

## Documentos

- [Guía de uso](docs/guia-de-uso.md)
- [Hoja para la prueba en el consultorio](docs/guia-prueba-presencial.md)
- [Poner WhatsApp de verdad](docs/whatsapp.md)
- [Publicar en internet](docs/publicar.md)
- [Decisiones tomadas al construirlo](docs/decisiones.md)
- [Qué es el MVP](docs/2026-12-22-mvp.md)
