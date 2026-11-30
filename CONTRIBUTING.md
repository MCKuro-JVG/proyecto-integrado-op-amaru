# Colaboración en Ópticas Amaru

El propietario administra el acceso a `MCKuro-JVG/proyecto-integrado-op-amaru`. Un colaborador recibe permisos después de aceptar su invitación. Una persona aparece como contribuidora cuando GitHub atribuye sus commits en el historial de la rama principal. Ambos registros se consultan por separado.

## Ramas y Pull Requests

| Rama | Uso |
| --- | --- |
| `main` | Versión estable que se publica en alwaysdata. |
| `develop` | Integración y comprobación antes de preparar una versión. |
| `feature/modulo-cliente` | Cambios de catálogo, cuenta y experiencia de compra de esta revisión. |
| `feature/convenios`, `feature/autenticacion` | Nombres sugeridos para trabajos posteriores acotados. |
| `fix/*`, `refactor/*` | Correcciones y mantenimiento, respectivamente. |

1. Acepta la invitación con tu propia cuenta de GitHub. Configura en Git tu nombre y un correo vinculado a esa cuenta. Puedes usar la dirección privada que ofrece GitHub.
2. Clona el repositorio. Ejecuta `git switch develop` y `git pull --ff-only` antes de crear tu rama con `git switch -c feature/tema`.
3. Haz una modificación real y revisa `git status` y `git diff`. Ejecuta las pruebas pertinentes. Incluye los pasos y los resultados que puedas reproducir.
4. Crea un commit con un título breve en presente, por ejemplo `Corrige el estado vacío de mis pedidos`. Sube con `git push -u origin feature/tema`.
5. Abre un Pull Request hacia `develop`. Explica el problema, la solución y la verificación. Solicita revisión y responde las observaciones antes de integrar.
6. Abre un Pull Request de `develop` a `main` para publicar cambios probados. El despliegue usa el commit integrado en `main` y deja constancia del resultado en el registro de pruebas.

La coautoría se usa cuando hay colaboración comprobable en el cambio. Los aportes previos con evidencia se incorporan mediante nuevos commits de su autora. Conservamos el historial y excluimos credenciales, volcados, notas con datos personales y archivos privados.

## Distribución para confirmar con el equipo

| Integrante | Responsabilidades propuestas |
| --- | --- |
| Jomián | Backend, MariaDB, APIs, despliegue e integración. |
| Sharon | Módulo cliente, catálogo, compra, pruebas de interfaz y observaciones. |
| Asumí | Convenios, autenticación, validación, pruebas funcionales y documentación. |

Los nombres de las cuentas de Sharon y Asumí quedan pendientes de confirmación. Una vez confirmados, la persona propietaria puede enviar las invitaciones en **Settings → Collaborators → Add people**. Cada integrante acepta su invitación y realiza sus aportes con su cuenta. [Invitaciones de colaboradores en GitHub](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/repository-access-and-collaboration/inviting-collaborators-to-a-personal-repository).

## Registro de pruebas

Usa `docs/SEGUIMIENTO_CLIENTE.md` para asociar cada observación a una prueba y su resultado. En un Pull Request distingue la prueba local, la revisión visual y la comprobación en alwaysdata. Cuando una prueba requiera registros de compra o de contacto, utiliza datos ficticios y evidencia sin información privada.
