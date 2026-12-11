from django.db import models
from django.contrib.auth.models import User




class PerfilUsuario(models.Model):

    usuario = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="perfil"
    )

    dashboard = models.BooleanField(default=False)

    supervisor = models.BooleanField(default=False) #Esta persona puede supervisar las ventas, inventario y finanzas de todas las sucursales.

    ventas = models.BooleanField(default=False)      # Ventas, cortes, devoluciones

    gastos= models.BooleanField(default=False)      # Gastos, cuentas por pagar, servicios

    compras = models.BooleanField(default=False)    # Compras, proveedores, inventario

    finanzas = models.BooleanField(default=False)    # Gastos, cuentas por pagar, servicios

    inventario = models.BooleanField(default=False)  # Inventario, compras, proveedores, administracion de inventario

    nomina = models.BooleanField(default=False)

    administracion = models.BooleanField(default=False)






class EmpresaUsuario(models.Model):
    class Rol(models.TextChoices):
        ADMINISTRADOR = "administrador", "Administrador"
        OPERADOR = "operador", "Operador"

    empresa = models.ForeignKey(
        "sucursales.Empresa",
        on_delete=models.CASCADE,
        related_name="membresias",
    )
    usuario = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="membresias_empresa",
    )
    rol = models.CharField(max_length=20, choices=Rol.choices)

    class Meta:
        verbose_name = "Membresía de empresa"
        verbose_name_plural = "Membresías de empresa"
        constraints = [
            models.UniqueConstraint(
                fields=["empresa", "usuario"],
                name="unique_membresia_empresa_usuario",
            ),
        ]

    def __str__(self):
        return f"{self.usuario} en {self.empresa} ({self.get_rol_display()})"

