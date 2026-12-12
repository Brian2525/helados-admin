from calendar import monthrange
from datetime import date

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from apps.sucursales.models import Sucursal
from apps.gastos.models import CategoriaGasto, validar_categoria_de_sucursal
from apps.gastos.models import Gasto



class ServicioRecurrente(models.Model):
    class Frecuencia(models.IntegerChoices):
        MENSUAL = 1, "Mensual"
        BIMESTRAL = 2, "Bimestral"
        TRIMESTRAL = 3, "Trimestral"
        SEMESTRAL = 6, "Semestral"
        ANUAL = 12, "Anual"

    sucursal = models.ForeignKey(
        Sucursal,
        on_delete=models.PROTECT,
        related_name="servicios"
    )

    categoria = models.ForeignKey(
        CategoriaGasto,
        on_delete=models.PROTECT
    )

    nombre = models.CharField(
        max_length=100
    )

    proveedor = models.CharField(
        max_length=100,
        blank=True
    )

    monto_estimado = models.DecimalField(
        max_digits=12,
        decimal_places=2
    )

    dia_pago = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(31)],
        help_text="Si el mes es más corto, el vencimiento cae en su último día.",
    )

    intervalo_meses = models.PositiveSmallIntegerField(
        "frecuencia", choices=Frecuencia.choices, default=Frecuencia.MENSUAL,
    )
    fecha_primer_vencimiento = models.DateField(
        blank=True, null=True,
        help_text="Obligatoria para frecuencias distintas de mensual. Define el mes en que empieza el calendario.",
    )
    

    activo = models.BooleanField(
        default=True
    )

    observaciones = models.TextField(
        blank=True,
        null=True
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(intervalo_meses__in=[1, 2, 3, 6, 12])
                    & (models.Q(intervalo_meses=1) | models.Q(fecha_primer_vencimiento__isnull=False))
                ),
                name="servicio_recurrencia_valida",
            ),
        ]

    def clean(self):
        super().clean()
        validar_categoria_de_sucursal(self)
        inicio = self.fecha_primer_vencimiento
        if not inicio and self.intervalo_meses in self.Frecuencia.values and self.intervalo_meses != self.Frecuencia.MENSUAL:
            raise ValidationError({"fecha_primer_vencimiento": "Indica cuándo vence el primer pago de este servicio."})
        if inicio and self.dia_pago and inicio.day != min(self.dia_pago, monthrange(inicio.year, inicio.month)[1]):
            raise ValidationError({"fecha_primer_vencimiento": "La fecha debe coincidir con el día de pago o con el último día del mes si es más corto."})

    def vencimiento_en_mes(self, anio, mes):
        """Devuelve el vencimiento del mes o None si este mes no corresponde al ciclo."""
        inicio = self.fecha_primer_vencimiento
        if inicio:
            meses_transcurridos = (anio - inicio.year) * 12 + mes - inicio.month
            if meses_transcurridos < 0 or meses_transcurridos % self.intervalo_meses:
                return None
        return date(anio, mes, min(self.dia_pago, monthrange(anio, mes)[1]))

    def __str__(self):
        return f"{self.sucursal} - {self.nombre}"

# Create your models here.




class PagoServicio(models.Model):

    servicio = models.ForeignKey(
        ServicioRecurrente,
        on_delete=models.CASCADE,
        related_name="pagos"
    )

    fecha_pago = models.DateField()
    fecha_vencimiento = models.DateField(
        blank=True, null=True,
        help_text="Vencimiento que cubre este pago, aunque lo registres antes o después de esa fecha.",
    )

    monto = models.DecimalField(
        max_digits=12,
        decimal_places=2
    )

    observaciones = models.TextField(
        blank=True,
        null=True
    )

    gasto = models.OneToOneField(
        Gasto,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="pago_servicio"
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    class Meta:
        ordering = ["-fecha_pago"]

    def clean(self):
        super().clean()
        if not self.servicio_id:
            return

        vencimiento = self.fecha_vencimiento
        if not vencimiento:
            if self.servicio.intervalo_meses != ServicioRecurrente.Frecuencia.MENSUAL:
                raise ValidationError({"fecha_vencimiento": "Indica qué vencimiento cubre el pago."})
            return

        if vencimiento != self.servicio.vencimiento_en_mes(vencimiento.year, vencimiento.month):
            raise ValidationError({"fecha_vencimiento": "La fecha no coincide con un vencimiento programado del servicio."})

    def __str__(self):
        return (
            f"{self.servicio.nombre} - "
            f"{self.fecha_pago}"
        )
    
    def save(self, *args, **kwargs):

        nuevo = self.pk is None

        super().save(*args, **kwargs)

        if nuevo and not self.gasto:

            gasto = Gasto.objects.create(
                sucursal=self.servicio.sucursal,
                categoria=self.servicio.categoria,
                fecha=self.fecha_pago,
                monto=self.monto,
               
            )

            self.gasto = gasto

            super().save(
                update_fields=["gasto"]
            )
