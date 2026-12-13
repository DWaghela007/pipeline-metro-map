import pytest

from conftest import job, run_data, step
from metro_map import State, build_network, duration, station_name
from metro_map.model import common_prefix, state_of


@pytest.mark.parametrize("raw, expected", [
    ("Set up job", None),
    ("Complete job", None),
    ("Post Run actions/checkout@v7", None),
    ("Run actions/checkout@v7", "Checkout"),
    ("Run actions/setup-node@v7", "Setup node"),
    ("Run github/codeql-action/init@v3", "Codeql action"),
    ("Run tests", "Run tests"),  # a named step: the "Run" stays
    ("Run pytest -q", "Run pytest -q"),
    ("Install Playwright browsers on every runner", "Install Playwright brow…"),
])
def test_station_names(raw, expected):
    assert station_name(raw) == expected


@pytest.mark.parametrize("status, conclusion, expected", [
    ("completed", "success", State.PASSED), ("completed", "neutral", State.PASSED),
    ("completed", "failure", State.FAILED), ("completed", "timed_out", State.FAILED),
    ("completed", "cancelled", State.CANCELLED), ("completed", "skipped", State.SKIPPED),
    ("in_progress", None, State.RUNNING), ("queued", None, State.PENDING),
])
def test_github_states_map_to_station_states(status, conclusion, expected):
    assert state_of(status, conclusion) == expected


def test_durations_read_like_a_timetable():
    assert [duration(x) for x in (None, 0, 9.4, 71, 3600 + 125)] == ["—", "0s", "9s", "1m 11s", "1h 02m"]


def test_real_framework_run_is_one_line_then_an_interchange(framework):
    net = build_network(framework)
    assert [len(s.tracks) for s in net.segments] == [1, 1]
    e2e, publish = (s.tracks[0] for s in net.segments)
    assert [s.name for s in e2e.stops][:5] == ["Checkout", "Setup node", "Install dependencies", "Install Playwright brow…", "Type check"]
    assert [s.name for s in publish.stops] == ["Deploy pages"]
    assert net.state == State.PASSED and net.first_failure() is None
    assert (net.slowest().name, net.slowest().seconds) == ("Run tests", 71)
    assert (net.run_number, net.event, net.sha, round(net.seconds)) == (4, "push", "6a00e1a", 168)


def test_matrix_jobs_with_the_same_steps_share_a_corridor(matrix):
    net = build_network(matrix)
    corridor = net.segments[0].tracks
    assert len(corridor) == 1 and len(corridor[0].jobs) == 4
    assert corridor[0].label == "pytest · Python ×4"
    assert net.segments[1].tracks[0].label == "Examples are up to date"
    # The corridor's time at a station is its slowest line.
    from metro_map.model import seconds
    setup_python = [seconds(s["started_at"], s["completed_at"]) for j in matrix["jobs"] if j["name"].startswith("pytest")
                    for s in j["steps"] if s["name"] == "Run actions/setup-python@v7"]
    assert len(setup_python) == 4 and corridor[0].stops[1].seconds == max(setup_python)


def test_parallel_jobs_with_different_steps_get_their_own_rows():
    data = run_data([
        job("lint", [step(1, "Run ruff")], start="2026-12-13T03:00:00Z", end="2026-12-13T03:00:30Z"),
        job("unit", [step(1, "Run pytest"), step(2, "Upload coverage")], start="2026-12-13T03:00:01Z", end="2026-12-13T03:01:00Z"),
        job("deploy", [step(1, "Ship it")], start="2026-12-13T03:02:00Z", end="2026-12-13T03:02:30Z"),
    ])
    net = build_network(data)
    assert [[t.label for t in s.tracks] for s in net.segments] == [["lint", "unit"], ["deploy"]]
    assert net.segments[0].columns == 2


def test_failure_and_skipped_job_are_reported():
    data = run_data([
        job("test", [step(1, "Run tests", "failure"), step(2, "Upload", "skipped")], conclusion="failure",
            start="2026-12-13T03:00:00Z", end="2026-12-13T03:01:00Z"),
        job("deploy", [], conclusion="skipped", start="2026-12-13T03:01:05Z", end="2026-12-13T03:01:05Z"),
    ], conclusion="failure")
    net = build_network(data)
    assert net.state == State.FAILED
    assert net.first_failure().name == "Run tests"
    assert [(s.name, s.state) for s in net.segments[1].tracks[0].stops] == [("deploy", State.SKIPPED)]


def test_common_prefix_cuts_back_to_a_word():
    assert common_prefix(["pytest · Python 3.10 · ubuntu", "pytest · Python 3.13 · windows"]) == "pytest · Python"
    assert common_prefix(["build", "build"]) == "build"
    assert common_prefix(["alpha", "beta"]) == "alpha"


def test_input_without_jobs_is_refused():
    with pytest.raises(ValueError, match="metro-map fetch"):
        build_network({"workflow_runs": []})
