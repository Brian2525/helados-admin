const VERSION = "pos-offline-5";
const SHELL = `${VERSION}-shell`;
const ASSETS = `${VERSION}-assets-`;

self.addEventListener("install", event => event.waitUntil(self.skipWaiting()));
self.addEventListener("activate", event => event.waitUntil((async () => {
    for (const name of await caches.keys()) {
        if (name.startsWith("pos-offline-") && !name.startsWith(VERSION)) {
            await caches.delete(name);
        }
    }
    await self.clients.claim();
})()));

self.addEventListener("message", event => {
    const data = event.data || {};
    if (data.type === "logout") {
        event.waitUntil((async () => {
            for (const name of await caches.keys()) {
                if (name.startsWith("pos-offline-")) await caches.delete(name);
            }
            event.ports[0]?.postMessage({ok: true});
        })());
        return;
    }
    if (data.type !== "prepare" || !/^\d+:\d+:\d+$/.test(data.key || "") || !data.url) return;
    event.waitUntil((async () => {
        try {
            const url = new URL(data.url, self.location.origin);
            if (url.origin !== self.location.origin || url.pathname !== "/ventas/pos/" ||
                url.searchParams.get("offline") !== data.key) return;
            const response = await fetch(url.href, {credentials: "same-origin", cache: "no-store"});
            if (!response.ok || !response.headers.get("content-type")?.includes("text/html")) return;
            const html = await response.clone().text();
            const usuario = html.match(/<script id="pos-usuario" type="application\/json">(\d+)<\/script>/);
            const empresa = html.match(/<script id="pos-empresa" type="application\/json">(\d+)<\/script>/);
            const sucursal = html.match(/name="sucursal_id"[^>]*value="(\d+)"/);
            if (!usuario || !empresa || !sucursal ||
                [usuario[1], empresa[1], sucursal[1]].join(":") !== data.key) return;
            const shell = await caches.open(SHELL);
            const usuarioId = data.key.split(":")[0];
            for (const anterior of await shell.keys()) {
                const clave = new URL(anterior.url).searchParams.get("offline");
                if (clave && clave.split(":")[0] !== usuarioId) await shell.delete(anterior);
            }
            for (const nombre of await caches.keys()) {
                if (nombre.startsWith(ASSETS) && nombre.slice(ASSETS.length).split(":")[0] !== usuarioId) {
                    await caches.delete(nombre);
                }
            }
            await shell.put(url.href, response);
            const assets = await caches.open(ASSETS + data.key);
            await Promise.all((data.assets || []).map(async asset => {
                try {
                    const resource = new URL(asset, self.location.origin);
                    if (resource.protocol !== "https:" && resource.origin !== self.location.origin) return;
                    const cached = await fetch(resource.href, {mode: resource.origin === self.location.origin ? "same-origin" : "no-cors"});
                    if (cached.ok || cached.type === "opaque") await assets.put(resource.href, cached);
                } catch (_) { /* Una imagen ausente no invalida el resto del catálogo. */ }
            }));
            for (const nombre of await caches.keys()) {
                if (nombre.startsWith("pos-offline-") && !nombre.startsWith(VERSION)) {
                    await caches.delete(nombre);
                }
            }
            if (event.ports[0]) event.ports[0].postMessage({ok: true});
        } catch (_) { /* Se conserva la última copia válida. */ }
    })());
});

self.addEventListener("fetch", event => {
    const request = event.request;
    const url = new URL(request.url);
    if (request.method !== "GET") return;
    if (request.mode === "navigate" && url.origin === self.location.origin &&
        url.pathname === "/ventas/pos/") {
        event.respondWith((async () => {
            try { return await fetch(request); }
            catch (_) {
                const shell = await caches.open(SHELL);
                const key = url.searchParams.get("offline");
                const cached = key && /^\d+:\d+:\d+$/.test(key) ? await shell.match(request) : null;
                return cached || new Response("No hay un catálogo local para esta sesión.", {
                    status: 503, headers: {"Content-Type": "text/plain; charset=utf-8"}
                });
            }
        })());
        return;
    }
    if ((url.origin === self.location.origin &&
        (url.pathname.startsWith("/static/") || url.pathname.startsWith("/media/"))) ||
        url.hostname === "cdn.tailwindcss.com" || request.destination === "image") {
        event.respondWith((async () => {
            const client = event.clientId ? await self.clients.get(event.clientId) : null;
            const key = client ? new URL(client.url).searchParams.get("offline") : null;
            if (!key) return fetch(request);
            const cache = await caches.open(ASSETS + key);
            if (url.origin === self.location.origin && url.pathname.endsWith("/ventas/pos_offline.js")) {
                try {
                    const nuevo = await fetch(request, {cache: "no-store"});
                    if (nuevo.ok) await cache.put(request, nuevo.clone());
                    return nuevo;
                } catch (_) {
                    const guardado = await cache.match(request);
                    if (guardado) return guardado;
                    throw new Error("No hay script local del POS.");
                }
            }
            const saved = await cache.match(request);
            if (saved) return saved;
            const response = await fetch(request);
            if (response.ok || response.type === "opaque") await cache.put(request, response.clone());
            return response;
        })());
    }
});
