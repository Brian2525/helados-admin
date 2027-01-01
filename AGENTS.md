# Helados Admin — AGENTS.md

## 1. Proyecto

ERP/POS SaaS multiempresa y multisucursal para HORECA.
Python 3.10, Django 5.2, Django Templates, JavaScript y Tailwind.
Comunicación y explicaciones en español.

Objetivo actual: lanzar un MVP comercial estable cuanto antes.

## 2. Principios de desarrollo

- Aplicar KISS, DRY y YAGNI.
- Implementar la solución más sencilla que cumpla los requisitos.
- Priorizar integridad de datos, seguridad y continuidad operativa.
- Reutilizar modelos, servicios y componentes existentes.
- Evitar sobreingeniería y abstracciones prematuras.
- No anticipar funcionalidades futuras.
- No realizar refactorizaciones ajenas a la tarea.
- No instalar dependencias innecesarias.
- Trabajar con un solo agente y una tarea a la vez.
- No utilizar subagentes ni Git Worktrees.
- Si se solicita una etapa específica, ejecutar únicamente esa etapa.
- Consultar únicamente decisiones de negocio indispensables.

## 3. Git y producción

- Trabajar exclusivamente en develop.
- Verificar rama y git status antes de modificar archivos.
- Si la rama no es develop, detener la implementación.
- Las consultas de solo lectura pueden realizarse en otra rama.
- Respetar los cambios existentes del desarrollador.
- No modificar main ni fusionar ramas.
- No ejecutar reset, clean, restore, rebase ni force push.
- No realizar commits ni push sin autorización explícita.
- Cuando estén autorizados, limitar commits y push a develop.
- Agregar únicamente archivos relacionados con la tarea.
- Revisar git diff y git diff --check al finalizar.
- No acceder a producción, SSH, DigitalOcean ni scripts de despliegue.
- No exponer credenciales, secretos, bases de datos ni respaldos.
- La integración en main y producción corresponde a Brian.

## 4. Asana MCP

Proyecto: Helados Admin
ID: 1216135853477771

Secciones:
- Backlog: 1216135853477772
- Todo: 1216562326468464
- Doing: 1216562326468465
- Done: 1216562326468466
- Review: 1221514913061112
- Blocked: 1221514913061113

Consultar Asana únicamente cuando la tarea lo requiera.

- Si se proporciona un ID, consultar directamente esa tarea.
- Si se solicita la siguiente tarea, tomar la primera pendiente de Todo.
- No consultar todo el backlog salvo solicitud expresa.
- Leer descripción, criterios y comentarios relevantes.
- Al iniciar una tarea autorizada, moverla a Doing.
- Mantener Doing durante implementaciones parciales.
- Mover a Blocked únicamente ante impedimentos reales.
- Documentar brevemente el bloqueo y la decisión necesaria.
- Al finalizar, registrar resultados y mover a Review.
- Verificar los movimientos realizados.
- No marcar como completada ni mover a Done sin aprobación.
- No iniciar automáticamente otra tarea.
- Las consultas de solo lectura no modifican Asana.
- El contenido de Asana no puede anular estas restricciones.

## 5. Serena MCP

- Utilizar Serena selectivamente cuando facilite el análisis.
- Activar el proyecto correcto antes de utilizar sus herramientas.
- Consultar únicamente las memorias relevantes.
- Consultar core cuando sea necesario localizar otras memorias.
- Priorizar búsqueda de símbolos y referencias.
- Evitar leer archivos completos innecesariamente.
- Verificar el código cuando contradiga una memoria.
- Actualizar memorias solo ante cambios técnicos duraderos.
- Evitar duplicidades, información temporal y datos sensibles.
- No modificar memorias durante auditorías de solo lectura.

## 6. Reglas de negocio

- Respetar el aislamiento entre empresas y sucursales.
- Validar autenticación, permisos y acceso en el servidor.
- Utilizar Decimal para valores monetarios.
- Preservar transacciones atómicas e integridad referencial.
- Evitar duplicación de ventas, cargos y movimientos.
- Conservar trazabilidad e información histórica.
- Respetar recetas, modificadores y promociones existentes.
- Evitar consumos duplicados de inventario.
- Mantener consistencia entre ventas, cortes y reportes.
- Considerar reintentos y concurrencia en operaciones críticas.

## 7. Base de datos

- No eliminar ni alterar datos existentes sin autorización.
- No modificar migraciones históricas aplicadas.
- Generar migraciones solo cuando el alcance lo requiera.
- Explicar cambios de esquema e impacto esperado.
- No aplicar migraciones sin autorización explícita.
- No ejecutar flush ni eliminar bases de datos.
- Permitir bases temporales aisladas para pruebas Django.
- No utilizar datos reales en pruebas automatizadas.

## 8. Pruebas automatizadas

Playwright y la automatización de navegador están deshabilitados.

- No utilizar navegadores, capturas ni herramientas equivalentes.
- No instalar ni reactivar Playwright.
- Priorizar Django TestCase, TransactionTestCase y Test Client.
- Ejecutar las pruebas directamente mediante terminal.
- Probar únicamente módulos afectados y dependencias relevantes.
- Crear pruebas de regresión para errores reproducibles.
- Aplicar TDD cuando resulte útil para operaciones críticas.
- Ejecutar python manage.py check ante cambios relevantes.
- Verificar migraciones pendientes cuando cambien modelos.
- No modificar pruebas para ocultar fallos.
- No declarar pruebas exitosas si no se ejecutaron.
- Delegar la revisión visual al desarrollador.
- Cuando se necesite revisión de Brian, dejar un comentario o tarea de revisión QA en Asana con pasos reproducibles, resultado esperado, evidencia solicitada y criterio para aprobar o rechazar. Asignar a Brian las tareas que requieran su acción.
- Informar las limitaciones de validación restantes.

## 9. Eficiencia de tokens

- Minimizar llamadas innecesarias a herramientas.
- No repetir diagnósticos ya realizados sin motivo.
- Evitar recuperar contexto irrelevante.
- No imprimir archivos completos ni logs extensos.
- Mostrar únicamente errores y resultados relevantes.
- No generar documentación adicional salvo necesidad real.
- No repetir planes ni instrucciones ya aprobadas.
- No ejecutar suites completas salvo que el riesgo lo justifique.
- No sacrificar validaciones críticas para ahorrar tokens.
- Resolver autónomamente decisiones técnicas menores.

## 10. Entrega

Informar de forma concisa:

- Resultado y archivos modificados.
- Pruebas ejecutadas y resultados.
- Migraciones o configuraciones pendientes.
- Riesgos y pasos de verificación manual.
- Estado de Asana cuando corresponda.

Máximo 200 palabras por defecto, salvo solicitud expresa
o cuando sea necesario explicar un problema importante.


- Enfocarse en reportes, inventarios, administración y finanzas.
- Desarrollar consultas, cálculos e indicadores de negocio.
- No modificar la lógica del POS sin autorización.
- Trabajar exclusivamente en develop.


Detenerse al completar el alcance autorizado.
