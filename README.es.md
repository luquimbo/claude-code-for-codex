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

El redactor y el revisor mantienen conversaciones independientes. Codex retoma la que corresponde y comprueba qué cambió.

## Elegí el alcance

| Trabajo | Qué puede hacer Claude |
| --- | --- |
| Textos, planes y análisis | Recibe el contexto y los documentos de texto seleccionados. Trabaja sin acceso a la terminal, a herramientas de archivos ni a MCP. |
| Revisión de código | Lee el material y busca evidencia en el repositorio. Codex comprueba cada hallazgo. |
| Implementación | Puede editar archivos y ejecutar comandos en el mismo worktree. Codex revisa los cambios y las pruebas. |

En un repositorio también podés pedir **modo chat** para trabajar solo con texto. Para código, comenzá en la raíz del worktree. Usá proyectos de confianza. La verificación de Git detecta cambios después de la ejecución y tiene límites. Publicar, desplegar o enviar mensajes requiere autorización aparte.

Elegí el modelo y el esfuerzo una vez por tarea. La opción predeterminada es Opus 5.5 Medium. `1c` selecciona Opus 5.5 High en el menú inicial. La disponibilidad depende de tu CLI y tu cuenta.

## Privacidad y problemas frecuentes

El contexto seleccionado se envía a Claude a través de su CLI. Las revisiones de Git pueden incluir código, cambios locales, asuntos de commits y archivos de texto sin seguimiento. Revisá el material antes de compartirlo. Los registros locales en `~/.codex/claude-code-for-codex/` pueden contener información privada.

- Si las skills no aparecen, ejecutá `codex plugin list --marketplace claude-code-for-codex` y abrí un chat nuevo.
- Si falla la autenticación, revisá `claude auth status`. El plugin requiere la suscripción y rechaza configuraciones externas de claves o proveedores.
- Si cambia un documento, revisá los cambios y pedí otra comprobación antes de aceptar.
- Si se agota la cuota, el plugin se detiene.

Plugin independiente de la comunidad mantenido por [@luquimbo](https://github.com/luquimbo). [Licencia MIT](LICENSE).
