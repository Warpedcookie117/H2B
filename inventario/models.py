from django.db import models
from django.core.exceptions import ValidationError
from tienda_temp.models import Empleado, Usuario
from django.db.models import Sum
from django.db.models import JSONField
from sucursales.models import Sucursal





class Categoria(models.Model):
    nombre = models.CharField(max_length=100, unique=True)
    descripcion = models.TextField(blank=True, null=True)
    fecha_creacion = models.DateTimeField(auto_now_add=True)

    padre = models.ForeignKey(
        'self',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='subcategorias'
    )

    class Meta:
        unique_together = ('nombre', 'padre')
        verbose_name = "Categoría"
        verbose_name_plural = "Categorías"
        ordering = ['nombre']

    def __str__(self):
        return self.nombre


class Temporada(models.Model):
    nombre = models.CharField(max_length=100, unique=True)
    descripcion = models.TextField(blank=True, null=True)

    # Opcional: rango de fechas (solo para referencia)
    inicio_mes = models.PositiveSmallIntegerField(null=True, blank=True)  # 1–12
    inicio_dia = models.PositiveSmallIntegerField(null=True, blank=True)  # 1–31
    fin_mes = models.PositiveSmallIntegerField(null=True, blank=True)
    fin_dia = models.PositiveSmallIntegerField(null=True, blank=True)

    class Meta:
        ordering = ['nombre']
        verbose_name = "Temporada"
        verbose_name_plural = "Temporadas"

    def __str__(self):
        return self.nombre

    def rango(self):
        if self.inicio_mes and self.inicio_dia and self.fin_mes and self.fin_dia:
            return f"{self.inicio_dia}/{self.inicio_mes} a {self.fin_dia}/{self.fin_mes}"
        return "Sin rango definido"
    

class Ubicacion(models.Model):
    nombre = models.CharField(max_length=50)
    direccion = models.CharField(max_length=255)

    sucursal = models.ForeignKey(
        Sucursal,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="ubicaciones"
    )

    TIPO_CHOICES = [
        ("piso", "Piso de Venta"),
        ("bodega", "Bodega Interna"),
        ("global", "Global / Almacén Central"),
    ]
    tipo = models.CharField(max_length=20, choices=TIPO_CHOICES, default="global")

    activa = models.BooleanField(default=True)

    def __str__(self):
        # Si pertenece a una sucursal → mostrar "(sucursal)"
        if self.sucursal:
            return f"{self.nombre} (sucursal)"

        # Si es global → mostrar "(global)"
        return f"{self.nombre} (Almacen)"




class Producto(models.Model):
    nombre = models.CharField(max_length=150)
    # Descripción del producto para mostrar al cliente en el front (carrito, catálogo, etc.) — no se usa en el formulario de registro aún
    descripcion = models.TextField(blank=True)
    phash = models.CharField(max_length=16, null=True, blank=True)

    precio_mayoreo = models.DecimalField(max_digits=10, decimal_places=1)
    precio_menudeo = models.DecimalField(max_digits=10, decimal_places=1)
    precio_docena = models.DecimalField(
        max_digits=10,
        decimal_places=1,
        blank=True,
        null=True,
        help_text="Opcional. Solo si el dueño decide manejar precio por docena."
    )

    foto_url = models.ImageField(upload_to='productos/', blank=True, null=True)

    codigo_barras = models.CharField(
        max_length=50,
        blank=True,
        null=True,
        db_index=True,
        help_text=(
            "Código de barras escaneado o generado automáticamente. "
            "Puede repetirse entre variantes del mismo producto físico; "
            "la unicidad real la garantiza firma_unica."
        )
    )
    
    costo = models.DecimalField(
    max_digits=10,
    decimal_places=1,
    blank=True,
    null=True,
    help_text="Costo del producto — solo visible para el dueño"
    )
    
    
    tipo_codigo = models.CharField(
        max_length=20,
        choices=[
            ('code128', 'Code 128'),
            ('code39', 'Code 39'),
            ('ean13', 'EAN-13'),
            ('ean14', 'EAN-14'),
            ('itf14', 'ITF-14'),
            ('datamatrix', 'DataMatrix'),
        ],
        blank=True,
        null=True,
        help_text="Tipo de código de barras usado",
    )

    tamano_etiqueta = models.CharField(
        max_length=20,
        choices=[
            ('chica', 'Chica'),
            ('mediana', 'Mediana'),
            ('grande', 'Grande'),
        ],
        default='mediana'
    )

    categoria_padre = models.ForeignKey(
        "inventario.Categoria",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='productos_padre'
    )

    categoria = models.ForeignKey(
        "inventario.Categoria",
        on_delete=models.CASCADE,
        blank=True,
        null=True,
        related_name='productos_hijo'
    )

    temporada = models.ManyToManyField(
        "inventario.Temporada",
        blank=True,
        related_name='productos'
    )

    dueño = models.ForeignKey(
        Empleado,
        on_delete=models.SET_NULL,
        null=True,
        blank=False,
        related_name='productos'
    )

    registrado_por = models.ForeignKey(
        Empleado,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='productos_registrados'
    )

    fecha_registro = models.DateTimeField(auto_now_add=True)

    firma_unica = models.CharField(
        max_length=600,
        unique=True,
        blank=True,
        null=True,
        help_text="Huella digital interna para evitar duplicados"
    )

    # ============================================================
    # SOFT DELETE
    # ============================================================

    activo = models.BooleanField(
        default=True,
        help_text="False = producto desactivado, no aparece en inventario ni POS"
    )

    fecha_desactivacion = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Fecha en que fue desactivado — se llena automáticamente"
    )

    desactivado_por = models.ForeignKey(
        Empleado,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='productos_desactivados',
        help_text="Empleado que desactivó el producto — se llena automáticamente"
    )

    motivo_desactivacion = models.CharField(
        max_length=300,
        blank=True,
        null=True,
        help_text="Razón por la que se desactivó — lo escribe el usuario en el modal"
    )

    # ============================================================
    # REPRESENTACIÓN
    # ============================================================

    def __str__(self):
        return self.nombre

    # ============================================================
    # PROPIEDADES DE INVENTARIO
    # ============================================================

    @property
    def cantidad_total(self):
        return self.inventarios.aggregate(
            total=Sum("cantidad_actual")
        )["total"] or 0

    def cantidad_en_ubicacion(self, ubicacion):
        inv = self.inventarios.filter(ubicacion=ubicacion).first()
        return inv.cantidad_actual if inv else 0

    # ============================================================
    # MÉTODOS DE CICLO DE VIDA
    # ============================================================

    def desactivar(self, empleado, motivo=""):
        from django.utils import timezone
        self.activo = False
        self.fecha_desactivacion = timezone.now()
        self.desactivado_por = empleado
        self.motivo_desactivacion = motivo
        self.save()

    def reactivar(self):
        self.activo = True
        self.fecha_desactivacion = None
        self.desactivado_por = None
        self.motivo_desactivacion = None
        self.save()

    # ============================================================
    # VALIDACIONES
    # ============================================================

    def clean(self):
        super().clean()

        if not self.dueño:
            raise ValidationError({'dueño': 'Todo producto debe tener un dueño asignado.'})

        if self.precio_mayoreo < 0:
            raise ValidationError({'precio_mayoreo': 'El precio de mayoreo no puede ser negativo.'})

        if self.precio_menudeo < 0:
            raise ValidationError({'precio_menudeo': 'El precio de menudeo no puede ser negativo.'})

        if self.precio_docena is not None:
            if self.precio_docena < 0:
                raise ValidationError({'precio_docena': 'El precio por docena no puede ser negativo.'})
            if self.precio_docena > self.precio_mayoreo:
                raise ValidationError({'precio_docena': 'El precio por docena no puede ser mayor que el precio de mayoreo.'})

        if self.precio_mayoreo > self.precio_menudeo:
            raise ValidationError({'precio_mayoreo': 'El precio de mayoreo no puede ser mayor que el precio de menudeo.'})


    # ============================================================
    # META
    # ============================================================

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['firma_unica'],
                name='unique_producto_por_firma'
            )
        ]


# ============================================================
# PRECIOS POR CANTIDAD (Media docena, Decena, Caja)
#
# Precio POR PIEZA que aplica desde cierta cantidad del mismo producto,
# igual que la docena (precio_docena, desde 12): media docena desde 6,
# decena desde 10 y caja desde las piezas que diga (`piezas`). Ejemplo:
# media docena $25 → 8 piezas = 8 × $25. Los tipos son fijos (nadie
# escribe nombres). Las reglas viven en
# inventario/services/presentacion_service.py; el POS elige el escalón en
# static/js/pos/precios.js.
# ============================================================

class TipoPresentacion(models.TextChoices):
    MEDIA_DOCENA = "media_docena", "Media docena"
    DECENA = "decena", "Decena"
    CAJA = "caja", "Caja"


class Presentacion(models.Model):
    producto = models.ForeignKey(Producto, on_delete=models.CASCADE, related_name="presentaciones")
    tipo = models.CharField(max_length=20, choices=TipoPresentacion.choices)
    piezas = models.PositiveIntegerField()                          # desde cuántas piezas aplica
    precio = models.DecimalField(max_digits=10, decimal_places=1)   # de UNA pieza

    class Meta:
        ordering = ["piezas", "tipo"]
        verbose_name = "Precio por cantidad"
        verbose_name_plural = "Precios por cantidad"
        constraints = [
            models.UniqueConstraint(fields=["producto", "tipo", "piezas"], name="presentacion_unica"),
            models.CheckConstraint(condition=models.Q(precio__gt=0), name="presentacion_precio_positivo"),
            models.CheckConstraint(
                condition=(
                    models.Q(tipo=TipoPresentacion.MEDIA_DOCENA, piezas=6)
                    | models.Q(tipo=TipoPresentacion.DECENA, piezas=10)
                    | models.Q(tipo=TipoPresentacion.CAJA, piezas__gte=2)
                ),
                name="presentacion_piezas_del_tipo",
            ),
        ]

    @property
    def nombre(self):
        """'Media docena', 'Decena' o 'Caja de 24': lo que dicen el POS y el ticket."""
        if self.tipo == TipoPresentacion.CAJA:
            return f"Caja de {self.piezas}"
        return self.get_tipo_display()

    def __str__(self):
        return f"{self.producto_id} · {self.nombre} ${self.precio}"




    # Define los atributos que existen para cada subcategoría.
class Atributo(models.Model):
    TIPO_DATOS = [
        ("texto", "Texto"),
        ("numero", "Número"),
    ]

    nombre = models.CharField(max_length=100)
    categoria = models.ForeignKey(
        Categoria,
        on_delete=models.CASCADE,
        related_name='atributos'
    )
    tipo = models.CharField(max_length=20, choices=TIPO_DATOS, default="texto")

    class Meta:
        unique_together = ('nombre', 'categoria')

    def __str__(self):
        return f"{self.nombre} ({self.categoria.nombre})"


    # Guarda el valor de cada atributo por subcategoría para cada producto
class ValorAtributo(models.Model):
    producto = models.ForeignKey(Producto, on_delete=models.CASCADE, related_name='valores_atributo')
    atributo = models.ForeignKey(Atributo, on_delete=models.CASCADE)
    valor = models.CharField(max_length=100, blank=True)

    class Meta:
        unique_together = ('producto', 'atributo')

    def __str__(self):
        return f"{self.atributo.nombre}: {self.valor}"
    


class SolicitudAjuste(models.Model):
    producto = models.ForeignKey(Producto, on_delete=models.CASCADE)
    ubicacion = models.ForeignKey(Ubicacion, on_delete=models.CASCADE)
    usuario = models.ForeignKey(Usuario, on_delete=models.CASCADE)

    cantidad = models.IntegerField()
    motivo = models.CharField(max_length=200, blank=True)

    estado = models.CharField(
        max_length=20,
        choices=[
            ("pendiente", "Pendiente"),
            ("aprobado", "Aprobado"),
            ("rechazado", "Rechazado"),
        ],
        default="pendiente"
    )

    fecha_solicitud = models.DateTimeField(auto_now_add=True)
    fecha_respuesta = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"Solicitud #{self.id} - {self.producto.nombre}"



    

###CLASES DE INVENTARIO####
class Inventario(models.Model):
    producto = models.ForeignKey(Producto, on_delete=models.CASCADE, related_name='inventarios')
    ubicacion = models.ForeignKey(Ubicacion, on_delete=models.CASCADE, related_name='inventarios')
    cantidad_actual = models.PositiveIntegerField(default=0)

    class Meta:
        unique_together = ('producto', 'ubicacion')

    def __str__(self):
        return f"{self.producto.nombre} en {self.ubicacion.nombre}: {self.cantidad_actual} piezas"
    
    
    
class TransferenciaInventario(models.Model):
    producto = models.ForeignKey(Producto, on_delete=models.CASCADE)
    cantidad = models.PositiveIntegerField()
    origen = models.ForeignKey(
        Ubicacion,
        related_name='transferencias_origen',
        on_delete=models.CASCADE
    )
    destino = models.ForeignKey(
        Ubicacion,
        related_name='transferencias_destino',
        on_delete=models.CASCADE
    )
    fecha = models.DateTimeField(auto_now_add=True)
    realizado_por = models.ForeignKey(
        Empleado,
        on_delete=models.SET_NULL,
        null=True,
        blank=True
    )

    class Meta:
        ordering = ['-fecha']
        verbose_name = "Transferencia de Inventario"
        verbose_name_plural = "Transferencias de Inventario"

    def __str__(self):
        return f"Transferencia de {self.cantidad} {self.producto.nombre} ({self.origen} a {self.destino})"

    def clean(self):
        # Validar que origen y destino no sean iguales
        if self.origen == self.destino:
            raise ValidationError("La ubicación de origen y destino no pueden ser iguales.")
        # Validar cantidad positiva
        if self.cantidad <= 0:
            raise ValidationError("La cantidad debe ser mayor que cero.")


 
 



class MovimientoInventario(models.Model):

    TIPO_MOVIMIENTO = [
        ('entrada', 'Entrada'),
        ('salida', 'Salida'),
        ('ajuste', 'Ajuste'),
    ]

    MOTIVO_MOVIMIENTO = [
        ('devolucion', 'Devolución de cliente'),
        ('compra', 'Compra a proveedor'),
        ('reabastecimiento', 'Reabastecimiento interno'),
        ('nuevo', 'Nuevo producto'),

        ('venta', 'Venta'),
        ('daño', 'Daño'),
        ('perdida', 'Pérdida'),

        ('correccion', 'Corrección de inventario'),
        ('conteo', 'Conteo físico'),

        ('transferencia', 'Transferencia entre ubicaciones'),
    ]

    transferencia = models.ForeignKey(
        "TransferenciaInventario",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="movimientos"
    )

    producto = models.ForeignKey("Producto", on_delete=models.CASCADE, related_name='movimientos')
    tipo = models.CharField(max_length=20, choices=TIPO_MOVIMIENTO)
    motivo = models.CharField(max_length=30, choices=MOTIVO_MOVIMIENTO, null=True, blank=True)
    cantidad = models.PositiveIntegerField()

    origen = models.ForeignKey(
        "Ubicacion",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='movimientos_origen'
    )

    destino = models.ForeignKey(
        "Ubicacion",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='movimientos_destino'
    )

    fecha = models.DateTimeField(auto_now_add=True)
    realizado_por = models.ForeignKey("tienda_temp.Empleado", on_delete=models.SET_NULL, null=True)
    class Meta:
        ordering = ['-fecha']
        verbose_name = "Movimiento de Inventario"
        verbose_name_plural = "Movimientos de Inventario"

    def __str__(self):
        return f"{self.get_tipo_display()} - {self.producto.nombre} ({self.cantidad})"

    def clean(self):
        # Cantidad válida
        if self.cantidad <= 0:
            raise ValidationError("La cantidad debe ser mayor que cero.")

        # Validaciones estructurales según tipo
        if self.tipo == 'entrada' and not self.destino:
            raise ValidationError("Las entradas requieren una ubicación destino.")

        if self.tipo == 'salida' and not self.origen:
            raise ValidationError("Las salidas requieren una ubicación origen.")

        if self.tipo == 'ajuste' and not self.destino:
            raise ValidationError("Los ajustes requieren una ubicación destino.")


class PiezaPorRevisar(models.Model):
    """
    Pieza que regresó un cliente (cambio con ticket) de un producto que ya
    se borró de la BD: no hay a qué Inventario sumarla. Queda aquí para que
    una dueña la registre otra vez o la descarte (pestaña "Por revisar").
    """
    ESTADOS = [
        ("pendiente", "Pendiente"),
        ("registrado", "Registrado"),
        ("descartado", "Descartado"),
    ]

    nombre = models.CharField(max_length=150)
    atributos = models.JSONField(null=True, blank=True)
    cantidad = models.PositiveIntegerField()
    # Piso de la sucursal donde se hizo el cambio (ahí está la pieza).
    ubicacion = models.ForeignKey(Ubicacion, on_delete=models.SET_NULL, null=True, blank=True,
                                  related_name="piezas_por_revisar")
    # Renglón de devolución que la trajo (string: ventas ya importa inventario).
    renglon = models.ForeignKey("ventas.VentaDetalle", on_delete=models.SET_NULL, null=True, blank=True,
                                related_name="piezas_por_revisar")
    # Id del ticket original (el que trajo el cliente).
    ticket = models.IntegerField()
    creada = models.DateTimeField(auto_now_add=True)
    creada_por = models.ForeignKey(Empleado, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="piezas_por_revisar_creadas")
    estado = models.CharField(max_length=20, choices=ESTADOS, default="pendiente")
    resuelta_por = models.ForeignKey(Empleado, on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name="piezas_por_revisar_resueltas")
    resuelta_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-creada"]
        verbose_name = "Pieza por revisar"
        verbose_name_plural = "Piezas por revisar"

    def __str__(self):
        return f"{self.nombre} x{self.cantidad} (ticket {self.ticket})"
