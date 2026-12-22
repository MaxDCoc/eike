"""El panel de Max: consultorios, médicos y quién trabaja en cada uno.

Los turnos no están a propósito. Para que Eike funcione no hace falta ver quién se atiende.
"""

from django import forms
from django.contrib import admin
from django.contrib.admin.models import LogEntry
from django.contrib.auth.models import Group
from django.contrib.contenttypes.models import ContentType

from turnos import reloj
from turnos.dominio.identidad import mostrar_celular, normalizar_celular, normalizar_dni
from turnos.errores import ErrorDeNegocio
from turnos.models import Agenda, Consultorio, Cuenta, Membresia, Mensaje
from turnos.servicios.cuentas import borrar_cuenta, cambiar_celular
from turnos.servicios.turnos import limpiar_nombre

admin.site.site_header = "Eike"
admin.site.site_title = "Panel de Eike"
admin.site.index_title = "Consultorios y equipo"
admin.site.unregister(Group)


def _limpiar(funcion, valor):
    try:
        return funcion(valor)
    except ErrorDeNegocio as e:
        raise forms.ValidationError(e.mensaje) from None


@admin.register(Consultorio)
class ConsultorioAdmin(admin.ModelAdmin):
    list_display = ["nombre", "direccion", "telefono", "slug"]
    prepopulated_fields = {"slug": ["nombre"]}


class AgendaForm(forms.ModelForm):
    def clean(self):
        datos = super().clean()
        horas = [datos.get(h) for h in ("hora_fila", "hora_anotan", "hora_inicio")]
        if None not in horas and horas != sorted(horas):
            self.add_error("hora_anotan", "Primero la fila, después se anota y después atiende.")
        total, app = datos.get("cupos_total"), datos.get("cupos_app")
        if total is not None and app is not None:
            libres = max(total - Agenda(minimo_fila=datos.get("minimo_fila")).minimo_para_la_fila(total), 0)
            if app > libres:
                self.add_error("cupos_app", f"Con {total} cupos, la app puede tener hasta {libres}.")
        return datos


@admin.register(Agenda)
class AgendaAdmin(admin.ModelAdmin):
    form = AgendaForm
    list_display = ["medico_nombre", "consultorio", "cupos_total", "cupos_app", "hora_inicio"]
    fieldsets = [
        (None, {"fields": ["consultorio", "medico_nombre", "especialidad"]}),
        ("Horarios de siempre", {"fields": ["hora_fila", "hora_anotan", "hora_inicio"]}),
        ("Números", {"fields": ["cupos_total", "cupos_app", "minimo_fila"]}),
        ("La app", {"fields": ["apertura_app_dias", "cierre_app_hora"]}),
        ("Quién confirma", {"fields": ["medico_confirma"]}),
    ]

    def has_delete_permission(self, request, obj=None):
        # Borrarla se llevaría puestos los turnos de la gente.
        return False


class CuentaForm(forms.ModelForm):
    dni = forms.CharField(label="DNI", max_length=12)
    celular = forms.CharField(max_length=25, help_text="Con código de área: 3777 400123")

    class Meta:
        model = Cuenta
        fields = ["dni", "nombre", "celular"]

    def clean_dni(self):
        return _limpiar(normalizar_dni, self.cleaned_data["dni"])

    def clean_nombre(self):
        return _limpiar(limpiar_nombre, self.cleaned_data["nombre"])

    def clean_celular(self):
        return _limpiar(normalizar_celular, self.cleaned_data["celular"])


@admin.register(Cuenta)
class CuentaAdmin(admin.ModelAdmin):
    form = CuentaForm
    list_display = ["nombre", "dni", "celular_corto"]
    search_fields = ["nombre", "dni"]

    @admin.display(description="celular")
    def celular_corto(self, cuenta):
        return mostrar_celular(cuenta.celular)

    def save_model(self, request, obj, form, change):
        if change:
            nuevo, obj.celular = obj.celular, form.initial["celular"]
            cambiar_celular(obj, nuevo)
        super().save_model(request, obj, form, change)

    def delete_model(self, request, obj):
        ids = {Cuenta: [obj.pk], Membresia: list(obj.membresia_set.values_list("pk", flat=True))}
        borrar_cuenta(obj, reloj.ahora())
        # El historial del panel guarda el nombre de lo que se tocó.
        for modelo, pks in ids.items():
            LogEntry.objects.filter(
                content_type=ContentType.objects.get_for_model(modelo), object_id__in=map(str, pks)
            ).update(object_repr="cuenta borrada", change_message="")

    def delete_queryset(self, request, queryset):
        for cuenta in queryset:
            self.delete_model(request, cuenta)


class MembresiaForm(forms.ModelForm):
    """Pide DNI y celular juntos: el DNI solo no prueba que la cuenta sea de esa persona."""

    dni = forms.CharField(label="DNI", max_length=12)
    celular = forms.CharField(max_length=25, help_text="El mismo con el que ingresa a Eike.")

    class Meta:
        model = Membresia
        fields = ["agenda", "rol"]

    def clean(self):
        datos = super().clean()
        if self.errors:
            return datos
        dni, celular = _limpiar(normalizar_dni, datos["dni"]), _limpiar(normalizar_celular, datos["celular"])
        cuenta = Cuenta.objects.filter(dni=dni, celular=celular).first()
        if cuenta is None:
            raise forms.ValidationError(
                "No hay una cuenta con ese DNI y ese celular. Primero tiene que ingresar a Eike una vez, "
                "o la podés cargar vos en Cuentas."
            )
        if Membresia.objects.filter(cuenta=cuenta, agenda=datos["agenda"]).exists():
            raise forms.ValidationError("Esa persona ya trabaja con ese médico.")
        self.instance.cuenta = cuenta
        return datos


@admin.register(Membresia)
class MembresiaAdmin(admin.ModelAdmin):
    form = MembresiaForm
    fields = ["dni", "celular", "agenda", "rol"]
    list_display = ["cuenta", "rol", "agenda"]
    list_filter = ["rol", "agenda"]

    def has_change_permission(self, request, obj=None):
        # Para cambiar un rol se quita y se da de nuevo.
        return False


@admin.register(Mensaje)
class MensajeAdmin(admin.ModelAdmin):
    """Para saber si los WhatsApp salen y, si no, por qué. No muestra a quién ni qué decían."""

    list_display = fields = ["creado_en", "tipo", "estado", "intentos", "enviado_en", "error"]
    list_filter = ["estado", "tipo"]
    ordering = ["-id"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
