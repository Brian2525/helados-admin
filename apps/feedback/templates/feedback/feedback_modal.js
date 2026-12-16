(function () {
    const modal = document.getElementById("feedback-modal");
    const form = document.getElementById("feedback-form");
    const estado = document.getElementById("feedback-error");
    const encabezado = document.getElementById("feedback-encabezado");
    const confirmacion = document.getElementById("feedback-confirmacion");
    if (!modal || !form || !estado || !encabezado || !confirmacion) return;

    const botonEnviar = form.querySelector('button[type="submit"]');
    let envioExitoso = false;

    window.abrirFeedback = function () {
        form.querySelector("#feedback-url").value = window.location.href;
        form.querySelector("#feedback-pagina").value = document.title;
        form.querySelector("#feedback-resolucion").value = `${window.innerWidth}x${window.innerHeight}`;
        modal.classList.remove("hidden");
        form.querySelector('textarea[name="descripcion"]').focus();
    };

    window.cerrarFeedback = function () {
        modal.classList.add("hidden");
        if (envioExitoso) {
            confirmacion.classList.add("hidden");
            encabezado.classList.remove("hidden");
            form.classList.remove("hidden");
            estado.classList.add("hidden");
            envioExitoso = false;
        }
    };

    function mostrarError(mensaje) {
        estado.textContent = mensaje;
        estado.classList.remove("hidden");
    }

    form.addEventListener("submit", async function (event) {
        event.preventDefault();
        if (botonEnviar.disabled) return;
        botonEnviar.disabled = true;
        try {
            const respuesta = await fetch(form.action, {
                method: "POST",
                body: new FormData(form),
                credentials: "same-origin",
            });
            const datos = await respuesta.json();
            if (!respuesta.ok || !datos.success) {
                const errores = datos.errors
                    ? Object.values(datos.errors).flat().join(" ")
                    : datos.message || "No se pudo enviar el reporte. Intenta de nuevo.";
                mostrarError(errores);
                return;
            }
            form.reset();
            envioExitoso = true;
            form.classList.add("hidden");
            encabezado.classList.add("hidden");
            confirmacion.classList.remove("hidden");
            confirmacion.querySelector("button").focus();
        } catch (error) {
            mostrarError("No se pudo enviar el reporte. Intenta de nuevo.");
        } finally {
            botonEnviar.disabled = false;
        }
    });
}());
