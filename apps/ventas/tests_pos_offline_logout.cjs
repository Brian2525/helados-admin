const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const html = fs.readFileSync(path.join(__dirname, "../core/templates/core/components/pos_offline_logout.html"), "utf8");
const script = html.match(/<script>([\s\S]*?)<\/script>/)[1]
    .replace("{{ request.user.pk }}", "7")
    .replace("{% url 'logout' %}", "/logout/");
const ventas = [{uuid: "A", usuario_id: 7, key: "7:4:2"}, {uuid: "B", usuario_id: 8, key: "8:9:3"}];
const catalogos = [{key: "7:4:2"}];
const cache = new Set(["pos-offline-5-shell", "pos-offline-5-assets-7:4:2"]);
const avisos = [];
const navigator = {onLine: false};
const form = {dataset: {}, addEventListener(_tipo, handler) { this.submit = handler; },
    requestSubmit() { this.enviado = true; }};
const db = {
    close() {},
    transaction(tabla) {
        const tx = {oncomplete: null};
        tx.objectStore = () => tabla === "ventas" ? {getAll() {
            const req = {};
            queueMicrotask(() => { req.result = ventas; req.onsuccess?.(); });
            return req;
        }} : {clear() {
            catalogos.length = 0;
            queueMicrotask(() => tx.oncomplete?.());
        }};
        return tx;
    },
};
const indexedDB = {open() {
    const req = {result: db};
    queueMicrotask(() => req.onsuccess?.());
    return req;
}};
vm.runInNewContext(script, {document: {querySelectorAll: () => [form]}, navigator, indexedDB,
    caches: {keys: async () => [...cache], delete: async nombre => cache.delete(nombre)},
    alert: texto => avisos.push(texto), confirm: () => true});

(async () => {
    let detenido = false;
    await form.submit({preventDefault() { detenido = true; }});
    assert.equal(detenido, true);
    assert.equal(form.enviado, undefined);
    assert.match(avisos[0], /Conéctate/);
    assert.equal(ventas.length, 2);

    navigator.onLine = true;
    await form.submit({preventDefault() {}});
    assert.equal(form.enviado, true);
    assert.equal(catalogos.length, 0);
    assert.equal(cache.size, 0);
    assert.deepEqual(ventas.map(v => v.uuid), ["A", "B"]);
    const formSinRequestSubmit = {
        dataset: {},
        addEventListener(_tipo, handler) { this.handler = handler; },
        submit() { this.enviado = true; },
    };
    vm.runInNewContext(script, {document: {querySelectorAll: () => [formSinRequestSubmit]}, navigator,
        indexedDB, caches: {keys: async () => [], delete: async () => true},
        alert: texto => avisos.push(texto), confirm: () => true});
    await formSinRequestSubmit.handler({preventDefault() {}});
    assert.equal(formSinRequestSubmit.enviado, true);
    assert.deepEqual(ventas.map(v => v.uuid), ["A", "B"]);
    const cacheDelWorker = new Set(["pos-offline-5-shell"]);
    const formSinCacheApi = {dataset: {}, addEventListener(_tipo, handler) { this.handler = handler; },
        requestSubmit() { this.enviado = true; }};
    class CanalPrueba {
        constructor() {
            this.port1 = {onmessage: null, close() {}};
            this.port2 = {respuesta: this.port1, close() {}};
        }
    }
    const navegadorConWorker = {onLine: true, serviceWorker: {getRegistration: async () => ({
        active: {postMessage(_mensaje, puertos) {
            cacheDelWorker.clear();
            queueMicrotask(() => puertos[0].respuesta.onmessage({data: {ok: true}}));
        }},
    })}};
    vm.runInNewContext(script.replace("{% url 'ventas:pos_nueva_venta' %}", "/ventas/pos/"),
        {document: {querySelectorAll: () => [formSinCacheApi]}, navigator: navegadorConWorker,
            indexedDB, MessageChannel: CanalPrueba, setTimeout, clearTimeout,
            alert: texto => avisos.push(texto), confirm: () => true});
    await formSinCacheApi.handler({preventDefault() {}});
    assert.equal(formSinCacheApi.enviado, true);
    assert.equal(cacheDelWorker.size, 0);
    assert.deepEqual(ventas.map(v => v.uuid), ["A", "B"]);
    const formConWorkerFallido = {dataset: {}, addEventListener(_tipo, handler) { this.handler = handler; },
        requestSubmit() { this.enviado = true; }};
    const navegadorConWorkerFallido = {onLine: true, serviceWorker: {getRegistration: async () => ({
        active: {postMessage(_mensaje, puertos) {
            queueMicrotask(() => puertos[0].respuesta.onmessage({data: {ok: false}}));
        }},
    })}};
    vm.runInNewContext(script.replace("{% url 'ventas:pos_nueva_venta' %}", "/ventas/pos/"),
        {document: {querySelectorAll: () => [formConWorkerFallido]}, navigator: navegadorConWorkerFallido,
            indexedDB, MessageChannel: CanalPrueba, setTimeout, clearTimeout,
            alert: texto => avisos.push(texto), confirm: () => true});
    await formConWorkerFallido.handler({preventDefault() {}});
    assert.equal(formConWorkerFallido.enviado, undefined);
    assert.match(avisos.at(-1), /cache\/Error/);
    const formConError = {dataset: {}, addEventListener(_tipo, handler) { this.handler = handler; },
        requestSubmit() { this.enviado = true; }};
    const indexedDBConError = {open() {
        const req = {};
        queueMicrotask(() => { req.error = {name: "VersionError"}; req.onerror?.(); });
        return req;
    }};
    vm.runInNewContext(script, {document: {querySelectorAll: () => [formConError]}, navigator,
        indexedDB: indexedDBConError, caches: {keys: async () => [], delete: async () => true},
        alert: texto => avisos.push(texto), confirm: () => true});
    await formConError.handler({preventDefault() {}});
    assert.equal(formConError.enviado, undefined);
    assert.match(avisos.at(-1), /almacenamiento\/VersionError/);
    console.log("Salida POS, caché del Worker y diagnóstico: 15 casos correctos");
})().catch(error => { console.error(error); process.exitCode = 1; });
