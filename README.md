# DUNGEORY

DUNGEORY es un orquestador de agentes Hermes para construir software. El estado vive fuera del repo,
en `~/.dungeory` (o `DUNGEORY_HOME`), y cada sesión es una máquina de estados con un log de
eventos auditable.

Estado actual: **M0, M1, M2, M3, M4 y la TUI completos**. El pipeline escribe specs,
construye en un worktree, ejecuta CI, rehace rebase, abre un PR, lo revisa con un LLM,
aplica el gate humano y lo marca listo. Falta Telegram y el endurecimiento final.

## Requisitos

- Python 3.12+
- Hermes instalado y funcionando con al menos un proveedor
- Las API keys de los proveedores que uses, en el entorno, `$DUNGEORY_HOME/.env` o
  `~/.hermes/.env`
- `gh` autenticado para PR, revisión y merge
- OpenCode 1.18+ y `opencode providers` configurado si usas `backend = "opencode"`
- Un bot de Telegram propio antes de M5

## Instalación

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e ".[dev]"
# opcional: credenciales en ~/.dungeory/.env
mkdir -p "$HOME/.dungeory"
cp .env.example "$HOME/.dungeory/.env"
```

## Uso

```bash
# configuración global en $DUNGEORY_HOME/global/global.toml
dungeory init

# registrar un proyecto
dungeory project init --slug demo --repo /ruta/al/repo --github acme/demo

# crear una sesión
dungeory new --project demo --request "Agrega un endpoint de salud"

# 1) Spec Writer: features.json + specs/*.md
dungeory run --project demo --session <id>

# revisar y aprobar la lista de features
dungeory approve --project demo --session <id>

# 2) Builder + CI determinista
dungeory run --project demo --session <id>

# 3) Rebase, CI final, push y PR draft
dungeory publish --project demo --session <id>

# 4) Revisor de código + Approver + PR listo
dungeory review --project demo --session <id>

# inspeccionar
dungeory status --project demo --session <id>
dungeory logs --project demo --session <id>
dungeory list --project demo

# reanudar una sesión bloqueada o interrumpida
dungeory resume --project demo --session <id> --stage building --reason "..."

# tras mergear el PR en GitHub, cerrar la sesión
dungeory sync-pr --project demo --session <id>

# proveedores por módulo
dungeory providers list --project demo
dungeory providers check --project demo --role builder

# dashboard de solo lectura
dungeory tui --project demo
dungeory tui --project demo --session <id>
```

El flujo de M4 termina en `pr_opened`: el revisor LLM aprobó, el PR quedó listo y el gate
humano es el merge en GitHub. `sync-pr` detecta el merge y pasa la sesión a `done`. Si el
revisor encuentra un hallazgo `high` o `critical`, vuelve a `reworking` y el loop tiene un
tope de iteraciones.

Los requests que no vienen de la CLI se crean como `blocked_human` hasta que un humano
los revisa. `dungeory resume --stage spec_drafted` es la aprobación explícita.

## Layout de datos

```text
$DUNGEORY_HOME/
  global/global.toml
  projects/<slug>/
    project.toml
    sessions/<id>/
      state.json
      events.jsonl
      request.md
      features.json
      specs/
      reviews/
      verdicts/
      ci/<iteracion>.json
      transcripts/
      hermes/<rol>/
      worktree/
      pr-body.md
```

`state.json` se escribe de forma atómica y bajo lock. `events.jsonl` es append-only y
también se serializa con `flock`, pensado para varios workers y para la TUI futura.

## Proveedores por módulo

Hermes es el backend por defecto. DUNGEORY no habla con los SDKs de cada proveedor:
delega en el backend del rol. Cada rol puede usar backend, proveedor, modelo, permisos y
fallbacks distintos.

```toml
[roles.gatekeeper]
backend = "hermes"
provider = "opencode-go"
model = "deepseek-v4.1-flash"
permissions = []

[roles.spec_writer]
backend = "hermes"
provider = "anthropic"
model = "claude-sonnet-4.6"
fallbacks = [{ provider = "openrouter", model = "anthropic/claude-sonnet-4.6" }]
permissions = ["read", "glob", "grep", "edit"]

[roles.builder]
backend = "hermes"
provider = "openai"
model = "gpt-5.4"
fallbacks = [{ provider = "openrouter", model = "openai/gpt-5.4" }]
permissions = ["read", "edit", "bash", "glob", "grep"]

[roles.code]
backend = "opencode"
provider = "opencode-go"
model = "glm-5.3"
permissions = []
context = "fresh"
```

Roles disponibles: `gatekeeper`, `spec_writer`, `builder`, `security`, `ux`, `ui`,
`code`, `approver` y `reviewer_secondary`. Los defaults actuales usan `opencode-go` y
backend `hermes`. Si un proyecto no define `[roles.*]`, hereda la configuración global.
Los proyectos con el antiguo `[models]` se migran automáticamente.

Backends:

- `hermes`: usa `--provider`, `--model` y `--toolsets`; perfil por rol/sesión.
- `opencode`: usa un agente OpenCode con los `permissions` del rol; el prompt entra por
  stdin y las sesiones se aíslan con `XDG_DATA_HOME`/`XDG_STATE_HOME`.
- `direct`: reservado; hoy no hay implementación.

En el sandbox, el revisor de código ya usa `backend = "opencode"` con un agente sin tools.

Las credenciales de Hermes se buscan en el entorno, `$DUNGEORY_HOME/.env` y
`~/.hermes/.env`; el runner copia al perfil solo las keys necesarias, con permisos `0600`.
OpenCode usa su `auth.json`, que el runner copia al data home aislado del rol/sesión con
`0600`. Si el proveedor principal falla, se reintenta con el siguiente fallback y se
guardan todos los intentos en `state`/`transcripts`.

```bash
dungeory providers list --project sandbox
dungeory providers check --project sandbox --role builder
```

`list` muestra backend, permisos, proveedor, modelo, fallbacks y si la key está presente.
`check` lanza un one-shot mínimo de Hermes por target y reporta OK/error, latencia e
intentos.

Esta fase cubre API keys. Para proveedores OAuth (por ejemplo Nous o Claude Code) habrá
que copiar/renovar el `auth.json` de Hermes en el perfil efímero o usar `hermes proxy`.

## Pipeline M2

- **Spec Writer**: perfil Hermes `sessions/<id>/hermes/spec-writer`, toolset `file`, escribe
  `features.json` y `specs/<id>.md`. Valida con pydantic y reintenta una vez.
- **Aprobación humana**: `dungeory approve` exige que la lista de features coincida con
  la que se construirá.
- **Builder**: perfil `sessions/<id>/hermes/builder`, toolsets `file,terminal`, trabaja en
  `sessions/<id>/worktree`, rama `dungeory/<session>`, sin credenciales de GitHub.
- **Brain**: se inyecta `brain/stack.md` y `brain/adr/*.md`; se registra commit y versión.
  Un cambio del Brain bloquea la sesión. El Builder no puede modificar `brain/`.
- **CI determinista**: ejecuta los comandos de `[commands]` del `project.toml` en el
  worktree, sin secretos en el entorno, y guarda `ci/<iteracion>.json`.
- **Git**: el orquestador hace el commit; el agente nunca hace commit ni push.

Ejemplo de comandos para el sandbox:

```toml
[commands]
test = "python3 -m unittest discover -s tests -v"
lint = "python3 -m compileall -q sandbox_math tests"
```

El proyecto piloto es [`Nesthings/dungeory-sandbox`](https://github.com/Nesthings/dungeory-sandbox).

## Pipeline M3

- **Publicación serializada**: un lock por proyecto en
  `$DUNGEORY_HOME/projects/<slug>/.publish.lock` evita que dos sesiones publiquen a la vez.
- **Rebase antes del push**: `git fetch origin <base>` + `git rebase origin/<base>`.
  Si hay conflicto, la sesión pasa a `blocked_human` y el worktree queda limpio.
- **CI otra vez**: se ejecutan los comandos del proyecto sobre el árbol rebasado y se
  guarda `ci/publish-<iteracion>.json`. Si falla, vuelve a `reworking`.
- **Push seguro**: `git push --force-with-lease` solo si la rama remota ya existía.
- **PR draft idempotente**: si ya hay un PR abierto para la rama, se actualiza el cuerpo
  con `gh api`; si no, se crea con `gh pr create --draft`.
- **Cuerpo del PR**: sesión, rama, Brain, features, specs, resultado de CI y request.

PR de ejemplo: <https://github.com/Nesthings/dungeory-sandbox/pull/3>.

## Pipeline M4

- **Revisor de código**: perfil `sessions/<id>/hermes/reviewer`, `--toolsets none`, modelo
  `glm-5.3` (distinto al Builder). Recibe diff, specs, Brain, stat y paths; no tiene acceso
  al repo ni credenciales.
- **Salida estructurada**: JSON validado con pydantic (`Review`). Un JSON inválido se
  reintenta una vez; después la sesión pasa a `blocked_human`.
- **Approver determinista**: `Verdict.from_reviews`; solo `high`/`critical` bloquean. Un
  `fail` exige al menos un hallazgo bloqueante.
- **Loop**: si falla y quedan iteraciones, vuelve a `reworking`; el Builder y la CI corren
  de nuevo y `publish` actualiza el PR. Al llegar al tope, `blocked_human`.
- **Gate humano**: por defecto `approval = "pr"`, así que todo PR requiere merge humano.
  `gates/human.py` implementa además la política `direct` por allowlist, dependencias y
  tamaño de diff; el auto-merge queda fuera de M4.
- **Comentario en el PR**: el veredicto y los hallazgos se publican como comentario.
- **PR listo**: si el revisor aprueba, `gh pr ready` saca el PR de draft y la sesión pasa
  a `pr_opened`.
- **Cierre**: `dungeory sync-pr` consulta el estado; mergeado -> `done`, cerrado sin
  merge -> `blocked_human`.

Artefactos por iteración: `reviews/code-<iteracion>.json`, `.raw.txt`, `.md` y
`verdicts/<iteracion>.json`.

PR de ejemplo ya revisado y listo: <https://github.com/Nesthings/dungeory-sandbox/pull/3>.

## TUI

```bash
dungeory tui --project sandbox
dungeory tui --project sandbox --session 20261027-180325-6731
```

![TUI de The Living Dungeon](docs/tui-living.svg)

![TUI con The Forgekeeper activo](docs/tui-living-active.svg)

- **THE ARCHITECT** (Brain) arriba a todo el ancho, con stack, ADRs, commit y versión.
- Flujo horizontal: **THE GATEKEEPER → THE SCRIBE → THE FORGEKEEPER →
  [THE INQUISITOR / THE ORACLE / THE ARTIFICER / THE EXAMINER] → THE ARBITER**.
- **THE GATEKEEPER** está partido en dos sub-rectángulos: arriba su personaje y
  abajo el modelo conectado con punto verde más el cuadro de texto del request.
- Los paneles usan el marco biselado de tres filetes del documento: filo exterior
  claro/oscuro, hueco casi negro, segundo filete invertido y esquinas macizas.
- Los cuatro revisores van apilados en una columna, en el orden pedido. Para
  priorizar el personaje muestran solo el título y el dibujo; se omite el texto
  verbose y la línea de estado.
- Cada panel intenta mostrar su personaje animado. El personaje se ajusta a la caja
  mayor con la proporción natural de su módulo y se centra; nunca se estira.
- Paneles con área de personaje menor de 9 filas muestran una versión compacta. Los
  revisores, por altura, quedan en una tira de 2×1 y el Architect en 8×4.
- El brillo del marco indica el módulo activo: el activo va a tono máximo y los demás
  atenuados. El estado va en la segunda línea interior: verde OK, color del módulo en
  RUNNING, ámbar PENDING, gris WAITING.
- **Shift+Tab** (o Shift+←/→) cambia el módulo enfocado; **Tab** avanza.
- El selector de modelos solo muestra el módulo actual, no todos los módulos.
- La barra inferior es una sola línea: agente/modelo conectado + proyecto, estado,
  iteración y PR. No hay footer ni ayudas duplicadas.
- **Ctrl+N** lleva el foco al cuadro de texto de The Gatekeeper. Escribe un request y
  pulsa **Enter** para crear una sesión nueva; no lanza el pipeline automáticamente.
- **Enter** sobre el módulo enfocado abre el despliegue de modelos disponibles para ese
  módulo. Elige uno y se guarda como override en el `project.toml` del proyecto.
- El modelo y el indicador de conexión de abajo siguen al módulo enfocado: al moverte
  con Shift+Tab, cambia el agente mostrado.
- También puedes hacer clic en un módulo para enfocarlo; si tiene agente, lo selecciona.
- `r` refresca, `q` sale. La TUI es de solo lectura salvo el alta de requests y refresca
  cada 2 segundos.
- `DUNGEORY_TUI_DEBUG=1 dungeory tui ...` escribe `tui-debug.log` con panel, área,
  personaje, tamaño natural y ratio para comprobar que no hay estiramiento.
- Los revisores Seguridad/UX/UI aparecen como `pendiente`: ya tienen proveedor/modelo
  configurado, pero su revisión todavía no está implementada.

## Desarrollo

```bash
ruff check .
mypy src tests
pytest
```

El CI de GitHub Actions corre los tres comandos.

## Documentos

- [`docs/spike.md`](docs/spike.md): resultados del spike de Hermes, contrato del runner,
  modelos verificados y decisiones de integración.
- [`docs/opencode-spike.md`](docs/opencode-spike.md): validación de OpenCode como revisor
  de código, permisos, stdin y comparación con Hermes.

## Roadmap

1. **M5** — Telegram, topics, botones y transcripción de audios.
2. **M6** — Endurecimiento, runbook, ADRs y limpieza de perfiles/worktrees.
