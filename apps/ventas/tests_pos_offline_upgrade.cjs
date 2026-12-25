const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const catalogos = [{key: "7:4:2", version: 2}];
const ventas = [{uuid: "A", key: "7:4:2", estado: "pendiente"}];
const db = {
    objectStoreNames: {contains: nombre => ["catalogos", "ventas"].includes(nombre)},
    transaction(tabla) {
        const store = {
            clear() { catalogos.length = 0; },
            getAll() {
                const req = {};
                queueMicrotask(() => { req.result = [...ventas]; req.onsuccess?.(); });
                return req;
            },
        };
        return {objectStore: () => store};
    },
    close() {},
};
const indexedDB = {open(_nombre, version) {
    assert.equal(version, 3);
    const req = {result: db, transaction: db.transaction("catalogos")};
    queueMicrotask(() => { req.onupgradeneeded?.(); req.onsuccess?.(); });
    return req;
}};
const context = {window: {}, indexedDB};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, "static/ventas/pos_offline.js"), "utf8"), context);

(async () => {
    const pendientes = await context.window.posOffline.ventasPendientes("7:4:2");
    assert.equal(catalogos.length, 0);
    assert.deepEqual(pendientes.map(v => v.uuid), ["A"]);
    console.log("Actualización IndexedDB: catálogo anterior invalidado; venta conservada");
})().catch(error => { console.error(error); process.exitCode = 1; });
