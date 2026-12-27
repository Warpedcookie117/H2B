{% load static %}// Service worker de la PWA. Lo sirve main/pwa_views.py en /sw.js.
// Reglas:
//  - Las páginas SIEMPRE van al servidor (llevan sesión, CSRF, stock, caja).
//    Si no hay internet se muestra /offline/.
//  - /static/ en producción lleva hash en el nombre: se guarda y se reusa.
//  - Todo lo demás (APIs, ventas, WebSockets, agente de impresión, CDN) no se toca.

const VERSION = "{{ version }}";
const CACHE_BASE = "modelo-base-v" + VERSION;
const CACHE_STATIC = "modelo-static-v" + VERSION;
const OFFLINE_URL = "/offline/";
const GUARDAR_STATIC = {{ guardar_static|yesno:"true,false" }};

self.addEventListener("install", (event) => {
    event.waitUntil(
        caches.open(CACHE_BASE)
            .then((c) => c.addAll([OFFLINE_URL, "{% static 'img/pwa/icon-192.png' %}"]))
            .then(() => self.skipWaiting())
    );
});

self.addEventListener("activate", (event) => {
    event.waitUntil(
        caches.keys()
            .then((keys) => Promise.all(
                keys.filter((k) => k.startsWith("modelo-") && k !== CACHE_BASE && k !== CACHE_STATIC)
                    .map((k) => caches.delete(k))
            ))
            .then(() => self.clients.claim())
    );
});

self.addEventListener("fetch", (event) => {
    const req = event.request;
    if (req.method !== "GET") return;

    const url = new URL(req.url);
    if (url.origin !== self.location.origin) return;

    // Páginas: siempre del servidor; sin internet, la pantalla de aviso.
    if (req.mode === "navigate") {
        event.respondWith(
            fetch(req).catch(() =>
                caches.open(CACHE_BASE).then((c) => c.match(OFFLINE_URL))
            )
        );
        return;
    }

    // Archivos con hash: si ya está guardado se usa, si no se baja y se guarda.
    // (El logo de la pantalla sin conexión vive en CACHE_BASE: caches.match
    // busca en todos.)
    if (url.pathname.startsWith("/static/")) {
        event.respondWith(
            caches.match(req).then((guardado) =>
                guardado || fetch(req).then((resp) => {
                    if (GUARDAR_STATIC && resp.ok) {
                        const copia = resp.clone();
                        caches.open(CACHE_STATIC).then((c) => c.put(req, copia));
                    }
                    return resp;
                })
            )
        );
    }
});
