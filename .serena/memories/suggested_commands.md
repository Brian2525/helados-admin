# Comandos de desarrollo
Desde la raíz, con el entorno Python del proyecto y las dependencias de `requirements.txt`.

- Servidor local → `python manage.py runserver`. Comprobaciones → `python manage.py check`.
- Pruebas por módulo → `python manage.py test apps.<modulo>` (p. ej. `python manage.py test apps.ventas`). Suite completa → `python manage.py test`. Ubicación de casos en `mem:testing`.
- Comandos propios → `python manage.py <comando>` con `cerrar_cajas`, `generar_nominas`, `generar_cuentas_prueba` o `cuentas_pagadas`. Revisar implementación, `--help` y efectos sobre datos antes de ejecutar.
- PowerShell admite `Get-ChildItem` y `Select-String` como alternativas a `ls` y `grep`. Para búsquedas también sirve `rg`.
- Script de despliegue en `deploy.sh`.