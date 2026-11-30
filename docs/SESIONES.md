# Sesiones entre pestañas

Django guarda la sesión y el navegador envía su cookie en las pestañas del mismo perfil. La pestaña podía conservar el nombre, el menú y formularios del usuario anterior mientras las solicitudes siguientes ya enviaban la cookie de una cuenta diferente. El carrito persistía en la pestaña sin comprobar a qué sesión pertenecía. [Sesiones de Django](https://docs.djangoproject.com/en/5.2/topics/http/sessions/).

## Decisión

La aplicación conserva la autenticación por sesión, los permisos de Django y Django REST Framework, CSRF y el límite de inactividad. La autenticación independiente por pestaña requeriría una capa adicional de credenciales y una integración distinta para formularios, descargas y Django Admin. El almacenamiento de pestaña sirve para recordar qué sesión abrió una pantalla. Los permisos se resuelven en Django en cada petición. Para cuentas simultáneas se pueden usar perfiles separados de Chrome o navegadores diferentes. [Autenticación de DRF](https://www.django-rest-framework.org/api-guide/authentication/#sessionauthentication) · [Almacenamiento por pestaña](https://developer.mozilla.org/en-US/docs/Web/API/Window/sessionStorage) · [Perfiles de Chrome](https://support.google.com/chrome/answer/2364824).

## Funcionamiento

- Django emite una huella derivada de la sesión autenticada. La interfaz la envía con las solicitudes de la API, los formularios HTML y los enlaces protegidos. Si la huella difiere, se responde con HTTP 409 antes de ejecutar la vista. Las integraciones REST directas que no utilizan el flujo web conservan sus contratos y sus permisos. Una huella por sí sola no autentica a nadie.
- La pestaña verifica la sesión al volver a mostrarse, periódicamente mientras está visible y al recibir un aviso de otra pestaña. Estas verificaciones carecen de datos de identidad y no renuevan la cookie ni el plazo de inactividad. Las consultas automáticas del panel de convenios tampoco renuevan la sesión.
- El aviso de cambio o vencimiento retira la interfaz anterior y elimina el carrito y los datos de compra en memoria de la pestaña. Pulsar **Cargar sesión actual** reconstruye el menú con la identidad autenticada por Django. El carrito se conserva al recargar con la misma sesión y durante un inicio explícito de invitado a cliente en esa pestaña.
- El cierre de sesión afecta a todas las pestañas del mismo perfil. Si se usa el formulario clásico de Django o se cambia la contraseña y la sesión rota, es posible que esa pestaña también solicite cargar la sesión actual. Un cambio de sesión no reenvía los formularios.

El navegador conserva solamente una huella de contexto por pestaña. La sesión real sigue en MariaDB y su cookie se envía por HTTPS en el hosting. La protección CSRF, el bloqueo de intentos y el alcance de cada rol mantienen sus comprobaciones. [CSRF en Django](https://docs.djangoproject.com/en/5.2/ref/csrf/).
