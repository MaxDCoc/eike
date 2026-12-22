# Decisiones que tomé al construir el MVP

Lo que no estaba definido en [qué es el MVP](2026-12-22-mvp.md) y hubo que resolver. Si alguna no te cierra, se cambia.

## Las que conviene que mires

| Qué decidí | Por qué | Qué pasa si está mal |
|---|---|---|
| Si un número choca, se corre quien se anotó con la app | A quien está en la fila la secretaria ya se lo dijo en voz alta | A alguien le cambia el número. La pantalla se lo dice sola |
| El día de hoy no se borra del calendario, se avisa con **No atiendo** | La secretaria ya puede tener gente anotada | Un día marcado por error queda como "No atiende" |
| Un día ya marcado cambia de cupos, pero no de hora | La gente ya sabe a qué hora ir | Con turnos dados hay que avisar que no atiende y marcar otro día |
| Hasta el día anterior, al menos la mitad queda para la fila. El mismo día no hay mínimo | Ese día la secretaria ya ve cuánta gente hay en la fila | Podría pasar todo a la app y que llegue alguien a la puerta. Los trae de vuelta con un toque |
| Los números que pasan a la app el mismo día son los últimos | Quien viene desde su casa necesita tiempo, y nadie de la fila pierde su lugar | |
| Cuando entra la última persona anotada, la app deja de dar turnos para hoy | Si la secretaria se olvida de traerlos, alguien saldría de su casa y el médico ya se fue | Si el médico pensaba esperar, la secretaria anota a esa persona a mano |
| Sumar a alguien sin números lo pone siempre al final | Nadie que ya tiene número se corre | Una urgencia se resuelve hablando, no en la app |
| Hay un solo horario por médico y día | Alcanza para el primer consultorio | Mañana y tarde se cargan como dos agendas, y una persona podría sacar en las dos |
| La página no dice si quedan números para la fila hoy | Hay que preguntar en la prueba si hace falta | Alguien puede ir y no conseguir |
| Borrar una cuenta cancela los turnos que tenga por delante | Si no, queda un lugar tomado por nadie | La persona pierde esos turnos |
| "No atiendo" con el día empezado no cancela a quien ya pasó o está adentro | Ya se atendieron | |
| 200 claves por día en total: 120 como mucho para gente nueva, y sin tope para el equipo. Por conexión, 40 por hora y 80 por día | Cada mensaje cuesta, y Meta permite 250 personas por día sin verificar el negocio | En un día pico alguien queda sin clave. Se sube con `CLAVES_POR_DIA` |
| La lista se cierra a la medianoche | Cada día es una lista | Quien atienda después de las 0 sigue con el cuaderno |

## Pantallas y textos

- El primer **Siguiente** del día cuenta como que el médico llegó y confirmó.
- Si el médico atiende hoy, la pregunta por mañana aparece recién a las 18:00.
- Con internet, la secretaria contesta si el doctor atiende antes de ver la lista. Sin internet, la lista se abre igual.
- El médico no carga días ni cupos: lo hace la secretaria. Él confirma, mira su día y avisa si no atiende.
- El médico puede no usar Eike. Si no tiene cuenta, o si la secretaria toca **Me encargo yo**, no le llega nada y contesta ella. Lo elige ella, no él, porque es para quien no quiere entrar.
- Con todo delegado, si el médico contesta desde un link viejo, su respuesta vale. Y si la agenda no tiene secretaria, se le pregunta a él igual: alguien tiene que contestar.
- Quien tiene un solo rol de trabajo entra directo a su pantalla. Si hay varias cuentas abiertas, alcanza con que una tenga el rol.
- Los datos del ingreso quedan 10 minutos para corregirlos sin escribirlos de nuevo.
- **No atiendo** se confirma en otra pantalla, que dice cuántos turnos se cancelan.
- Sumé tres pantallas que no estaban en la lista: el inicio, el día del médico y el modo prueba.

## Lista sin internet

- Una compu que ya no lleva la lista no puede hacer retroceder el número.
- Si un cambio llega roto, se rechaza solo ese y los demás siguen.
- Si se publica una versión nueva justo antes de un corte, puede hacer falta recargar con internet. Por eso conviene publicar fuera del horario de atención.

## WhatsApp y seguridad

- No hay otro proveedor para la clave. Se agrega si Meta no aprueba la plantilla.
- No se sabe si un mensaje llegó, solo si Meta lo aceptó.
- Un mensaje que falla se reintenta cada minuto y vence: un recordatorio viejo no sirve.
- En modo prueba con WhatsApp de verdad, solo se escribe a los celulares de `WHATSAPP_SOLO_A`.
- El panel muestra si los WhatsApp salieron, sin celular ni texto.
- La clave admite 5 intentos y vence a los 5 minutos.
- Alguien puede registrarse con el DNI de otro. No le da acceso a nada ajeno, pero el dueño no puede entrar hasta que lo corrijas en el panel.
- La dirección de quien entra se lee de un solo lugar, que hay que [comprobar al publicar](publicar.md).

## Cómo está armado

- La base de prueba usa el PostgreSQL instalado en tu compu. Docker queda como alternativa.
- La rama `main` tiene los documentos y el logo. Todo el MVP está en `mvp`.
- En modo prueba, el mismo servidor manda los mensajes, y las páginas de error son las reales.
- `/salud` responde antes de mirar el dominio, porque el hosting pregunta por su red interna.
- Escribí las pantallas antes que sus pruebas de navegador. Lo compensé rompiendo cosas a propósito para ver que las pruebas lo notaran.

## Detalles menores que quedaron

- Con WhatsApp de verdad, el aviso "ese DNI usa otro celular" puede tardar distinto que los demás. Alguien muy paciente podría deducir si un DNI tiene cuenta.
- El modo prueba escribe "mie" sin acento.
