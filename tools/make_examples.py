"""Rebuild the example maps in media/.

* framework / matrix: real runs, fetched with `metro-map fetch` from
  DWaghela007/playwright-typescript-framework and DWaghela007/test-weather-station.
* demo-stopped: the framework run edited by this script so that "Type check" fails.
  It is not a real run; it shows how a failure looks.

Run from the repository root:  python tools/make_examples.py
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from metro_map import build_network, render_svg  # noqa: E402


def stopped_demo(real: dict) -> dict:
    demo = copy.deepcopy(real)
    demo["run"].update(conclusion="failure", run_number=None, head_sha="", display_title="Demo: a type error stops the line")
    e2e, publish = demo["jobs"]
    failed = False
    for step in e2e["steps"]:
        if step["name"] == "Type check":
            step["conclusion"] = "failure"
            failed = True
        elif failed and not step["name"].startswith(("Post ", "Complete")):
            # Later steps without `if: !cancelled()` are skipped after a failure.
            if step["name"] in ("Run tests", "Prepare report for GitHub Pages"):
                step.update(conclusion="skipped", started_at=step["started_at"], completed_at=step["started_at"])
    e2e["conclusion"] = "failure"
    publish.update(conclusion="skipped", steps=[], started_at=e2e["completed_at"], completed_at=e2e["completed_at"])
    return demo


def main() -> None:
    media = ROOT / "media"
    media.mkdir(exist_ok=True)
    framework = json.loads((ROOT / "examples" / "framework-run.json").read_text(encoding="utf-8"))
    matrix = json.loads((ROOT / "examples" / "matrix-run.json").read_text(encoding="utf-8"))
    demo = stopped_demo(framework)
    (ROOT / "examples" / "demo-stopped-run.json").write_text(json.dumps(demo, indent=1, ensure_ascii=False) + "\n",
                                                            encoding="utf-8", newline="\n")
    jobs = [
        ("framework", framework, "CI PIPELINE · METRO MAP", framework["repository"]),
        ("matrix", matrix, "CI PIPELINE · MATRIX JOBS SHARE A CORRIDOR", matrix["repository"]),
        ("demo-stopped", demo, "DEMO · EDITED RUN, NOT REAL", "demo: what a failed run looks like"),
    ]
    for name, data, kicker, repo in jobs:
        net = build_network(data)
        for theme in ("light", "dark"):
            (media / f"{name}-{theme}.svg").write_text(render_svg(net, theme, kicker=kicker, repo=repo),
                                                       encoding="utf-8", newline="\n")
    print(f"wrote {len(jobs) * 2} maps -> media/")


if __name__ == "__main__":
    main()
