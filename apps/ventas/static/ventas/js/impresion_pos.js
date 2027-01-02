(function () {
    "use strict";

    function claveConfig(sucursalId) {
        return "helados_impresora_pos:" + String(sucursalId || "default");
    }

    function obtenerConfigImpresora(sucursalId) {
        const defaults = {
            driver: "navegador",
            ancho: "80",
            puerto: "",
        };
        try {
            const raw = localStorage.getItem(claveConfig(sucursalId));
            if (!raw) return defaults;
            const parsed = JSON.parse(raw);
            return {
                driver: parsed.driver === "star_passprnt" ? "star_passprnt" : "navegador",
                ancho: parsed.ancho === "58" ? "58" : "80",
                puerto: typeof parsed.puerto === "string" ? parsed.puerto.trim() : "",
            };
        } catch (_) {
            return defaults;
        }
    }

    function guardarConfigImpresora(sucursalId, config) {
        const limpia = {
            driver: config.driver === "star_passprnt" ? "star_passprnt" : "navegador",
            ancho: config.ancho === "58" ? "58" : "80",
            puerto: String(config.puerto || "").trim(),
        };
        try {
            localStorage.setItem(claveConfig(sucursalId), JSON.stringify(limpia));
        } catch (_) {
            return false;
        }
        return true;
    }

    function construirUrlStarPassPRNT(opciones) {
        const params = [];
        const size = opciones.ancho === "58" ? "2" : "3";
        params.push("size=" + size);
        if (opciones.puerto) {
            params.push("port=" + encodeURIComponent(opciones.puerto));
        }
        if (opciones.abrirCajon) {
            params.push("drawer=1");
        }
        if (opciones.html) {
            params.push("html=" + encodeURIComponent(opciones.html));
        }
        const backUrl = opciones.backUrl || window.location.href;
        params.push("back=" + encodeURIComponent(backUrl));
        return "starpassprnt://v1/print/nopreview?" + params.join("&");
    }

    function escapeHtml(texto) {
        return String(texto == null ? "" : texto)
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;");
    }

    function htmlDesdeTicket(ticket, ancho) {
        const anchoPx = ancho === "58" ? 384 : 576;
        const css =
            "body{font-family:monospace;font-size:24px;width:" + anchoPx + "px;margin:0;padding:8px;color:#000;}" +
            ".c{text-align:center;}.b{font-weight:bold;}.sep{border-top:2px dashed #000;margin:10px 0;}" +
            ".row{display:flex;justify-content:space-between;gap:8px;}.mod{padding-left:18px;font-size:20px;}";

        const partes = [];
        partes.push("<div class='c b'>" + escapeHtml(ticket.empresa) + "</div>");
        partes.push("<div class='c'>" + escapeHtml(ticket.sucursal) + "</div>");

        if (ticket.tipo === "corte_caja") {
            partes.push("<div class='c b'>CORTE DE CAJA #" + escapeHtml(ticket.folio) + "</div>");
            partes.push("<div class='c'>" + escapeHtml(ticket.tipo_corte_display) + " · " + escapeHtml(ticket.fecha_hora) + "</div>");
            if (ticket.responsable) {
                partes.push("<div class='c'>Responsable: " + escapeHtml(ticket.responsable) + "</div>");
            }
            partes.push("<div class='sep'></div>");
            partes.push("<div class='row'><span>Ventas incluidas</span><span>" + escapeHtml(ticket.numero_ventas) + "</span></div>");
            partes.push("<div class='row'><span>Efectivo ventas</span><span>$" + escapeHtml(ticket.efectivo) + "</span></div>");
            partes.push("<div class='row'><span>Tarjeta ventas</span><span>$" + escapeHtml(ticket.tarjeta) + "</span></div>");
            if (ticket.otro && ticket.otro !== "0.00") {
                partes.push("<div class='row'><span>Otro método</span><span>$" + escapeHtml(ticket.otro) + "</span></div>");
            }
            partes.push("<div class='row b'><span>TOTAL VENTAS</span><span>$" + escapeHtml(ticket.total_ventas) + "</span></div>");
            partes.push("<div class='sep'></div>");
            partes.push("<div class='row'><span>Fondo cambio</span><span>$" + escapeHtml(ticket.fondo_cambio) + "</span></div>");
            partes.push("<div class='row b'><span>EFECTIVO ESPERADO</span><span>$" + escapeHtml(ticket.efectivo_esperado) + "</span></div>");
            if (ticket.efectivo_contado != null) {
                partes.push("<div class='row'><span>Efectivo contado</span><span>$" + escapeHtml(ticket.efectivo_contado) + "</span></div>");
                partes.push("<div class='row b'><span>DIFERENCIA</span><span>$" + escapeHtml(ticket.diferencia) + "</span></div>");
                partes.push("<div class='row'><span>Retiro estimado</span><span>$" + escapeHtml(ticket.retiro_estimado) + "</span></div>");
            }
            if (ticket.observacion) {
                partes.push("<div class='sep'></div><div>Obs.: " + escapeHtml(ticket.observacion) + "</div>");
            }
            partes.push("<div class='sep'></div><div class='c'>Firma: ___________________</div>");
        } else {
            partes.push("<div class='c'>Ticket #" + escapeHtml(ticket.folio) + " · " + escapeHtml(ticket.fecha_hora) + "</div>");
            if (ticket.usuario) {
                partes.push("<div class='c'>Atendió: " + escapeHtml(ticket.usuario) + "</div>");
            }
            if (ticket.estado === "anulada") {
                partes.push("<div class='c b'>*** VENTA ANULADA ***</div>");
            }
            partes.push("<div class='sep'></div>");
            (ticket.items || []).forEach(function (item) {
                const nombre = item.cantidad + "x " + item.producto + (item.variante ? " (" + item.variante + ")" : "");
                partes.push("<div class='row'><span>" + escapeHtml(nombre) + "</span><span>$" + escapeHtml(item.subtotal) + "</span></div>");
                (item.modificadores || []).forEach(function (mod) {
                    const extra = mod.precio_extra && mod.precio_extra !== "0.00" ? "+$" + escapeHtml(mod.precio_extra) : "";
                    partes.push("<div class='row mod'><span>+ " + escapeHtml(mod.nombre) + "</span><span>" + extra + "</span></div>");
                });
            });
            partes.push("<div class='sep'></div>");
            partes.push("<div class='row'><span>Subtotal</span><span>$" + escapeHtml(ticket.subtotal) + "</span></div>");
            if (ticket.descuento && ticket.descuento !== "0.00") {
                partes.push("<div class='row'><span>Descuento</span><span>-$" + escapeHtml(ticket.descuento) + "</span></div>");
            }
            partes.push("<div class='row b'><span>TOTAL</span><span>$" + escapeHtml(ticket.total) + "</span></div>");
            partes.push("<div class='sep'></div>");
            partes.push("<div class='row'><span>Pago</span><span>" + escapeHtml(ticket.metodo_pago_display) + "</span></div>");
            if (ticket.efectivo && ticket.efectivo !== "0.00") {
                partes.push("<div class='row'><span>Efectivo</span><span>$" + escapeHtml(ticket.efectivo) + "</span></div>");
            }
            if (ticket.tarjeta && ticket.tarjeta !== "0.00") {
                partes.push("<div class='row'><span>Tarjeta</span><span>$" + escapeHtml(ticket.tarjeta) + "</span></div>");
            }
            if (ticket.monto_recibido && ticket.monto_recibido !== "0.00") {
                partes.push("<div class='row'><span>Recibido</span><span>$" + escapeHtml(ticket.monto_recibido) + "</span></div>");
            }
            if (ticket.cambio && ticket.cambio !== "0.00") {
                partes.push("<div class='row'><span>Cambio</span><span>$" + escapeHtml(ticket.cambio) + "</span></div>");
            }
            partes.push("<div class='sep'></div><div class='c'>¡Gracias por su compra!</div>");
        }

        return "<!DOCTYPE html><html><head><meta charset='utf-8'><style>" + css + "</style></head><body>" + partes.join("") + "</body></html>";
    }

    function imprimirTicketPOS(ticket, sucursalId, opcionesExtra) {
        const extra = opcionesExtra || {};
        const config = obtenerConfigImpresora(sucursalId);
        const ancho = extra.ancho || config.ancho;
        if (config.driver === "star_passprnt" && ticket) {
            const url = construirUrlStarPassPRNT({
                ancho: ancho,
                puerto: config.puerto,
                abrirCajon: Boolean(ticket.abrir_cajon),
                html: htmlDesdeTicket(ticket, ancho),
                backUrl: extra.backUrl || window.location.href,
            });
            window.location.href = url;
            return "star_passprnt";
        }
        window.print();
        return "navegador";
    }

    function abrirCajonStarPOS(sucursalId, backUrl) {
        const config = obtenerConfigImpresora(sucursalId);
        if (config.driver !== "star_passprnt") {
            return false;
        }
        const url = construirUrlStarPassPRNT({
            ancho: config.ancho,
            puerto: config.puerto,
            abrirCajon: true,
            html: "<!DOCTYPE html><html><head><meta charset='utf-8'></head><body></body></html>",
            backUrl: backUrl || window.location.href,
        });
        window.location.href = url;
        return true;
    }

    window.ImpresionPOS = {
        obtenerConfig: obtenerConfigImpresora,
        guardarConfig: guardarConfigImpresora,
        construirUrlStarPassPRNT: construirUrlStarPassPRNT,
        imprimirTicket: imprimirTicketPOS,
        abrirCajonStar: abrirCajonStarPOS,
    };
})();
