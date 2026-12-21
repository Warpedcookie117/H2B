"""Producto sin registro (cobro rápido): se escoge de quién es y el dinero va a ella."""
import json
from decimal import Decimal

from django.urls import reverse
from django.utils import timezone

from ventas.models import Venta
from ventas.services import devolucion_service
from ventas.services.clip_service import opciones_de_clip
from ventas.services.corte_service import resumen_ventas_dueno_por_caja
from ventas.services.reparto import desglose_por_dueno, ventas_para_desglose
from ventas.tests.base import D, VentasBaseTestCase, crear_empleado


class SinRegistroTest(VentasBaseTestCase):
    """Rosa es la responsable de servicios."""

    def setUp(self):
        self.entrar(self.cajero)

    def entrar(self, empleado):
        self.client.force_login(empleado.user)
        s = self.client.session
        s["sucursal_actual"] = self.sucursal.id
        s["caja_actual"] = self.caja_anais.id
        s.save()

    def sr(self, precio, duena_id, nombre="Prod. sin registro"):
        return {"es_servicio": True, "nombre_servicio": nombre, "cantidad": 1,
                "precio_aplicado": precio, "duena_id": duena_id}

    def cobrar(self, carrito, efectivo=0, tarjeta=0, descuento=0):
        return self.client.post(
            reverse("ventas:procesar_venta"), content_type="application/json",
            data=json.dumps({"carrito": carrito, "pagado_efectivo": efectivo,
                             "pagado_tarjeta": tarjeta, "descuento_pct": descuento}))

    def filas(self):
        return {f["empleado_id"]: f for f in desglose_por_dueno(ventas_para_desglose(Venta.objects.all()))}

    def test_sin_duena_no_se_cobra(self):
        otro = crear_empleado("ivan", "Ivan")   # dueño que no sale en los botones
        for malo in (None, "", 99999, otro.id, self.cajero.id):
            r = self.cobrar([self.sr(50, malo)], efectivo=50)
            self.assertEqual(r.status_code, 400, malo)
        self.assertFalse(Venta.objects.exists())

    def test_el_dinero_va_a_la_que_escogieron(self):
        r = self.cobrar([self.sr(100, self.anais.id), self.sr(40, self.yareli.id),
                         self.sr(20, None, "Copias")], efectivo=160)
        self.assertEqual(r.status_code, 200, r.content)
        f = self.filas()
        for emp, total in ((self.anais, 100), (self.yareli, 40), (self.rosa, 20)):
            self.assertEqual((f[emp.id]["total"], f[emp.id]["efectivo"]), (D(total), D(total)))
        self.assertEqual(f[self.anais.id]["servicios"]["sin_registro"]["total"], D(100))
        self.assertIsNone(f[self.rosa.id]["servicios"]["sin_registro"])

        # Su dashboard dice lo mismo que el corte
        hoy = timezone.localdate()
        for emp, sr, serv in ((self.anais, 100, 0), (self.yareli, 40, 0), (self.rosa, 0, 20)):
            [caja] = resumen_ventas_dueno_por_caja(emp, hoy)
            self.assertEqual((caja["sin_registro"], caja["servicios"]), (sr, serv))

    def test_tarjeta_y_descuento_cuadran(self):
        r = self.cobrar([self.sr(100, self.anais.id), self.sr(40, self.yareli.id)],
                        tarjeta=126, descuento=10)
        self.assertEqual(r.status_code, 200, r.content)
        venta = Venta.objects.get()
        # La cajita de Anais está vacía: la tarjeta va al Clip de la responsable
        self.assertEqual(venta.clip_de_id, self.rosa.id)
        f = self.filas()
        self.assertEqual(sum(x["total"] for x in f.values()), venta.total)
        self.assertEqual(sum(x["tarjeta"] for x in f.values()), venta.pagado_tarjeta)
        self.assertEqual(f[self.anais.id]["efectivo"], D(90))

    def test_el_clip_cuenta_a_la_que_escogieron(self):
        carrito = [self.sr(100, self.anais.id), {"producto_id": self.prod_yareli.id, "cantidad": 1,
                                                 "precio_aplicado": 10}]
        self.assertEqual(opciones_de_clip(carrito, self.caja_anais)["empleado_id"], self.anais.id)

    def test_la_devolucion_se_le_descuenta_a_ella(self):
        self.cobrar([self.sr(100, self.anais.id)], efectivo=100)
        venta = Venta.objects.get()
        [renglon] = devolucion_service.consultar_ticket(venta.id)["renglones"]
        self.assertEqual(renglon["duena"]["empleado_id"], self.anais.id)
        devolucion_service.devolver_dinero(
            self.anais, self.sucursal, self.caja_anais.id, venta.id,
            [{"detalle_id": renglon["detalle_id"], "cantidad": 1}])
        f = self.filas()
        self.assertEqual((f[self.anais.id]["total"], f[self.anais.id]["efectivo"]), (Decimal(0), Decimal(0)))
        self.assertNotIn(self.rosa.id, f)

    def test_los_de_antes_siguen_con_la_responsable(self):
        self.crear_venta([self.servicio("Prod. sin registro", 75)], efectivo=75)
        f = self.filas()
        self.assertEqual(list(f), [self.rosa.id])
        self.assertEqual(f[self.rosa.id]["servicios"]["sin_registro"]["total"], D(75))

    def test_pos_y_dashboard_pintan(self):
        crear_empleado("ivan", "Ivan")
        r = self.client.get(reverse("ventas:pos"))
        self.assertEqual({d["id"] for d in r.context["duenas_sin_registro"]},
                         {self.rosa.id, self.anais.id, self.yareli.id})
        self.assertContains(r, 'class="pos-duena-btn"', count=3)
