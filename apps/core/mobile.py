def es_navegador_movil(request):
    agente = request.META.get("HTTP_USER_AGENT", "").lower()
    return any(marca in agente for marca in ("iphone", "ipod", "android", "mobile"))
