from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.forms import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from inventario.forms import AgregarInventarioForm, AjusteInventarioForm, TransferenciaInventarioForm
from inventario.services.inventario_service import InventarioService
from inventario.templatetags.cloudinary_helpers import foto_mini
from inventario.models import MovimientoInventario, Producto, Inventario, SolicitudAjuste, TransferenciaInventario, Ubicacion
from django.http import JsonResponse
from django.db.models import Count, Sum
from django.db.models.functions import ExtractHour, ExtractIsoWeekDay
from django.utils.timezone import now
from datetime import datetime, time, timedelta
import json
from inventario.services.correo import enviar_correo
from django.urls import reverse
from inventario.utils import color_from_name
from main import settings
from ventas.models import IdempotencyKey, Venta


DIAS_SEMANA = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]


def _hora_12(h):
    """18 → '6 pm', 0 → '12 am'."""
    return f"{(h % 12) or 12} {'am' if h < 12 else 'pm'}"


@login_required
def dashboard_inventario(request):
 
    # KPI 1 — Total productos activos
    productos_total = Producto.objects.filter(activo=True).count()
 
    # KPI 2 — Productos distintos por ubicación
    kpis_ubicaciones = []
    ubicaciones = Ubicacion.objects.filter(activa=True).select_related("sucursal").order_by("nombre")
 
    for u in ubicaciones:
        u.color = color_from_name(u.nombre)  # igual que el context processor
        count = (
            Inventario.objects
            .filter(ubicacion=u, cantidad_actual__gt=0)
            .values("producto")
            .distinct()
            .count()
        )
        kpis_ubicaciones.append({
            "ubicacion": u,
            "productos_count": count,
        })
 
    # Horas y días pico — sale SOLO de los tickets del POS (cada venta queda
    # con fecha y hora), no de los conteos de inventario, que no son
    # confiables. Ventana: las 4 semanas completas antes de hoy, así cada día
    # de la semana entra exactamente 4 veces y se comparan parejo (hoy va a
    # medias, por eso no entra).
    # Solo número de ventas, NUNCA montos: esta página la ve cualquier
    # empleado y el dinero es de los dueños.
    tz     = timezone.get_current_timezone()
    fin    = datetime.combine(timezone.localdate(), time.min, tzinfo=tz)
    inicio = fin - timedelta(days=28)
    ventas_ventana = Venta.objects.filter(fecha__gte=inicio, fecha__lt=fin)

    por_hora = {
        r["h"]: r
        for r in ventas_ventana
        .annotate(h=ExtractHour("fecha"))
        .values("h")
        .annotate(tickets=Count("id"))
        .order_by("h")
    }
    por_dia = {
        r["d"]: r
        for r in ventas_ventana
        .annotate(d=ExtractIsoWeekDay("fecha"))   # 1 = lunes … 7 = domingo
        .values("d")
        .annotate(tickets=Count("id"))
        .order_by("d")
    }

    # Horas: de la primera a la última con ventas, rellenando con 0 las de en
    # medio para que el eje no se salte horas.
    picos_horas = [
        {
            "label":   _hora_12(h),
            "titulo":  f"{_hora_12(h)} a {_hora_12((h + 1) % 24)}",
            "tickets": por_hora.get(h, {}).get("tickets", 0),
        }
        for h in (range(min(por_hora), max(por_hora) + 1) if por_hora else [])
    ]
    picos_dias = [
        {
            "label":   nombre,
            "titulo":  nombre,
            "tickets": por_dia.get(i, {}).get("tickets", 0),
        }
        for i, nombre in enumerate(DIAS_SEMANA, start=1)
    ]

    picos_tickets = sum(d["tickets"] for d in picos_dias)
    hora_fuerte = dia_fuerte = None
    if picos_tickets:
        h = max(picos_horas, key=lambda x: x["tickets"])
        hora_fuerte = {"rango": h["titulo"], "tickets": h["tickets"]}
        d = max(picos_dias, key=lambda x: x["tickets"])
        dia_fuerte = {"nombre": d["label"], "tickets": d["tickets"], "promedio": round(d["tickets"] / 4)}

    # Más vendidos
    mas_vendidos = (
        MovimientoInventario.objects
        .filter(tipo="salida", motivo="venta")
        .values("producto__nombre")
        .annotate(total=Sum("cantidad"))
        .order_by("-total")[:10]
    )

    context = {
        "productos_total":       Producto.objects.filter(activo=True).count(),
        "kpis_ubicaciones":      kpis_ubicaciones,
        "picos_horas":           picos_horas,
        "picos_dias":            picos_dias,
        "picos_tickets":         picos_tickets,
        "picos_desde":           inicio.date(),
        "picos_hasta":           (fin - timedelta(days=1)).date(),
        "hora_fuerte":           hora_fuerte,
        "dia_fuerte":            dia_fuerte,
        "mas_vendidos":          mas_vendidos,
        "ahora":                 now(),
    }
 
    return render(request, "inventario/dashboard_inventario.html", context)


#-----VISTAS PARA MANEJAR EL INVENTARIO--------#

@login_required
def agregar_inventario(request, producto_id, ubicacion_id):
    from urllib.parse import quote
    is_ajax = request.headers.get("X-Requested-With") == "XMLHttpRequest"

    def fallback_redirect(toast_msg=None, error=False):
        """Para POST nativo (formulario tradicional), volver a la página
        del producto/ubicación en lugar de devolver JSON crudo al navegador.
        Pasa toast_msg como query param para que el JS lo muestre como
        badge sobre la card específica (mostrarToastEnCard)."""
        if error and toast_msg:
            messages.error(request, toast_msg)
        url = reverse("inventario:productos_por_ubicacion", kwargs={"ubicacion_id": ubicacion_id})
        sep = "&" if "?" in url else "?"
        redirect_url = f"{url}{sep}highlight={producto_id}&new=1"
        if toast_msg and not error:
            redirect_url += f"&toast={quote(toast_msg)}"
        return redirect(redirect_url)

    if request.method != "POST":
        if is_ajax:
            return JsonResponse(
                {"success": False, "errors": ["Método no permitido"]},
                status=405
            )
        return fallback_redirect("Método no permitido.", error=True)

    # ============================
    # IDEMPOTENCY: claim del token antes de procesar
    # ============================
    idem_obj = None
    if is_ajax:
        idem_key = request.POST.get("idempotency_key")
        empleado_idem = getattr(request.user, "empleado", None)
        idem_obj, cached = IdempotencyKey.claim(idem_key, "agregar_inventario", empleado_idem)
        if cached is not None:
            status = cached.pop("__status", 200)
            return JsonResponse(cached, status=status)

    def respond_ajax(data, status=200):
        if idem_obj:
            if data.get("success"):
                idem_obj.commit(data, status_code=status)
            else:
                idem_obj.release()
        return JsonResponse(data, status=status)

    producto = get_object_or_404(Producto, id=producto_id)
    ubicacion = get_object_or_404(Ubicacion, id=ubicacion_id)

    inventario, _ = Inventario.objects.get_or_create(
        producto=producto,
        ubicacion=ubicacion,
        defaults={"cantidad_actual": 0}
    )

    # VALIDAR FORM
    # El template envía el campo como "cantidad_inicial", se pasa al form como "cantidad"
    post_data = request.POST.copy()
    if "cantidad_inicial" in post_data and "cantidad" not in post_data:
        post_data["cantidad"] = post_data["cantidad_inicial"]

    form = AgregarInventarioForm(post_data)

    if not form.is_valid():
        errs = sum(form.errors.values(), [])
        if is_ajax:
            return respond_ajax({"success": False, "errors": errs})
        return fallback_redirect(" ".join(errs) or "Datos inválidos.", error=True)

    cantidad = form.cleaned_data["cantidad"]
    empleado = getattr(request.user, "empleado", None)

    try:
        InventarioService.entrada(
            producto=producto,
            cantidad=cantidad,
            destino=ubicacion,
            empleado=empleado,
            motivo="reabastecimiento"
        )
    except ValidationError as e:
        if is_ajax:
            return respond_ajax({"success": False, "errors": e.messages})
        return fallback_redirect(" ".join(e.messages), error=True)

    inventario.refresh_from_db()

    if is_ajax:
        return respond_ajax({
            "success": True,
            "cantidad_actual": inventario.cantidad_actual,
        })

    return fallback_redirect(
        f"Se agregaron {cantidad} piezas. Total: {inventario.cantidad_actual}.",
    )


def puede_transferir(empleado, origen: Ubicacion, destino: Ubicacion):
    rol = empleado.rol.lower()

    # 1. Dueño, cajero y almacenista → acceso total
    if rol in ["dueño", "dueno", "cajero", "almacenista"]:
        return "transferencia_total"

    # 2. Ayudante general → solo dentro de la misma sucursal
    if rol == "ayudante":
        # misma sucursal
        if origen.sucursal_id and destino.sucursal_id:
            if origen.sucursal_id == destino.sucursal_id:
                return "transferencia_misma_sucursal"

        # NO puede transferir entre sucursales
        # NO puede transferir desde sucursal → almacén
        # NO puede transferir desde almacén → sucursal
        # NO puede hacer ajustes negativos directos
        return "prohibido"

    # 3. Cualquier otro rol desconocido → prohibido
    return "prohibido"






@login_required
def transferir_inventario(request):
    if request.method != "POST":
        return JsonResponse({"success": False, "errors": ["Método no permitido"]}, status=405)

    producto_id = request.POST.get("producto_id")
    origen_id = request.POST.get("origen_id")
    destino_id = request.POST.get("destino")
    cantidad = request.POST.get("cantidad")

    if not all([producto_id, origen_id, destino_id, cantidad]):
        return JsonResponse({"success": False, "errors": ["Datos incompletos"]})

    producto = get_object_or_404(Producto, id=producto_id)
    origen = get_object_or_404(Ubicacion, id=origen_id)
    destino = get_object_or_404(Ubicacion, id=destino_id)

    form = TransferenciaInventarioForm(
        request.POST,
        producto=producto,
        origen=origen
    )

    form.instance.producto = producto
    form.instance.origen = origen
    form.instance.destino = destino

    if not form.is_valid():
        return JsonResponse({"success": False, "errors": sum(form.errors.values(), [])})

    cantidad = form.cleaned_data["cantidad"]
    empleado = getattr(request.user, "empleado", None)

    # ⭐ VALIDAR PERMISOS
    permiso = puede_transferir(empleado, origen, destino)

    if permiso == "prohibido":
        return JsonResponse({
            "success": False,
            "errors": ["No tienes permiso para transferir entre estas ubicaciones."]
        })

    # ⭐ TRANSFERENCIA NORMAL (dueño, cajero, almacenista o misma sucursal)
    try:
        resultado = InventarioService.transferencia(
            producto=producto,
            cantidad=cantidad,
            origen=origen,
            destino=destino,
            empleado=empleado
        )
    except ValidationError as e:
        return JsonResponse({"success": False, "errors": e.messages})

    return JsonResponse({
        "success": True,
        "mensaje": f"Transferidos {cantidad} de {producto.nombre} hacia {destino.nombre}.",
        "cantidad_transferida": int(cantidad),
        "destino_nombre": destino.nombre,
        "origen_nombre": origen.nombre,
        **resultado
    })




@login_required
def ajustar_inventario(request, producto_id, ubicacion_id):
    if request.method != "POST":
        return JsonResponse(
            {"success": False, "errors": ["Método no permitido"]},
            status=405
        )

    producto = get_object_or_404(Producto, id=producto_id)
    ubicacion = get_object_or_404(Ubicacion, id=ubicacion_id)

    inventario = get_object_or_404(
        Inventario,
        producto=producto,
        ubicacion=ubicacion
    )

    form = AjusteInventarioForm(request.POST)
    if not form.is_valid():
        return JsonResponse({
            "success": False,
            "errors": sum(form.errors.values(), [])
        })

    cantidad = form.cleaned_data["cantidad"]
    motivo = form.cleaned_data["motivo"]
    empleado = getattr(request.user, "empleado", None)

    cantidad_actual = inventario.cantidad_actual

    # ⭐ Si es dueño → ajuste directo SIEMPRE
    if empleado and empleado.rol == "dueño":
        inv = InventarioService.ajuste(
            producto=producto,
            nueva_cantidad=cantidad,
            ubicacion=ubicacion,
            empleado=empleado,
            motivo=motivo
        )

        return JsonResponse({
            "success": True,
            "producto_id": producto.id,
            "ubicacion_id": ubicacion.id,
            "cantidad_actual": inv.cantidad_actual,
            "ajuste_directo": True
        })

    # ⭐ Si NO es dueño:
    # Si la cantidad nueva es MAYOR O IGUAL → ajuste directo (no molestar al dueño)
    if cantidad >= cantidad_actual:
        inv = InventarioService.ajuste(
            producto=producto,
            nueva_cantidad=cantidad,
            ubicacion=ubicacion,
            empleado=empleado,
            motivo=motivo
        )

        return JsonResponse({
            "success": True,
            "producto_id": producto.id,
            "ubicacion_id": ubicacion.id,
            "cantidad_actual": inv.cantidad_actual,
            "ajuste_directo": True
        })

    # ⭐ Si la cantidad nueva es MENOR → solicitud al dueño
    dueno = producto.dueño
    email_dueno = getattr(getattr(dueno, "user", None), "email", None)

    if not email_dueno:
        return JsonResponse({
            "success": False,
            "errors": ["El dueño del producto no tiene correo registrado."]
        })

    solicitud = SolicitudAjuste.objects.create(
        producto=producto,
        ubicacion=ubicacion,
        usuario=empleado.user,
        cantidad=cantidad,
        motivo=motivo,
    )

    url_aprobar = request.build_absolute_uri(
        reverse("inventario:aprobar_solicitud", args=[solicitud.id])
    )

    url_rechazar = request.build_absolute_uri(
        reverse("inventario:rechazar_solicitud", args=[solicitud.id])
    )

    mensaje = (
        f"El empleado {empleado.user.username} solicita ajustar el inventario.\n\n"
        f"Producto: {producto.nombre}\n"
        f"Ubicación: {ubicacion.nombre}\n"
        f"Nueva cantidad solicitada: {cantidad}\n"
        f"Motivo: {motivo}\n\n"
        f"Aprobar solicitud:\n{url_aprobar}\n\n"
        f"Rechazar solicitud:\n{url_rechazar}\n"
    )

    enviar_correo("Solicitud de ajuste de inventario", mensaje, email_dueno)

    return JsonResponse({
        "success": True,
        "solicitud": True,
        "mensaje": f"Solicitud enviada al dueño ({email_dueno})."
    })
    
    
    


#vista que aprueba la solicitudAjuste desde el link del correo.
@login_required
def aprobar_solicitud(request, solicitud_id):
    solicitud = get_object_or_404(SolicitudAjuste, id=solicitud_id)

    if request.user != solicitud.producto.dueño.user:
        return render(request, "inventario/solicitudajuste/error_permiso.html")

    if solicitud.estado != "pendiente":
        return render(request, "inventario/solicitudajuste/error_procesada.html")

    try:
        InventarioService.aplicar_ajuste(solicitud, request.user.empleado)
    except ValidationError as e:
        messages.error(request, " ".join(e.messages))
        return redirect("inventario:solicitudes_pendientes")

    solicitud.estado = "aprobado"
    solicitud.fecha_respuesta = timezone.now()
    solicitud.save()

    return render(request, "inventario/solicitudajuste/solicitud_aprobada.html")
    
    
    
#vista que rechaza la solicitudAjuste desde el link del correo.
@login_required
def rechazar_solicitud(request, solicitud_id):
    solicitud = get_object_or_404(SolicitudAjuste, id=solicitud_id)

    if request.user != solicitud.producto.dueño.user:
        return render(request, "inventario/solicitudajuste/error_permiso.html", {
            "mensaje": "No tienes permiso para rechazar esta solicitud."
        })

    if solicitud.estado != "pendiente":
        return render(request, "inventario/solicitudajuste/error_procesada.html", {
            "mensaje": "Esta solicitud ya fue procesada anteriormente."
        })

    solicitud.estado = "rechazado"
    solicitud.fecha_respuesta = timezone.now()
    solicitud.save()

    return render(request, "inventario/solicitudajuste/solicitud_rechazada.html", {
        "solicitud": solicitud
    })
    
@login_required
def aprobar_solicitud_panel(request, solicitud_id):
    empleado = getattr(request.user, "empleado", None)
    if not empleado or empleado.rol != "dueño":
        return render(request, "inventario/solicitudajuste/error_permiso.html")

    solicitud = get_object_or_404(SolicitudAjuste, id=solicitud_id)

    if solicitud.estado != "pendiente":
        messages.error(request, "Esta solicitud ya fue procesada.")
        return redirect("inventario:solicitudes_pendientes")

    try:
        InventarioService.aplicar_ajuste(solicitud, empleado)
    except ValidationError as e:
        messages.error(request, " ".join(e.messages))
        return redirect("inventario:solicitudes_pendientes")

    solicitud.estado = "aprobado"
    solicitud.fecha_respuesta = timezone.now()
    solicitud.aprobado_por = empleado
    solicitud.save()

    messages.success(request, "Solicitud aprobada y ajuste aplicado correctamente.")
    return redirect("inventario:solicitudes_pendientes")


@login_required
def rechazar_solicitud_panel(request, solicitud_id):
    empleado = getattr(request.user, "empleado", None)
    if not empleado or empleado.rol != "dueño":
        return render(request, "inventario/solicitudajuste/error_permiso.html")

    solicitud = get_object_or_404(SolicitudAjuste, id=solicitud_id)

    if solicitud.estado != "pendiente":
        messages.error(request, "Esta solicitud ya fue procesada.")
        return redirect("inventario:solicitudes_pendientes")

    solicitud.estado = "rechazado"
    solicitud.fecha_respuesta = timezone.now()
    solicitud.aprobado_por = empleado
    solicitud.save()

    messages.success(request, "Solicitud rechazada correctamente.")
    return redirect("inventario:solicitudes_pendientes")


#opcion en el navbar para ver las solicitudes pendientes de empleados 
@login_required
def mis_solicitudes(request):
    solicitudes = SolicitudAjuste.objects.filter(usuario=request.user).order_by("-fecha_solicitud")

    return render(request, "inventario/mis_solicitudes.html", {
        "solicitudes": solicitudes
    })
    
#solicitudes pendientes para el dueño, donde podra aceptar o rechazar la solicitud.
@login_required
def solicitudes_pendientes(request):
    empleado = getattr(request.user, "empleado", None)

    # Solo dueños pueden ver solicitudes pendientes
    if not empleado or empleado.rol != "dueño":
        return render(request, "inventario/solicitudajuste/error_permiso.html")

    solicitudes = SolicitudAjuste.objects.filter(
        producto__dueño=request.user.empleado,
        estado="pendiente"
    ).order_by("-fecha_solicitud")

    # Preparamos datos completos para el template
    solicitudes_data = []

    for s in solicitudes:
        inventario = Inventario.objects.filter(
            producto=s.producto,
            ubicacion=s.ubicacion
        ).first()

        # Si el inventario se eliminó de esa ubicación después de la solicitud,
        # se muestra marcada y solo se puede rechazar (aprobar no tiene sobre qué aplicar)
        if not inventario:
            solicitudes_data.append({
                "solicitud": s,
                "inventario_eliminado": True,
            })
            continue

        solicitudes_data.append({
            "solicitud": s,
            "inventario_eliminado": False,
            "cantidad_actual": inventario.cantidad_actual,
            "delta": inventario.cantidad_actual - s.cantidad,
        })

    return render(request, "inventario/solicitudes_pendientes.html", {
        "solicitudes": solicitudes_data
    })

#vistas para la transferencia multiple de inventario

@login_required
def buscar_producto_en_ubicacion(request):
    q = request.GET.get("q", "").strip()
    ubicacion_id = request.GET.get("ubicacion")

    if not q or not ubicacion_id:
        return JsonResponse({"resultados": []})

    inventarios = (
        Inventario.objects
        .filter(
            ubicacion_id=ubicacion_id,
            producto__nombre__icontains=q
        )
        .select_related("producto")
        .order_by("producto__nombre")
    )

    resultados = [
        {
            "id": inv.producto.id,
            "nombre": inv.producto.nombre,
            "cantidad_actual": inv.cantidad_actual,
            # orden.js la pinta en un cuadro de 48 px (w-12 h-12).
            # Antes se mandaba el original de ~2.5 MB para eso.
            "foto_url": foto_mini(inv.producto.foto_url) or None,
            "codigo_barras": inv.producto.codigo_barras or "",
        }
        for inv in inventarios
    ]

    return JsonResponse({"resultados": resultados})


@login_required
def transferencia_multiple(request, ubicacion_origen_id):
    if request.method != "POST":
        return JsonResponse({"success": False, "errors": ["Método no permitido."]}, status=405)

    origen = get_object_or_404(Ubicacion, id=ubicacion_origen_id)
    empleado = getattr(request.user, "empleado", None)

    try:
        data = json.loads(request.body)
    except:
        return JsonResponse({"success": False, "errors": ["Formato JSON inválido."]})

    destino_id = data.get("destino_id")
    if not destino_id:
        return JsonResponse({"success": False, "errors": ["Debes seleccionar una ubicación destino."]})

    destino = get_object_or_404(Ubicacion, id=destino_id)

    productos_raw = data.get("productos", [])
    if not productos_raw:
        return JsonResponse({"success": False, "errors": ["No se enviaron productos para transferir."]})

    # Convertir a objetos reales
    productos = []
    for item in productos_raw:
        producto = get_object_or_404(Producto, id=item["id"])
        cantidad = int(item["cantidad"])
        productos.append({"producto": producto, "cantidad": cantidad})

    try:
        resultados = InventarioService.transferencia_multiple(
            origen=origen,
            destino=destino,
            productos=productos,
            empleado=empleado
        )
    except ValidationError as e:
        return JsonResponse({"success": False, "errors": e.messages})

    return JsonResponse({
        "success": True,
        "mensaje": "Redistribución completada correctamente.",
        "resultados": resultados
    })
        
    
#Ajax para el formulario de nevo producto.    
#Existe este producto en la base de datos?, existe inventario de este producto en esta ubicacion?
@login_required
def verificar_estado_producto(request):
    producto_id = request.GET.get('producto')
    ubicacion_id = request.GET.get('ubicacion')

    producto_existe = Producto.objects.filter(id=producto_id).exists()

    inventario_existe = False
    if producto_existe and ubicacion_id:
        inventario_existe = Inventario.objects.filter(
            producto_id=producto_id,
            ubicacion_id=ubicacion_id
        ).exists()

    return JsonResponse({
        'producto_existe': producto_existe,
        'inventario_existe': inventario_existe
    })
    
@login_required
def eliminar_inventario_ubicacion(request, producto_id, ubicacion_id):
    if request.method != "DELETE":
        return JsonResponse(
            {"success": False, "errors": ["Método no permitido"]},
            status=405
        )

    inventario = Inventario.objects.filter(
        producto_id=producto_id,
        ubicacion_id=ubicacion_id
    ).first()

    if not inventario:
        return JsonResponse({
            "success": False,
            "errors": ["No existe inventario en esta ubicación."]
        })

    # No borrar mientras haya solicitudes de ajuste esperando al dueño:
    # quedarían huérfanas y romperían su panel de pendientes
    pendientes = SolicitudAjuste.objects.filter(
        producto_id=producto_id,
        ubicacion_id=ubicacion_id,
        estado="pendiente"
    ).count()

    if pendientes:
        return JsonResponse({
            "success": False,
            "errors": [
                f"Este producto tiene solicitudes de ajuste pendientes en esta ubicación ({pendientes}). "
                "El dueño debe aprobarlas o rechazarlas antes de eliminar el inventario."
            ]
        })

    # Si todavía tenía piezas, se deja constancia en el historial del producto
    # (si no, esas piezas desaparecerían sin rastro y el historial no cuadraría).
    with transaction.atomic():
        inventario = Inventario.objects.select_for_update().filter(pk=inventario.pk).first()
        if inventario is None:
            return JsonResponse({"success": True})
        if inventario.cantidad_actual > 0:
            MovimientoInventario.objects.create(
                producto_id=producto_id,
                tipo="salida",
                motivo="correccion",
                cantidad=inventario.cantidad_actual,
                origen_id=ubicacion_id,
                realizado_por=getattr(request.user, "empleado", None),
            )
        inventario.delete()

    return JsonResponse({"success": True})

#sirve para decir cuantas ubicaciones tienen inventario, cuales, cuanto hay para saber que modal abrir
@login_required
def ubicaciones_del_producto(request, producto_id):
    inventarios = (
        Inventario.objects
        .filter(producto_id=producto_id, cantidad_actual__gt=0)
        .select_related("ubicacion")
    )

    ubicaciones = [
        {
            "id": inv.ubicacion.id,
            "nombre": inv.ubicacion.nombre,
            "cantidad": inv.cantidad_actual,
        }
        for inv in inventarios
    ]

    return JsonResponse({
        "total": len(ubicaciones),
        "ubicaciones": ubicaciones
    })