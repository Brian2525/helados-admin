(() => {
    const formatoExistencia = new Intl.NumberFormat("es-MX", { maximumFractionDigits: 6 });

    for (const panel of document.querySelectorAll("[data-existencia-movimiento]")) {
        const input = panel.closest("form")?.elements.namedItem(panel.dataset.cantidadCampo);
        if (!input) continue;

        const cantidadMovimiento = panel.querySelector("[data-cantidad-movimiento]");
        const saldoEstimado = panel.querySelector("[data-saldo-estimado]");
        const aviso = panel.querySelector("[data-saldo-negativo]");
        const saldo = panel.dataset.saldo === "" ? null : Number(panel.dataset.saldo);
        const factor = Number(panel.dataset.factor);
        const unidad = panel.dataset.unidad;
        const signo = factor < 0 ? "−" : "+";

        function actualizarExistencia() {
            const valor = input.valueAsNumber;
            const cantidad = Number.isFinite(valor) && valor > 0 ? valor : 0;
            cantidadMovimiento.textContent = `${cantidad ? signo : ""}${formatoExistencia.format(cantidad)} ${unidad}`;
            if (saldo === null) return;

            const resultado = Math.round((saldo + factor * cantidad) * 1e6) / 1e6;
            saldoEstimado.textContent = `${formatoExistencia.format(resultado || 0)} ${unidad}`;
            aviso.hidden = factor > 0 || cantidad === 0 || resultado >= 0;
        }

        input.addEventListener("input", actualizarExistencia);
        input.addEventListener("change", actualizarExistencia);
        actualizarExistencia();
    }
})();
