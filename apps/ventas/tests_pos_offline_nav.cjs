const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const html = fs.readFileSync(path.join(__dirname, "templates/ventas/pos/_nav_pos.html"), "utf8");
const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];
const enlaces = [
    {href: "https://example.test/ventas/pos/"},
    {href: "https://example.test/ventas/pos/mas/"},
];
for (const enlace of enlaces) enlace.addEventListener = (_tipo, handler) => { enlace.click = handler; };
const avisos = [];
const navigator = {onLine: false};
vm.runInNewContext(script, {
    document: {querySelectorAll: () => enlaces},
    navigator, location: {pathname: "/ventas/pos/"}, URL,
    alert: texto => avisos.push(texto),
});

let bloqueado = false;
enlaces[1].click({preventDefault: () => { bloqueado = true; }});
assert.equal(bloqueado, true);
assert.match(avisos[0], /Sin conexión/);

bloqueado = false;
enlaces[0].click({preventDefault: () => { bloqueado = true; }});
assert.equal(bloqueado, true);
assert.equal(avisos.length, 1);

navigator.onLine = true;
bloqueado = false;
enlaces[1].click({preventDefault: () => { bloqueado = true; }});
assert.equal(bloqueado, false);
console.log("Navegación POS offline: 3 casos correctos");
