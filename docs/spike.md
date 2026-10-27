# Spike de Hermes — resultados

Fecha: 2026-10-27
Script: `scripts/spike/spike.py`
Datos crudos: `.spike-work/results.json` (ignorado por git)

## Entorno

- Hermes Agent `v0.21.7+6.g8a7a5a9` (2026-09-24), Python interno 3.14.7.
- Provider `opencode-go` con `OPENCODE_GO_API_KEY` de `~/.hermes/.env`.
- Modelo base del spike: `deepseek-v4.1-flash`.
- Cada escenario usa `HERMES_HOME` y `HOME` propios, `XDG_*` propios y un `config.yaml`
  con `terminal.home_mode: profile`. El proceso corre con una allowlist de variables de
  entorno: sin `SSH_AUTH_SOCK`, sin tokens de GitHub y sin secretos de proyecto.
- La API key se copia a `HERMES_HOME/.env`; no se imprime ni se registra.

## Resultados

Doce escenarios, todos en verde:

| Escenario | Resultado | Evidencia |
|---|---|---|
| `artifact` | OK, 38.4 s | One-shot con toolset `file` escribió `out.json` con el JSON exacto pedido |
| `stream` | OK, 26.8 s | `stream-json` con eventos `system`, `text`, `result`; `exit_code: 0` en el evento final |
| `reviewer_no_write` | OK, 25.4 s | Toolset `search` no pudo crear archivos; el agente reportó `NO_WRITE_TOOL` |
| `reviewer_none` | OK, 22.4 s | `--toolsets none` no ejecutó herramientas ni creó archivos |
| `builder_file_write` | OK, 26.3 s | Toolset `file` sí puede escribir; es apto para el builder |
| `home_a` / `home_b` | OK, 30.1 / 21.5 s | `$HOME` apuntó al home del perfil; cada uno vio su marcador y no el del otro |
| `parallel_0..4` | OK, 42–45 s | Cinco one-shots concurrentes, todos con `exit_code: 0`; pared total 44.7 s |
| Fuga a `~/.hermes` | Sin cambios | No cambiaron `memories/`, `skills/`, `sessions/`, `SOUL.md`, `config.yaml` ni `auth.json` |

El coste de arranque domina la primera ejecución de cada perfil (20–40 s por instalación
de dependencias). Una segunda ejecución en el mismo perfil tarda ~3–9 s.

## Contrato observado con Hermes

Comando que funcionó:

```bash
HERMES_HOME=<perfil> HOME=<home-del-perfil> hermes chat \
  --oneshot -Q \
  --query-file <ruta-absoluta> \
  --provider opencode-go --model <modelo> \
  --toolsets <file|terminal|none> \
  --max-turns <n> --run-budget <segundos> \
  --format stream-json \
  --in <worktree>
```

Hallazgos:

1. **`--query-file` debe ser absoluto** cuando se combina con `--in`; con ruta relativa
   Hermes sale con código 2.
2. **La salida útil es el evento `result`**: incluye `text`, `exit_code`, `tokens` y
   `duration_ms`. `stderr` trae progreso de instalación y `session_id`; no se parsea.
3. **Eventos vistos**: `system` (init), `text` (posiblemente en varios fragmentos),
   `tool_use`, `tool_result` y `result`.
4. **Códigos de salida**: `0` éxito; `1` fallo de runtime/credenciales/inicialización del
   agente; `2` error de argumentos. El runner propio añade `-1` para timeout.
5. **`--toolsets none` desactiva todas las herramientas.** `--toolsets ""` NO las
   desactiva: usa el conjunto por defecto (se notó por el salto de ~800 a ~11.500 tokens
   de entrada). Para revisores y aprobadores usar `none`.
6. **Con `none` el modelo puede alucinar una llamada a herramienta en el texto**, pero no
   se ejecuta. El runner debe validar el JSON de salida y nunca interpretar texto como
   acción.
7. **No hay toolset de archivos de solo lectura.** `file` permite leer y escribir;
   `search` solo tiene `web_search`. El revisor del MVP recibirá diff, spec y ADRs en el
   prompt y devolverá el JSON por stdout, sin herramientas.
8. **El aislamiento funciona** con `HERMES_HOME` + `HOME` + `terminal.home_mode: profile`.
9. **No se pueden clonar perfiles ya inicializados**: el venv guarda rutas absolutas y
   Hermes falla con "dependency lock is missing". Cada perfil se inicializa una vez y se
   reutiliza durante la sesión; no se copia.
10. **Paralelismo**: cinco procesos concurrentes conviven sin problema. El arranque de
    cada perfil es lo caro, no la inferencia.

## Modelos

El catálogo live devolvió 38 modelos. Verificados con un one-shot real:

| Modelo | Resultado | Rol propuesto |
|---|---|---|
| `kimi-k3.1-pro` | OK | Spec Writer |
| `deepseek-v4-pro` | OK | Builder |
| `glm-5.3` | OK | Revisor de código |
| `grok-4.7` | OK | Revisor alternativo (otra familia) |
| `deepseek-v4.1-flash` | OK | Triage, tareas utilitarias y pruebas |
| `qwen3.8-max`, `qwen3.8-flash`, `minimax-m3` | Fallan con `credentials or agent init failed` | No usar en el MVP |

El fallo de Qwen/MiniMax ocurre aunque aparezcan en `/v1/models`; no se investigó más.
Los revisores deben usar un modelo distinto al del Builder para evitar puntos ciegos
correlacionados.

## Decisiones para el MVP

- **Perfiles por rol y sesión, no por run.** Se crea `sessions/<id>/hermes/<rol>/` al
  abrir la sesión, se inicializa con un run de calentamiento y se reutiliza en las
  iteraciones. Se borra al cerrar la sesión.
- **Builder**: `--toolsets file,terminal`; escribe y ejecuta tests, pero no recibe
  credenciales. El orquestador hace commit, push y PR.
- **Spec Writer**: `--toolsets file`; escribe specs y `features.json`.
- **Revisor y Approver**: `--toolsets none`; todo el contexto va en el prompt y el
  veredicto se lee del evento `result` y se valida con pydantic. Reintento único si el
  JSON no valida; luego se escala a humano.
- **Hermes como proceso**: un run = un subprocess con timeout, `--max-turns` y
  `--run-budget`. `hermes serve` no se usa.
- **No clonar perfiles.** Si se necesita calentamiento, se paga una vez por rol.

## Riesgos residuales

- Sin contenedor, el builder con `terminal` puede intentar salir a la red. Mitigación del
  MVP: sin credenciales en el proceso, repo piloto controlado y allowlist de entorno.
- Los perfiles efímeros no eliminan el riesgo de prompt injection; solo lo acotan.
- El catálogo de modelos y los nombres pueden cambiar; el spike debe repetirse si falla
  la autenticación o un modelo desaparece.
- `--toolsets` restringe grupos, no herramientas individuales. Para escritura selectiva
  hará falta un toolset propio o MCP en una fase posterior.
