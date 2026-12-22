# WhatsApp de verdad

En modo prueba los mensajes no salen: se ven en `/dev/mensajes`. Esta guía es para cuando haga falta mandarlos.
Lo de Meta se leyó en su documentación el 22/12/2026.

## Lo que hay que hacer en Meta

1. Entrar a [developers.facebook.com](https://developers.facebook.com), crear una app del tipo **Empresa** y sumarle **WhatsApp**.
2. En **Configuración de la API** aparece un número de prueba gratis. Agregar ahí tu celular como destinatario: el número de prueba solo le escribe a los que están cargados.
3. Copiar el **identificador del número de teléfono** (no es el número en sí).
4. Crear las tres plantillas de abajo en el administrador de WhatsApp y esperar que las aprueben.
5. Para uso real: sumar un número que no tenga WhatsApp en ningún celular, verificar la empresa, cargar un medio de pago y crear un **usuario del sistema** con un token que no venza, con permiso `whatsapp_business_messaging`.

## Las tres plantillas

Idioma de todas: **Español (Argentina)**, código `es_AR`. El nombre tiene que ser exactamente este.

| Nombre | Categoría | Texto | Botón |
|---|---|---|---|
| `eike_clave` | Autenticación | Lo escribe Meta. Marcar la recomendación de seguridad y vencimiento a los **5 minutos** | Copiar código |
| `eike_recordatorio` | Utilidad | `Falta confirmar si hay atención el {{1}}. Contestá con un toque, así nadie viene de más.` | Ir al sitio web, **dinámica**: `https://TU-SITIO/confirmar/{{1}}`, con el texto `Contestar` |
| `eike_no_atiende` | Utilidad | `Se canceló tu turno del {{1}}. Entrá para ver los detalles.` | Ir al sitio web, **estática**: `https://TU-SITIO/mis-turnos`, con el texto `Ver mis turnos` |

Ejemplo para la variable de la fecha: `miércoles 23`.

## Lo que va en el `.env`

```
MENSAJERIA=meta
WHATSAPP_TOKEN=...
WHATSAPP_NUMERO_ID=...
WHATSAPP_SOLO_A=3777 xxxxxx
```

`WHATSAPP_SOLO_A` es una protección: en modo prueba Eike solo escribe a esos celulares. Los de los datos inventados podrían ser de alguien. El token nunca va en un chat ni en un commit.

Para probar: abrir Eike, ingresar con tu DNI y tu celular, y ver si llega la clave.

## Si no llega

El panel (`/admin/`, en **Mensajes**) dice qué contestó Meta. Las claves que fallan quedan en el registro del servidor.

| Código | Qué pasó | Qué hacer |
|---|---|---|
| 190 | Venció el token | Crear otro, de un usuario del sistema |
| 131030 | El celular no está cargado en el número de prueba | Agregarlo en el panel de Meta |
| 131026 | Ese celular no tiene WhatsApp | Revisar el número |
| 132001 | La plantilla no existe o falta que la aprueben | Revisar el nombre y el idioma |
| 131042 | Problema con el pago | Cargar el medio de pago |

Cuando el error es pasajero, Eike reintenta cada minuto, hasta 5 veces.

## Lo que todavía no se probó

- **El 9 de los celulares argentinos.** Eike manda `+549` y los 10 números, que es como WhatsApp identifica a los celulares de acá. La documentación de Meta no dice nada sobre este caso. Si con tu celular bien cargado Meta contesta 131030, es esto: el cambio es una línea en `turnos/mensajeria/meta.py`.
- **Si Meta aprueba la plantilla de la clave** para una cuenta nueva sin empresa verificada.
- **La entrega.** Meta contesta que aceptó el mensaje, no que llegó. Para saberlo hay que recibir sus avisos (webhooks), que no están en esta versión.

## Fuentes

- [Plantillas de autenticación con botón de copiar](https://developers.facebook.com/docs/whatsapp/business-management-api/authentication-templates/copy-code-button-authentication-templates)
- [Plantillas](https://developers.facebook.com/documentation/business-messaging/whatsapp/templates/overview)
- [Códigos de error](https://developers.facebook.com/docs/whatsapp/cloud-api/support/error-codes)
- [Versiones de la API](https://developers.facebook.com/docs/graph-api/changelog): se usa la v27.0, del 4/11/2026
