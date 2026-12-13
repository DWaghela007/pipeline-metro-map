import json
import re
import xml.etree.ElementTree as ET

import pytest

from conftest import job, run_data, step
from metro_map import build_network, fetch_run, latest_run_id, render_svg
from metro_map.__main__ import main
from metro_map.render import Layout, train_route

SVG = "{http://www.w3.org/2000/svg}"


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_real_runs_render_as_valid_svg_with_a_text_alternative(framework, matrix, theme):
    for data in (framework, matrix):
        svg = render_svg(build_network(data), theme, repo=data["repository"])
        root = ET.fromstring(svg)
        assert root.get("role") == "img" and root.find(f"{SVG}title").text == root.get("aria-label")
        assert "Arrived" in svg and "The run arrived" in root.get("aria-label")


def test_slowest_stop_is_called_out(framework):
    svg = render_svg(build_network(framework))
    assert "SLOWEST STOP · Run tests 1m 11s (42% of the run)" in svg
    label = ET.fromstring(svg).get("aria-label")
    assert "Slowest stop: Run tests, 1m 11s" in label and "Deploy pages (passed, 7s)" in label


def test_train_arrives_at_the_terminus_of_a_green_run(framework):
    lay = Layout(build_network(framework))
    route, halt = train_route(lay)
    assert halt is None
    assert route.startswith("M56 262") and route.endswith(f"{lay.x(1, 0):.0f} 262")
    assert "offset-path:path('" + route + "')" in render_svg(build_network(framework))


def failing_run(fail_at="Run tests"):
    names = ["Checkout", "Run tests", "Upload report"]
    steps = []
    failed = False
    for i, n in enumerate(names, 1):
        if n == fail_at:
            steps.append(step(i, n, "failure"))
            failed = True
        else:
            steps.append(step(i, n, "skipped" if failed else "success"))
    return run_data([
        job("test", steps, conclusion="failure", start="2026-12-13T03:00:00Z", end="2026-12-13T03:01:00Z"),
        job("deploy & <ship>", [], conclusion="skipped", start="2026-12-13T03:01:05Z", end="2026-12-13T03:01:05Z"),
    ], conclusion="failure")


def test_train_stops_at_the_red_signal_of_the_first_failure():
    net = build_network(failing_run())
    route, halt = train_route(Layout(net))
    assert halt.name == "Run tests"
    svg = render_svg(net, "dark")
    ET.fromstring(svg)  # the job name's & and < are escaped
    assert "Stopped at Run tests" in svg and "animation:ping" in svg
    assert 'stroke-dasharray="4 5"' in svg  # the untravelled line is dashed
    assert "deploy &amp; &lt;ship&gt;" in svg
    assert "The run stopped at Run tests (failed)" in ET.fromstring(svg).get("aria-label")


def test_failure_in_a_parallel_row_holds_the_next_line():
    data = run_data([
        job("lint", [step(1, "Run ruff")], start="2026-12-13T03:00:00Z", end="2026-12-13T03:00:30Z"),
        job("unit", [step(1, "Run pytest", "failure")], conclusion="failure", start="2026-12-13T03:00:01Z", end="2026-12-13T03:01:00Z"),
        job("deploy", [], conclusion="skipped", start="2026-12-13T03:02:00Z", end="2026-12-13T03:02:00Z"),
    ], conclusion="failure")
    route, halt = train_route(Layout(build_network(data)))
    assert halt.name == "Run pytest"
    assert "C" not in route  # the train never took the curve into the interchange


def test_running_run_is_en_route():
    data = run_data([job("test", [step(1, "Checkout"), step(2, "Run tests", None, status="in_progress")],
                         conclusion=None, status="in_progress")], conclusion=None, status="in_progress")
    svg = render_svg(build_network(data))
    assert "En route" in svg


def test_motion_is_switched_off_for_reduced_motion(framework):
    assert "@media (prefers-reduced-motion: reduce){*{animation:none!important}}" in render_svg(build_network(framework))


def test_bad_theme_and_empty_run_are_refused(framework):
    with pytest.raises(ValueError, match="Unknown theme"):
        render_svg(build_network(framework), "neon")
    with pytest.raises(ValueError, match="no jobs"):
        render_svg(build_network(run_data([])))


def test_fetch_keeps_only_the_fields_it_needs_and_follows_pages():
    pages = {
        "/repos/a/b/actions/workflows/ci.yml/runs?status=completed&per_page=1&branch=main": {"workflow_runs": [{"id": 9}]},
        "/repos/a/b/actions/runs/9": {"id": 9, "name": "CI", "run_number": 3, "head_sha": "x", "actor": {"login": "someone"}},
        "/repos/a/b/actions/runs/9/jobs?per_page=100&page=1": {"total_count": 2, "jobs": [job("one", [step(1, "A")])]},
        "/repos/a/b/actions/runs/9/jobs?per_page=100&page=2": {"total_count": 2, "jobs": [{**job("two", []), "runner_name": "r"}]},
    }
    calls = []

    def get(path):
        calls.append(path)
        return pages[path]

    assert latest_run_id(get, "a/b", "ci.yml", "main") == 9
    data = fetch_run(get, "a/b", 9)
    assert [j["name"] for j in data["jobs"]] == ["one", "two"]
    assert "actor" not in data["run"] and "runner_name" not in data["jobs"][1]
    assert data["repository"] == "a/b" and len(calls) == 4


def test_no_completed_runs_is_a_clear_error():
    with pytest.raises(ValueError, match="No completed runs of ci.yml"):
        latest_run_id(lambda path: {"workflow_runs": []}, "a/b", "ci.yml")


def test_command_line_render(tmp_path, capsys, framework):
    src = tmp_path / "run.json"
    src.write_text(json.dumps(framework), encoding="utf-8")
    assert main(["render", str(src), "--out-dir", str(tmp_path / "out"), "--kicker", "LIVE"]) == 0
    for theme in ("light", "dark"):
        svg = (tmp_path / "out" / f"metro-{theme}.svg").read_text(encoding="utf-8")
        assert re.search(r">LIVE<", svg)
    assert "arrived in 2m 48s" in capsys.readouterr().out


def test_command_line_reports_bad_input_without_a_traceback(tmp_path, capsys):
    bad = tmp_path / "bad.json"
    bad.write_text("{}", encoding="utf-8")
    assert main(["render", str(bad)]) == 2
    assert "metro-map:" in capsys.readouterr().err
