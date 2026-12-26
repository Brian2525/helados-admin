import uuid
from django.db import models
import os
from pathlib import Path
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.core.files.storage import FileSystemStorage


def almacenamiento_capacitacion():
    return FileSystemStorage(
        location=Path(os.environ.get(
            "CAPACITACION_ROOT", settings.BASE_DIR / "private_capacitacion"
        )),
        base_url=None,
    )


class GuiaCapacitacion(models.Model):
    class Tema(models.TextChoices):
        SOFTWARE = "software", "Software de ventas"
        LAVADO = "lavado", "Lavado de máquinas"
        OPERACION = "operacion", "Operación del lugar"

    tema = models.CharField(max_length=20, choices=Tema.choices, unique=True)
    archivo = models.FileField(
        upload_to="",
        storage=almacenamiento_capacitacion,
        validators=[FileExtensionValidator(["pdf"])],
    )

    def clean(self):
        super().clean()
        if self.archivo:
            self.archivo.open("rb")
            try:
                if self.archivo.read(5) != b"%PDF-":
                    raise ValidationError({"archivo": "Selecciona un PDF válido."})
            finally:
                self.archivo.seek(0)

    def __str__(self):
        return self.get_tema_display()



class OperacionAgente(models.Model):
    class Estado(models.TextChoices):
        INICIADA = "iniciada"
        PENDIENTE = "pendiente"
        EJECUTANDO = "ejecutando"
        COMPLETADA = "completada"
        ERROR = "error"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    empresa = models.ForeignKey("sucursales.Empresa", on_delete=models.PROTECT)
    sucursal = models.ForeignKey("sucursales.Sucursal", on_delete=models.PROTECT)
    creada = models.DateTimeField(auto_now_add=True)
    confirmada = models.DateTimeField(null=True)
    estado = models.CharField(max_length=16, choices=Estado, default=Estado.INICIADA)
    huella = models.CharField(max_length=64)
    herramienta = models.CharField(max_length=80, blank=True)
    argumentos = models.JSONField(default=dict)
    respuesta = models.TextField(blank=True)
