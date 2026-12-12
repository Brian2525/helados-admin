document.addEventListener("DOMContentLoaded", () => {
    for (const sucursal of document.querySelectorAll("select[data-sucursal-de-gasto]")) {
        const categoria = sucursal.form?.querySelector("select[data-categoria-de-gasto]");
        if (!categoria) continue;

        function actualizarCategorias() {
            const empresa = sucursal.selectedOptions[0]?.dataset.empresa || "";
            for (const opcion of categoria.options) {
                const sucursalHistorica = opcion.dataset.sucursalHistorica;
                const visible = sucursalHistorica
                    ? sucursalHistorica === sucursal.value
                    : !opcion.dataset.empresa || opcion.dataset.empresa === empresa;
                if (!visible && opcion.selected) categoria.value = "";
                opcion.hidden = !visible;
                opcion.disabled = !visible;
            }
        }

        sucursal.addEventListener("change", actualizarCategorias);
        actualizarCategorias();
    }
});
