from django.urls import reverse
from apps.usuarios.models import EmpresaUsuario
from apps.sucursales.acceso import (
    EMPRESA_ACTIVA,
    empresa_activa,
    empresas_administrables,
    empresas_del_usuario,
    sucursales_del_usuario,
)


def sidebar_menu(request):

    if not request.user.is_authenticated:
        return {"sidebar_menu": []}

    perfil = getattr(request.user, "perfil", None)
    empresa = empresa_activa(request)
    empresas = list(empresas_del_usuario(request.user).order_by("nombre", "pk"))
    sin_empresa = sucursales_del_usuario(request.user).filter(empresa__isnull=True).exists()
    administra_empresa = empresa is not None and empresas_administrables(request.user).filter(pk=empresa.pk).exists()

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
    
    if request.user.is_superuser or getattr(perfil, "dashboard", False):

        menu.append({
            "titulo": "Dashboard",
            "icono": "📊",
            "url": reverse("dashboard:home"),
        })

    if request.user.is_superuser or getattr(perfil, "administracion", False):
        menu.append({
            "titulo": "Compras",
            "submenu": [{
                "titulo": "Qué pedir hoy",
                "url": reverse("compras:recomendaciones"),
            }],
        })

    # ============================
    # Finanzas
    # ============================
    if request.user.is_superuser or getattr(perfil, "finanzas", False):

        menu.append({
            "titulo": "Compromisos de pago",
            "url": reverse("gastos:compromisos_pago"),
        })
    


    if request.user.is_superuser or getattr(perfil, "finanzas", False):
        
            menu.append({
                    "titulo": "Cuentas por pagar",
                    "icono": "💳",
                    "url": reverse("compras:cuenta_list"),
        
                })

     # ============================
        # Servicios
        # ============================

    if request.user.is_superuser or getattr(perfil, "administracion", False):

            menu.append({
                "titulo": "Servicios",
                "icono": "  💳",

                "submenu": [
                    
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
    if request.user.is_superuser or getattr(perfil, "administracion", False):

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
        
                

    administrador_global = request.user.is_superuser or getattr(perfil, "administracion", False)
    administra_por_membresia = EmpresaUsuario.objects.filter(
        usuario=request.user, rol=EmpresaUsuario.Rol.ADMINISTRADOR,
    ).exists()
    administracion = []
    if administrador_global or administra_por_membresia:
        administracion.append({"titulo": "Empresas", "url": reverse("sucursales:empresas")})
        administracion.append({"titulo": "Usuarios", "url": reverse("usuarios:lista")})
    administra_sucursales = administra_empresa and (
        administrador_global or EmpresaUsuario.objects.filter(
            usuario=request.user, empresa=empresa, rol=EmpresaUsuario.Rol.ADMINISTRADOR,
        ).exists()
    )
    if administra_sucursales or (empresa is None and administrador_global):
        administracion.append({"titulo": "Sucursales", "url": reverse("sucursales:list")})
    if (
        administra_empresa
        or (empresa is None and EMPRESA_ACTIVA not in request.session and empresas_administrables(request.user).exists())
        or (empresa is None and (request.user.is_superuser or getattr(perfil, "administracion", False)))
    ):
        administracion.append({"titulo": "Variantes por sucursal", "url": reverse("ventas:disponibilidad_variantes")})
    if administra_empresa and not (request.user.is_superuser or getattr(perfil, "finanzas", False) or getattr(perfil, "gastos", False)):
        administracion.append({"titulo": "Categorías de gastos", "url": reverse("gastos:categoria_list")})
    if administracion:
        menu.append({"titulo": "Administración", "submenu": administracion})




    # ============================
    # Ventas
    # ============================

    


    if request.user.is_superuser or getattr(perfil, "inventario", False) or getattr(perfil, "ventas", False):
    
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

    if request.user.is_superuser or getattr(perfil, "inventario", False) :

        menu.append({

            "titulo": "Inventario",
            "icono": "📦",

            "submenu": [

                {
                    "titulo": "Productos",
                    "url": reverse("inventario:producto_list"),
                },
                {
                    "titulo": "Asistente",
                    "url": reverse("agente"),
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

    if request.user.is_superuser or getattr(perfil, "finanzas", False) or getattr(perfil, "gastos", False):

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

    if request.user.is_superuser or getattr(perfil, "nomina", False):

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

    puede_cambiar_empresa = (len(empresas) + (1 if sin_empresa else 0)) > 1
    modo_sin_empresa = (
        (EMPRESA_ACTIVA in request.session and request.session[EMPRESA_ACTIVA] is None)
        or (not empresas and sin_empresa)
    )

    return {
        "sidebar_menu": menu,
        "empresa_activa": empresa,
        "empresas_disponibles": empresas,
        "puede_operar_sin_empresa": sin_empresa,
        "puede_cambiar_empresa": puede_cambiar_empresa,
        "modo_sin_empresa": modo_sin_empresa,
    }
