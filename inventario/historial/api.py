"""
HTTP delgado del historial: lee la petición, llama al caso de uso y devuelve
JSON. Lo ve cualquiera con sesión (el detalle del producto es para todos los
roles).

GET /inventario/api/historial/<producto_id>/
  clase    transferencia | venta | entrada | correccion   (sin ella: todas)
  antes    id del último evento que ya se ve (para "Ver más")
  limite   cuántos (default 20, máximo 100)
"""
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.utils.timezone import localtime
from django.views.decorators.http import require_GET

from inventario.historial.domain.errores import ProductoNoExiste
from inventario.historial.infrastructure import contenedor


def _evento_json(e):
    return {
        "id": e.id,
        "fecha": localtime(e.fecha).isoformat(),
        "clase": e.clase.value,
        "etiqueta": e.etiqueta,
        "texto": e.texto,
        "cantidad": e.cantidad,
        "quien": e.quien,
        "saldos": [
            {"lugar": s.lugar.nombre, "antes": s.antes, "despues": s.despues}
            for s in e.saldos
        ],
    }


@login_required
@require_GET
def api_historial_producto(request, producto_id):
    g = request.GET
    try:
        pagina = contenedor.ver_historial()(
            producto_id,
            clase=g.get("clase"),
            antes=g.get("antes"),
            limite=g.get("limite"),
        )
    except ProductoNoExiste as e:
        return JsonResponse({"error": str(e)}, status=404)

    return JsonResponse({
        "eventos": [_evento_json(e) for e in pagina.eventos],
        "total": pagina.total,
        "hay_mas": pagina.hay_mas,
        "siguiente": pagina.eventos[-1].id if pagina.eventos else None,
        "completo": pagina.completo,
        "conteos": pagina.conteos,
        "clase": pagina.clase.value if pagina.clase else "",
    })
