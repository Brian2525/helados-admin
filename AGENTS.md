# Helados Admin — Instrucciones para Codex

## Contexto

ERP y POS desarrollado en Django 5.2 y Python 3.10.
Sistema multiempresa y multisucursal.

## Metodología de desarrollo

- Analiza el problema antes de modificar código.
- Limita los cambios al alcance de la tarea solicitada.
- Divide las funcionalidades complejas en etapas revisables.
- Si se solicita una etapa, implementa únicamente esa etapa.
- Evita refactorizaciones ajenas a la tarea.
- Reutiliza funciones y servicios existentes.
- Explica las decisiones técnicas en español.

## Serena MCP

- Activa el proyecto actual en Serena al iniciar la sesión.
- Consulta las instrucciones iniciales de Serena.
- Utiliza búsqueda semántica para localizar modelos,
  funciones, clases y referencias.
- Revisa las dependencias antes de modificar símbolos
  utilizados por otros módulos.
- Evita leer archivos completos cuando puedas consultar
  únicamente los símbolos relevantes.

## Playwright MCP

- Utiliza Playwright para validar cambios de interfaz.
- Realiza pruebas únicamente en entornos locales o de prueba.
- Utiliza usuarios y datos de prueba.
- Revisa errores de consola y solicitudes fallidas.
- Comprueba las vistas del POS en escritorio y tablet.
- No realices operaciones en producción.

## Reglas de negocio

- Respeta el aislamiento entre empresas y sucursales.
- Conserva los permisos existentes.
- Evita duplicar movimientos de inventario.
- Conserva la integridad de ventas y cierres históricos.
- Utiliza Decimal para cálculos monetarios.
- Respeta las transacciones atómicas existentes.

## Base de datos

- No elimines datos sin autorización.
- No modifiques migraciones históricas aplicadas.
- Informa de los cambios de esquema necesarios.
- No ejecutes migraciones sin autorización explícita.

## Validación

- Ejecuta python manage.py check.
- Ejecuta las pruebas relacionadas con los cambios.
- Agrega pruebas de regresión cuando corresponda.
- No declares una prueba como exitosa si no se ejecutó.

## Entrega

Al finalizar, informa:

1. Qué problema se resolvió.
2. Qué archivos se modificaron.
3. Qué pruebas se ejecutaron y sus resultados.
4. Qué riesgos o pendientes existen.
5. Cómo puedo verificar manualmente el cambio.




## Gestión del conocimiento con Serena

- Consulta las memorias relevantes antes de iniciar
  funcionalidades complejas.
- Reutiliza el conocimiento existente del proyecto.
- Actualiza las memorias cuando cambien decisiones
  arquitectónicas o reglas de negocio.
- Evita almacenar información temporal o redundante.
- Nunca almacenes credenciales, contraseñas, tokens
  o datos personales en las memorias.
- Si una memoria contradice el código actual,
  verifica el código y reporta la discrepancia.

## Eficiencia de contexto

- Prioriza búsquedas de símbolos y referencias.
- Consulta únicamente los archivos necesarios.
- Evita repetir análisis ya realizados cuando
  la información siga vigente.
- Evita generar documentación que no aporte valor.
- Utiliza Playwright cuando la tarea requiera
  validación de interfaz o comportamiento web.

## Control de cambios

- Consulta git status antes de realizar modificaciones.
- Respeta los cambios existentes del desarrollador.
- No ejecutes git reset, git clean o git restore
  sin autorización explícita.
- No realices commits ni push sin autorización.
- Revisa el diff al finalizar cada implementación.
- Evita modificar archivos ajenos a la tarea.

## Desarrollo incremental

- Cuando una tarea esté dividida en procedimientos,
  ejecuta únicamente el procedimiento solicitado.
- No adelantes funcionalidades de etapas posteriores.
- Al finalizar una etapa, proporciona instrucciones
  para verificar su funcionamiento.
- Espera la aprobación del desarrollador antes de
  continuar cuando se haya solicitado revisión por etapas.