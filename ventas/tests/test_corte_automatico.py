"""
Corte de las 3 am y sesión de caja que dura un día.

Dic-2026: el POS de la caja Fabiola se quedó abierto del 20 al 21; nadie
volvió a entrar a la caja, el corte automático (que solo corría al entrar)
no se hizo, y el corte manual del 21 juntó los dos días ($109k, corte 490).
Además se siguió cobrando con la cuenta de quien entró el día anterior.
"""
from datetime import datetime, time, timedelta
from io import StringIO

from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from ventas.models import CorteCaja
from ventas.services.corte_service import DIAS_ATRAS_SIN_CORTE, cortes_automaticos
from ventas.tests.base import VentasBaseTestCase


def hoy_local():
    return timezone.localtime().date()


def a_las(dia, hora, minuto=0):
    return timezone.make_aware(datetime.combine(dia, time(hora, minuto)))


class CorteDeLasTresTests(VentasBaseTestCase):

    def venta(self, dia, hora=12, caja=None, monto=100):
        return self.crear_venta([self.renglon(self.prod_anais, monto)], efectivo=monto,
                                caja=caja or self.caja_fabiola, fecha=a_las(dia, hora))

    def corte_manual(self, ventas, dia, hora=19, caja=None):
        caja = caja or self.caja_fabiola
        corte = CorteCaja.objects.create(caja=caja, caja_nombre=caja.nombre, empleado=self.cajero,
                                         total_general=0, total_por_dueno={})
        CorteCaja.objects.filter(pk=corte.pk).update(fecha=a_las(dia, hora))
        corte.ventas.set(ventas)
        return corte

    def test_pos_abierto_varios_dias_un_corte_por_dia(self):
        hoy = hoy_local()
        d3, d2, d1 = (hoy - timedelta(days=n) for n in (3, 2, 1))
        self.corte_manual([self.venta(d3)], d3)
        a = [self.venta(d2, 10), self.venta(d2, 18)]
        b = [self.venta(d1, 11)]
        de_hoy = self.crear_venta([self.renglon(self.prod_anais, 50)], efectivo=50,
                                  caja=self.caja_fabiola)

        creados = cortes_automaticos()

        self.assertEqual(len(creados), 2)
        self.assertEqual(set(creados[0].ventas.values_list("id", flat=True)), {v.id for v in a})
        self.assertEqual(set(creados[1].ventas.values_list("id", flat=True)), {v.id for v in b})
        self.assertTrue(all(c.empleado_id is None for c in creados))
        self.assertFalse(de_hoy.cortes.exists())

    def test_correr_dos_veces_no_repite(self):
        ayer = hoy_local() - timedelta(days=1)
        self.venta(ayer)
        self.assertEqual(len(cortes_automaticos()), 1)
        self.assertEqual(cortes_automaticos(), [])

    def test_no_toca_ventas_viejas_de_antes_del_ultimo_corte(self):
        # Hay ventas sin corte de may-jul 2026: no se cortan de golpe.
        hoy = hoy_local()
        vieja = self.venta(hoy - timedelta(days=60))
        self.corte_manual([self.venta(hoy - timedelta(days=5))], hoy - timedelta(days=5))

        self.assertEqual(cortes_automaticos(), [])
        self.assertFalse(vieja.cortes.exists())

    def test_caja_sin_cortes_solo_revisa_los_ultimos_dias(self):
        hoy = hoy_local()
        vieja = self.venta(hoy - timedelta(days=DIAS_ATRAS_SIN_CORTE + 3), caja=self.caja_anais)
        reciente = self.venta(hoy - timedelta(days=2), caja=self.caja_anais)

        creados = cortes_automaticos()

        self.assertEqual([list(c.ventas.values_list("id", flat=True)) for c in creados], [[reciente.id]])
        self.assertFalse(vieja.cortes.exists())

    def test_caja_cortada_ayer_no_crea_nada(self):
        ayer = hoy_local() - timedelta(days=1)
        self.corte_manual([self.venta(ayer, 10)], ayer, 20)
        self.assertEqual(cortes_automaticos(), [])

    def test_comando(self):
        self.venta(hoy_local() - timedelta(days=1))
        out = StringIO()
        call_command("corte_automatico", stdout=out)
        self.assertIn("Caja Fabiola", out.getvalue())
        self.assertEqual(CorteCaja.objects.count(), 1)

        out = StringIO()
        call_command("corte_automatico", stdout=out)
        self.assertIn("Sin cajas pendientes", out.getvalue())


class SesionDeCajaPorDiaTests(VentasBaseTestCase):

    def entrar(self, dia=None):
        self.login(self.cajero)
        s = self.client.session
        s["sucursal_actual"] = self.sucursal.id
        s["caja_actual"] = self.caja_fabiola.id
        if dia is not None:
            s["caja_dia"] = dia
        s.save()

    def test_sesion_de_ayer_se_cierra_y_va_al_login(self):
        self.entrar((hoy_local() - timedelta(days=1)).isoformat())
        r = self.client.get(reverse("ventas:pos"), HTTP_ACCEPT="text/html")
        self.assertRedirects(r, reverse("tienda_temp:login"), fetch_redirect_response=False)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_cobrar_con_sesion_de_ayer_responde_con_mensaje(self):
        self.entrar((hoy_local() - timedelta(days=1)).isoformat())
        r = self.client.post("/ventas/procesar-venta/", data="{}", content_type="application/json")
        self.assertEqual(r.status_code, 401)
        self.assertIn("Vuelve a entrar", r.json()["message"])
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_sesion_de_hoy_sigue(self):
        self.entrar(hoy_local().isoformat())
        r = self.client.get(reverse("ventas:pos"), HTTP_ACCEPT="text/html")
        self.assertEqual(r.status_code, 200)

    def test_sesion_de_antes_del_cambio_cuenta_desde_hoy(self):
        self.entrar()
        r = self.client.get(reverse("ventas:pos"), HTTP_ACCEPT="text/html")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.client.session["caja_dia"], hoy_local().isoformat())

    def test_sin_caja_no_se_cierra(self):
        # Dashboard de una dueña que no entró a ninguna caja: no le afecta.
        self.login(self.anais)
        r = self.client.get(reverse("tienda_temp:login"))
        self.assertIn("_auth_user_id", self.client.session)

    def test_entrar_a_la_caja_guarda_el_dia(self):
        self.login(self.cajero)
        self.cajero.user.set_password("clave123")
        self.cajero.user.save()
        self.login(self.cajero)
        r = self.client.post(reverse("sucursales:entrar_caja_ajax"),
                             {"caja_id": self.caja_fabiola.id, "password": "clave123"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.client.session["caja_dia"], hoy_local().isoformat())
