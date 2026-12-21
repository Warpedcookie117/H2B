import math

from django.core.exceptions import ValidationError
from django.db import transaction
from ventas.models import Venta, VentaDetalle, Promocion
from inventario.services.inventario_service import InventarioService
from inventario.models import Producto
from inventario.services import presentacion_service
from ventas.services.ticket_service import generar_texto_ticket
from sucursales.models import Caja

# Porcentajes de descuento manual que el cajero puede aplicar en el POS.
# Espejo de los botones data-pct en templates/ventas/pos.html — los dos lados
# tienen que coincidir o el descuento se pierde al guardar la venta.
DESCUENTOS_PERMITIDOS = (5, 10, 15)

# Espejo de las reglas de static/js/pos/pago.js::validarPago. Se validan
# también aquí porque esta es la fuente de verdad que lee
# ventas/services/corte_service.py para el corte de caja: si solo se
# valida en el navegador, un JS desactualizado o un bug futuro en el
# modal podría guardar una venta con datos mal capturados.
BILLETE_MAXIMO = 1000


def tope_efectivo(restante):
    """Lo que falta por cobrar + un billete grande: el cliente junta billetes
    como puede (cuenta de $993 con 500+200+200+200 = $1,100 se vale); lo que
    se atrapa es un cero de más."""
    return max(restante, 0) + BILLETE_MAXIMO


def _centavos(monto):
    """
    Pesos → centavos enteros. El cobro se compara así: con decimales, $9.00
    menos 15% da 7.6499999 y el pago exacto de $7.65 se rechazaba. MISMO
    redondeo que centavos() de static/js/pos/core.js: si cambia uno, cambia
    el otro, o la pantalla y el servidor pueden diferir por un centavo.
    """
    return math.floor(float(monto) * 100 + 0.5)


class POSService:

    @staticmethod
    def _cap_regalos(carrito):
        """Limita la cantidad de cada regalo a los productos disparadores presentes en el carrito."""
        items_normales = [i for i in carrito if not i.get("es_regalo") and not i.get("es_servicio")]

        # Precarga categorías de los productos normales
        ids_normales = [int(i["producto_id"]) for i in items_normales if i.get("producto_id")]
        prods_cache = {
            p.id: p
            for p in Producto.objects.filter(pk__in=ids_normales).select_related("categoria__padre")
        } if ids_normales else {}

        promos_cache = {}

        for item in carrito:
            if not item.get("es_regalo"):
                continue

            cantidad = int(item.get("cantidad", 1))
            promo_id = item.get("promo_id")
            max_permitido = 1  # mínimo conservador

            if promo_id:
                if promo_id not in promos_cache:
                    promos_cache[promo_id] = (
                        Promocion.objects
                        .select_related("categoria_disparadora")
                        .filter(pk=promo_id, activo=True)
                        .first()
                    )
                promo = promos_cache[promo_id]

                if promo and promo.tipo_condicion == "categoria" and promo.categoria_disparadora:
                    cat_id = promo.categoria_disparadora_id
                    max_permitido = 0
                    for ni in items_normales:
                        p = prods_cache.get(int(ni["producto_id"]))
                        if p and (
                            p.categoria_id == cat_id or
                            (p.categoria and p.categoria.padre_id == cat_id)
                        ):
                            max_permitido += int(ni.get("cantidad", 1))
                    # Si no se encontraron disparadores (ej. promo editada entre tanto), permitir 1
                    if max_permitido == 0:
                        max_permitido = 1
                # promo de monto → max 1

            item["cantidad"] = min(cantidad, max_permitido)

    @staticmethod
    @transaction.atomic
    def crear_venta(empleado, sucursal, caja_id, carrito, pagado_efectivo, pagado_tarjeta, descuento_pct=0,
                    clip_empleado_id=None, ticket_cambio=None):
        """
        ticket_cambio (opcional, cambio con ticket; solo dueñas, lo valida la
        vista): {"venta_id", "renglones": [{"detalle_id", "cantidad"}]}. Lo
        que regresa paga como si fuera dinero (devolucion_service): se cobra
        solo lo que falta; si el ticket vale más, Venta.total queda negativo
        y el cambio es lo que se le devuelve al cliente.
        """

        POSService._cap_regalos(carrito)

        # 0) Cambio con ticket: se valida y se bloquean los renglones del
        # ticket antes de todo (dos cambios a la vez no regresan la misma pieza).
        calculo = None
        if ticket_cambio:
            from ventas.services import devolucion_service
            calculo = devolucion_service.calcular_credito(
                ticket_cambio.get("venta_id"), ticket_cambio.get("renglones"), bloquear=True,
            )

        # Producto sin registro: sin dueña no se cobra (el dinero va a ella).
        from ventas.services.reparto import duenas_sin_registro, es_sin_registro
        duenas = {}
        if any(es_sin_registro(i) for i in carrito):
            duenas = {e.id: e for e in duenas_sin_registro()}
            for i in carrito:
                if not es_sin_registro(i):
                    continue
                if not i.get("duena_id"):
                    # También cae aquí una pestaña del POS que no se recargó.
                    raise ValueError("Falta escoger de quién es el producto sin registro. "
                                     "Si no te sale la opción, recarga la página (F5).")
                if i["duena_id"] not in duenas:
                    raise ValueError("Esa dueña no se puede escoger. Quita el producto sin registro "
                                     "y vuélvelo a agregar.")

        detalles = []
        subtotal = 0

        # 1) Calcular subtotal usando precio_aplicado del POS
        for item in carrito:
            cantidad       = int(item["cantidad"])
            precio_unitario = float(item["precio_aplicado"])
            subtotal_item  = precio_unitario * cantidad
            subtotal      += subtotal_item

            if item.get("es_servicio"):
                detalles.append({
                    "tipo": "servicio",
                    "producto":        None,
                    "nombre_snapshot": f"Servicio: {item.get('nombre_servicio', 'Servicio')}",
                    "cantidad":        cantidad,
                    "precio_unitario": precio_unitario,
                    "subtotal":        subtotal_item,
                    "atributos_snap":  {"tipo": "servicio"},
                    "duena":           duenas[item["duena_id"]] if es_sin_registro(item) else None,
                })
            elif item.get("es_regalo"):
                producto = Producto.objects.get(pk=item["producto_id"])
                detalles.append({
                    "tipo":            "regalo",
                    "producto":        producto,
                    "nombre_snapshot": producto.nombre,
                    "cantidad":        cantidad,
                    "precio_unitario": 0,
                    "subtotal":        0,
                    "atributos_snap":  {"tipo": "regalo", "promo": item.get("promo_nombre", "")},
                })
            else:
                producto = Producto.objects.get(pk=item["producto_id"])
                if item.get("presentacion_id"):
                    # Formato de antes, cuando el renglón contaba cajas: lo manda
                    # una pestaña del POS que no se recargó. Cobrarlo como piezas
                    # vendería la caja entera al precio de una pieza.
                    raise ValueError("Se actualizó el sistema. Recarga la página (F5) y vuelve a pasar los productos.")
                precio_cantidad = None
                if item.get("precio_por_cantidad_id"):
                    # Media docena, decena o caja: precio por pieza que sale de la
                    # BD, nunca del navegador. Si cambió, se avisa en vez de cobrar
                    # otro total a escondidas.
                    precio_cantidad = presentacion_service.para_venta(producto.pk, item["precio_por_cantidad_id"])
                    if abs(float(precio_cantidad.precio) - precio_unitario) > 0.01:
                        raise ValueError(
                            f'"{producto.nombre}": el precio de {precio_cantidad.nombre.lower()} ahora es '
                            f'${precio_cantidad.precio:,.2f} por pieza. Quítalo de la cuenta y vuélvelo a pasar.'
                        )
                detalles.append({
                    "tipo":            "normal",
                    "producto":        producto,
                    "nombre_snapshot": producto.nombre,
                    "cantidad":        cantidad,
                    "precio_unitario": precio_unitario,
                    "subtotal":        subtotal_item,
                    "atributos_snap":  None,
                    "presentacion_nombre": precio_cantidad.nombre if precio_cantidad else None,
                })

        # 2) Descuento — lista blanca contra valores manipulados: el cliente
        # puede mandar cualquier número, aquí solo pasan los autorizados.
        # DEBE coincidir con los botones data-pct de templates/ventas/pos.html;
        # si agregas uno allá y no aquí, la venta se guarda SIN descuento.
        pct = descuento_pct if descuento_pct in DESCUENTOS_PERMITIDOS else 0
        subtotal_c = _centavos(subtotal)
        descuento_c = math.floor(subtotal_c * pct / 100 + 0.5)
        total_c = subtotal_c - descuento_c
        efectivo_c = _centavos(pagado_efectivo)
        tarjeta_c = _centavos(pagado_tarjeta)

        # 2b) Con ticket de cambio el total es lo nuevo menos lo que vale el
        # ticket (puede quedar negativo) y los pagos se validan contra lo
        # que falta por cobrar.
        total_venta_c = total_c
        if calculo is not None:
            total_venta_c = total_c - _centavos(calculo["credito"])
            if total_venta_c <= 0 and (efectivo_c > 0 or tarjeta_c > 0):
                raise ValueError("El ticket ya paga todo. No cobres nada.")
            total_c = max(0, total_venta_c)

        # De regreso a pesos, ya cerrados a centavos.
        subtotal, descuento = subtotal_c / 100, descuento_c / 100
        total, total_venta = total_c / 100, total_venta_c / 100
        pagado_efectivo, pagado_tarjeta = efectivo_c / 100, tarjeta_c / 100

        # 3) Validar pagos

        # La tarjeta nunca da cambio: no puede cobrar más que el total de la cuenta.
        if tarjeta_c > total_c:
            raise ValueError(
                f"¿Seguro? Pusiste ${pagado_tarjeta:,.2f} en tarjeta y la cuenta es de "
                f"${total:,.2f} — checa que no se te haya ido un cero de más."
            )

        # El efectivo puede pasarse de lo que falta, pero no por más de un billete grande.
        restante_efectivo = (total_c - tarjeta_c) / 100
        tope = tope_efectivo(restante_efectivo)
        if pagado_efectivo > tope:
            raise ValueError(
                f"Solo te faltaban ${restante_efectivo:,.2f} por cobrar en efectivo — no puedes "
                f"registrar más de ${tope:,.2f}. Fíjate bien cuánto dinero te dieron."
            )

        falta_c = total_c - efectivo_c - tarjeta_c
        if falta_c > 0:
            raise ValueError(
                f"Todavía te faltan ${falta_c / 100:,.2f} por cobrar para completar el pago."
            )

        # Cálculo de cambio
        cambio = max(0, -falta_c) / 100
        if total_venta < 0:
            cambio = -total_venta   # lo que sobra del ticket se le devuelve

        if calculo is not None and pagado_efectivo == 0 and pagado_tarjeta == 0:
            metodo_pago = "ticket"
        else:
            metodo_pago = POSService.determinar_metodo_pago(pagado_efectivo, pagado_tarjeta)

        # 4) Ubicación de venta
        ubicacion_venta = sucursal.ubicaciones.get(tipo="piso")

        # 5) Snapshot del nombre de la caja
        try:
            caja = Caja.objects.select_related("sucursal__dueño_servicios__user").get(pk=caja_id)
            caja_nombre = caja.nombre
        except Caja.DoesNotExist:
            caja = None
            caja_nombre = None

        # 5b) En qué Clip se cobró la tarjeta (clip_service): el que el POS le
        # mostró a la cajera, si sigue siendo válido. Se calcula ANTES de
        # crear la venta para que su cajita no cuente esta misma venta.
        clip_de_id = None
        if pagado_tarjeta > 0:
            from ventas.services.clip_service import clip_de_la_venta
            clip_de_id = clip_de_la_venta(carrito, caja, restante_efectivo, clip_empleado_id)

        # 6) Crear Venta
        venta = Venta.objects.create(
            empleado=empleado,
            ubicacion=ubicacion_venta,
            caja_id=caja_id,
            caja_nombre=caja_nombre,
            subtotal=subtotal,
            descuento=descuento,
            total=total_venta,
            metodo_pago=metodo_pago,
            pagado_efectivo=pagado_efectivo,
            pagado_tarjeta=pagado_tarjeta,
            cambio=cambio,
            pago_en_seco=True,   # regla vigente: nada queda como deuda (reparto.py)
            clip_de_id=clip_de_id,
            ticket_cambio=calculo["ticket"] if calculo is not None else None,
        )

        # 6b) Lo que regresa del ticket: renglones de devolución y piezas al
        # Piso, antes de descontar lo nuevo (se puede llevar la misma pieza).
        por_revisar = 0
        if calculo is not None:
            from ventas.services.devolucion_service import aplicar_devolucion
            por_revisar = aplicar_devolucion(venta, calculo, empleado, sucursal)

        # 7) Crear detalles + descontar inventario
        for d in detalles:
            if d["tipo"] == "servicio":
                VentaDetalle.objects.create(
                    venta=venta,
                    producto=None,
                    nombre_snapshot=d["nombre_snapshot"],
                    atributos_snapshot=d["atributos_snap"],
                    cantidad=d["cantidad"],
                    precio_unitario=d["precio_unitario"],
                    subtotal=d["subtotal"],
                    duena=d["duena"],
                )
            else:
                producto = d["producto"]
                atributos_snap = d["atributos_snap"] or {
                    v.atributo.nombre: v.valor
                    for v in producto.valores_atributo.select_related("atributo").all()
                }
                VentaDetalle.objects.create(
                    venta=venta,
                    producto=producto,
                    nombre_snapshot=d["nombre_snapshot"],
                    atributos_snapshot=atributos_snap,
                    cantidad=d["cantidad"],
                    precio_unitario=d["precio_unitario"],
                    subtotal=d["subtotal"],
                    presentacion_nombre=d.get("presentacion_nombre"),
                )
                try:
                    InventarioService.salida_inteligente(
                        producto=producto,
                        cantidad=d["cantidad"],
                        empleado=empleado,
                        sucursal=sucursal
                    )
                except ValidationError as e:
                    # Como ValueError, procesar_venta lo responde con este mensaje y la
                    # cajera ve QUÉ producto no tiene stock (si no, solo "Error al
                    # procesar la venta"). El atomic deshace la venta completa.
                    regalo = " (regalo)" if d["tipo"] == "regalo" else ""
                    raise ValueError(f'"{producto.nombre}"{regalo}: {" ".join(e.messages)}') from e

        # 8) Generar ticket (impresión la maneja el cliente via QZ Tray)
        ticket_texto = generar_texto_ticket(venta)

        # 9) Regresar venta + detalles + ticket
        return {
            "venta": venta,
            "detalles": detalles,
            "ticket_texto": ticket_texto,
            "por_revisar": por_revisar,
        }

    @staticmethod
    def determinar_metodo_pago(efectivo, tarjeta):
        if efectivo > 0 and tarjeta > 0:
            return "mixto"
        elif efectivo > 0:
            return "efectivo"
        elif tarjeta > 0:
            return "tarjeta"
        else:
            raise ValueError("No registraste ningún pago — captura el efectivo o la tarjeta antes de confirmar.")