## Integración con Asana MCP

Proyecto: Helados Admin
Project ID: 1216135853477771

### Selección de tareas

- Consultar Asana cuando el usuario solicite
  trabajar sobre el backlog.
- Seleccionar únicamente tareas de Ready for Codex,
  salvo que el usuario indique otra tarea.
- Priorizar P0, después P1 y finalmente P2.
- Revisar dependencias antes de iniciar.
- Trabajar sobre una sola tarea por sesión,
  salvo indicación explícita.
- No asumir requisitos ambiguos.

### Inicio de una tarea

- Leer título, descripción, comentarios y subtareas.
- Identificar los criterios de aceptación.
- Consultar las memorias relevantes de Serena.
- Revisar el estado de Git.
- Identificar archivos y dependencias afectados.
- Presentar un plan cuando se solicite revisión
  previa o existan decisiones de negocio pendientes.
- Mover a Doing al comenzar una implementación
  autorizada.

### Implementación

- Respetar el alcance de la tarea.
- No implementar funcionalidades adicionales.
- Para errores de dinero, inventarios, permisos
  y cierres, crear primero pruebas de regresión
  cuando sea viable.
- Aplicar cambios mínimos y verificables.

### Validación

- Ejecutar las pruebas relacionadas.
- Ejecutar python manage.py check.
- Utilizar Playwright para cambios de interfaz.
- Revisar git diff y git diff --check.
- Actualizar las memorias relevantes de Serena
  cuando cambien reglas o arquitectura.

### Finalización

Cuando el usuario autorice gestionar la tarea
en Asana:

- Registrar un comentario con el resumen técnico.
- Incluir archivos modificados.
- Incluir resultados de pruebas.
- Documentar riesgos y limitaciones.
- Mover la tarea a Review si cumple los criterios.
- Mover a Blocked si existe un impedimento real.
- No marcar como completada sin aprobación.
- No realizar commits ni push sin autorización.

### Trabajo simultáneo

- Cada agente debe trabajar en una rama y
  un worktree independientes.
- No intervenir en tareas asignadas a otro agente.
- Evitar modificaciones concurrentes sobre
  los mismos archivos.
- Coordinar previamente cambios de modelos,
  migraciones y dependencias compartidas.