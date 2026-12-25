const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const ventas = new Map();
const db = {
    close() {},
    transaction(_tabla) {
        const tx = {oncomplete: null, onerror: null};
        tx.objectStore = () => ({
            add(venta) {
                if (ventas.has(venta.uuid)) throw new Error("UUID repetido");
                ventas.set(venta.uuid, venta);
                queueMicrotask(() => tx.oncomplete?.());
            },
            put(venta) {
                ventas.set(venta.uuid, venta);
                queueMicrotask(() => tx.oncomplete?.());
            },
            delete(uuid) {
                ventas.delete(uuid);
                queueMicrotask(() => tx.oncomplete?.());
            },
            getAll() {
                const req = {};
                queueMicrotask(() => {
                    req.result = [...ventas.values()];
                    req.onsuccess?.();
                    queueMicrotask(() => tx.oncomplete?.());
                });
                return req;
            },
        });
        return tx;
    },
};
const indexedDB = {open() {
    const req = {result: db};
    queueMicrotask(() => req.onsuccess?.());
    return req;
}};
const context = {window: {}, indexedDB};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, "static/ventas/pos_offline.js"), "utf8"), context);
const pos = context.window.posOffline;

(async () => {
    await pos.guardarVenta({uuid: "A", key: "7:4:2", usuario_id: 7, sucursal_id: 2, estado: "pendiente"});
    await pos.guardarVenta({uuid: "B", key: "8:9:3", usuario_id: 8, sucursal_id: 3, estado: "pendiente"});

    assert.deepEqual((await pos.ventasPendientes("7:4:2")).map(v => v.uuid), ["A"]);
    assert.deepEqual((await pos.ventasPendientes("8:9:3")).map(v => v.uuid), ["B"]);
    assert.equal((await pos.ventasPendientes("7:4:3")).length, 0);

    await pos.actualizarVenta({uuid: "A", key: "7:4:2", estado: "rechazada"});
    assert.equal((await pos.ventasPendientes("7:4:2"))[0].estado, "rechazada");
    assert.equal((await pos.ventasPendientes("8:9:3"))[0].estado, "pendiente");

    await pos.quitarVenta("A");
    assert.equal((await pos.ventasPendientes("7:4:2")).length, 0);
    assert.deepEqual((await pos.ventasPendientes("8:9:3")).map(v => v.uuid), ["B"]);
    console.log("Pendientes por cuenta y sucursal: 6 casos correctos");
})().catch(error => { console.error(error); process.exitCode = 1; });
