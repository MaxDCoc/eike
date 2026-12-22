from datetime import date, datetime, time, timedelta

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone


class Consultorio(models.Model):
    slug = models.SlugField("dirección en la web", unique=True)
    nombre = models.CharField(max_length=80)
    direccion = models.CharField("dirección", max_length=120)
    telefono = models.CharField("teléfono", max_length=30)

    def __str__(self) -> str:
        return self.nombre


class Agenda(models.Model):
    consultorio = models.ForeignKey(Consultorio, on_delete=models.PROTECT)
    medico_nombre = models.CharField("médico", max_length=80)
    especialidad = models.CharField(max_length=60)
    cupos_total = models.PositiveSmallIntegerField(
        "cupos por día", default=12, validators=[MinValueValidator(1), MaxValueValidator(60)]
    )
    cupos_app = models.PositiveSmallIntegerField("cupos para la app", default=4)
    minimo_fila = models.PositiveSmallIntegerField(
        "mínimo para la fila", null=True, blank=True, help_text="Vacío: la mitad de los cupos del día."
    )
    apertura_app_dias = models.PositiveSmallIntegerField("la app abre, días antes", default=7)
    cierre_app_hora = models.TimeField("la app cierra el día anterior a las", default=time(20))
    hora_fila = models.TimeField("la gente hace fila desde")
    hora_anotan = models.TimeField("la secretaria anota desde")
    hora_inicio = models.TimeField("el médico empieza a las")
    medico_confirma = models.BooleanField(
        "preguntarle también al médico si atiende",
        default=True,
        help_text="Sin marcar, al médico no le llega ningún mensaje: de todo se encarga la secretaria.",
    )

    class Meta:
        verbose_name = "agenda de un médico"
        verbose_name_plural = "agendas de médicos"

    def __str__(self) -> str:
        return f"{self.medico_nombre} en {self.consultorio}"

    def al_medico_se_le_pregunta(self) -> bool:
        """Solo si tiene cuenta y no lo delegó. A la secretaria se le pregunta siempre."""
        return self.medico_confirma and self.membresia_set.filter(rol=Membresia.Rol.MEDICO).exists()

    def minimo_para_la_fila(self, total: int) -> int:
        return self.minimo_fila if self.minimo_fila is not None else (total + 1) // 2


class Jornada(models.Model):
    """Un día de atención."""

    agenda = models.ForeignKey(Agenda, on_delete=models.CASCADE)
    fecha = models.DateField()
    hora_fila = models.TimeField()
    hora_anotan = models.TimeField()
    hora_inicio = models.TimeField()
    abre_app = models.DateTimeField()
    cierra_app = models.DateTimeField()
    numero_actual = models.PositiveSmallIntegerField(default=0)
    llego_en = models.DateTimeField(null=True, blank=True)
    ultimo_movimiento = models.DateTimeField(null=True, blank=True)
    no_atiende_en = models.DateTimeField(null=True, blank=True)
    codigo_mostrador = models.CharField(max_length=4)
    equipo_lista = models.UUIDField(null=True, blank=True)
    lista_vista_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["fecha"]
        constraints = [models.UniqueConstraint(fields=["agenda", "fecha"], name="una_jornada_por_dia")]

    def __str__(self) -> str:
        return f"{self.agenda} el {self.fecha:%d/%m/%Y}"

    def momento(self, hora: time, dias: int = 0) -> datetime:
        return en_argentina(self.fecha + timedelta(days=dias), hora)

    def confirmaciones(self) -> list["Confirmacion"]:
        return list(self.confirmacion_set.order_by("creada_en", "id"))


class Cupo(models.Model):
    class Canal(models.TextChoices):
        FILA = "fila", "Fila"
        APP = "app", "App"
        BAJA = "baja", "Ya no se usa"

    jornada = models.ForeignKey(Jornada, on_delete=models.CASCADE)
    numero = models.PositiveSmallIntegerField()
    canal = models.CharField(max_length=4, choices=Canal)

    class Meta:
        ordering = ["numero"]
        constraints = [models.UniqueConstraint(fields=["jornada", "numero"], name="un_cupo_por_numero")]

    def __str__(self) -> str:
        return f"{self.numero} ({self.canal})"


class Cuenta(models.Model):
    """Una persona. No es el usuario de Django: ese solo sirve para el panel."""

    dni = models.CharField("DNI", max_length=8, unique=True)
    nombre = models.CharField(max_length=80)
    celular = models.CharField(max_length=20)
    acepto_en = models.DateTimeField("aceptó el aviso el", null=True, blank=True, editable=False)
    version = models.PositiveIntegerField(default=1, editable=False)

    class Meta:
        verbose_name = "cuenta"

    def __str__(self) -> str:
        return self.nombre

    @property
    def nombre_corto(self) -> str:
        partes = self.nombre.split()
        return f"{partes[0]} {partes[-1][0]}." if len(partes) > 1 else self.nombre


class Membresia(models.Model):
    class Rol(models.TextChoices):
        MEDICO = "medico", "Médico"
        SECRETARIA = "secretaria", "Secretaria"

    cuenta = models.ForeignKey(Cuenta, on_delete=models.CASCADE)
    agenda = models.ForeignKey(Agenda, on_delete=models.CASCADE)
    rol = models.CharField(max_length=10, choices=Rol)

    class Meta:
        verbose_name = "miembro del equipo"
        verbose_name_plural = "miembros del equipo"
        constraints = [models.UniqueConstraint(fields=["cuenta", "agenda"], name="un_rol_por_agenda")]

    def __str__(self) -> str:
        return f"{self.cuenta}, {self.get_rol_display().lower()} de {self.agenda}"


class Turno(models.Model):
    class Origen(models.TextChoices):
        FILA = "fila", "Fila"
        APP = "app", "App"
        MOSTRADOR = "mostrador", "Mostrador"

    class Motivo(models.TextChoices):
        PACIENTE = "paciente", "Lo canceló la persona"
        SECRETARIA = "secretaria", "Lo canceló la secretaria"
        NO_ATIENDE = "no_atiende", "El médico no atiende"

    jornada = models.ForeignKey(Jornada, on_delete=models.CASCADE)
    cupo = models.ForeignKey(Cupo, on_delete=models.PROTECT)
    origen = models.CharField(max_length=9, choices=Origen)
    cuenta = models.ForeignKey(Cuenta, null=True, blank=True, on_delete=models.SET_NULL)
    nombre = models.CharField(max_length=80, blank=True)
    clave_envio = models.UUIDField(unique=True)
    numero_anterior = models.PositiveSmallIntegerField(null=True, blank=True)
    creado_en = models.DateTimeField()
    cancelado_en = models.DateTimeField(null=True, blank=True)
    motivo = models.CharField(max_length=10, choices=Motivo, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["cupo"], condition=Q(cancelado_en__isnull=True), name="un_turno_activo_por_cupo"
            ),
            models.UniqueConstraint(
                fields=["jornada", "cuenta"],
                condition=Q(cancelado_en__isnull=True, cuenta__isnull=False),
                name="un_turno_activo_por_persona",
            ),
        ]

    def __str__(self) -> str:
        return f"Turno {self.pk}"

    @property
    def numero(self) -> int:
        return self.cupo.numero


class OperacionAplicada(models.Model):
    """Lo que ya mandó un equipo. Guarda el resultado para que reenviar no repita nada."""

    id = models.UUIDField(primary_key=True)
    jornada = models.ForeignKey(Jornada, on_delete=models.CASCADE)
    resultado = models.JSONField()
    aplicada_en = models.DateTimeField()


class Confirmacion(models.Model):
    class Ronda(models.TextChoices):
        VISPERA = "vispera", "El día anterior"
        MISMO_DIA = "mismo_dia", "El mismo día"

    class Respuesta(models.TextChoices):
        ATIENDE = "atiende", "Atiende"
        NO_ATIENDE = "no_atiende", "No atiende"
        NO_SE = "no_se", "Todavía no sabe"

    jornada = models.ForeignKey(Jornada, on_delete=models.CASCADE)
    cuenta = models.ForeignKey(Cuenta, null=True, on_delete=models.SET_NULL)
    ronda = models.CharField(max_length=9, choices=Ronda, blank=True)
    respuesta = models.CharField(max_length=10, choices=Respuesta)
    creada_en = models.DateTimeField()


class IntentoIngreso(models.Model):
    id = models.UUIDField(primary_key=True)
    dni = models.CharField(max_length=8)
    celular = models.CharField(max_length=20)
    ip = models.GenericIPAddressField(null=True)
    clave_hash = models.CharField(max_length=64, blank=True)
    referencia = models.CharField(max_length=80, blank=True)
    vence_en = models.DateTimeField()
    intentos = models.PositiveSmallIntegerField(default=0)
    verificado_en = models.DateTimeField(null=True, blank=True)
    usado_en = models.DateTimeField(null=True, blank=True)
    creado_en = models.DateTimeField(db_index=True)


class CodigoErrado(models.Model):
    """Códigos del mostrador mal escritos, para que nadie los adivine probando."""

    cuenta = models.ForeignKey(Cuenta, on_delete=models.CASCADE)
    creado_en = models.DateTimeField()


class Mensaje(models.Model):
    """WhatsApp por enviar o enviado."""

    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente"
        ENVIADO = "enviado", "Enviado"
        FALLIDO = "fallido", "Fallido"

    tipo = models.CharField(max_length=12)
    celular = models.CharField(max_length=20)
    parametros = models.JSONField(default=dict)
    clave = models.CharField(max_length=80, unique=True)
    estado = models.CharField(max_length=9, choices=Estado, default=Estado.PENDIENTE, db_index=True)
    intentos = models.PositiveSmallIntegerField(default=0)
    creado_en = models.DateTimeField()
    vence_en = models.DateTimeField(null=True, blank=True)
    intentar_desde = models.DateTimeField(null=True, blank=True)
    enviado_en = models.DateTimeField(null=True, blank=True)
    error = models.CharField(max_length=200, blank=True)


def en_argentina(fecha: date, hora: time) -> datetime:
    return datetime.combine(fecha, hora, tzinfo=timezone.get_default_timezone())
