"""The usage-stats workflow's script, run against a real git remote.

Only GitHub's traffic API is stood in for (a ``gh`` on PATH that prints a
saved response): the script starts the branch, appends each finished day
once, and does nothing without its token.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/usage-stats.yml"


def _day(ago: int) -> str:
    return f"{datetime.now(timezone.utc) - timedelta(days=ago):%Y-%m-%d}"


def _run(tmp_path: Path, name: str, days: list[tuple[int, int, int]], token="t") -> str:
    step = yaml.safe_load(WORKFLOW.read_text())["jobs"]["clones"]["steps"][0]
    temp = tmp_path / name
    (temp / "bin").mkdir(parents=True)
    response = {
        "clones": [
            {"timestamp": f"{_day(ago)}T00:00:00Z", "count": count, "uniques": uniques}
            for ago, count, uniques in days
        ]
    }
    (temp / "response.json").write_text(json.dumps(response))
    gh = temp / "bin/gh"
    gh.write_text(f'#!/bin/sh\ncat "{temp}/response.json"\n')
    gh.chmod(0o755)
    done = subprocess.run(
        ["bash", "-e", "-o", "pipefail", "-c", step["run"]],
        env={
            **os.environ,
            "PATH": f"{temp / 'bin'}:{os.environ['PATH']}",
            "GH_TOKEN": token,
            "PUSH_TOKEN": "t",
            "REMOTE": str(tmp_path / "remote.git"),
            "RUNNER_TEMP": str(temp),
            "GITHUB_REPOSITORY": "CHART-Scope/CHART",
        },
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stderr
    return done.stdout


def _saved(tmp_path: Path) -> list[str]:
    return subprocess.run(
        ["git", "-C", str(tmp_path / "remote.git"), "show", "usage-stats:clones.csv"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.splitlines()


def test_each_finished_day_is_saved_once(tmp_path):
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)

    assert "not set" in _run(tmp_path, "no-token", [(1, 9, 9)], token="")
    refs = ["git", "-C", str(remote), "for-each-ref"]
    assert subprocess.run(refs, capture_output=True, text=True).stdout == ""

    _run(tmp_path, "first", [(3, 21, 10), (2, 0, 0), (0, 5, 4)])
    first = ["date,clones,unique_cloners", f"{_day(3)},21,10", f"{_day(2)},0,0"]
    assert _saved(tmp_path) == first

    # The next week overlaps the last: only the new day is added.
    _run(tmp_path, "second", [(3, 21, 10), (2, 0, 0), (1, 7, 3)])
    assert _saved(tmp_path) == [*first, f"{_day(1)},7,3"]
    assert "No new days" in _run(tmp_path, "third", [(1, 7, 3)])
