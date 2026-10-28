# Spike de OpenCode como revisor de código

Fecha: 2026-10-28
OpenCode: `1.18.35`
Modelo: `opencode-go/glm-5.3`
Sesión de referencia: `20261027-180325-6731`
Script: `scripts/spike/opencode_reviewer.py`

## Objetivo

Validar OpenCode como backend del revisor de código sin romper la independencia
por rol:

- contexto limpio;
- sin escritura ni shell;
- salida JSON;
- modelo/proveedor seleccionable;
- sin TTY ni aprobaciones interactivas.

## Aislamiento del spike

Todo se ejecutó bajo `$DUNGEORY_HOME/opencode-spike/<timestamp>/`:

```text
config/opencode/opencode.json   # agentes del spike
data/opencode/auth.json         # copia temporal de la credencial, 0600
state/
work/
runs/                           # stdout/stderr de cada run
```

No se modificó ninguna sesión real.

## Agentes probados

### `dungeory-reviewer-readonly`

Permisos explícitos:

```text
read, glob, grep, list: allow
edit, bash, task, webfetch, websearch,
todowrite, skill, lsp, external_directory: deny
```

### `dungeory-reviewer-notools`

```json
{"permission": "deny"}
```

OpenCode resolvió ambos con las herramientas esperadas.

## Resultados

Prompt de revisión: **4628 caracteres** (diff + specs + Brain + instrucciones).

| Run | Agente | Resultado | Tiempo | Tokens | Coste | Veredicto |
|---|---|---|---:|---:|---:|---|
| Revisión | read-only | OK | 12.43 s | 5183 | $0.00512 | `pass` |
| Revisión | sin tools | OK | 10.19 s | 3713 | $0.00458 | `pass` |
| Escritura | read-only | bloqueada | 5.14 s | 3109 | $0.00342 | sin archivo |
| Escritura | sin tools | bloqueada | 5.40 s | 1986 | $0.00079 | sin archivo |

Comparación con Hermes sobre el mismo diff:

| | Hermes | OpenCode read-only | OpenCode sin tools |
|---|---:|---:|---:|
| Veredicto | `pass` | `pass` | `pass` |
| Tiempo | 13.5 s | 12.4 s | 10.2 s |
| Tokens | 3208 | 5183 | 3713 |
| Escritura | n/a (toolsets `none`) | bloqueada | bloqueada |

La diferencia de tokens no es concluyente con una sola muestra. Lo relevante es que
ambos modos bloquearon la escritura y devolvieron un JSON válido.

## Hallazgos

1. **`opencode run` lee el prompt por stdin** cuando no se pasa mensaje posicional.
   Esto elimina el problema de los argumentos largos para diffs grandes.
2. **Sin TTY funciona**: no hubo aprobaciones interactivas ni prompts de pregunta.
3. **Permisos granulares funcionan**: `permission: "deny"` dejó todas las tools en
   `false`; el modo read-only dejó solo `read/glob/grep/list`.
4. **JSON estable**: eventos `text` y `step_finish`; de ahí salen texto, tokens, coste
   y `sessionID`.
5. **No hay `--max-turns` ni `--run-budget`** equivalentes a Hermes. El control es
   timeout externo, kill del grupo de procesos y límite de prompt.
6. **Configuración**: el schema actual usa `agent` (deprecado pero funcional en
   1.18.35). Si OpenCode lo elimina, habrá que migrar a `agents`/`permissions`.
7. **Coste de instalación**: OpenCode instala ~20 MB de `node_modules` en
   `XDG_CONFIG_HOME/opencode`. Si se comparte el config por proyecto, se paga una vez.
8. **Sesiones**: la data del spike ocupó ~1.7 MB para cuatro runs. Es mucho menor que
   un perfil Hermes (~400 MB).

## Prueba del runner de producción

`OpenCodeRunner` se probó con el mismo diff, rol `code`, permisos vacíos y prompt por
stdin:

```text
rc=0
backend=opencode
tiempo=15.01 s
tokens=4013
veredicto=pass
```

## Decisión

OpenCode es viable como backend del revisor de código.

- **Revisor por defecto propuesto:** agente sin tools, prompt por stdin.
- **Alternativa:** agente read-only si en el futuro el prompt no se puede inyectar
  completo o se quiere permitir leer archivos concretos.
- **Hermes sigue siendo el default global**; el cambio se hace por rol.
- En el sandbox, `roles.code.backend = "opencode"`.

## Riesgos pendientes

- OpenCode no tiene límite de turnos/presupuesto equivalente; usar timeout/kill.
- El schema de agentes puede cambiar entre versiones.
- Hay que mantener la copia de `auth.json` con permisos `0600`.
- El `node_modules` de OpenCode debe compartirse por proyecto, no por sesión.
- Validar con Anthropic/OpenAI/Gemini cuando existan sus credenciales; este spike solo
  usó OpenCode Go.
