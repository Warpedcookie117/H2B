"""
HTTP delgado de mercancía parada: lee la petición, llama al caso de uso y
devuelve JSON. Ninguna regla vive aquí.

GET /inventario/api/mercancia-parada/
  desde, hasta   AAAA-MM-DD, ambas inclusive (sin ellas: últimos 30 días)
  alcance        tienda | mios                (default tienda)
  nuevos         1 = incluir productos nuevos (default no)
  limite         cuántos productos           (default 20)
  categoria, subcategoria, atributo + valor   tipo de producto (ids; opcionales)
  modo           solo | esconder              (default solo)

GET /inventario/api/mercancia-parada/categorias/
GET /inventario/api/mercancia-parada/atributos/?subcategoria=ID
  Lo que se puede elegir en el filtro por tipo de producto.
"""
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.urls import reverse
from django.utils.timezone import localtime, now
from django.views.decorators.http import require_GET

from inventario.mercancia_parada.domain.errores import PeriodoInvalido, SinPermiso
from inventario.mercancia_parada.domain.permisos import Actor
from inventario.mercancia_parada.domain.tipo_producto import TipoProducto
from inventario.mercancia_parada.infrastructure import contenedor


def _actor(request):
    emp = getattr(request.user, "empleado", None)
    return Actor(id=emp.id, rol=emp.rol) if emp else None


def _iso(valor):
    return localtime(valor).isoformat() if valor else None


def _producto_json(p, hoy):
    return {
        "id": p.id,
        "nombre": p.nombre,
        "codigo_barras": p.codigo_barras,
        "categoria": p.categoria,
        "duena": p.duena,
        "foto": p.foto,
        "foto_mini": p.foto_mini,
        "piezas": p.piezas,
        "fecha_registro": _iso(p.fecha_registro),
        "dias_registrado": p.dias_registrado(hoy),
        "ultima_venta": _iso(p.ultima_venta),
        "url": reverse("inventario:detalle_producto", args=[p.id]),
        "existencias": [
            {"ubicacion_id": e.ubicacion_id, "ubicacion": e.ubicacion_nombre, "tipo": e.tipo, "piezas": e.piezas}
            for e in p.existencias
        ],
    }


@login_required
@require_GET
def api_mercancia_parada(request):
    hoy = localtime(now()).date()
    g = request.GET
    try:
        r = contenedor.listar_mercancia_parada()(
            actor=_actor(request),
            hoy=hoy,
            desde=g.get("desde"),
            hasta=g.get("hasta"),
            alcance=g.get("alcance"),
            incluir_nuevos=g.get("nuevos") == "1",
            limite=g.get("limite"),
            tipo=TipoProducto.desde_texto(
                categoria=g.get("categoria"),
                subcategoria=g.get("subcategoria"),
                atributo=g.get("atributo"),
                valor=g.get("valor"),
                modo=g.get("modo"),
            ),
        )
    except SinPermiso as e:
        return JsonResponse({"error": str(e)}, status=403)
    except PeriodoInvalido as e:
        return JsonResponse({"error": str(e)}, status=400)

    return JsonResponse({
        "productos": [_producto_json(p, hoy) for p in r.pagina.productos],
        "total_productos": r.pagina.total_productos,
        "total_piezas": r.pagina.total_piezas,
        "desde": r.periodo.desde.isoformat(),
        "hasta": r.periodo.hasta.isoformat(),
        "hoy": r.hoy.isoformat(),
        "alcance": r.alcance.value,
        "incluir_nuevos": r.incluir_nuevos,
        "limite": r.limite,
        "ubicaciones": [{"id": u.id, "nombre": u.nombre, "tipo": u.tipo} for u in r.ubicaciones],
        "tipo": {
            "categoria": r.tipo.categoria_id,
            "subcategoria": r.tipo.subcategoria_id,
            "atributo": r.tipo.atributo_id,
            "valor": r.tipo.valor,
            "modo": r.tipo.modo.value,
        },
    })


@login_required
@require_GET
def api_mercancia_parada_categorias(request):
    try:
        categorias = contenedor.listar_categorias()(_actor(request))
    except SinPermiso as e:
        return JsonResponse({"error": str(e)}, status=403)
    return JsonResponse({
        "categorias": [
            {
                "id": c.id,
                "nombre": c.nombre,
                "subcategorias": [{"id": s.id, "nombre": s.nombre} for s in c.subcategorias],
            }
            for c in categorias
        ],
    })


@login_required
@require_GET
def api_mercancia_parada_atributos(request):
    try:
        atributos = contenedor.listar_atributos()(_actor(request), request.GET.get("subcategoria"))
    except SinPermiso as e:
        return JsonResponse({"error": str(e)}, status=403)
    return JsonResponse({
        "atributos": [{"id": a.id, "nombre": a.nombre, "valores": list(a.valores)} for a in atributos],
    })
