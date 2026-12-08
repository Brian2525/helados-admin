from django.urls import reverse


def sidebar_menu(request):

    if not request.user.is_authenticated:
        return {"sidebar_menu": []}

    if request.user.is_superuser:
        perfil = None
    else:
        perfil = request.user.perfil

    menu = []

    # ============================
    # Dashboard
    # ============================

    if request.user.is_superuser:
        menu.append({
            "titulo": "admin",
            "icono": "📊",
            "url": reverse("admin:index"),
        })
    
    if request.user.is_superuser or perfil.dashboard:

        menu.append({
            "titulo": "Dashboard",
            "icono": "📊",
            "url": reverse("dashboard:home"),
        })

    # ============================
    # Finanzas
    # ============================
    if request.user.is_superuser or perfil.finanzas:

        menu.append({
            "titulo": "Compromisos de pago",
            "url": reverse("gastos:compromisos_pago"),
        })
    


    if request.user.is_superuser or perfil.finanzas:
        
            menu.append({
                    "titulo": "Cuentas por pagar",
                    "icono": "💳",
                    "url": reverse("compras:cuenta_list"),
        
                })

     # ============================
        # Servicios
        # ============================

    if request.user.is_superuser or perfil.administracion:

            menu.append({
                "titulo": "Servicios",
                "icono": "  💳",

                "submenu": [
                    
                    {
                        "titulo": "Registrar servicio",
                        "url": reverse("servicios:create"),
                    },

                    {
                        "titulo": "Servicios pendientes",
                        "url": reverse("servicios:pendientes"),
                    },
                    {
                        "titulo": "Lista de servicios",
                        "url": reverse("servicios:list"),
                    }
                ]
                
                
            })


    # ============================
    # Reportes 
    # ==========================
    # 
    # 
    # 
    # 
    if request.user.is_superuser or perfil.administracion:

        menu.append({
            "titulo": "Reportes",
            "icono": "📊",

            "submenu": [
                 
                 {
                    "titulo": "Mensual",
                    "url": reverse("reportes:reporte_mensual_list"),
                },

                {
                    "titulo": "Promociones",
                    "url": reverse("reportes:reporte_promociones"),
                },

            ]

        })
        
                

    if request.user.is_superuser or perfil.administracion:

        menu.append({

            "titulo": "Sucursales",
            "icono": "👥",

            "submenu": [
                 
                 {
                    "titulo": "Todas",
                    "url": reverse("sucursales:list"),
                },

            

            ]

        })




    # ============================
    # Ventas
    # ============================

    


    if request.user.is_superuser or perfil.inventario or perfil.ventas:
    
            menu.append({
    
                "titulo": "Ventas",
                "icono": "🏪",
    
                "submenu": [

                     {
                        "titulo": "POS",
                        "url": reverse("ventas:pos_nueva_venta"),
                    }, 
                    {
                        "titulo": "Registrar venta",
                        "url": reverse("ventas:venta_diaria_create"),
                    },
    
                    {
                        "titulo": "Ventas diarias",
                        "url": reverse("ventas:venta_diaria_list"),
                    },
    
    
    
                ]
    
            })

    # ============================
    # Inventario
    # ============================

    if request.user.is_superuser or perfil.inventario :

        menu.append({

            "titulo": "Inventario",
            "icono": "📦",

            "submenu": [

                {
                    "titulo": "Productos",
                    "url": reverse("inventario:producto_list"),
                },
                {
                    "titulo": "Inventario diario",
                    "url": reverse("inventario:inventario_diario"), 

                },
                {
                    "titulo": "Historico de inventario diario",
                    "url": reverse("inventario:inventario_list"), 
                }, 

                {
                    "titulo": "Preparar producto",
                    "url": reverse("inventario:preparacion_list"), 
                },
                {
                   "titulo": "Recibir mercancia ",
                    "url": reverse("inventario:recepcion_list"), 
                },
                
                {  "titulo": "Merma o perdida de inventario",
                     "url": reverse("inventario:merma_list"),
                },



                {
                   "titulo": "Cierre inventario",
                    "url": reverse("inventario:cierre_inventario"), 
                }, 
               

            ]

        })

    # ============================
    # Finanzas
    # ============================

    if request.user.is_superuser or perfil.finanzas or perfil.gastos:

        menu.append({

            "titulo": "Gastos",
            "icono": "💰",

            "submenu": [

                {
                    "titulo": "Crear",
                    "url": reverse("gastos:create"),
                },

                {
                    "titulo": "Listado",
                    "url": reverse("gastos:list"),
                },

                {
                    "titulo": "Categorías",
                    "url": reverse("gastos:categoria_list"),
                },

                {
                    "titulo": "Servicios recurrentes",
                    "url": reverse("servicios:list"),
                },

            ]

        })

    # ============================
    # Nómina
    # ============================

    if request.user.is_superuser or perfil.nomina:

        menu.append({

            "titulo": "Nómina",
            "icono": "👥",

            "submenu": [
                 
                 {
                    "titulo": "Pendiente",
                    "url": reverse("nomina:pendientes"),
                },

                {
                    "titulo": "Historial",
                    "url": reverse("nomina:historial"),
                },

                {
                    "titulo": "Empleados",
                    "url": reverse("nomina:empleado_list"),
                },

            ]

        })

    return {
        "sidebar_menu": menu
    }