from django.contrib import messages
from django.contrib.auth import logout
from django.http import JsonResponse
from django.shortcuts import redirect
from django.utils import timezone

from sucursales.models import Sucursal, Caja

MENSAJE_DIA_TERMINADO = "Se terminó el día. Vuelve a entrar con tu cuenta."


class SucursalMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):

        request.sucursal_actual = None
        request.caja_actual = None

        sucursal_id = request.session.get("sucursal_actual")
        caja_id = request.session.get("caja_actual")

        # -------------------------
        # SESIÓN DE CAJA: dura solo el día en que se entró
        # -------------------------
        # Si el POS se quedaba abierto, al día siguiente se seguía cobrando
        # con la cuenta de quien entró ayer (la sesión dura 2 semanas) y el
        # corte de ayer no se hacía. Ahora, al cambiar el día, se cierra la
        # sesión y cada quien entra con su cuenta.
        if caja_id and request.user.is_authenticated:
            hoy = timezone.localtime(timezone.now()).date().isoformat()
            dia = request.session.get("caja_dia")
            if dia is None:
                # Sesiones de antes de este cambio: cuentan desde hoy.
                request.session["caja_dia"] = hoy
            elif dia != hoy:
                logout(request)
                return self._dia_terminado(request)

        # -------------------------
        # SUCURSAL
        # -------------------------
        if sucursal_id:
            suc = Sucursal.objects.filter(id=sucursal_id).first()
            if suc:
                request.sucursal_actual = suc
            else:
                request.session.pop("sucursal_actual", None)

        # -------------------------
        # CAJA
        # -------------------------
        if caja_id:
            caja = Caja.objects.filter(id=caja_id).first()
            if caja:
                request.caja_actual = caja
            else:
                request.session.pop("caja_actual", None)

        return self.get_response(request)

    @staticmethod
    def _dia_terminado(request):
        # El POS y los dashboards piden datos con fetch: les va JSON con el
        # mensaje (pago.js lo enseña al cobrar). Una página normal va al login.
        acepta = request.headers.get("Accept", "")
        es_fetch = (
            request.method != "GET"
            or "application/json" in acepta
            or "text/html" not in acepta
        )
        if es_fetch:
            return JsonResponse({"status": "error", "message": MENSAJE_DIA_TERMINADO}, status=401)
        messages.info(request, MENSAJE_DIA_TERMINADO)
        return redirect("tienda_temp:login")
