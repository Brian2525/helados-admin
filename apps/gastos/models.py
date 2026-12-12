from django.db import models
from apps.sucursales.models import Sucursal
from decimal import Decimal
from django.conf import settings
from django.utils import timezone
import datetime 
from django.core.exceptions import ObjectDoesNotExist, ValidationError


class CategoriaGasto(models.Model):
    CODIGO_NOMINA = "nomina"

    empresa = models.ForeignKey(
        "sucursales.Empresa",
        on_delete=models.PROTECT,
        related_name="categorias_gasto",
        null=True,
        blank=True,
    )

    nombre = models.CharField(
        max_length=100,
    )
    nombre_normalizado = models.CharField(max_length=300, editable=False)
    codigo_sistema = models.CharField(max_length=20, blank=True, null=True, unique=True, editable=False)

    descripcion = models.TextField(
        blank=True,
        null=True
    )

    activa = models.BooleanField(
        default=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    class Meta:
        verbose_name = "Categoría de gasto"
        verbose_name_plural = "Categorías de gastos"
        ordering = ["nombre"]
        constraints = [
            models.UniqueConstraint(
                fields=["nombre_normalizado"], condition=models.Q(empresa__isnull=True),
                name="categoria_gasto_nombre_generico_unico",
            ),
            models.UniqueConstraint(
                fields=["empresa", "nombre_normalizado"], condition=models.Q(empresa__isnull=False),
                name="categoria_gasto_nombre_empresa_unico",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(codigo_sistema__isnull=True)
                    | models.Q(codigo_sistema="nomina", empresa__isnull=True, activa=True)
                ),
                name="categoria_gasto_sistema_valida",
            ),
        ]

    def __str__(self):
        return self.nombre
    
    @property
    def etiqueta(self):
        return f"{self.nombre} · {self.empresa.nombre if self.empresa_id else 'General'}"

    def clean(self):
        super().clean()
        nombre = (self.nombre or "").strip().casefold()
        if self.codigo_sistema == self.CODIGO_NOMINA and nombre != "nómina":
            raise ValidationError({"nombre": "La categoría reservada Nómina no puede renombrarse."})
        if type(self).objects.filter(empresa_id=self.empresa_id, nombre_normalizado=nombre).exclude(pk=self.pk).exists():
            raise ValidationError({"nombre": "Ya existe una categoría con este nombre en el catálogo."})

    def delete(self, *args, **kwargs):
        if self.codigo_sistema == self.CODIGO_NOMINA:
            raise ValidationError("La categoría reservada Nómina no puede eliminarse.")
        return super().delete(*args, **kwargs)

    def save(self, *args, **kwargs):
        self.nombre_normalizado = self.nombre.strip().casefold()
        if self.codigo_sistema == self.CODIGO_NOMINA and self.nombre_normalizado != "nómina":
            raise ValidationError("La categoría reservada Nómina no puede renombrarse.")
        if self.pk and self.codigo_sistema != self.CODIGO_NOMINA and type(self).objects.filter(
            pk=self.pk, codigo_sistema=self.CODIGO_NOMINA,
        ).exists():
            raise ValidationError("La categoría reservada Nómina debe conservar su código de sistema.")
        campos = kwargs.get("update_fields")
        if campos is not None and "nombre" in campos:
            kwargs["update_fields"] = {*campos, "nombre_normalizado"}
        return super().save(*args, **kwargs)


def validar_categoria_de_sucursal(instancia):
    if not instancia.categoria_id or not instancia.sucursal_id:
        return
    try:
        categoria, sucursal = instancia.categoria, instancia.sucursal
    except ObjectDoesNotExist:
        return  # Cada llave foránea valida su propia existencia.
    if instancia.pk and type(instancia).objects.filter(
        pk=instancia.pk, categoria_id=categoria.pk, sucursal_id=sucursal.pk,
    ).exists():
        return
    if not categoria.activa or (categoria.empresa_id and categoria.empresa_id != sucursal.empresa_id):
        raise ValidationError({"categoria": "Elige una categoría activa disponible para esta sucursal."})
    

class Gasto(models.Model):
    def clean(self):
        super().clean()
        validar_categoria_de_sucursal(self)

    class OrigenFondos(models.TextChoices):
        NO_ESPECIFICADO = (
            "no_especificado",
            "No especificado"
        )
        CAJA_CHICA = (
            "caja_chica",
            "Caja chica"
        )
        CAJA_VENTAS = (
            "caja_ventas",
            "Caja de ventas"
        )
        BANCO = (
            "banco",
            "Cuenta bancaria"
        )
        OTRO = (
            "otro",
            "Otro"
        )

    class Estado(models.TextChoices):
        REGISTRADO = "registrado", "Registrado"
        ANULADO = "anulado", "Anulado"

    sucursal = models.ForeignKey(
        Sucursal,
        on_delete=models.PROTECT
    )

    fecha = models.DateField(
        default=timezone.localdate
    )

    categoria = models.ForeignKey(
        CategoriaGasto,
        on_delete=models.PROTECT
    )

    descripcion = models.CharField(
        max_length=255,
        blank=True,
        null=True
    )

    monto = models.DecimalField(
        max_digits=12,
        decimal_places=2
    )

    origen_fondos = models.CharField(
        max_length=20,
        choices=OrigenFondos.choices,
        null=True,
        blank=True,
        default=None
    )

    estado = models.CharField(
        max_length=20,
        choices=Estado.choices,
        default=Estado.REGISTRADO
    )

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="gastos_registrados"
    )

    comprobante = models.FileField(
        upload_to="gastos/comprobantes/%Y/%m/",
        blank=True,
        null=True
    )

    pago_nomina = models.OneToOneField(
        "nomina.PagoNomina",
        on_delete=models.SET_NULL,
        null=True,
        blank=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    class Meta:
        verbose_name = "Gasto"
        verbose_name_plural = "Gastos"
        ordering = ["-fecha", "-created_at"]

        constraints = [
            models.CheckConstraint(
                condition=models.Q(monto__gt=0),
                name="gasto_monto_positivo"
            )
        ]

    def __str__(self):
        return (
            f"{self.categoria.nombre} - "
            f"${self.monto} - "
            f"{self.sucursal}"
        )



class CajaChica(models.Model):

    sucursal = models.OneToOneField(
        Sucursal,
        on_delete=models.PROTECT,
        related_name="caja_chica"
    )

    fondo_objetivo = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=200
    )

    saldo_actual = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0
    )

    activa = models.BooleanField(
        default=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    class Meta:
        verbose_name = "Caja chica"
        verbose_name_plural = "Cajas chicas"

        constraints = [
            models.CheckConstraint(
                condition=models.Q(fondo_objetivo__gte=0),
                name="cajachica_fondo_no_negativo"
            ),
            models.CheckConstraint(
                condition=models.Q(saldo_actual__gte=0),
                name="cajachica_saldo_no_negativo"
            )
        ]
        permissions = [
            ("puede_reponer_caja_chica", "Puede reponer caja chica"),
        ]

    def __str__(self):
        return f"Caja chica - {self.sucursal}"

    @property
    def monto_para_reponer(self):
        return max(
            self.fondo_objetivo - self.saldo_actual,
            Decimal("0.00")
        )




class MovimientoCajaChica(models.Model):

    class TipoMovimiento(models.TextChoices):
        APERTURA = "apertura", "Apertura"
        GASTO = "gasto", "Gasto"
        REPOSICION = "reposicion", "Reposición"
        AJUSTE_ENTRADA = (
            "ajuste_entrada",
            "Ajuste de entrada"
        )
        AJUSTE_SALIDA = (
            "ajuste_salida",
            "Ajuste de salida"
        )
        REVERSO = "reverso", "Reverso"

    caja_chica = models.ForeignKey(
        CajaChica,
        on_delete=models.PROTECT,
        related_name="movimientos"
    )

    tipo = models.CharField(
        max_length=20,
        choices=TipoMovimiento.choices
    )

    # Positivo: entra dinero
    # Negativo: sale dinero
    monto = models.DecimalField(
        max_digits=12,
        decimal_places=2
    )

    saldo_anterior = models.DecimalField(
        max_digits=12,
        decimal_places=2
    )

    saldo_nuevo = models.DecimalField(
        max_digits=12,
        decimal_places=2
    )

    gasto = models.OneToOneField(
        Gasto,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="movimiento_caja_chica"
    )

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="movimientos_caja_chica"
    )

    movimiento_revertido = models.OneToOneField(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reversion"
    )

    observaciones = models.TextField(
        blank=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    class Meta:
        verbose_name = "Movimiento de caja chica"
        verbose_name_plural = "Movimientos de caja chica"
        ordering = ["-created_at", "-id"]

        constraints = [
            models.CheckConstraint(
                condition=~models.Q(monto=0),
                name="mov_cajachica_monto_no_cero"
            ),
            models.CheckConstraint(
                condition=models.Q(saldo_nuevo__gte=0),
                name="mov_cajachica_saldo_no_negativo"
            )
        ]

    def __str__(self):
        return (
            f"{self.caja_chica.sucursal} - "
            f"{self.get_tipo_display()} - "
            f"${self.monto}"
        )









