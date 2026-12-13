from __future__ import annotations

import json
from pathlib import Path

import pytest

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def step(n, name, conclusion="success", start="2026-12-13T03:00:00Z", end="2026-12-13T03:00:10Z", status="completed"):
    return {"number": n, "name": name, "status": status, "conclusion": conclusion, "started_at": start, "completed_at": end}


def job(name, steps, conclusion="success", start="2026-12-13T03:00:00Z", end="2026-12-13T03:01:00Z", status="completed"):
    return {"name": name, "status": status, "conclusion": conclusion, "started_at": start, "completed_at": end, "steps": steps}


def run_data(jobs, conclusion="success", **run):
    return {
        "repository": "acme/shop",
        "run": {"name": "CI", "run_number": 7, "event": "push", "status": "completed", "conclusion": conclusion,
                "head_sha": "abcdef1234567", "head_branch": "main", "display_title": "Fix cart",
                "run_started_at": "2026-12-13T03:00:00Z", **run},
        "jobs": jobs,
    }


@pytest.fixture
def framework():
    return json.loads((EXAMPLES / "framework-run.json").read_text(encoding="utf-8"))


@pytest.fixture
def matrix():
    return json.loads((EXAMPLES / "matrix-run.json").read_text(encoding="utf-8"))
