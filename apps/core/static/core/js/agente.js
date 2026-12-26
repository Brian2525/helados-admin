const formularioAgente = document.getElementById("chat-agente");
const enviarAgente = formularioAgente.querySelector("button");
const etiquetaAgente = enviarAgente.textContent;

formularioAgente.addEventListener("submit", () => {
    enviarAgente.disabled = true;
    enviarAgente.textContent = "Procesando…";
});
window.addEventListener("pageshow", () => {
    enviarAgente.disabled = false;
    enviarAgente.textContent = etiquetaAgente;
});
