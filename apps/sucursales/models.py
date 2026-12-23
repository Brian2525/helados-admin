
# Create your models here.
from django.db import models
from django.contrib.auth.models import User


class Empresa(models.Model):
    nombre = models.CharField(max_length=100)
    propietario = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="empresas_propias",
    )

    class Meta:
        ordering = ["nombre"]
        verbose_name = "Empresa"
        verbose_name_plural = "Empresas"

    def __str__(self):
        return self.nombre


class Sucursal(models.Model):
    class Tipo(models.TextChoices):
        OPERATIVA = "operativa", "Operativa"
        ADMINISTRATIVA = "administrativa", "Administrativa"

    empresa = models.ForeignKey(
        Empresa,
        on_delete=models.SET_NULL,
        related_name="sucursales",
        blank=True,
        null=True,
    )

    propietario = models.ForeignKey(
    User,
    on_delete=models.CASCADE,
    related_name="sucursales_propias",
    blank=True,
    null=True,
)



    nombre = models.CharField(
        max_length=100,
        help_text="Ejemplo: SUR16, SUR20, SUR24"

    )

    usuarios= models.ManyToManyField(
        User,
        related_name="sucursales_asignadas",
        blank=True,
        )

    direccion = models.TextField(
        blank=True,
        null=True
    )

    telefono = models.CharField(
        max_length=20,
        blank=True,
        null=True
    )

    responsable = models.CharField(
        max_length=100,
        blank=True,
        null=True
    )

    fecha_apertura = models.DateField(
        blank=True,
        null=True
    )

    activa = models.BooleanField(
        default=True
    )

    tipo = models.CharField(
        max_length=20,
        choices=Tipo.choices,
        default=Tipo.OPERATIVA,
    )

    notas = models.TextField(
        blank=True,
        null=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    class Meta:
        ordering = ["nombre"]
        verbose_name = "Sucursal"
        verbose_name_plural = "Sucursales"

        constraints = [
            models.UniqueConstraint(
                fields=["propietario", "nombre"],
                name="unique_sucursal_por_propietario"
            )
        ]

    def __str__(self):
        return self.nombre
