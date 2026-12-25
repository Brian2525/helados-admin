const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");

const handlers = {};
const entries = new Map();
const cacheNames = new Set(["pos-offline-4-shell", "pos-offline-5-shell"]);
const shell = {
    async match(request) { return entries.get(request.url || request)?.clone(); },
    async keys() { return [...entries.keys()].map(url => ({url})); },
};
const context = {
    self: {location: {origin: "https://example.test"}, clients: {claim: async () => {}},
        addEventListener(type, handler) { handlers[type] = handler; }},
    caches: {async open() { return shell; }, async keys() { return [...cacheNames]; },
        async delete(name) { cacheNames.delete(name); if (name === "pos-offline-5-shell") entries.clear(); return true; }},
    fetch: async () => { throw new Error("Sin conexión"); },
    URL, Response,
};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, "static/ventas/pos_offline_sw.js"), "utf8"), context);
const url = "https://example.test/ventas/pos/?offline=7%3A4%3A2";
entries.set(url, new Response("POS guardado", {status: 200}));
async function navegar(target) {
    let result;
    handlers.fetch({request: {method: "GET", mode: "navigate", url: target},
        respondWith(promise) { result = promise; }});
    return result;
}
(async () => {
    await new Promise(resolve => handlers.activate({waitUntil(promise) { promise.then(resolve); }}));
    assert.equal(cacheNames.has("pos-offline-4-shell"), false);
    assert.equal(cacheNames.has("pos-offline-5-shell"), true);
    assert.equal((await navegar("https://example.test/ventas/pos/")).status, 503);
    assert.equal((await (await navegar(url)).text()), "POS guardado");
    assert.equal((await navegar("https://example.test/ventas/pos/?offline=8%3A4%3A2")).status, 503);
    await new Promise(resolve => {
        handlers.message({data: {type: "logout"}, ports: [{postMessage: resolve}], waitUntil() {}});
    });
    assert.equal((await navegar(url)).status, 503);
    console.log("Recarga offline POS: 4 casos correctos");
})().catch(error => { console.error(error); process.exitCode = 1; });
