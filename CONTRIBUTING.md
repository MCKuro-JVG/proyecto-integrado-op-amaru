# Colaboración en Ópticas Amaru

El propietario administra el acceso a `MCKuro-JVG/proyecto-integrado-op-amaru`. Un colaborador recibe permisos después de aceptar su invitación. Una persona aparece como contribuidora cuando GitHub atribuye sus commits en el historial de la rama principal. Ambos registros se consultan por separado.

## Ramas y Pull Requests

| Rama | Uso |
| --- | --- |
| `main` | Versión estable que se publica en alwaysdata. |
| `develop` | Integración y comprobación antes de preparar una versión. |
| `feature/jomian-backend` | Jomián Vargas, backend y control del despliegue. |
| `feature/sharon-cliente` | Sharon Flores, experiencia de cliente y catálogo. |
| `feature/asumi-convenios` | Asumí Munita, afiliaciones y códigos QR. |
| `fix/*`, `refactor/*` | Correcciones y mantenimiento, respectivamente. |

1. Inicia sesión con tu cuenta de GitHub y acepta la invitación en Notificaciones o en el enlace de la invitación. Configura en Git tu nombre y un correo vinculado a esa cuenta. GitHub ofrece una dirección privada para commits. [Invitación de Ópticas Amaru](https://github.com/MCKuro-JVG/proyecto-integrado-op-amaru/invitations).
2. Clona el repositorio y ejecuta `git fetch origin`. Usa `git switch --track origin/feature/sharon-cliente` para la rama de Sharon o el mismo comando con tu rama. Cuando incorpores cambios de integración, usa `git merge origin/develop` desde tu rama.
3. Haz una modificación real y revisa `git status` y `git diff`. Ejecuta las pruebas pertinentes. Incluye los pasos y los resultados que puedas reproducir.
4. Crea un commit con un título breve en presente, por ejemplo `Corrige el estado vacío de mis pedidos`. Sube con `git push -u origin feature/tema`.
5. Abre un Pull Request hacia `develop`. Explica el problema, la solución y las pruebas. Solicita aprobación a otra persona del equipo y resuelve sus observaciones antes de integrar.
6. Abre un Pull Request de `develop` a `main` para publicar cambios probados. El despliegue usa el commit integrado en `main` y deja constancia del resultado en el registro de pruebas.

La coautoría se usa cuando hay colaboración comprobable en el cambio. Los aportes previos con evidencia se incorporan mediante nuevos commits de su autora. Conservamos el historial y excluimos credenciales, volcados, notas con datos personales y archivos privados.

## Primeros aportes

| Integrante | Tarea inicial y criterio de revisión |
| --- | --- |
| Jomián Vargas | Documentar cómo comprobar el respaldo y las migraciones en una copia de prueba de MariaDB. El PR debe incluir el plan ejecutado y el resultado sin exponer datos ni credenciales. |
| Sharon Flores | Probar alta, acceso y carrito del cliente en escritorio y móvil. Entregar una mejora acotada a un hallazgo reproducible y sus pasos de verificación. |
| Asumí Munita | Ampliar las pruebas de registro por QR. El PR debe verificar que la solicitud queda pendiente y que los beneficios se habilitan solo con afiliación vigente y validada. |

Sharon y Asumí cuentan con invitaciones al rol de colaboradora con escritura. El acceso se habilita cuando cada una la acepta con su propia cuenta. La administración del repositorio queda a cargo de su propietario. [Permisos e invitaciones de GitHub](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/repository-access-and-collaboration/permission-levels-for-a-personal-account-repository).

## Registro de pruebas

Usa `docs/SEGUIMIENTO_CLIENTE.md` para asociar cada observación a una prueba y su resultado. En un Pull Request distingue la prueba local, la revisión visual y la comprobación en alwaysdata. Cuando una prueba requiera registros de compra o de contacto, utiliza datos ficticios y evidencia sin información privada.
