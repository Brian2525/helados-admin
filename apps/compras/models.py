from django.db import models
import datetime 
from django.utils import timezone
from apps.gastos.models import CategoriaGasto
from apps.sucursales.models import Empresa, Sucursal
from decimal import Decimal
from django.db.models import Sum
from apps.gastos.models import Gasto, CategoriaGasto, validar_categoria_de_sucursal
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator

# Create your models here.
class Proveedor(models.Model):

    propietario = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="proveedores",
    )

    nombre = models.CharField(max_length=200)

    descripcion = models.TextField(
        blank=True,
        null=True
    )

    telefono = models.CharField(
        max_length=20,
        blank=True
    )

    correo = models.EmailField(
        blank=True
    )

    direccion = models.TextField(
        blank=True
    )



    activo = models.BooleanField(
        default=True
    )

    def __str__(self):
        return self.nombre
    
    def get_queryset(self):

        queryset = Proveedor.objects.all()

        q = self.request.GET.get("q")

        if q:

            queryset = queryset.filter(
                nombre__icontains=q
            )

        return queryset.order_by("nombre")


class ConfiguracionCompraInsumo(models.Model):
    empresa = models.ForeignKey(Empresa, on_delete=models.PROTECT)
    variante = models.ForeignKey("inventario.VarianteProducto", on_delete=models.PROTECT)
    proveedor = models.ForeignKey(Proveedor, on_delete=models.PROTECT)
    plazo_entrega_dias = models.PositiveIntegerField()
    presentacion_compra = models.DecimalField(
        max_digits=12, decimal_places=4,
        validators=[MinValueValidator(Decimal("0.0001"))],
        help_text="Cantidad por presentación en la unidad de inventario del insumo.",
    )
    nombre_presentacion = models.CharField(
        max_length=40,
        default="caja",
        help_text="Nombre singular de la presentación, por ejemplo caja o bolsa.",
    )
    dias_cobertura_compra = models.PositiveIntegerField(
        default=14,
        validators=[MinValueValidator(1)],
        help_text="Días que debe cubrir la compra desde su entrega.",
    )

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=["empresa", "variante"], name="uniq_compra_insumo_empresa_variante",
        )]

    def clean(self):
        super().clean()
        self.validar_empresa_variante()
        if self.proveedor.propietario_id != self.empresa.propietario_id:
            raise ValidationError({"proveedor": "El proveedor debe pertenecer al propietario de la empresa."})
        if not self.proveedor.activo:
            raise ValidationError({"proveedor": "El proveedor debe estar activo."})
        if not self.variante.producto.controlar_inventario:
            raise ValidationError({"variante": "El insumo debe controlar inventario."})

    def validar_empresa_variante(self):
        if (self.empresa_id and self.variante_id
                and self.variante.producto.empresa_id != self.empresa_id):
            raise ValidationError({"variante": "El insumo debe pertenecer a la empresa de la compra."})

    def save(self, *args, **kwargs):
        self.validar_empresa_variante()
        return super().save(*args, **kwargs)
    
class CuentaPorPagar(models.Model):
    def clean(self):
        super().clean()
        validar_categoria_de_sucursal(self)

    ESTATUS = [
        ("pendiente", "Pendiente"),
        ("parcial", "Pago parcial"),
        ("pagado", "Pagado"),
        ("vencido", "Vencido"),
    ]

    sucursal = models.ForeignKey(
        Sucursal,
        on_delete=models.PROTECT
    )

    proveedor = models.ForeignKey(
        Proveedor,
        on_delete=models.PROTECT
    )

    fecha = models.DateField(
        default=datetime.date.today
    )

    fecha_vencimiento = models.DateField()

    descripcion = models.CharField(
        max_length=255
    )

    monto_total = models.DecimalField(
        max_digits=12,
        decimal_places=2
    )

    categoria = models.ForeignKey(
        CategoriaGasto,
        on_delete=models.PROTECT
    )

    observaciones = models.TextField(
        blank=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    class Meta:
        ordering = ["fecha_vencimiento"]

    def __str__(self):
        return f"{self.proveedor} - ${self.saldo}"

    @property
    def total_pagado(self):
        return self.pagos.aggregate(
            total=Sum("monto")
        )["total"] or Decimal("0.00")

    @property
    def saldo(self):
        return self.monto_total - self.total_pagado

    @property
    def estatus(self):
        if self.saldo <= Decimal("0.00"):
            return "pagado"

        programaciones = self.programaciones.all()

        if not programaciones.exists():
            return "pendiente"

        if programaciones.filter(estado="pagado").exists():
            return "parcial"

        if self.fecha_vencimiento < timezone.localdate():
            return "vencido"

        return "pendiente"
    




class ProgramacionPago(models.Model):

    cuenta = models.ForeignKey(
        CuentaPorPagar,
        on_delete=models.CASCADE,
        related_name="programaciones"
    )

    numero = models.PositiveIntegerField()

    fecha_vencimiento = models.DateField()

    monto = models.DecimalField(
        max_digits=12,
        decimal_places=2
    )

    estado = models.CharField(
        max_length=20,
        choices=[
            ("pendiente", "Pendiente"),
            ("pagado", "Pagado"),
        ],
        default="pendiente"
    )

 
    created_at = models.DateTimeField(
        auto_now_add=True
    )

    class Meta:
        ordering = ["numero"]



#Abonos de cuentas por pagar

class PagoCuentaPorPagar(models.Model):

    cuenta = models.ForeignKey(
        CuentaPorPagar,
        on_delete=models.PROTECT,
        related_name="pagos"
    )

    programacion = models.ForeignKey(
        ProgramacionPago,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="pagos",
    )

    fecha = models.DateField()

    monto = models.DecimalField(
        max_digits=12,
        decimal_places=2
    )

    observaciones = models.TextField(
        blank=True,
        null=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    class Meta:
        ordering = ["-fecha"]
