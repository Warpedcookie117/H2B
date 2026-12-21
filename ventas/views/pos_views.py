
import json
import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.serializers.json import DjangoJSONEncoder
from django.db import models
from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from inventario.models import Inventario, Producto, Ubicacion
from inventario.services import presentacion_service
from sucursales.models import Caja, Sucursal
from tienda_temp.models import Empleado
from ventas.models import IdempotencyKey, Oferta, Promocion
from ventas.services.pos_service import POSService

logger = logging.getLogger(__name__)


@login_required
def pos_view(request):

    empleado = request.user.empleado

    # 0) Validar rol
    if empleado.rol not in ["cajero", "dueño"]:
        messages.error(request, "No tienes permiso para usar el POS.")
        return redirect("tienda_temp:dashboard_socio")

    # 1) Validar sucursal activa
    sucursal_id = request.session.get("sucursal_actual")
    if not sucursal_id:
        messages.error(request, "Debes seleccionar una sucursal.")
        return redirect("sucursales:crear_sucursal")  # ruta segura

    # 2) Validar caja activa
    caja_id = request.session.get("caja_actual")
    if not caja_id:
        messages.error(request, "Debes autenticarte en una caja.")
        return redirect("sucursales:dashboard_sucursal", sucursal_id=sucursal_id)

    # 3) Obtener Piso
    try:
        ubicacion_pos = Ubicacion.objects.get(
            sucursal_id=sucursal_id,
            tipo="piso"
        )
    except Ubicacion.DoesNotExist:
        messages.error(request, "La sucursal no tiene Piso configurado.")
        return redirect("sucursales:dashboard_sucursal", sucursal_id=sucursal_id)

    from sucursales.models import Caja
    caja_nombre = "Caja"
    try:
        caja_nombre = Caja.objects.get(id=caja_id).nombre
    except Caja.DoesNotExist:
        pass

    # date.today() lee el reloj del SISTEMA OPERATIVO (normalmente UTC en un
    # VPS), no la hora de Monterrey — pasadas las 6pm ya cae en el dia
    # siguiente y las ofertas por fecha_inicio/fecha_fin se activan o
    # apagan horas antes o despues de lo debido. localdate() usa la zona
    # horaria configurada en Django (America/Mexico_City).
    from django.utils import timezone
    hoy = timezone.localdate()

    # 4) Cargar productos — lookup directo por ubicacion_id (evita GROUP BY + HAVING)
    # Sin caché: siempre datos reales de la BD; el WS mantiene el stock en vivo tras la carga.
    piso_map = {
        inv["producto_id"]: inv["cantidad_actual"]
        for inv in Inventario.objects.filter(
            ubicacion=ubicacion_pos, cantidad_actual__gt=0
        ).values("producto_id", "cantidad_actual")
    }

    bodega_map = {}
    ubicacion_bodega = Ubicacion.objects.filter(
        sucursal_id=sucursal_id, tipo="bodega"
    ).first()
    if ubicacion_bodega and piso_map:
        bodega_map = {
            inv["producto_id"]: inv["cantidad_actual"]
            for inv in Inventario.objects.filter(
                ubicacion=ubicacion_bodega,
                producto_id__in=piso_map.keys(),
            ).values("producto_id", "cantidad_actual")
        }

    productos_qs = (
        Producto.objects
        .filter(id__in=piso_map.keys())
        .only(
            "id", "nombre", "precio_menudeo", "precio_mayoreo", "precio_docena",
            "foto_url", "codigo_barras", "categoria_id", "categoria_padre_id",
        )
        .prefetch_related("valores_atributo__atributo", "presentaciones")
        .order_by("nombre")
    )

    productos_list = []
    for p in productos_qs:
        p.stock_piso   = piso_map.get(p.id, 0)
        p.stock_bodega = bodega_map.get(p.id, 0)
        p.atributos_json = json.dumps(
            {va.atributo.nombre: va.valor for va in p.valores_atributo.all()},
            cls=DjangoJSONEncoder,
        )
        p.presentaciones_json = _presentaciones_json(p)
        productos_list.append(p)

    promociones_data = list(
        Promocion.objects.filter(activo=True).values(
            "id", "nombre", "tipo_condicion", "tipo_resultado",
            "categoria_disparadora_id", "monto_minimo",
            "producto_regalo_id", "categoria_regalo_id",
            "filtros_atributos", "filtros_disparador", "atributos_enlazados",
        )
    )

    ofertas_qs = Oferta.objects.filter(activo=True).filter(
        models.Q(fecha_inicio__isnull=True) | models.Q(fecha_inicio__lte=hoy)
    ).filter(
        models.Q(fecha_fin__isnull=True) | models.Q(fecha_fin__gte=hoy)
    ).prefetch_related("productos_combo")
    ofertas_data = [{
        "id": o.id, "nombre": o.nombre, "tipo": o.tipo, "aplica_a": o.aplica_a,
        "producto_id": o.producto_id, "categoria_id": o.categoria_id,
        "valor": o.valor, "cantidad_n": o.cantidad_n,
        "filtros_atributos": o.filtros_atributos,
        "productos_combo_ids": (
            list(o.productos_combo.values_list("id", flat=True))
            if o.aplica_a == "combo" else []
        ),
    } for o in ofertas_qs]

    es_dueno = empleado.rol == "dueño"

    sucursal_obj = Sucursal.objects.select_related("dueño_servicios__user").get(id=sucursal_id)
    dueno_servicios_id = sucursal_obj.dueño_servicios_id or ""

    # Quiénes salen en el cobro rápido para decir de quién es lo sin registro.
    from ventas.services.reparto import duenas_sin_registro, nombre_de
    duenas_sin_reg = [{"id": e.id, "nombre": nombre_de(e)} for e in duenas_sin_registro()]

    duenos_json = "[]"
    if es_dueno:
        duenos = list(
            Empleado.objects.filter(rol="dueño")
            .select_related("user")
            .values("id", "user__first_name", "user__last_name", "user__username")
        )
        for d in duenos:
            nombre = f"{d['user__first_name']} {d['user__last_name']}".strip()
            d["nombre"] = nombre or d["user__username"]
        duenos_json = json.dumps(duenos, cls=DjangoJSONEncoder)

    return render(
        request,
        "ventas/pos.html",
        {
            "productos":          productos_list,
            "ubicacion_pos":      ubicacion_pos,
            "caja_nombre":        caja_nombre,
            "promociones_json":   json.dumps(promociones_data, cls=DjangoJSONEncoder),
            "ofertas_json":       json.dumps(ofertas_data,    cls=DjangoJSONEncoder),
            "es_dueno":           es_dueno,
            "duenos_json":        duenos_json,
            "dueno_servicios_id": dueno_servicios_id,
            "duenas_sin_registro": duenas_sin_reg,
        },
    )


    
@login_required
@require_POST
def procesar_venta(request):

    # 0) Validar rol
    empleado = request.user.empleado

    if empleado.rol not in ["cajero", "dueno", "dueño"]:
        return JsonResponse({"status": "error", "message": "No tienes permiso"}, status=403)

    # Parsear JSON una sola vez al inicio — necesitamos idempotency_key antes
    # de cualquier otra cosa para reclamar la llave atómicamente.
    try:
        data = json.loads(request.body)
    except Exception:
        return JsonResponse({"status": "error", "message": "JSON inválido."}, status=400)

    # ============================
    # IDEMPOTENCY: claim del token antes de tocar nada
    # ============================
    idem_key = data.get("idempotency_key")
    idem_obj = None
    if idem_key:
        idem_obj, cached = IdempotencyKey.claim(idem_key, "venta", empleado)
        if cached is not None:
            status = cached.pop("__status", 200)
            return JsonResponse(cached, status=status)

    def respond(payload, status=200):
        """Devuelve JSON, commitea/libera la llave idempotente según éxito."""
        if idem_obj:
            if payload.get("status") == "ok":
                idem_obj.commit(payload, status_code=status)
            else:
                idem_obj.release()
        return JsonResponse(payload, status=status)

    # Guard contra doble envío concurrente (defensa adicional al idempotency)
    lock_key = f"pos_lock_{empleado.id}"
    if cache.get(lock_key):
        return respond({"status": "error", "message": "Venta en proceso, espera un momento."}, status=409)
    cache.set(lock_key, True, timeout=15)

    try:
        # 1) Validar caja activa
        sucursal_id = request.session.get("sucursal_actual")
        caja_id = request.session.get("caja_actual")

        if not sucursal_id or not caja_id:
            return respond({"status": "error", "message": "Debes autenticarte en una caja."}, status=400)

        # 2) Obtener sucursal
        try:
            sucursal = Sucursal.objects.get(id=sucursal_id)
        except Sucursal.DoesNotExist:
            return respond({"status": "error", "message": "Sucursal inválida."}, status=400)

        # Verificar que la caja pertenece a esta sucursal
        from sucursales.models import Caja
        if not Caja.objects.filter(id=caja_id, sucursal_id=sucursal_id).exists():
            return respond({"status": "error", "message": "Caja no válida para esta sucursal."}, status=403)

        carrito = data.get("carrito", [])
        pagado_efectivo = data.get("pagado_efectivo")
        pagado_tarjeta = data.get("pagado_tarjeta")
        descuento_pct = data.get("descuento_pct")
        # El Clip que el modal le mostró a la cajera (ahí pasaron la tarjeta).
        clip_empleado_id = data.get("clip_empleado_id")
        if not isinstance(clip_empleado_id, int) or isinstance(clip_empleado_id, bool):
            clip_empleado_id = None

        # 4) Validación básica
        if not carrito:
            return respond({"status": "error", "message": "Carrito vacío."}, status=400)

        # 5) Convertir carrito
        carrito_real = []
        for item in carrito:
            try:
                carrito_real.append({
                    "producto_id":    item.get("producto_id"),
                    "cantidad":       int(item.get("cantidad")),
                    "precio_aplicado": float(item.get("precio_aplicado")),
                    "es_servicio":    item.get("es_servicio", False),
                    "es_regalo":      item.get("es_regalo", False),
                    "nombre_servicio": item.get("nombre_servicio", ""),
                    "duena_id":       item.get("duena_id"),
                    "promo_id":       item.get("promo_id"),
                    "promo_nombre":   item.get("promo_nombre", ""),
                    # Media docena / decena / caja: el servidor revisa su precio.
                    "precio_por_cantidad_id": item.get("precio_por_cantidad_id"),
                    # Formato viejo (renglón por cajas): se copia solo para rechazarlo.
                    "presentacion_id": item.get("presentacion_id"),
                })
            except Exception:
                return respond({"status": "error", "message": "Error en item del carrito."}, status=400)

        # 5b) Cambio con ticket (opcional): el ticket paga como si fuera dinero.
        # Solo dueñas; el saldo lo calcula el servidor (devolucion_service).
        ticket_cambio = data.get("ticket_cambio") or None
        if ticket_cambio is not None:
            if empleado.rol != "dueño":
                return respond({"status": "error", "message": "Solo una dueña puede hacer cambios."}, status=403)
            if not isinstance(ticket_cambio, dict):
                return respond({"status": "error", "message": "Error en el ticket de cambio."}, status=400)

        # 6) Crear venta con POSService
        try:
            resultado = POSService.crear_venta(
                empleado=empleado,
                sucursal=sucursal,
                caja_id=caja_id,
                carrito=carrito_real,
                pagado_efectivo=float(pagado_efectivo),
                pagado_tarjeta=float(pagado_tarjeta),
                descuento_pct=int(descuento_pct or 0),
                clip_empleado_id=clip_empleado_id,
                ticket_cambio=ticket_cambio,
            )

            venta = resultado["venta"]
            ticket_texto = resultado["ticket_texto"]

            # A qué cajón va el efectivo (modal del POS). La venta YA está guardada:
            # cualquier falla aquí solo omite la llave — nunca debe convertir un cobro
            # exitoso en error (la cajera reintentaría y se duplicaría la venta).
            # Import perezoso dentro del try: si el módulo no carga, el POS sigue cobrando.
            reparto = None
            try:
                from ventas.services.reparto import reparto_efectivo_venta
                reparto = reparto_efectivo_venta(venta.pk)
                # idem_obj.commit guarda en un JSONField sin encoder: un Decimal
                # (o un NaN, que PostgreSQL rechaza) tronaría allá, ya fuera de este try.
                json.dumps(reparto, allow_nan=False)
            except Exception:
                logger.exception("reparto_efectivo_venta falló venta=%s", venta.pk)
                reparto = None

            # Lo que quedó de lo vendido, para que el POS actualice esas cards
            # aunque el websocket no llegue (Redis caído). Valores absolutos, igual
            # que el WS: si llegan los dos no se descuenta doble. Opcional, como
            # el reparto: si falla se omite y el cobro sigue "ok".
            stock = None
            try:
                ids = {int(i["producto_id"]) for i in carrito_real
                       if not i["es_servicio"] and i["producto_id"]}
                if ticket_cambio is not None:
                    # Lo que regresó también cambió de stock.
                    ids |= _productos_que_regresaron(venta)
                stock = _stock_por_producto(sucursal_id, ids)
                if stock is not None:
                    stock = {str(pid): s for pid, s in stock.items()}
            except Exception:
                logger.exception("stock tras la venta falló venta=%s", venta.pk)
                stock = None

            payload = {
                "status": "ok",
                "venta_id": venta.id,
                "total_venta": float(venta.total),
                "pagado_efectivo": float(pagado_efectivo),
                "pagado_tarjeta": float(pagado_tarjeta),
                "cambio": float(venta.cambio),
                "impresion_ok": False,
                "descuento": float(venta.descuento),
                "url_html": reverse("ventas:ticket_venta", args=[venta.id]),
                "url_pdf": reverse("ventas:ticket_venta_pdf", args=[venta.id]),
                "url_termico": reverse("ventas:ticket_venta_termico", args=[venta.id]),
                "ticket_texto": ticket_texto,
            }
            if reparto is not None:
                payload["reparto_efectivo"] = reparto
            if stock is not None:
                payload["stock"] = stock
            if ticket_cambio is not None:
                # Piezas de productos borrados que fueron a "Por revisar".
                payload["por_revisar"] = resultado["por_revisar"]
            return respond(payload)

        except ValueError as e:
            return respond({"status": "error", "message": str(e)}, status=400)

        except Exception as e:
            logger.error("Error en POSService.crear_venta: %s", e, exc_info=True)
            return respond({"status": "error", "message": "Error al procesar la venta."}, status=400)

    finally:
        cache.delete(lock_key)


# ============================================================
# Cambios con ticket y devolver dinero (solo dueñas)
# ============================================================

MSG_SOLO_DUENA = "Solo una dueña puede hacer cambios."


def _es_duena(request):
    empleado = getattr(request.user, "empleado", None)
    return empleado is not None and empleado.rol == "dueño"


def _errores(mensaje, status=400):
    return JsonResponse({"success": False, "errors": [mensaje]}, status=status)


def _productos_que_regresaron(venta):
    return {pid for pid in venta.detalles.filter(devuelve__isnull=False, producto__isnull=False)
            .values_list("producto_id", flat=True)}


@login_required
def ticket_para_devolver(request, venta_id):
    """Renglones del ticket con lo que queda por regresar (modal "Paga con ticket" / "Devolver dinero")."""
    if not _es_duena(request):
        return _errores(MSG_SOLO_DUENA, status=403)
    from ventas.services import devolucion_service
    try:
        datos = devolucion_service.consultar_ticket(venta_id)
    except devolucion_service.TicketNoEncontrado as e:
        return _errores(str(e), status=404)
    return JsonResponse({"success": True, **datos})


@login_required
@require_POST
def ticket_credito(request, venta_id):
    """Cuánto vale lo que regresa (solo calcula, no guarda nada)."""
    if not _es_duena(request):
        return _errores(MSG_SOLO_DUENA, status=403)
    from ventas.services import devolucion_service
    try:
        data = json.loads(request.body)
        renglones = data.get("renglones") if isinstance(data, dict) else None
    except Exception:
        return _errores("JSON inválido.")
    try:
        calculo = devolucion_service.calcular_credito(venta_id, renglones)
    except devolucion_service.TicketNoEncontrado as e:
        return _errores(str(e), status=404)
    except ValueError as e:
        return _errores(str(e))
    return JsonResponse({"success": True, "credito": float(calculo["credito"]),
                         "renglones": calculo["renglones"]})


@login_required
@require_POST
def devolver_dinero(request):
    """
    Devolver dinero de un ticket (caso raro: se cobró de más). Misma
    respuesta que procesar_venta (el POS enseña el mismo modal) + "por_revisar".
    Los errores traen las dos formas: status/message y success/errors.
    """
    empleado = request.user.empleado

    def error(mensaje, status=400):
        return {"status": "error", "message": mensaje, "success": False, "errors": [mensaje]}, status

    if empleado.rol != "dueño":
        payload, status = error(MSG_SOLO_DUENA, 403)
        return JsonResponse(payload, status=status)

    try:
        data = json.loads(request.body)
        if not isinstance(data, dict):
            raise ValueError
    except Exception:
        payload, status = error("JSON inválido.")
        return JsonResponse(payload, status=status)

    idem_key = data.get("idempotency_key")
    idem_obj = None
    if idem_key:
        idem_obj, cached = IdempotencyKey.claim(idem_key, "devolucion", empleado)
        if cached is not None:
            status = cached.pop("__status", 200)
            return JsonResponse(cached, status=status)

    def respond(payload, status=200):
        if idem_obj:
            if payload.get("status") == "ok":
                idem_obj.commit(payload, status_code=status)
            else:
                idem_obj.release()
        return JsonResponse(payload, status=status)

    # Mismo candado que procesar_venta: una operación de caja a la vez.
    lock_key = f"pos_lock_{empleado.id}"
    if cache.get(lock_key):
        return respond(*error("Venta en proceso, espera un momento.", 409))
    cache.set(lock_key, True, timeout=15)

    try:
        sucursal_id = request.session.get("sucursal_actual")
        caja_id = request.session.get("caja_actual")
        if not sucursal_id or not caja_id:
            return respond(*error("Debes autenticarte en una caja."))
        sucursal = Sucursal.objects.filter(id=sucursal_id).first()
        if sucursal is None:
            return respond(*error("Sucursal inválida."))
        if not Caja.objects.filter(id=caja_id, sucursal_id=sucursal_id).exists():
            return respond(*error("Caja no válida para esta sucursal.", 403))

        from ventas.services import devolucion_service
        try:
            resultado = devolucion_service.devolver_dinero(
                empleado, sucursal, caja_id, data.get("venta_id"), data.get("renglones"),
            )
        except devolucion_service.TicketNoEncontrado as e:
            return respond(*error(str(e), 404))
        except ValueError as e:
            return respond(*error(str(e)))
        except Exception as e:
            logger.error("Error en devolver_dinero: %s", e, exc_info=True)
            return respond(*error("No se pudo devolver el dinero."))

        venta = resultado["venta"]
        # Opcionales como en procesar_venta: si fallan, la devolución ya quedó.
        reparto = None
        try:
            from ventas.services.reparto import reparto_efectivo_venta
            reparto = reparto_efectivo_venta(venta.pk)
            json.dumps(reparto, allow_nan=False)
        except Exception:
            logger.exception("reparto_efectivo_venta falló venta=%s", venta.pk)
            reparto = None
        stock = None
        try:
            stock = _stock_por_producto(sucursal_id, _productos_que_regresaron(venta))
            if stock is not None:
                stock = {str(pid): s for pid, s in stock.items()}
        except Exception:
            logger.exception("stock tras la devolución falló venta=%s", venta.pk)
            stock = None

        payload = {
            "status": "ok",
            "success": True,
            "venta_id": venta.id,
            "total_venta": float(venta.total),
            "pagado_efectivo": 0.0,
            "pagado_tarjeta": 0.0,
            "cambio": float(venta.cambio),
            "impresion_ok": False,
            "descuento": 0.0,
            "url_html": reverse("ventas:ticket_venta", args=[venta.id]),
            "url_pdf": reverse("ventas:ticket_venta_pdf", args=[venta.id]),
            "url_termico": reverse("ventas:ticket_venta_termico", args=[venta.id]),
            "ticket_texto": resultado["ticket_texto"],
            "por_revisar": resultado["por_revisar"],
        }
        if reparto is not None:
            payload["reparto_efectivo"] = reparto
        if stock is not None:
            payload["stock"] = stock
        return respond(payload)
    finally:
        cache.delete(lock_key)


@login_required
@require_POST
def clip_de_la_venta(request):
    """
    Aviso del modal de cobro: en qué Clip se cobra la tarjeta de este
    carrito (clip_service: el de la que más vende o, si su cajita no alcanza,
    el de la responsable de servicios). Solo lee.
    """
    empleado = request.user.empleado
    if empleado.rol not in ["cajero", "dueno", "dueño"]:
        return JsonResponse({"status": "error", "message": "No tienes permiso"}, status=403)

    try:
        data = json.loads(request.body)
        carrito = data.get("carrito") or []
        caja_id = request.session.get("caja_actual")
        caja = (Caja.objects.select_related("sucursal__dueño_servicios__user")
                .filter(id=caja_id).first()) if caja_id else None
        from ventas.services.clip_service import opciones_de_clip
        clip = opciones_de_clip(carrito, caja)
    except Exception:
        logger.exception("clip_de_la_venta falló")
        return JsonResponse({"status": "error", "message": "No se pudo calcular el Clip."}, status=400)

    return JsonResponse({"status": "ok", "clip": clip})


@login_required
@require_POST
def set_dueno_servicios(request):
    empleado = request.user.empleado
    if empleado.rol != "dueño":
        return JsonResponse({"status": "error", "message": "Solo los dueños pueden cambiar esto."}, status=403)

    sucursal_id = request.session.get("sucursal_actual")
    if not sucursal_id:
        return JsonResponse({"status": "error", "message": "Sin sucursal activa."}, status=400)

    try:
        data = json.loads(request.body)
    except Exception:
        return JsonResponse({"status": "error", "message": "JSON inválido."}, status=400)

    dueno_id = data.get("dueno_id") or None

    try:
        sucursal = Sucursal.objects.get(id=sucursal_id)
    except Sucursal.DoesNotExist:
        return JsonResponse({"status": "error", "message": "Sucursal no encontrada."}, status=404)

    if dueno_id:
        try:
            nuevo_dueno = Empleado.objects.get(id=dueno_id, rol="dueño")
            sucursal.dueño_servicios = nuevo_dueno
        except Empleado.DoesNotExist:
            return JsonResponse({"status": "error", "message": "Dueño inválido."}, status=400)
    else:
        sucursal.dueño_servicios = None

    sucursal.save(update_fields=["dueño_servicios"])
    return JsonResponse({"status": "ok"})


@login_required
def stock_productos(request):
    """
    Devuelve el stock actualizado de todos los productos en la sucursal activa.
    Usado por el POS para refrescar las tarjetas sin recargar la página.
    """
    sucursal_id = request.session.get("sucursal_actual")
    if not sucursal_id:
        return JsonResponse({"error": "Sin sucursal"}, status=400)

    return JsonResponse(_stock_por_producto(sucursal_id) or {})


def _stock_por_producto(sucursal_id, producto_ids=None):
    """
    {producto_id: {"piso": n, "bodega": n}} en la sucursal; solo los
    producto_ids si se pasan (los que no tienen registro salen en 0).
    None si la sucursal no tiene piso.
    """
    ubs = {
        ub["tipo"]: ub["id"]
        for ub in Ubicacion.objects.filter(
            sucursal_id=sucursal_id, tipo__in=["piso", "bodega"]
        ).values("id", "tipo")
    }
    piso_id   = ubs.get("piso")
    bodega_id = ubs.get("bodega")

    if not piso_id:
        return None

    ub_ids = [x for x in [piso_id, bodega_id] if x]
    invs = Inventario.objects.filter(ubicacion_id__in=ub_ids)
    data = {}
    if producto_ids is not None:
        invs = invs.filter(producto_id__in=producto_ids)
        data = {pid: {"piso": 0, "bodega": 0} for pid in producto_ids}
    for inv in invs.values("producto_id", "ubicacion_id", "cantidad_actual"):
        pid = inv["producto_id"]
        if pid not in data:
            data[pid] = {"piso": 0, "bodega": 0}
        if inv["ubicacion_id"] == piso_id:
            data[pid]["piso"] = inv["cantidad_actual"]
        elif inv["ubicacion_id"] == bodega_id:
            data[pid]["bodega"] = inv["cantidad_actual"]

    return data


@login_required
def producto_card(request, producto_id):
    """
    Renderiza UNA card de producto para el Piso de la sucursal activa.
    El POS lo usa para insertar en vivo un producto que apareció en piso
    (nuevo, trasladado desde bodega, o restock de algo que se había agotado)
    sin recargar la página.

    Devuelve 204 si el producto no debe mostrarse (sin stock en piso o inactivo),
    lo que mantiene la misma regla que la carga inicial del POS.
    """
    # Mismo candado que pos_view: solo cajero/dueño operan el POS.
    empleado = getattr(request.user, "empleado", None)
    if empleado is None or empleado.rol not in ["cajero", "dueño"]:
        return HttpResponse(status=204)

    sucursal_id = request.session.get("sucursal_actual")
    if not sucursal_id:
        return HttpResponse(status=204)

    try:
        piso = Ubicacion.objects.get(sucursal_id=sucursal_id, tipo="piso")
    except Ubicacion.DoesNotExist:
        return HttpResponse(status=204)

    stock_piso = (
        Inventario.objects
        .filter(ubicacion=piso, producto_id=producto_id)
        .values_list("cantidad_actual", flat=True)
        .first()
    ) or 0

    # Misma regla que pos_view: solo se muestran productos con existencia en piso.
    if stock_piso <= 0:
        return HttpResponse(status=204)

    try:
        p = (
            Producto.objects
            .prefetch_related("valores_atributo__atributo", "presentaciones")
            .get(id=producto_id, activo=True)
        )
    except Producto.DoesNotExist:
        return HttpResponse(status=204)

    ubicacion_bodega = Ubicacion.objects.filter(
        sucursal_id=sucursal_id, tipo="bodega"
    ).first()
    stock_bodega = 0
    if ubicacion_bodega:
        stock_bodega = (
            Inventario.objects
            .filter(ubicacion=ubicacion_bodega, producto_id=producto_id)
            .values_list("cantidad_actual", flat=True)
            .first()
        ) or 0

    p.stock_piso = stock_piso
    p.stock_bodega = stock_bodega
    p.atributos_json = json.dumps(
        {va.atributo.nombre: va.valor for va in p.valores_atributo.all()},
        cls=DjangoJSONEncoder,
    )
    p.presentaciones_json = _presentaciones_json(p)

    return render(request, "ventas/_producto_card.html", {"p": p})


@login_required
def existencias_producto(request, producto_id):
    """
    Piezas del producto en Piso, Bodega y en las demás ubicaciones, en vivo.
    El POS lo pide cuando a la cuenta ya no le alcanza (ver traer_piezas.js).
    """
    empleado = getattr(request.user, "empleado", None)
    if empleado is None or empleado.rol not in ["cajero", "dueño"]:
        return JsonResponse({"error": "No tienes permiso."}, status=403)

    sucursal_id = request.session.get("sucursal_actual")
    if not sucursal_id:
        return JsonResponse({"error": "Entra a una caja para usar el POS."}, status=400)

    from ventas.services.existencias_service import SinPiso, existencias_para_pos
    try:
        return JsonResponse(existencias_para_pos(producto_id, sucursal_id))
    except Producto.DoesNotExist:
        return JsonResponse({"error": "Ese producto ya no existe o está desactivado."}, status=404)
    except SinPiso:
        return JsonResponse({"error": "La sucursal no tiene Piso configurado."}, status=400)


def _presentaciones_json(producto):
    """Precios por cantidad del producto para data-presentaciones de la card ("[]" si no tiene)."""
    return json.dumps(presentacion_service.de_producto(producto))
