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

6. **Comprobar de dónde sale la dirección de quien entra.** Eike la usa para frenar a quien pida claves sin parar, y la lee de la cabecera que dice `CABECERA_IP` (`CF-Connecting-IP`, ya puesta en `render.yaml`). Render no lo explica en su documentación, así que hay que probarlo una vez:

   En tu compu, un ingreso fallido al panel con una dirección inventada:

```powershell
$web = "https://eike.com.ar"
$p = Invoke-WebRequest "$web/admin/login/" -SessionVariable s -UseBasicParsing
$clave = [regex]::Match($p.Content, 'csrfmiddlewaretoken" value="([^"]+)').Groups[1].Value
$datos = @{ username = "prueba-direccion"; password = "x"; csrfmiddlewaretoken = $clave }
$cabeceras = @{ Referer = "$web/admin/login/"; "CF-Connecting-IP" = "10.0.0.1" }
(Invoke-WebRequest "$web/admin/login/" -Method Post -Body $datos -Headers $cabeceras -WebSession $s -UseBasicParsing).StatusCode
```

   Y en la pestaña **Shell** de Render:

```
python manage.py shell -c "from axes.models import AccessAttempt as A; print(*A.objects.filter(username='prueba-direccion').values_list('ip_address', flat=True))"
```

   Tiene que mostrar tu dirección real, o el pedido tiene que ser rechazado. **Si muestra `10.0.0.1`, cualquiera puede inventar la suya:** no lo uses con gente hasta corregirlo.

## Después

- El servidor y el que manda los WhatsApp corren juntos. Si uno se cae, Render levanta los dos.
- `/salud` responde `ok` si está andando.
- Los WhatsApp que fallan se ven en `/admin/`, en **Mensajes**.
- Se mandan hasta 200 claves por día, para que nadie gaste tu saldo. Si un día no alcanza, subí `CLAVES_POR_DIA`. Meta también tiene su tope: 250 personas por día mientras no verifiques el negocio.
- El registro de visitas guarda qué pantalla se abrió y cuánto tardó. No guarda nombres, DNI ni links.
- Publicá los cambios fuera del horario de atención: la lista de la secretaria se actualiza al recargarla con internet.
- Revisar que Render tenga prendidas las copias de seguridad de la base.
