from __future__ import annotations

import json
from collections.abc import Mapping

from factory.brain import BrainContext
from factory.config import Commands
from factory.schemas import FeatureList


def _brain_block(brain: BrainContext) -> str:
    if brain.empty:
        return "(Brain vacío: no hay stack.md ni ADRs.)"
    return f"Brain en commit {brain.commit}:\n\n{brain.text}"


def spec_writer_prompt(
    *,
    project: str,
    request_path: str,
    brain: BrainContext,
    max_features: int = 6,
) -> str:
    return f"""Eres el Spec Writer de la Software Factory para el proyecto `{project}`.

Lee el request en `{request_path}` y el Brain. Divide el trabajo en features pequeñas
siguiendo FDD. Debes escribir exactamente estos archivos, en el directorio actual:

1. `features.json` con esta forma exacta:
   {{"features": [{{"id": "F-001", "title": "...", "description": "...",
     "acceptance_tests": ["..."], "paths": ["..."], "depends_on": []}}]}}
   Reglas: entre 1 y {max_features} features; IDs F-001, F-002, ...; cada feature debe
   tener al menos un test de aceptación concreto y verificable; `paths` debe listar los
   archivos o directorios que se tocarán; `depends_on` solo puede referenciar IDs del
   mismo archivo; no inventes requisitos que no estén en el request.

2. Un archivo `specs/<id>.md` por cada feature, con título, contexto, criterios de
   aceptación y archivos esperados.

Reglas estrictas:
- No escribas ningún otro archivo.
- No edites código del proyecto.
- No toques nada fuera del directorio actual.
- Si el request contradice una decisión del Brain, no escribas `features.json`:
  escribe `blocked.md` explicando el conflicto en dos o tres líneas.
- El JSON debe ser válido y no puede llevar markdown alrededor.

{_brain_block(brain)}
"""


def _features_block(features: FeatureList) -> str:
    return json.dumps(features.model_dump(mode="json"), indent=2, ensure_ascii=False)


def builder_prompt(
    *,
    project: str,
    branch: str,
    features: FeatureList,
    specs: Mapping[str, str],
    brain: BrainContext,
    commands: Commands,
    iteration: int,
) -> str:
    specs_text = "\n\n".join(
        f"### {feature_id}\n\n{body}" for feature_id, body in sorted(specs.items())
    )
    command_lines = "\n".join(
        f"- {name}: `{command}`"
        for name, command in commands.model_dump().items()
        if command.strip()
    )
    return f"""Eres el Builder de la Software Factory para el proyecto `{project}`.

Estás en un git worktree en la rama `{branch}`. Implementa TODAS las features aprobadas.

Reglas estrictas:
- Trabaja solo dentro de este worktree.
- No hagas commit, push ni crees PRs; el orquestador se encarga de git.
- No modifiques ni crees archivos dentro de `brain/`.
- No instales dependencias nuevas ni agregues librerías de terceros salvo que el Brain
  lo permita explícitamente.
- Implementa el código y actualiza o agrega tests según los criterios de aceptación.
- Ejecuta los comandos del proyecto y corrige los fallos antes de terminar:
{command_lines or "- (el proyecto no define comandos)"}
- Cuando termines, responde DONE. No pegues el diff completo en la respuesta.

Iteración: {iteration}.

## Features aprobadas

{_features_block(features)}

## Specs

{specs_text}

## Brain

{_brain_block(brain)}
"""


def reviewer_prompt(
    *,
    project: str,
    iteration: int,
    features: FeatureList,
    specs: Mapping[str, str],
    diff: str,
    diff_stat: str,
    changed_paths: list[str],
    brain: BrainContext,
) -> str:
    feature_lines = "\n".join(
        f"- {feature.id}: {feature.title}" for feature in features.features
    )
    spec_text = "\n\n".join(
        f"### {feature.id}\n\n{specs.get(feature.id, '')}" for feature in features.features
    )
    paths = "\n".join(f"- {path}" for path in changed_paths)
    return f"""Eres el revisor de código de la Software Factory para `{project}`.

Revisa el diff contra las specs y el Brain. Busca bugs reales, regresiones, problemas de
seguridad y desviaciones de las decisiones registradas. No propongas refactors cosméticos.
Solo los hallazgos `high` o `critical` bloquean; los `low` y `medium` son informativos.

Responde ÚNICAMENTE con un objeto JSON válido, sin markdown ni texto adicional:
{{"role": "code", "verdict": "pass|fail", "findings": [{{"severity": "low|medium|high|critical",
  "file": "ruta", "line": 1, "message": "explicación", "rule": "opcional"}}],
  "summary": "resumen breve"}}

Reglas:
- `verdict` debe ser `fail` si y solo si incluyes al menos un hallazgo `high` o `critical`.
- Cada hallazgo debe citar un archivo del diff; usa `line` cuando sea posible.
- No inventes archivos ni requisitos. Si no hay problemas bloqueantes, responde `pass`.
- No tienes herramientas; todo el contexto está en este prompt.
- Iteración: {iteration}.

## Features

{feature_lines}

## Specs

{spec_text}

## Archivos modificados

{paths or '(sin archivos)'}

## Diff stat

{diff_stat or '(vacío)'}

## Diff

{diff}

## Brain

{_brain_block(brain)}
"""
