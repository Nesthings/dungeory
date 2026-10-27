# factory-dungeon

Orquestador de una Software Factory con agentes Hermes. El estado vive fuera del repo,
en `~/.factory` (o `FACTORY_HOME`), y cada sesión es una máquina de estados con un log de
eventos auditable.

Estado actual: **M0 (spike de Hermes) y M1 (núcleo) completos**. El pipeline de agentes
llega en M2.

## Requisitos

- Python 3.12+
- Hermes instalado y autenticado contra `opencode-go`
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

# inspeccionar
factoryctl status --project demo --session <id>
factoryctl logs --project demo --session <id>
factoryctl list --project demo

# aprobar la lista de features (requiere specs/features.json)
factoryctl approve --project demo --session <id>

# reanudar una sesión bloqueada o interrumpida
factoryctl resume --project demo --session <id> --stage building --reason "..."
```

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
      ci/
      verdicts/
      transcripts/
      hermes/
```

`state.json` se escribe de forma atómica y bajo lock. `events.jsonl` es append-only y
también se serializa con `flock`, pensado para varios workers y para la TUI futura.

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

1. **M2** — Spec Writer, Builder, worktree, CI determinista y sandbox piloto.
2. **M3** — PR vía `gh`, rebase, cola de merge por proyecto.
3. **M4** — Revisor de código, Approver y loop con tope de iteraciones.
4. **M5** — Telegram, topics, botones y transcripción de audios.
5. **M6** — Endurecimiento, runbook y ADRs.
