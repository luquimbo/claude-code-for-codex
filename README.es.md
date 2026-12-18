# Claude Code para Codex

[English](README.md) · [Referencia de comandos](docs/cli.md) · [Privacidad y seguridad](SECURITY.md)

Pedile a Claude una revisión independiente o delegale una tarea **desde el mismo chat de Codex**. Codex reúne el contexto relevante, revisa el resultado y le pasa tus correcciones a la misma sesión de Claude.

## Instalación

Necesitás Codex con soporte de plugins, Python 3.10 o posterior, Git para instalar y Claude Code con una suscripción de Claude.ai compatible. Cada consulta consume cuota de esa suscripción.

```bash
claude auth status
codex plugin marketplace add luquimbo/claude-code-for-codex --ref main
codex plugin add claude-code-for-codex@claude-code-for-codex
```

Abrí un chat local nuevo en Codex. Escribí `$review-claude` o `$delegate-claude` y elegí la skill. Si necesitás iniciar sesión, ejecutá `claude auth login --claudeai` en tu terminal. En Windows usá el ejecutable nativo de Claude o un punto de entrada de Python.

## Probalo con un correo

En una carpeta sin repositorio, pegá este pedido.

> `$review-claude` El taller dura 45 minutos. El borrador dice «Te esperamos para una clase de una hora». Revisá si hay diferencias con lo aprobado.

El revisor debería identificar la diferencia de 15 minutos. Ahora pedile una versión corregida al redactor.

> `$delegate-claude` Redactá una invitación de menos de 40 palabras con la duración correcta. Cerrá con «Reservá tu lugar». Solo quiero el borrador.

Podés seguir en el mismo chat.

> Cambiá únicamente el asunto y conservá el cuerpo palabra por palabra.

La delegación y la revisión mantienen conversaciones independientes. Codex retoma la que corresponde y comprueba qué cambió.

## Elegí el alcance

| Trabajo | Qué puede hacer Claude |
| --- | --- |
| Textos, planes y análisis | Recibe el contexto y los documentos de texto seleccionados. Trabaja sin acceso a la terminal, a herramientas de archivos ni a MCP. |
| Revisión de código | Lee el material y busca evidencia en el repositorio. Codex comprueba cada hallazgo. |
| Implementación | Puede editar archivos y ejecutar comandos en el mismo worktree. Codex revisa los cambios y las pruebas. |

En un repositorio también podés pedir **modo chat** para trabajar solo con texto. Para código, comenzá en la raíz del worktree. Usá proyectos de confianza. La verificación de Git detecta cambios después de la ejecución y tiene límites. Publicar, desplegar o enviar mensajes requiere autorización aparte.

Podés usar Claude al mismo tiempo desde tareas de Codex en distintos worktrees de Git. Cada worktree ejecuta una tarea de Claude por vez. Las tareas de solo texto también van de a una entre sí. Antes, actualizá todas las sesiones abiertas de Codex a la versión 1.6.0.

## Elegí cuánto contexto compartir

Las dos skills sirven para desarrollo, revisión de arquitectura, pruebas, diseño, investigación, análisis, estrategia, redacción y otras tareas. Codex prepara un único mensaje con el objetivo, las decisiones y correcciones, el estado actual, la evidencia, los límites y los criterios de aceptación. En desarrollo incluye el worktree, la rama, los archivos relevantes y las pruebas que ya se hicieron.

| Opción | Ejemplo de pedido en Codex |
| --- | --- |
| Resumen detallado (`handoff`, predeterminado) | `$delegate-claude Implementá la validación que acordamos. Incluí las dos alternativas descartadas y sus motivos.` |
| Mensajes seleccionados (`selected`) | `$review-claude Revisá la propuesta. Adjuntá solo mis dos mensajes con los requisitos de accesibilidad.` |
| Conversación completa (`full`) | `$delegate-claude Usá toda la conversación visible de este chat y prepará el plan de migración.` |
| Preguntar siempre (`ask`) | `Guardá para ambas skills que me preguntes qué contexto compartir en cada tarea nueva.` |

Podés elegir para una tarea o pedir que se guarde la preferencia para ambas skills. Para volver al valor inicial, pedí «Usá siempre un resumen detallado». Codex requiere autorización concreta para compartir mensajes. La elección guardada por sí sola no autoriza enviar el historial. El modo completo incluye el texto visible del usuario y las respuestas finales. Quedan fuera adjuntos, secretos, instrucciones internas, trazas y otros chats. Si falta historial o el mensaje supera los 180.000 bytes, Codex te ofrece acotar el contexto. El plugin no lee tu base de conversaciones. [Detalles y límites](docs/cli.md#context).

## Modelo y esfuerzo

Por defecto se usa la configuración de Claude Code. Podés pedir un cambio solo para esta tarea o pedirle a Codex que te ayude a cambiar la preferencia en Claude Code con [`/model` y `/effort`](https://code.claude.com/docs/en/model-config). Los cambios de modelo en la CLI se aplican a tareas nuevas sin actualizar el plugin. Las correcciones siguen en la misma sesión de Claude. Si configuraste variables `CLAUDEFORCODEX_MODEL` o `CLAUDEFORCODEX_EFFORT`, tienen prioridad sobre los valores de Claude.

Usá `coordinate.py status --run RUTA --brief` al recuperar una ejecución. Revisá el estado completo antes de aceptar el trabajo.
Ambos flujos priorizan los avisos de finalización y amplían el intervalo entre consultas. Si se corta la espera, Codex recupera la ejecución existente y revisa el resultado completo.

## Privacidad y problemas frecuentes

El contexto seleccionado se envía a Claude a través de su CLI. Las revisiones de Git pueden incluir código, cambios locales, asuntos de commits y archivos de texto sin seguimiento. Revisá el material antes de compartirlo. Los registros locales en `~/.codex/claude-code-for-codex/` pueden contener información privada.

- Si las skills no aparecen, ejecutá `codex plugin list --marketplace claude-code-for-codex` y abrí un chat nuevo.
- Si falla la autenticación, revisá `claude auth status`. El plugin requiere la suscripción y rechaza configuraciones externas de claves o proveedores.
- Si cambia un documento, revisá los cambios y pedí otra comprobación antes de aceptar.
- Si se agota la cuota, vence la sesión o se corta una tarea, resolvé la causa y pedile a Codex que la retome. Codex revisa los cambios parciales y sigue con la misma sesión de Claude. El plugin no reintenta ni cambia de cuenta por su cuenta.
- Si Claude está ocupado en otro chat, esperá y reenviá el pedido. El resultado anterior sigue siendo válido.
- Si no hay cambios para revisar, indicá la rama base o los archivos.
- Si aprobaste un commit y querés otro ajuste, pedile a Codex que continúe desde ahí. Comprueba el commit anterior y el contenido antes de retomar la sesión.

Plugin independiente de la comunidad mantenido por [@luquimbo](https://github.com/luquimbo). [Licencia MIT](LICENSE).
