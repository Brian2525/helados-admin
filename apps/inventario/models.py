from django.db import models
from apps.sucursales.models import Sucursal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.utils import timezone
from decimal import Decimal





class Receta(models.Model):
    class MomentoConsumo(models.TextChoices):
        VENTA = "venta", "Al vender"
        PREPARACION = "preparacion", "Al preparar"


    momento_consumo = models.CharField(
        max_length=20,
        choices=MomentoConsumo.choices,
        default=MomentoConsumo.VENTA,
    )

    variante_vendida = models.OneToOneField(
        "inventario.VarianteProducto",
        on_delete=models.PROTECT,
        related_name="receta"
    )

    activa = models.BooleanField(default=True)

    observaciones = models.TextField(
        blank=True,
        null=True
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["variante_vendida__producto__nombre", "variante_vendida__nombre"]

    def clean(self):
        tipo = self.variante_vendida.producto.tipo
        if tipo == "insumo":
            raise ValidationError("No puedes crear una receta de venta para un producto marcado solo como insumo.")

    def __str__(self):
        return f"Receta de {self.variante_vendida}"



    



class RecetaDetalle(models.Model):

    receta = models.ForeignKey(
        "inventario.Receta",
        on_delete=models.CASCADE,
        related_name="detalles"
    )

    insumo = models.ForeignKey(
        "inventario.VarianteProducto",
        on_delete=models.PROTECT,
        related_name="recetas_como_insumo"
    )

    cantidad = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        help_text="Cantidad consumida del insumo por 1 unidad vendida."
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["insumo__producto__nombre", "insumo__nombre"]
        constraints = [
            models.UniqueConstraint(
                fields=["receta", "insumo"],
                name="unique_insumo_por_receta"
            )
        ]

    def clean(self):
        if self.cantidad <= 0:
            raise ValidationError("La cantidad del insumo debe ser mayor que cero.")

        if self.insumo_id == self.receta.variante_vendida_id:
            raise ValidationError("La variante vendida no puede ser insumo de sí misma.")

        tipo = self.insumo.producto.tipo
        if tipo == "terminado":
            raise ValidationError("El insumo debe ser un producto tipo insumo o ambos.")

        self.validar_empresa()

    def validar_empresa(self):
        if (self.receta_id and self.insumo_id
                and self.receta.variante_vendida.producto.empresa_id
                != self.insumo.producto.empresa_id):
            raise ValidationError("El insumo y la variante vendida deben pertenecer a la misma empresa.")

    def save(self, *args, **kwargs):
        self.validar_empresa()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.receta.variante_vendida} -> {self.insumo} ({self.cantidad})"


class MovimientoInventario(models.Model):

    class MotivoMerma(models.TextChoices):
        ROTO = "roto", "Roto"
        CADUCIDAD = "caducidad", "Caducidad"
        TRASLADO_SUCURSAL= "traslado_sucursal", "Traslado a otra sucursal"
        ROBO= "robo", "Robo"
        PREPARACION_FALLIDA = (
            "preparacion_fallida",
            "Preparación fallida",
        )
        OTRO = "otro", "Otro"

    class TipoMovimiento(models.TextChoices):
        INVENTARIO_INICIAL = "inventario_inicial", "Inventario inicial"
        COMPRA = "compra", "Compra"
        AJUSTE_ENTRADA = "ajuste_entrada", "Ajuste entrada"
        AJUSTE_SALIDA = "ajuste_salida", "Ajuste salida"
        VENTA = "venta", "Consumo por venta"
        MERMA = "merma", "Merma"
        TRASLADO_ENTRADA = "traslado_entrada", "Traslado entrada"
        TRASLADO_SALIDA = "traslado_salida", "Traslado salida"
        PRODUCCION_ENTRADA = ("produccion_entrada","Producto preparado")
        PRODUCCION_SALIDA = ("produccion_salida","Consumo por preparación")

    TIPOS_ENTRADA = {
        TipoMovimiento.INVENTARIO_INICIAL,
        TipoMovimiento.COMPRA,
        TipoMovimiento.AJUSTE_ENTRADA,
        TipoMovimiento.TRASLADO_ENTRADA,
        TipoMovimiento.PRODUCCION_ENTRADA,
    }

    TIPOS_SALIDA = {
        TipoMovimiento.VENTA,
        TipoMovimiento.MERMA,
        TipoMovimiento.AJUSTE_SALIDA,
        TipoMovimiento.TRASLADO_SALIDA,
        TipoMovimiento.PRODUCCION_SALIDA,
    }



    sucursal = models.ForeignKey(
        Sucursal,
        on_delete=models.PROTECT,
        related_name="movimientos_inventario"
    )

    variante = models.ForeignKey(
        "inventario.VarianteProducto",
        on_delete=models.PROTECT,
        related_name="movimientos_inventario"
    )

    fecha_hora = models.DateTimeField(
        default=timezone.now
    )

    tipo = models.CharField(
        max_length=30,
        choices=TipoMovimiento.choices
    )

    cantidad = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        help_text="Guardar siempre como valor positivo."
    )

    motivo_merma = models.CharField(
    max_length=30,
    choices=MotivoMerma.choices,
    null=True,
    blank=True,
    )

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="movimientos_inventario",
        null=True,
        blank=True
    )

    venta = models.ForeignKey(
        "ventas.Venta",
        on_delete=models.PROTECT,
        related_name="movimientos_inventario",
        null=True,
        blank=True
    )

    venta_detalle = models.ForeignKey(
        "ventas.VentaDetalle",
        on_delete=models.PROTECT,
        related_name="movimientos_inventario",
        null=True,
        blank=True
    )

    observaciones = models.TextField(
        blank=True,
        null=True
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-fecha_hora", "-id"]
        permissions = [
                (
                    "realizar_recuento_inventario",
                    "Puede realizar recuentos de inventario"
                ),
                ]
        indexes = [
            models.Index(fields=["sucursal", "fecha_hora"]),
            models.Index(fields=["variante", "fecha_hora"]),
            models.Index(fields=["tipo", "fecha_hora"]),
        ]
        

    def clean(self):
        if self.cantidad <= 0:
            raise ValidationError("La cantidad del movimiento debe ser mayor que cero.")
        if (self.sucursal_id and self.variante_id
                and self.sucursal.empresa_id != self.variante.producto.empresa_id):
            raise ValidationError("La variante debe pertenecer a la empresa de la sucursal.")

    def save(self, *args, **kwargs):
        self.clean()
        return super().save(*args, **kwargs)

    @property
    def es_entrada(self):
        return self.tipo in self.TIPOS_ENTRADA

    @property
    def es_salida(self):
        return self.tipo in self.TIPOS_SALIDA

    @property
    def cantidad_firmada(self):
        if self.es_entrada:
            return self.cantidad
        if self.es_salida:
            return -self.cantidad
        return Decimal("0.0000")

    def __str__(self):
        return f"{self.sucursal} - {self.variante} - {self.tipo} - {self.cantidad}"



class CategoriaProducto(models.Model):
    nombre = models.CharField(
        max_length=100,
    )

    empresa = models.ForeignKey(
        "sucursales.Empresa",
        on_delete=models.PROTECT,
        related_name="categorias_producto",
        null=True,
        blank=True,
    )

    descripcion = models.TextField(
        blank=True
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
        ordering = ["nombre"]
        verbose_name = "Categoría de producto"
        verbose_name_plural = "Categorías de productos"
        constraints = [
            models.UniqueConstraint(
                fields=["empresa", "nombre"],
                name="unique_categoria_producto_por_empresa",
            ),
            models.UniqueConstraint(
                fields=["nombre"],
                condition=models.Q(empresa__isnull=True),
                name="unique_categoria_producto_sin_empresa",
            ),
        ]

    def __str__(self):
        return self.nombre





class Producto(models.Model):

    class TipoProducto(models.TextChoices):
        TERMINADO = "terminado", "Producto terminado"
        INSUMO = "insumo", "Insumo"
        AMBOS = "ambos", "Ambos"

    nombre = models.CharField(
        max_length=200
    )

    empresa = models.ForeignKey(
        "sucursales.Empresa",
        on_delete=models.PROTECT,
        related_name="productos",
        null=True,
        blank=True,
    )

    tipo = models.CharField(
        max_length=20,
        choices=TipoProducto.choices,
        default=TipoProducto.TERMINADO,
    )

    descripcion = models.TextField(
        blank=True
    )

    registrar_venta_diaria = models.BooleanField(
        default=True,
        help_text="Indica si sus variantes se muestran en el registro diario de ventas."
    )

    controlar_inventario = models.BooleanField(
        default=False,
        help_text=(
            "Indica si las variantes de este producto "
            "se incluyen en el conteo físico de inventario."
            )
        )

    
    categoria = models.ForeignKey(
        CategoriaProducto,
        on_delete=models.PROTECT,
        related_name="productos",
        null=True,
        blank=True,
        help_text="Categoría para organizar el producto."
    )

    imagen = models.ImageField(
        upload_to="productos/",
        null=True,
        blank=True,
        verbose_name="Imagen principal",
        help_text="Imagen principal del producto para el POS."
    )



    activo = models.BooleanField(
        default=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )


    class Meta:
        ordering = ["nombre"]

    def clean(self):
        super().clean()
        if self.categoria_id and self.empresa_id != self.categoria.empresa_id:
            raise ValidationError({"categoria": "La categoría debe pertenecer a la misma empresa que el producto."})

    def save(self, *args, **kwargs):
        self.clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.nombre



class VarianteProducto(models.Model):
    class UnidadMedida(models.TextChoices):
        UNIDAD = "unidad", "Unidad"
        GRAMO = "g", "Gramo"
        MILILITRO = "ml", "Mililitro"
        KILOGRAMO = "kg", "Kilogramo"
        LITRO = "l", "Litro"


    producto = models.ForeignKey(
        Producto,
        on_delete=models.PROTECT,
        related_name="variantes_producto"
    )

    nombre = models.CharField(
        max_length=200
    )

    precio_venta=models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0
    )

    activo = models.BooleanField(
        default=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    imagen = models.ImageField(
    upload_to="productos/variantes/",
    null=True,
    blank=True,
    verbose_name="Imagen de variante",
    help_text="Opcional. Reemplaza la imagen principal."
)
    unidad_medida = models.CharField(
    max_length=10,
    choices=UnidadMedida.choices,
    default=UnidadMedida.UNIDAD,
)

    stock_minimo_preparacion = models.DecimalField(
        "Stock mínimo para preparación",
        max_digits=12,
        decimal_places=4,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0"))],
        help_text="Avisar en el POS cuando la existencia de una sucursal sea menor. Dejar vacío para no avisar.",
    )

    costo_unitario_referencia = models.DecimalField(
        "Costo unitario de referencia",
        max_digits=18,
        decimal_places=8,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0"))],
        help_text="Costo por la unidad de inventario de esta variante (caja, litro, pieza, etc.).",
    )

    @property
    def imagen_pos_url(self):
        if self.imagen:
            return self.imagen.url

        if self.producto.imagen:
            return self.producto.imagen.url

        return ""


    class Meta:
        ordering = ["producto__nombre", "nombre"]

        constraints = [
            models.UniqueConstraint(
                fields=["producto", "nombre"],
                name="unique_variante_producto"
            )
        ]

    def __str__(self):
        return f"{self.producto.nombre} - {self.nombre}"





class CostoReferenciaHistorico(models.Model):
    variante = models.ForeignKey(
        VarianteProducto, on_delete=models.PROTECT, related_name="historial_costos_referencia",
    )
    vigente_desde = models.DateField(help_text="Primer día del mes desde el que aplica el costo.")
    costo_unitario = models.DecimalField(
        max_digits=18, decimal_places=8, null=True, blank=True,
        validators=[MinValueValidator(Decimal("0"))],
    )

    class Meta:
        ordering = ["-vigente_desde"]
        constraints = [models.UniqueConstraint(
            fields=["variante", "vigente_desde"], name="uniq_costo_referencia_variante_mes",
        )]

    def __str__(self):
        return f"{self.variante} desde {self.vigente_desde}"


class InventarioDiario(models.Model):

    sucursal = models.ForeignKey(
        Sucursal,
        on_delete=models.PROTECT,
        related_name="inventarios_diarios"
    )

    fecha = models.DateField()

    variante = models.ForeignKey(
        VarianteProducto,
        on_delete=models.PROTECT,
        related_name="inventarios_diarios"
    )

    # Cantidad físicamente contada
    cantidad = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        default=0
    )

    # Cantidad que el sistema esperaba
    consumo_teorico = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        null=True,
        blank=True,
    )


     # Cantidad que debería existir
    cantidad_teorica = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        null=True,
        blank=True,
    )

    # Persona que realizó el conteo
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="inventarios_diarios_registrados"
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    def clean(self):
        super().clean()
        if (self.sucursal_id and self.variante_id
                and self.sucursal.empresa_id != self.variante.producto.empresa_id):
            raise ValidationError({"variante": "La variante debe pertenecer a la empresa de la sucursal."})

    def save(self, *args, **kwargs):
        self.clean()
        return super().save(*args, **kwargs)

    @property
    def inventario_inicial(self):

        inventario_anterior = (
            InventarioDiario.objects
            .filter(
                sucursal=self.sucursal,
                variante=self.variante,
                fecha__lt=self.fecha
            )
            .order_by("-fecha")
            .first()
        )

        if inventario_anterior:
            return inventario_anterior.cantidad

        return 0

    @property
    def consumo(self):

        return self.inventario_inicial - self.cantidad

    @property
    def diferencia(self):

        if self.cantidad_teorica is None:
            return None

        return (
            self.cantidad
            - self.cantidad_teorica
        )

    class Meta:

        ordering = [
            "-fecha",
            "variante__producto__nombre",
            "variante__nombre",
        ]

        constraints = [
            models.UniqueConstraint(
                fields=[
                    "sucursal",
                    "variante",
                    "fecha",
                ],
                name="unique_inventario_"
                 "sucursal_fecha_variante"
            )
        ]

        indexes = [
            models.Index(
                fields=[
                    "sucursal",
                    "fecha",
                ]
            ),
        ]

    def __str__(self):
        return (
            f"{self.sucursal} - "
            f"{self.variante} - "
            f"{self.fecha}"
        )


class InventarioInicialAutorizado(models.Model):

    class Estado(models.TextChoices):
        BORRADOR = "borrador", "Borrador"
        AUTORIZADO = "autorizado", "Autorizado"

    sucursal = models.ForeignKey(
        "sucursales.Sucursal",
        on_delete=models.PROTECT,
        related_name="inventarios_iniciales_autorizados",
    )

    fecha_corte = models.DateTimeField(
        null=True,
        blank=True,
    )

    estado = models.CharField(
        max_length=20,
        choices=Estado.choices,
        default=Estado.BORRADOR,
    )

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
    )

    observaciones = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-fecha_corte", "-id"]

        constraints = [
            models.UniqueConstraint(
                fields=["sucursal"],
                name="uniq_inventario_inicial_sucursal",
            ),
        ]

    def __str__(self):
        return f"{self.sucursal} - {self.estado}"


class InventarioInicialDetalle(models.Model):

    inventario = models.ForeignKey(
        InventarioInicialAutorizado,
        on_delete=models.PROTECT,
        related_name="detalles",
    )

    variante = models.ForeignKey(
        "inventario.VarianteProducto",
        on_delete=models.PROTECT,
    )

    cantidad = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        default=0,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["inventario", "variante"],
                name="unique_inventario_inicial_detalle",
            )
        ]

    def clean(self):
        super().clean()

        if self.cantidad is not None and self.cantidad < 0:
            raise ValidationError(
                "La existencia inicial no puede ser negativa."
            )
        if (self.inventario_id and self.variante_id
                and self.inventario.sucursal.empresa_id != self.variante.producto.empresa_id):
            raise ValidationError("La variante debe pertenecer a la empresa de la sucursal.")

    def save(self, *args, **kwargs):
        self.clean()
        return super().save(*args, **kwargs)

###
###
###
#Modificadores para productos terminados, como toppings, sabores, etc.
###
###
###

class GrupoModificador(models.Model):

    nombre = models.CharField(
        max_length=100,
        unique=True,
    )

    minimo_selecciones = models.PositiveSmallIntegerField(
        default=0,
    )

    maximo_selecciones = models.PositiveSmallIntegerField(
        default=1,
    )

    activo = models.BooleanField(default=True)

    class Meta:
        verbose_name = "Grupo de modificadores"
        verbose_name_plural = "Grupos de modificadores"
        ordering = ["nombre"]

        constraints = [
            models.CheckConstraint(
                condition=models.Q(
                    maximo_selecciones__gte=models.F(
                        "minimo_selecciones"
                    )
                ),
                name="grupo_modificador_selecciones_validas",
            )
        ]

    def __str__(self):
        return self.nombre 

    



class Modificador(models.Model):

    grupo = models.ForeignKey(
        GrupoModificador,
        on_delete=models.PROTECT,
        related_name="modificadores",
    )

    nombre = models.CharField(
        max_length=100,
    )

    insumo = models.ForeignKey(
        "inventario.VarianteProducto",
        on_delete=models.PROTECT,
        related_name="modificadores_como_insumo",
        null=True,
        blank=True,
        help_text="Insumo que se consume al seleccionar esta opción.",
    )

    activo = models.BooleanField(default=True)

    class Meta:
        ordering = ["grupo__nombre", "nombre"]

        constraints = [
            models.UniqueConstraint(
                fields=["grupo", "nombre"],
                name="unique_modificador_por_grupo",
            )
        ]

    def clean(self):
        if self.insumo_id:
            if self.insumo.producto.tipo == "terminado":
                raise ValidationError(
                    "El modificador debe utilizar un "
                    "producto tipo insumo o ambos."
                )

    def __str__(self):
        return f"{self.grupo} - {self.nombre}"



class VarianteModificador(models.Model):

    variante = models.ForeignKey(
        "inventario.VarianteProducto",
        on_delete=models.PROTECT,
        related_name="modificadores_disponibles",
    )

    modificador = models.ForeignKey(
        Modificador,
        on_delete=models.PROTECT,
        related_name="variantes_configuradas",
    )

    cantidad = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        default=0,
        help_text="Cantidad consumida por unidad vendida.",
    )

    precio_extra = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
    )

    imagen = models.ImageField(
        upload_to="modificadores/",
        blank=True,
        null=True,
    )
    

    activo = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["variante", "modificador"],
                name="unique_variante_modificador",
            ),
            models.CheckConstraint(
                condition=models.Q(cantidad__gte=0),
                name="modificador_cantidad_no_negativa",
            ),
            models.CheckConstraint(
                condition=models.Q(precio_extra__gte=0),
                name="modificador_precio_no_negativo",
            ),
        ]

    def clean(self):

        if self.variante_id:
            if self.variante.producto.tipo == "insumo":
                raise ValidationError(
                    "No puedes asignar modificadores "
                    "a un producto que solo es insumo."
                )

        if self.modificador_id:

            insumo_id = self.modificador.insumo_id

            if insumo_id and self.cantidad <= 0:
                raise ValidationError(
                    "La cantidad del insumo debe "
                    "ser mayor que cero."
                )

            if not insumo_id and self.cantidad != 0:
                raise ValidationError(
                    "Una opción sin insumo debe "
                    "tener consumo igual a cero."
                )

            if insumo_id and insumo_id == self.variante_id:
                raise ValidationError(
                    "Una variante no puede consumirse "
                    "a sí misma."
                )

            self.validar_empresa()

    def validar_empresa(self):
        if not (self.modificador_id and self.variante_id):
            return
        empresa_id = self.variante.producto.empresa_id
        if self.modificador.insumo_id and empresa_id != self.modificador.insumo.producto.empresa_id:
            raise ValidationError("El insumo del modificador debe pertenecer a la misma empresa.")
        otras_empresas = self.modificador.variantes_configuradas.exclude(pk=self.pk).exclude(
            variante__producto__empresa_id=empresa_id
        )
        if otras_empresas.exists():
            raise ValidationError("El modificador no puede compartirse entre empresas.")

    def save(self, *args, **kwargs):
        self.validar_empresa()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.variante} - {self.modificador}"


