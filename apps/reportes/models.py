from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.sucursales.models import Sucursal


class ReporteMensual(models.Model):
    class TipoPeriodo(models.TextChoices):
        MENSUAL = "mensual", "Mensual"
        BIMESTRAL = "bimestral", "Bimestral"
        TRIMESTRAL = "trimestral", "Trimestral"
        ANUAL = "anual", "Anual"

    tipo_periodo = models.CharField(
        max_length=12, choices=TipoPeriodo.choices, default=TipoPeriodo.MENSUAL,
    )
    propietario = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="reportes_mensuales"
    )

    sucursal = models.ForeignKey(
        Sucursal,
        on_delete=models.PROTECT,
        related_name="reportes_mensuales",
        null=True,
        blank=True,
        help_text="NULL representa un reporte consolidado de todas las sucursales del propietario."
    )

    anio = models.PositiveIntegerField(
        validators=[MinValueValidator(2000), MaxValueValidator(2100)]
    )

    mes = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(12)]
    )

    datos = models.JSONField(
        default=dict,
        blank=True,
        help_text="Snapshot JSON del reporte mensual."
    )

    schema_version = models.PositiveSmallIntegerField(
        default=2
    )

    generado_por = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reportes_mensuales_generados"
    )

    generado_en = models.DateTimeField(
        default=timezone.now,
        help_text="Fecha/hora en que se generó o regeneró el snapshot actual."
    )

    creado_en = models.DateTimeField(
        auto_now_add=True
    )

    actualizado_en = models.DateTimeField(
        auto_now=True
    )

    class Meta:
        ordering = ["-anio", "-mes", "sucursal__nombre"]
        verbose_name = "Reporte mensual"
        verbose_name_plural = "Reportes mensuales"
        constraints = [
            models.CheckConstraint(
                check=Q(mes__gte=1) & Q(mes__lte=12),
                name="reporte_mensual_mes_valido"
            ),
            models.CheckConstraint(
                check=Q(anio__gte=2000) & Q(anio__lte=2100),
                name="reporte_mensual_anio_valido"
            ),
            models.UniqueConstraint(
                fields=["propietario", "sucursal", "anio", "mes", "tipo_periodo"],
                condition=Q(sucursal__isnull=False),
                name="uniq_reporte_mensual_propietario_sucursal_periodo"
            ),
            models.UniqueConstraint(
                fields=["propietario", "anio", "mes", "tipo_periodo"],
                condition=Q(sucursal__isnull=True),
                name="uniq_reporte_mensual_propietario_consolidado_periodo"
            ),
        ]
        indexes = [
            models.Index(fields=["propietario", "anio", "mes"]),
            models.Index(fields=["sucursal", "anio", "mes"]),
            models.Index(fields=["generado_en"]),
        ]

    def clean(self):
        if self.sucursal and self.sucursal.propietario_id != self.propietario_id:
            raise ValidationError(
                {
                    "sucursal": (
                        "La sucursal seleccionada no pertenece al propietario del reporte."
                    )
                }
            )
        duracion = {"mensual": 1, "bimestral": 2, "trimestral": 3, "anual": 12}.get(self.tipo_periodo)
        if duracion and self.mes and (self.mes - 1) % duracion:
            raise ValidationError({"mes": "El mes no inicia un periodo fijo de este tipo."})

    @property
    def es_consolidado(self):
        return self.sucursal_id is None

    @property
    def etiqueta_periodo(self):
        if self.tipo_periodo == self.TipoPeriodo.ANUAL:
            return f"Anual {self.anio}"
        if self.tipo_periodo == self.TipoPeriodo.BIMESTRAL:
            return f"Bimestre {(self.mes + 1) // 2} de {self.anio}"
        if self.tipo_periodo == self.TipoPeriodo.TRIMESTRAL:
            return f"Trimestre {(self.mes + 2) // 3} de {self.anio}"
        return f"{self.mes:02d}/{self.anio}"

    def __str__(self):
        alcance = (
            "Consolidado"
            if self.es_consolidado
            else self.sucursal.nombre
        )
        return f"{alcance} - {self.etiqueta_periodo}"
