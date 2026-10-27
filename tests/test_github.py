from __future__ import annotations

from pathlib import Path

import pytest

from dungeory.errors import DungeoryError
from dungeory.github import GhClient
from tests.support import make_fake_gh


@pytest.fixture
def fake_gh(tmp_path: Path) -> Path:
    return make_fake_gh(tmp_path / "gh")


def test_create_view_and_update(fake_gh: Path, tmp_path: Path) -> None:
    body = tmp_path / "body.md"
    body.write_text("body\n", encoding="utf-8")
    client = GhClient(gh_bin=str(fake_gh), repo="acme/demo", cwd=tmp_path)
    assert client.find_open_pr("dungeory/x") is None
    created = client.create_draft(
        head="dungeory/x", base="main", title="[dungeory] F-001: x", body_file=body
    )
    assert created.number == 7
    assert created.is_draft
    existing = client.find_open_pr("dungeory/x")
    assert existing is not None
    updated = client.update(number=7, title="new", body_file=body)
    assert updated.url.endswith("/pull/7")
    log = Path(str(fake_gh) + ".log").read_text(encoding="utf-8")
    assert "--repo acme/demo" in log
    assert "pr create --draft" in log
    assert "api --method PATCH repos/acme/demo/pulls/7" in log


def test_mark_ready(fake_gh: Path, tmp_path: Path) -> None:
    client = GhClient(gh_bin=str(fake_gh), repo="acme/demo", cwd=tmp_path)
    ready = client.mark_ready(7)
    assert not ready.is_draft


def test_missing_gh_binary(tmp_path: Path) -> None:
    client = GhClient(gh_bin=str(tmp_path / "missing"), repo="acme/demo")
    with pytest.raises(DungeoryError, match="gh binary not found"):
        client.find_open_pr("dungeory/x")


def test_gh_failure_is_reported(fake_gh: Path, tmp_path: Path) -> None:
    body = tmp_path / "body.md"
    body.write_text("body\n", encoding="utf-8")
    client = GhClient(gh_bin=str(fake_gh), repo="acme/demo", cwd=tmp_path)
    with pytest.raises(DungeoryError, match="unexpected args"):
        client._run(["unknown", "command"])
