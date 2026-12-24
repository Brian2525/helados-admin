(function () {
    "use strict";
    const dbName = "helados-pos-catalogos";
    function abrirDb() {
        return new Promise((resolve, reject) => {
            const request = indexedDB.open(dbName, 3);
            request.onupgradeneeded = () => {
                if (request.result.objectStoreNames.contains("catalogos")) {
                    request.transaction.objectStore("catalogos").clear();
                } else {
                    request.result.createObjectStore("catalogos", {keyPath: "key"});
                }
                if (!request.result.objectStoreNames.contains("ventas")) {
                    request.result.createObjectStore("ventas", {keyPath: "uuid"});
                }
            };
            request.onsuccess = () => resolve(request.result);
            request.onerror = () => reject(request.error);
        });
    }
    async function leer(key) {
        const db = await abrirDb();
        return new Promise((resolve, reject) => {
            const tx = db.transaction("catalogos", "readonly");
            const request = tx.objectStore("catalogos").get(key);
            request.onsuccess = () => resolve(request.result?.version === 3 ? request.result : null);
            request.onerror = () => reject(request.error);
            tx.oncomplete = () => db.close();
        });
    }
    async function guardar(snapshot) {
        const db = await abrirDb();
        return new Promise((resolve, reject) => {
            const tx = db.transaction("catalogos", "readwrite");
            const store = tx.objectStore("catalogos");
            store.put({...snapshot, version: 3});
            const usuario = snapshot.key.split(":")[0];
            store.openCursor().onsuccess = event => {
                const cursor = event.target.result;
                if (!cursor) return;
                if (String(cursor.key).split(":")[0] !== usuario) cursor.delete();
                cursor.continue();
            };
            tx.oncomplete = () => { db.close(); resolve(); };
            tx.onerror = () => { db.close(); reject(tx.error); };
            tx.onabort = () => { db.close(); reject(tx.error); };
        });
    }
    async function ventasPendientes(key) {
        const db = await abrirDb();
        return new Promise((resolve, reject) => {
            const tx = db.transaction("ventas", "readonly");
            const request = tx.objectStore("ventas").getAll();
            request.onsuccess = () => resolve(request.result.filter(v => v.key === key));
            request.onerror = () => reject(request.error);
            tx.oncomplete = () => db.close();
        });
    }
    async function guardarVenta(venta) {
        const db = await abrirDb();
        return new Promise((resolve, reject) => {
            const tx = db.transaction("ventas", "readwrite");
            tx.objectStore("ventas").add(venta);
            tx.oncomplete = () => { db.close(); resolve(); };
            tx.onerror = () => { db.close(); reject(tx.error); };
            tx.onabort = () => { db.close(); reject(tx.error); };
        });
    }
    async function actualizarVenta(venta) {
        const db = await abrirDb();
        return new Promise((resolve, reject) => {
            const tx = db.transaction("ventas", "readwrite");
            tx.objectStore("ventas").put(venta);
            tx.oncomplete = () => { db.close(); resolve(); };
            tx.onerror = () => { db.close(); reject(tx.error); };
        });
    }
    async function quitarVenta(uuid) {
        const db = await abrirDb();
        return new Promise((resolve, reject) => {
            const tx = db.transaction("ventas", "readwrite");
            tx.objectStore("ventas").delete(uuid);
            tx.oncomplete = () => { db.close(); resolve(); };
            tx.onerror = () => { db.close(); reject(tx.error); };
        });
    }
    function crearVentaPendiente(datos) {
        const total = Math.round(Number(datos.calculo.total) * 100);
        const recibido = Math.round(Number(datos.monto_recibido) * 100);
        if (!Number.isSafeInteger(total) || total < 0 || !datos.items.length ||
            !["efectivo", "tarjeta"].includes(datos.metodo_pago) ||
            (datos.metodo_pago === "efectivo" && (!Number.isSafeInteger(recibido) || recibido < total))) {
            throw new Error("Los datos del cobro no son válidos.");
        }
        return {
            uuid: datos.uuid, key: datos.key, usuario_id: datos.usuario_id,
            sucursal_id: datos.sucursal_id, fecha_hora: datos.fecha_hora,
            items: datos.items, subtotal: datos.calculo.subtotal,
            descuento: datos.calculo.descuento, total: datos.calculo.total,
            metodo_pago: datos.metodo_pago,
            monto_recibido: datos.metodo_pago === "efectivo" ? (recibido / 100).toFixed(2) : "0.00",
            estado: "pendiente"
        };
    }
    const centavos = value => Math.round(Number(value) * 100);
    const precio = cents => (cents / 100).toFixed(2);
    function calcular(carrito, catalogo, promociones, fechaLocal) {
        const variantes = {};
        for (const producto of Object.values(catalogo)) {
            for (const variante of producto.variantes) variantes[variante.id] = variante;
        }
        const cantidades = {};
        let subtotal = 0;
        for (const item of Object.values(carrito)) {
            const variante = variantes[item.variante_id];
            if (!variante) throw new Error("El catálogo local no contiene un producto del carrito.");
            const opciones = variante.grupos.flatMap(g => g.opciones);
            let unitario = centavos(variante.precio);
            for (const id of item.modificadores_ids) {
                const opcion = opciones.find(o => o.id === id);
                if (!opcion) throw new Error("Un modificador ya no está disponible.");
                unitario += centavos(opcion.precio_extra);
            }
            subtotal += unitario * item.cantidad;
            cantidades[variante.id] = (cantidades[variante.id] || 0) + item.cantidad;
        }
        const disponibles = {...cantidades};
        const precios = Object.fromEntries(Object.entries(variantes).map(([id, v]) => [id, centavos(v.precio)]));
        const fecha = fechaLocal.slice(0, 10);
        const dia = (new Date(fecha + "T12:00:00").getDay() + 6) % 7;
        const vigentes = promociones.filter(p =>
            (!p.fecha_inicio || fecha >= p.fecha_inicio) &&
            (!p.fecha_fin || fecha <= p.fecha_fin) && p.dias[dia]);
        const aplicadas = [];
        let descuento = 0;
        function agregar(p, veces, porAplicacion, importe) {
            if (importe <= 0) return;
            aplicadas.push({nombre: p.nombre, cantidad_aplicaciones: veces,
                descuento_por_aplicacion: precio(porAplicacion), descuento: precio(importe)});
            descuento += importe;
        }
        function elegibles(detalle) {
            return detalle.variantes.reduce((n, id) => n + (disponibles[id] || 0), 0);
        }
        for (const p of vigentes.filter(p => p.tipo === "compra_lleva")) {
            if (!p.cantidad_compra || !p.cantidad_lleva || p.cantidad_lleva <= p.cantidad_compra) continue;
            const ids = [...new Set(p.detalles.flatMap(d => d.variantes))].sort((a, b) => a - b);
            for (const id of ids) {
                const cantidad = disponibles[id] || 0;
                const grupos = Math.floor(cantidad / p.cantidad_lleva);
                if (!grupos || !precios[id]) continue;
                const porAplicacion = precios[id] * (p.cantidad_lleva - p.cantidad_compra);
                agregar(p, grupos, porAplicacion, porAplicacion * grupos);
                disponibles[id] -= grupos * p.cantidad_lleva;
            }
        }
        for (const p of vigentes.filter(p => p.tipo !== "compra_lleva")) {
            if (p.tipo === "descuento_unidad") {
                const unidades = p.detalles.reduce((n, d) => n + elegibles(d), 0);
                agregar(p, unidades, centavos(p.descuento_por_unidad),
                    unidades * centavos(p.descuento_por_unidad));
                continue;
            }
            const grupos = p.detalles.length ? Math.min(...p.detalles.filter(d => d.cantidad > 0)
                .map(d => Math.floor(elegibles(d) / d.cantidad))) : 0;
            if (!Number.isFinite(grupos) || grupos <= 0) continue;
            if (p.tipo === "descuento_grupo") {
                const porAplicacion = centavos(p.descuento_total);
                agregar(p, grupos, porAplicacion, porAplicacion * grupos);
            } else if (p.tipo === "precio_grupo") {
                let normal = 0;
                for (const detalle of p.detalles) {
                    let restantes = detalle.cantidad * grupos;
                    for (const id of detalle.variantes) {
                        const usadas = Math.min(restantes, disponibles[id] || 0);
                        normal += usadas * (precios[id] || 0);
                        restantes -= usadas;
                        if (!restantes) break;
                    }
                }
                const importe = Math.max(0, normal - centavos(p.precio_grupo) * grupos);
                agregar(p, grupos, importe / grupos, importe);
            }
        }
        if (descuento > subtotal) throw new Error("Las promociones locales exceden el subtotal.");
        return {subtotal: precio(subtotal), descuento: precio(descuento),
            total: precio(subtotal - descuento), promociones: aplicadas};
    }
    window.posOffline = {leer, guardar, calcular, crearVentaPendiente,
        ventasPendientes, guardarVenta, actualizarVenta, quitarVenta};
})();
