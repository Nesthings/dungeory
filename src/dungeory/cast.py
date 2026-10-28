from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CastMember:
    key: str
    title: str
    role: str
    character: str
    accent: str


CAST: dict[str, CastMember] = {
    "brain": CastMember(
        "brain", "THE ARCHITECT", "ARQUITECTURA", "architect", "#70B278"
    ),
    "entrada": CastMember(
        "entrada", "THE GATEKEEPER", "UMBRAL", "gatekeeper", "#F4A03C"
    ),
    "spec": CastMember("spec", "THE SCRIBE", "ESPECIFICACIÓN", "scribe", "#B9A7FF"),
    "builder": CastMember(
        "builder", "THE FORGEKEEPER", "CONSTRUCCIÓN", "forgekeeper", "#FF8A3C"
    ),
    "security": CastMember(
        "security", "THE INQUISITOR", "SEGURIDAD", "inquisitor", "#A9BCC8"
    ),
    "ux": CastMember("ux", "THE ORACLE", "UX", "oracle", "#C8C2B4"),
    "ui": CastMember("ui", "THE ARTIFICER", "UI", "artificer", "#D6D2C4"),
    "code": CastMember("code", "THE EXAMINER", "CÓDIGO", "examiner", "#AEB7C2"),
    "approver": CastMember(
        "approver", "THE ARBITER", "VEREDICTO", "arbiter", "#C9C3B5"
    ),
}


def cast(key: str) -> CastMember:
    return CAST[key]
