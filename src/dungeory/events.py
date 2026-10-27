from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from dungeory.fs import file_lock
from dungeory.schemas import utcnow


class Event(BaseModel):
    ts: datetime = Field(default_factory=utcnow)
    type: str = Field(min_length=1)
    session_id: str = Field(min_length=1)
    data: dict[str, Any] = Field(default_factory=dict)


def append_event(
    path: Path,
    *,
    session_id: str,
    event_type: str,
    data: dict[str, Any] | None = None,
) -> Event:
    event = Event(type=event_type, session_id=session_id, data=data or {})
    line = event.model_dump_json() + "\n"
    with file_lock(path.with_name(path.name + ".lock")):
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(line)
            handle.flush()
            os.fsync(handle.fileno())
    return event


def read_events(path: Path, *, limit: int | None = None) -> list[Event]:
    if not path.is_file():
        return []
    events: list[Event] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            events.append(Event.model_validate_json(line))
        except ValueError:
            continue
    if limit is not None and limit > 0:
        return events[-limit:]
    return events
