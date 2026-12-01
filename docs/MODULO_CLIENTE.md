# Módulo cliente de Ópticas Amaru

El cliente navega por páginas HTML, CSS y JavaScript. Django sirve la plantilla adecuada, Django REST Framework comprueba permisos y valida las operaciones y el ORM guarda los cambios en MariaDB. Los comprobantes y las recetas se abren mediante vistas autorizadas, con almacenamiento privado local o R2 según la configuración. Alwaysdata utiliza la base académica separada.

| Ubicación | Responsabilidad |
| --- | --- |
| `frontend_amaru/` y `amaru/static/` | Páginas, interfaz de la API, navegación, carrito y accesibilidad. |
| `amaru/config/` | Sesión, cookies, correo, base y configuración de cada entorno. |
| `gestion/auth.py`, `registration.py` y `recovery.py` | Inicio de sesión, altas de cuentas, verificación y recuperación. |
| `gestion/api.py`, `serializers.py`, `api_urls.py` | Permisos, contratos y rutas REST. |
| `gestion/membership.py`, `organization_qr.py` y `unions.py` | Afiliaciones, representantes y códigos con alcance por organización. |
| `gestion/agenda.py` y `services.py` | Disponibilidad, reservas, solicitudes, atenciones y auditoría. |
| `gestion/purchases.py`, `commercial.py`, `stock.py` y `benefits.py` | Precios, descuentos, stock, transferencias y revisión de comprobantes. |

## Cuenta y recuperación

El registro particular crea en una transacción el usuario y la ficha activa cuando los identificadores están disponibles. La cuenta puede ingresar de inmediato. `gestion_clientregistration` conserva la aceptación de privacidad, la autorización opcional de promociones y el método `self_service`. La bitácora registra el alta. El registro público responde con un conflicto genérico si el RUT o correo ya está asociado con una cuenta o una ficha.

Las solicitudes generadas antes de este cambio conservan su estado. El comando `python amaru/manage.py audit_legacy_registrations` cuenta los casos sin incluir datos personales. Para resolver una solicitud, el personal autorizado usa **Administración de Ópticas Amaru → Regularización de cuentas anteriores** y verifica el correo y la identidad. Un vínculo en conflicto, una afiliación o indicios de intervención administrativa requieren revisión separada. La migración `0021_activacion_particular` registra el método de alta sin activar cuentas históricas. Las solicitudes de convenios y sindicatos conservan sus flujos propios.

La protección de acceso comparte los contadores entre procesos mediante MariaDB. El tercer fallo para el mismo identificador y origen bloquea temporalmente ese par. El tiempo inicial es 900 segundos y se ajusta con `LOGIN_LOCK_SECONDS`. Existe un límite adicional por origen. La autenticación correcta elimina el contador para ese par. El registro público conserva el reto firmado, el campo trampa, la protección CSRF y cuotas antispam. Corregir campos inválidos no aumenta la cuota específica de inscripción.

En `/recuperar/` las respuestas públicas conservan el mismo mensaje para correos válidos registrados o desconocidos. Si SMTP está habilitado, el envío se limita a las cuentas activas cuyo correo se verificó en el procedimiento anterior. El registro directo comprueba el formato del correo y conserva la recuperación mediante personal autorizado, que verifica al titular en Django Admin y genera un enlace con **Preparar recuperación de contraseña**. El enlace expira en una hora, queda invalidado al cambiar la contraseña y se entrega al titular por un canal privado. La bitácora registra su generación.

Para activar correo real, configura `AMARU_SMTP_ENABLED`, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USE_TLS`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` y `DEFAULT_FROM_EMAIL` en el entorno privado, usando un remitente autorizado. Prueba la entrega y recupera una cuenta ficticia antes de habilitarlo para clientes. Los formularios de Django gestionan el cambio y la confirmación. [Autenticación y recuperación en Django](https://docs.djangoproject.com/en/5.2/topics/auth/default/).

## Convenios y agenda

La ficha de un cliente muestra atención por convenio cuando el backend comprueba vigencia y pertenencia validada. El personal puede registrar una atención particular por separado. Ambos recorridos guardan la modalidad y la ficha en `gestion_inquiry`. La referencia corta `AT-…` permite localizar una solicitud en el panel autorizado. El estado de afiliación requiere la referencia privada completa y devuelve únicamente el estado y la fecha de revisión.

El formulario de código y el QR de trabajadores son recorridos de afiliación independientes. El QR de consultas atiende preguntas de la organización. Ambos QR pueden revocarse por separado. Los representantes tradicionales pueden listar, registrar y desactivar afiliaciones de su institución. Los sindicatos habilitados mantienen su gestión de trabajadores, verificación e invitaciones. Un código por sí solo no concede beneficios ni permisos.

En **Agendamientos y contactos → Horarios semanales**, el personal autorizado puede editar la lista de horas por día. Los bloqueos puntuales se administran aparte. Cambiar el horario semanal conserva las reservas existentes y las muestra como ocupadas en el calendario. La fecha solicitada queda pendiente de aprobación.

## Catálogo, carrito e inventario

El código comercial reutiliza el SKU único de `Product`. Como convención para altas nuevas se pueden usar prefijos `ARM`, `SOL`, `SEG` y `ACC` seguidos de tres dígitos. El SKU de la variante y su código de barras tienen su propia función. El inventario permite buscar por el código del producto y muestra color, tamaño y fotografía cuando están disponibles.

El carrito guarda solamente identificadores, opciones y cantidades en `sessionStorage`. Django revalida la afiliación, el stock, los descuentos, el total y la receta antes de crear un pago. Cuando el precio o las existencias necesitan confirmación, se indica que el total sigue pendiente. La cotización aprobada habilita la transferencia. Los comprobantes quedan privados y requieren revisión. Los pagos de este despliegue siguen siendo simulados.

Las imágenes de categorías son ilustrativas con licencias registradas en `frontend_amaru/img/creditos-fotograficos.txt`. Para presentar el catálogo oficial se requieren nombres, SKU, marcas, modelos, precios, variantes, existencias, fotos autorizadas y fichas de productos de seguridad. No se completan materiales o certificaciones a partir de una fotografía.

## Verificación y publicación

Antes de aplicar `0020_experiencia_cliente`, respalda la base del destino y revisa `migrate --plan`. Hay una tabla de control temporal, una columna para fotografías de variantes y nuevas opciones para modalidades y categorías. La migración no renombra códigos comerciales ni elimina filas. Ejecuta las pruebas en una base aislada. Después de integrar a `main`, recopila estáticos por versión y comprueba la recarga de WSGI, los archivos públicos y el recorrido con registros ficticios.

La revisión aplica transacciones en altas y consumos de enlaces, reutiliza validadores, mantiene los controles de acceso en la API y evita búsquedas duplicadas del catálogo. Consulta [transacciones de Django](https://docs.djangoproject.com/en/5.2/topics/db/transactions/), [guía de despliegue de Django](https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/) y [cuadrículas CSS de MDN](https://developer.mozilla.org/en-US/docs/Web/CSS/Guides/Grid_layout).
