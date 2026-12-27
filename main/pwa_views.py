"""
PWA: la app se puede instalar (icono en escritorio/celular, ventana sin barra
del navegador). Solo funciona CON internet: sin conexión se ve una pantalla
que lo dice, nunca datos guardados. Vender sin internet no se hace porque el
stock, el Clip y el reparto de las dueñas se calculan en el servidor al cobrar.

El service worker se sirve desde la raíz (/sw.js) para que cubra todo el
sitio; desde /static/ solo cubriría /static/.
"""
from django.conf import settings
from django.shortcuts import render
from django.views.decorators.cache import never_cache

# Subir este número cuando cambie sw.js u offline.html para que los
# navegadores tiren el caché viejo.
VERSION_SW = "1"


def manifest(request):
    return render(request, "pwa/manifest.webmanifest",
                  content_type="application/manifest+json")


@never_cache
def service_worker(request):
    resp = render(request, "pwa/sw.js", {
        "version": VERSION_SW,
        # En local los archivos de /static/ no llevan hash: si se guardaran,
        # los cambios de JS/CSS no se verían. Solo se guardan en producción.
        "guardar_static": not settings.DEBUG,
    }, content_type="application/javascript")
    resp["Service-Worker-Allowed"] = "/"
    return resp


def offline(request):
    return render(request, "pwa/offline.html")
