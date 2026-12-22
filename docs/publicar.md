# Publicar Eike en internet

Está preparado para [Render](https://render.com), con `render.yaml` y `Dockerfile`. **Todavía no se publicó nunca**: el primer armado puede necesitar ajustes. Cuesta unos US$ 13,30 por mes (servidor y base), según los precios que vimos el 22/12/2026.

## Antes

1. Tener andando WhatsApp de verdad: [whatsapp.md](whatsapp.md). Publicado, Eike no arranca con los mensajes simulados.
2. Registrar el dominio (por ejemplo `eike.com.ar`, en [nic.ar](https://nic.ar)).
3. Decidir qué nombre y qué contacto aparecen como responsable de los datos.
4. Subir este repositorio a GitHub, **privado**.

## Pasos

1. En Render: **New > Blueprint** y elegir el repositorio.
2. Completar lo que pide:

| Variable | Qué va |
|---|---|
| `HOSTS` | `eike.com.ar,www.eike.com.ar,eike.onrender.com` (sin `https://`) |
| `SITIO` | `https://eike.com.ar`. Va en los links de WhatsApp |
| `WHATSAPP_TOKEN`, `WHATSAPP_NUMERO_ID` | Los de Meta |
| `RESPONSABLE_NOMBRE`, `RESPONSABLE_CONTACTO` | Quién responde por los datos |

3. Cuando termine, en la pestaña **Shell** crear tu usuario del panel:

```
python manage.py createsuperuser
```

4. En **Settings > Custom Domains** agregar el dominio y copiar en nic.ar lo que indique.
5. Entrar a `/admin/` y cargar, en este orden: el consultorio, la agenda del médico y las personas del equipo.

Si falta una variable, Eike no arranca y el registro dice cuál.

## Después

- El servidor y el que manda los WhatsApp corren juntos. Si uno se cae, Render levanta los dos.
- `/salud` responde `ok` si está andando.
- Los WhatsApp que fallan se ven en `/admin/`, en **Mensajes**.
- Revisar que Render tenga prendidas las copias de seguridad de la base.
