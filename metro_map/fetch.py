"""Read one workflow run and its jobs from the GitHub REST API (standard library only).

Only the fields the map uses are kept, so the saved JSON is small and safe to commit.
"""
from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from typing import Any, Callable

API = "https://api.github.com"
RUN_FIELDS = ("id", "name", "run_number", "event", "status", "conclusion", "head_sha", "head_branch",
              "display_title", "run_started_at", "updated_at", "html_url")
JOB_FIELDS = ("name", "status", "conclusion", "started_at", "completed_at")
STEP_FIELDS = ("number", "name", "status", "conclusion", "started_at", "completed_at")

Getter = Callable[[str], Any]


def token_from_env() -> str | None:
    return os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")


def http_getter(token: str | None) -> Getter:
    def get(path: str) -> Any:
        req = urllib.request.Request(API + path, headers={
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "pipeline-metro-map",
            **({"Authorization": f"Bearer {token}"} if token else {}),
        })
        with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310 (fixed https host)
            return json.load(resp)
    return get


def _pick(d: dict, keys: tuple[str, ...]) -> dict:
    return {k: d.get(k) for k in keys}


def latest_run_id(get: Getter, repo: str, workflow: str, branch: str | None = None) -> int:
    query = {"status": "completed", "per_page": "1", **({"branch": branch} if branch else {})}
    path = f"/repos/{repo}/actions/workflows/{urllib.parse.quote(workflow, safe='')}/runs?{urllib.parse.urlencode(query)}"
    runs = get(path).get("workflow_runs") or []
    if not runs:
        raise ValueError(f"No completed runs of {workflow} in {repo}" + (f" on {branch}" if branch else ""))
    return int(runs[0]["id"])


def fetch_run(get: Getter, repo: str, run_id: int) -> dict:
    run = get(f"/repos/{repo}/actions/runs/{run_id}")
    jobs: list[dict] = []
    page = 1
    while True:
        batch = get(f"/repos/{repo}/actions/runs/{run_id}/jobs?per_page=100&page={page}")
        jobs.extend(batch.get("jobs") or [])
        if len(jobs) >= int(batch.get("total_count", 0)) or not batch.get("jobs"):
            break
        page += 1
    return {
        "repository": repo,
        "run": _pick(run, RUN_FIELDS),
        "jobs": [{**_pick(j, JOB_FIELDS), "steps": [_pick(s, STEP_FIELDS) for s in j.get("steps") or []]} for j in jobs],
    }
