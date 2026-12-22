# Acceso personal de trabajadores por convenio y sindicato

El registro de una afiliación y el acceso autenticado son estados independientes. Una afiliación vigente permite los beneficios cuando existe una cuenta personal asociada; una ficha sin usuario no tiene credenciales.

## Convenio por código (registro manual, QR o administrativo)

1. El titular abre Convenios, ingresa el código o escanea el QR de registro. El representante o administrador también puede registrar al titular desde Trabajadores registrados.
2. Ópticas Amaru valida identidad y pertenencia. Si existe una ficha, se conserva (incluidos pedidos, recetas y cotizaciones).
3. En Trabajadores registrados, la afiliación se muestra como activa y la cuenta como pendiente de activación. El administrador o representante autorizado del mismo convenio puede pulsar **Activar cuenta / Invitar** y confirmar la entrega privada al titular verificado.
4. El enlace individual (de un solo uso y con vencimiento) se entrega al titular por un canal seguro. El titular abre el enlace en un perfil independiente del navegador, acepta la invitación y establece su contraseña.
5. Inicia sesión con su correo y contraseña. La cuenta figura como activa, puede comprar y utiliza automáticamente los beneficios vigentes.
6. Si el cliente ya tenía una cuenta vinculada, sigue utilizando esas credenciales; no se emite una invitación que permita reemplazar su contraseña.

Las fichas anteriores con correo distinto, RUT inconsistente, usuario inactivo, duplicados o afiliación conflictiva requieren revisión separada. No se fusionan ni sobrescriben datos automáticamente.

## Sindicato administrado

- **Panel del Sindicato → Crear trabajador → Crear e invitar**: entregar el enlace individual al titular. El trabajador establece su contraseña o acepta desde su cuenta personal existente.
- QR de registro sindical: **Mis trabajadores → Activar cuenta / Reemitir invitación** (también desde el listado de trabajadores del administrador). Una vez aceptada, el administrador verifica y vincula la afiliación cuando corresponde.
- Si el trabajador tiene una ficha histórica sin acceso, el administrador puede preparar la invitación tras verificar su identidad y correo. Debe indicar una referencia de verificación. El enlace no permite sustituir una cuenta existente.
- La invitación se invalida al utilizarla o al emitir otra en el mismo ámbito. El acceso personal no se elimina al finalizar un beneficio.

## Validación y despliegue

El modelo de invitaciones conserva sus registros y añade una relación opcional a la solicitud de convenio tradicional. La migración **0024_invitacion_cuenta_convenio** no elimina fichas, usuarios, pedidos o afiliaciones. No se ejecuta sobre la base de datos real desde las pruebas.

```bash
cd amaru
python manage.py test gestion.test_worker_access --settings=config.test_settings --noinput
python manage.py test gestion --settings=config.test_settings --noinput
python manage.py makemigrations --check --dry-run --settings=config.test_settings
```

Verificar en una copia MariaDB separada: migración, activación de cuenta, inicio de sesión, carrito, descuento, comprobante, revisión de pago y consulta de pedidos. El entorno SQLite aislado reproduce un fallo de concurrencia preexistente (bloqueo de tabla en registros simultáneos); no se considera evidencia de que MariaDB esté validada.

Antes de desplegar en Alwaysdata: realizar copia de seguridad, probar la migración en una copia independiente de MariaDB y revisar permisos en ambos roles. Después de aprobación, aplicar la migración y recolectar archivos estáticos con la configuración de hosting habitual. No activar contraseñas de usuarios reales desde los datos de prueba ni enviar correos automáticamente.

### Resultado local (22 de diciembre de 2026)

- 8 pruebas de integración nuevas aprobadas: acceso con código y QR, ficha anterior, cuenta previa, registro administrativo, separación entre organizaciones, reemisión y revocación del enlace, sindicato QR y ficha sindical histórica. Las pruebas de compra comprueban descuento y subida de comprobante con datos ficticios.
- Suite completa: 240 pruebas; 232 aprobadas, 7 omitidas por sus condiciones de ejecución y 1 fallida por bloqueo de SQLite en registros simultáneos. Se reprodujo ese mismo fallo en la versión anterior sin cambios.
- Comprobación de migraciones y sintaxis JavaScript satisfactoria. Pendiente: validación de MariaDB, navegación manual y despliegue.
