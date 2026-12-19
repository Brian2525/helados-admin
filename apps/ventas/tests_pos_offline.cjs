const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");

const context = {window: {}};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, "static/ventas/pos_offline.js"), "utf8"), context);
const calcular = context.window.posOffline.calcular;
const catalogo = {
    "1": {variantes: [{id: 10, nombre: "Cono", precio: "15.00", grupos: [{
        opciones: [{id: 5, nombre: "Extra", precio_extra: "2.50"}]
    }]}]}
};
const carrito = {"10:5": {variante_id: 10, cantidad: 3, modificadores_ids: [5]}};
const base = {nombre: "3x2", tipo: "compra_lleva", fecha_inicio: null, fecha_fin: null,
    dias: [true, true, true, true, true, true, true], cantidad_compra: 2, cantidad_lleva: 3,
    detalles: [{cantidad: 1, variantes: [10]}]};
const resultado = calcular(carrito, catalogo, [base], "2026-12-19");
assert.equal(resultado.subtotal, "52.50");
assert.equal(resultado.descuento, "15.00");
assert.equal(resultado.total, "37.50");
assert.equal(calcular(carrito, catalogo, [], "2026-12-19").total, "52.50");
const grupo = {...base, nombre: "2 por 25", tipo: "precio_grupo", precio_grupo: "25.00",
    detalles: [{cantidad: 2, variantes: [10]}]};
assert.equal(calcular(carrito, catalogo, [grupo], "2026-12-19").total, "47.50");
const pendiente = context.window.posOffline.crearVentaPendiente({
    uuid: "11111111-1111-4111-8111-111111111111", key: "7:4:2", usuario_id: 7,
    sucursal_id: 2, fecha_hora: "2026-12-19T20:00:00Z",
    items: [{variante_id: 10, cantidad: "3", modificadores_ids: [5]}],
    calculo: resultado, metodo_pago: "efectivo", monto_recibido: "40.00"
});
assert.equal(pendiente.total, "37.50");
assert.equal(pendiente.monto_recibido, "40.00");
assert.equal(pendiente.estado, "pendiente");
assert.throws(() => context.window.posOffline.crearVentaPendiente({
    ...pendiente, calculo: resultado, monto_recibido: "20.00"
}));
assert.equal(context.window.posOffline.crearVentaPendiente({
    ...pendiente, calculo: resultado, metodo_pago: "tarjeta", monto_recibido: "0"
}).monto_recibido, "0.00");
console.log("Cálculo y captura local POS: 6 casos correctos");
