# Guía de uso de Eike

Todo lo de acá se puede probar hoy, en tu compu, con datos inventados. Nada sale a internet ni llega a ningún celular.

## 1. Abrirlo

1. En la carpeta `turnos-goya`, doble clic en **`iniciar.cmd`**.
2. La primera vez tarda un par de minutos. Después, unos segundos.
3. Se abre solo el **modo prueba** en `http://localhost:8000/dev/`.
4. Para cerrarlo, `Ctrl + C` en la ventana negra. La base de datos queda prendida, sin molestar, hasta que apagues la compu.

Si algo queda raro, abajo a la derecha del modo prueba está **Empezar de nuevo**: borra lo que hiciste y carga los datos inventados otra vez.

## 2. El recorrido, en 10 minutos

El modo prueba tiene 9 botones, en orden. Cada uno pone la hora de ese momento y entra como esa persona, así que no hay que esperar al día siguiente ni andar ingresando.

| | Tocá | Hacé | Tenés que ver |
|---|---|---|---|
| 1 | **Entrar como secretaria** | Tocá algunos días del calendario y **Marcar**. Después tocá uno ya marcado y cambiale los cupos | Los días en violeta y "Cupos guardados" |
| 2 | **Entrar como Rosa** | **Sacar** en el primer día y **Confirmar turno** | El papel con su número |
| 3 | **Ver los WhatsApp** | Abrí **Contestar** y tocá **Sí, atiendo** | "Dijiste que atendés mañana" |
| 4 | **Entrar como médico** | **Sí, atiendo** otra vez, porque ya es el mismo día | "Hoy atiende" en la página del consultorio |
| 5 | **Entrar como secretaria** | Escribí un nombre y apretá Enter, varias veces | Cada uno sale con su número |
| 6 | **Entrar como Elena** | Escribí el código de 4 números que muestra la lista | Elena entra en la fila sola |
| 7 | **Entrar como secretaria** | **Pasar a la app**, elegí cuántos y **Guardar** | "Sacar turno para hoy" en la página del consultorio |
| 8 | **Entrar como secretaria** | **Siguiente** con cada persona | El número grande avanza |
| 9 | **Entrar como Rosa** | Dejala abierta en otra pestaña y tocá **Siguiente** en la lista | El número cambia solo en menos de 20 segundos |

**Consejo:** para los pasos 6, 7 y 9, dejá la lista de la secretaria abierta en una pestaña y seguí el recorrido en otra.

### Probar el corte de internet

1. Con la lista de la secretaria abierta, apretá `F12`, pestaña **Red** (Network), y donde dice **Sin limitación** elegí **Sin conexión**.
2. Anotá tres nombres y tocá **Siguiente**. Dice "sin enviar", pero cada uno ya tiene su número.
3. Volvé a **Sin limitación**. En unos segundos dice **Todo guardado**, con los mismos números.

Cortar el wifi no alcanza para probarlo en tu compu: Eike está corriendo ahí mismo.

## 3. Probarlo desde un celular

1. Compu y celular en el **mismo wifi**. Si Eike está abierto, cerralo primero con `Ctrl + C`.
2. En la carpeta, abrí una terminal y escribí:

```powershell
.\iniciar.cmd -Celular
```

3. Muestra una dirección con números. Escribila en el celular.
4. Si Windows pregunta por el firewall, permití solo **redes privadas**.

Así, cualquiera en ese wifi puede entrar con los datos inventados. Usalo en tu casa. Con esta dirección, la lista no se puede volver a abrir sin internet: eso hace falta probarlo en la compu, o ya publicado.

## 4. Para cada persona

### Paciente

- **Mirar no pide nada:** la página del consultorio dice si hoy atiende y por qué número van.
- **Sacar turno:** elegir el día, poner DNI y celular, escribir la clave que llega por WhatsApp. La primera vez pide el nombre.
- **Turno para hoy:** aparece solo si la secretaria pasó números a la app. Son los últimos del día.
- **La sesión dura 24 horas.** Después se vuelve a pedir una clave.
- **Pidió la clave dos veces:** **Ya tengo la clave**, y escribir la última que llegó.
- **Turno para un familiar:** en **Es para otra persona**, entrar con el DNI de esa persona y el mismo celular. Si ya tenés uno ese día, dice **Sacar para otra persona**.
- **En la fila del consultorio:** **Estoy en el consultorio** y el código de 4 números que muestra la secretaria.
- **Si no puede ir:** **Mis turnos > No puedo ir**. El número queda para otro.
- **Si le cambia el número,** la pantalla se actualiza sola y lo dice. Pasa solo si la secretaria anotó a alguien con ese número al mismo tiempo.
- **Se paga siempre en el consultorio.**

### Secretaria

**Días y cupos** (el botón está arriba de la lista)

- **Marcar días:** tocar los días, poner cuántos atiende y cuántos de esos son por la app, y **Marcar**. Al menos la mitad queda para la fila.
- **Cambiar los cupos de un día:** tocar el día, cambiar los números y **Guardar cupos**. A quien ya tiene turno no se le cambia.
- **Marcó un día de más:** tocarlo y borrarlo, si nadie sacó turno. El día de hoy no se borra: se avisa con **No atiende hoy**.

- **Decir si atiende mañana:** tocar el día y contestar **Sí, atiende** o **No atiende**. También se puede desde el WhatsApp que le llega la noche anterior.
- **El médico no quiere usar el celular:** abajo de todo, en **Quién confirma si atiende**, tocar **Me encargo yo**. Desde ahí no le llega ningún mensaje. Se deshace con **Preguntarle también al médico**.

**La lista de hoy**

- **Anotar:** escribir el nombre y Enter. El recuadro dice qué número le toca.
- **Se equivocó:** **Deshacer** al instante, o la **×** al lado del nombre.
- **Llamar:** **Siguiente**. Si se pasó, **Volver**.
- **Sobran números:** **Pasar a la app**, elegir cuántos y **Guardar**. Cualquiera los puede sacar para hoy desde su casa. Para traerlos de vuelta: **Cambiar > Traer todos a la fila**. Hace falta internet.
- **Ya no quedan números:** igual se puede escribir el nombre. Eike avisa que va al final y que el médico atiende a una persona más, y pregunta antes de sumarlo. También anda sin internet. Si en la app hay números sin sacar, ofrece darle uno de esos.
- **¿Atiende mañana?:** si falta decirlo, la lista lo recuerda cuando entra la última persona, o a las 18:00. Así le pregunta antes de que se vaya.
- **"cobrar"** marca a quien sacó turno por la app y todavía no pagó.
- **Sin internet:** seguir igual. Tiene que haber abierto la lista ese día, con internet, al menos una vez. Si todavía no contestó si el doctor atiende, puede anotar lo mismo.
- **Antes de salir:** si hay anotados sin enviar, Eike no deja salir hasta que vuelva internet y se envíen. Al salir, los nombres se borran de esa compu.
- **Una compu a la vez:** si abre la lista en otra, toca **Seguir acá**.
- **El médico no viene:** **Opciones > El doctor no atiende hoy**. A los de la app les avisa por WhatsApp; a los de la fila, hay que avisarles en persona.

### Médico

No carga nada: los días y los cupos los lleva la secretaria. Y si prefiere solo atender, **puede no tocar Eike nunca**: ella toca **Me encargo yo** y también confirma por él. Ni siquiera hace falta que tenga cuenta.

Si quiere participar:

- **Confirmar:** la noche anterior y el mismo día le llega un WhatsApp con un link. Se contesta con un toque, sin ingresar.
- **Si nadie confirma,** la página dice "Hoy no confirmó. Llamá antes de ir". Así la gente no viaja en vano.
- **Mi día:** muestra a quién le toca y los próximos días.
- **No atiendo:** sirve para hoy o para un día que viene. Pide confirmar y avisa a quienes sacaron turno por la app. No se puede deshacer.

### Vos, en el panel

El panel está en `http://localhost:8000/admin/`. La primera vez hay que crear tu usuario: con Eike abierto, en otra terminal dentro de la carpeta:

```powershell
uv run python manage.py createsuperuser
```

Para sumar un consultorio, en este orden:

1. **Consultorios > Agregar.** El `slug` es el final de la dirección: `san-martin` queda en `/c/san-martin`.
2. **Agendas de médicos > Agregar.** Una por médico, con sus horarios y cupos de siempre.
3. **Cuentas > Agregar**, para la secretaria. O que ingrese una vez a Eike y se crea sola. Para el médico, solo si quiere participar.
4. **Miembros del equipo > Agregar.** Pide DNI **y** celular, para no darle la lista a la persona equivocada.

El panel no muestra los turnos: para administrar no hace falta saber quién se atiende. En **Mensajes** se ve si los WhatsApp salieron y, si no, por qué.

Si alguien pide que borren sus datos, borrá su cuenta en **Cuentas**: se va su nombre y se cancelan los turnos que tenga por delante.

## 5. Lo que todavía no hace

- **Mandar WhatsApp de verdad.** Está hecho, falta tu cuenta de Meta: [whatsapp.md](whatsapp.md).
- **Estar en internet.** Está preparado: [publicar.md](publicar.md).
- **Cobrar por la app, historial médico, estadísticas.** Quedaron afuera a propósito.

Qué resolví por mi cuenta y conviene que revises: [decisiones.md](decisiones.md).

Para el día de la prueba real, imprimí la [hoja para el consultorio](guia-prueba-presencial.md).
