# factory-dungeon

Orquestador de una Software Factory con agentes Hermes. El estado vive fuera del repo,
en `~/.factory` (o `FACTORY_HOME`), y cada sesión es una máquina de estados con un log de
eventos auditable.

Estado actual: **M0, M1 y M2 completos**. El pipeline ya escribe specs, construye en un
worktree y ejecuta CI determinista. Faltan PR, revisor y Telegram.

## Requisitos

- Python 3.12+
- Hermes instalado y autenticado contra `opencode-go`
- `OPENCODE_GO_API_KEY` en el entorno o en `~/.hermes/.env`
- `gh` autenticado para la fase de PR (M3)
- Un bot de Telegram propio antes de M5

## Instalación

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e ".[dev]"
cp .env.example .env
```

## Uso

```bash
# configuración global en $FACTORY_HOME/global/global.toml
factoryctl init

# registrar un proyecto
factoryctl project init --slug demo --repo /ruta/al/repo --github acme/demo

# crear una sesión
factoryctl new --project demo --request "Agrega un endpoint de salud"

# 1) Spec Writer: features.json + specs/*.md
factoryctl run --project demo --session <id>

# revisar y aprobar la lista de features
factoryctl approve --project demo --session <id>

# 2) Builder + CI determinista
factoryctl run --project demo --session <id>

# inspeccionar
factoryctl status --project demo --session <id>
factoryctl logs --project demo --session <id>
factoryctl list --project demo

# reanudar una sesión bloqueada o interrumpida
factoryctl resume --project demo --session <id> --stage building --reason "..."
```

El flujo de M2 termina en `reviewing`: la rama `factory/<session>` ya tiene el commit del
Builder y el CI pasó, pero todavía no se abre PR (M3) ni se ejecuta el revisor (M4).

Los requests que no vienen de la CLI se crean como `blocked_human` hasta que un humano
los revisa. `factoryctl resume --stage spec_drafted` es la aprobación explícita.

## Layout de datos

```text
$FACTORY_HOME/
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
```

`state.json` se escribe de forma atómica y bajo lock. `events.jsonl` es append-only y
también se serializa con `flock`, pensado para varios workers y para la TUI futura.

## Pipeline M2

- **Spec Writer**: perfil Hermes `sessions/<id>/hermes/spec-writer`, toolset `file`, escribe
  `features.json` y `specs/<id>.md`. Valida con pydantic y reintenta una vez.
- **Aprobación humana**: `factoryctl approve` exige que la lista de features coincida con
  la que se construirá.
- **Builder**: perfil `sessions/<id>/hermes/builder`, toolsets `file,terminal`, trabaja en
  `sessions/<id>/worktree`, rama `factory/<session>`, sin credenciales de GitHub.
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

El proyecto piloto es [`Nesthings/factory-sandbox`](https://github.com/Nesthings/factory-sandbox).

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

## Roadmap

1. **M3** — PR vía `gh`, rebase, cola de merge por proyecto.
2. **M4** — Revisor de código, Approver y loop con tope de iteraciones.
3. **M5** — Telegram, topics, botones y transcripción de audios.
4. **M6** — Endurecimiento, runbook, ADRs y limpieza de perfiles/worktrees.
