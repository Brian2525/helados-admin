def es_ipad(request):
    return "ipad" in request.META.get("HTTP_USER_AGENT", "").lower()


def es_navegador_movil(request):
    agente = request.META.get("HTTP_USER_AGENT", "").lower()
    if "ipad" in agente:
        return False
    return any(marca in agente for marca in ("iphone", "ipod", "android", "mobile"))
