const formularioAgente = document.getElementById("chat-agente");
const enviarAgente = formularioAgente.querySelector("button");
const etiquetaAgente = enviarAgente.textContent;
const selectorModo = document.getElementById("modo");
const campoMensaje = document.getElementById("mensaje");

if (selectorModo && campoMensaje) {
    const actualizarPlaceholder = () => {
        const opcion = selectorModo.options[selectorModo.selectedIndex];
        if (opcion && opcion.dataset.placeholder) {
            campoMensaje.placeholder = opcion.dataset.placeholder;
        }
    };
    selectorModo.addEventListener("change", actualizarPlaceholder);
    actualizarPlaceholder();
}

formularioAgente.addEventListener("submit", () => {
    enviarAgente.disabled = true;
    enviarAgente.textContent = "Procesando…";
});
window.addEventListener("pageshow", () => {
    enviarAgente.disabled = false;
    enviarAgente.textContent = etiquetaAgente;
});
