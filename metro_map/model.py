"""Turn a GitHub Actions run (run + jobs + steps, as the REST API returns them) into a metro network.

    station  = a step (bookkeeping steps such as "Set up job" and "Post ..." are left out)
    line     = a job
    corridor = jobs that ran at the same time with the same steps (a matrix), drawn as parallel lines
    segment  = jobs that overlap in time; segments follow each other left to right, joined at interchanges
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

HIDDEN_STEPS = ("Set up job", "Complete job")
MAX_NAME = 24


class State:
    PASSED = "passed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    SKIPPED = "skipped"
    RUNNING = "running"
    PENDING = "pending"

    STOPS_TRAIN = ("failed", "cancelled", "running", "pending")


def state_of(status: str | None, conclusion: str | None) -> str:
    """GitHub's status/conclusion pair → one station state."""
    if status in ("in_progress",):
        return State.RUNNING
    if status in ("queued", "waiting", "pending", "requested"):
        return State.PENDING
    return {
        "success": State.PASSED, "neutral": State.PASSED,
        "failure": State.FAILED, "timed_out": State.FAILED, "startup_failure": State.FAILED,
        "cancelled": State.CANCELLED,
        "skipped": State.SKIPPED,
        "action_required": State.PENDING, "stale": State.CANCELLED,
    }.get(conclusion or "", State.PENDING)


def parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def seconds(start: str | None, end: str | None) -> float | None:
    a, b = parse_time(start), parse_time(end)
    return max((b - a).total_seconds(), 0.0) if a and b else None


_USES = re.compile(r"^Run ([\w.-]+)/([\w.-]+)(?:/[\w./-]+)?@[\w.-]+$")


def station_name(step_name: str) -> str | None:
    """A short station name, or None for bookkeeping steps."""
    if step_name in HIDDEN_STEPS or step_name.startswith("Post "):
        return None
    m = _USES.match(step_name)
    if m:  # "Run actions/setup-node@v7" → "Setup node"
        name = m.group(2).replace("-", " ").replace("_", " ")
        name = name[:1].upper() + name[1:]
    else:  # a named step, or an unnamed `run:` step ("Run pytest -q"): the API can't tell them apart
        name = step_name.splitlines()[0] if step_name else "step"
    name = " ".join(name.split())
    return name if len(name) <= MAX_NAME else name[: MAX_NAME - 1].rstrip() + "…"


@dataclass
class Stop:
    name: str
    states: list[str]          # one per line in the corridor
    seconds: float | None      # longest across the corridor

    @property
    def state(self) -> str:
        """Worst state across the corridor, for the station marker."""
        for s in (State.FAILED, State.CANCELLED, State.RUNNING, State.PENDING, State.PASSED, State.SKIPPED):
            if s in self.states:
                return s
        return State.PENDING


@dataclass
class Track:
    jobs: list[str]
    stops: list[Stop]

    @property
    def label(self) -> str:
        if len(self.jobs) == 1:
            return self.jobs[0]
        return f"{common_prefix(self.jobs)} ×{len(self.jobs)}"


@dataclass
class Segment:
    tracks: list[Track]

    @property
    def columns(self) -> int:
        return max(len(t.stops) for t in self.tracks)


@dataclass
class Network:
    workflow: str
    run_number: int | None
    event: str
    sha: str
    branch: str
    title: str
    state: str
    started_at: datetime | None
    seconds: float | None
    segments: list[Segment] = field(default_factory=list)

    @property
    def tracks(self) -> list[Track]:
        return [t for s in self.segments for t in s.tracks]

    @property
    def stops(self) -> list[Stop]:
        return [stop for t in self.tracks for stop in t.stops]

    def slowest(self) -> Stop | None:
        timed = [s for s in self.stops if s.seconds is not None and s.state != State.SKIPPED]
        return max(timed, key=lambda s: s.seconds, default=None)

    def first_failure(self) -> Stop | None:
        return next((s for s in self.stops if s.state in (State.FAILED, State.CANCELLED)), None)


def common_prefix(names: list[str]) -> str:
    """Shared start of matrix job names, cut back to a word: 'pytest · Python 3.10 · …' → 'pytest · Python'."""
    prefix = names[0]
    for n in names[1:]:
        while not n.startswith(prefix):
            prefix = prefix[:-1]
    if all(n == prefix for n in names):
        return prefix
    cut = max(prefix.rfind(" "), 0)
    return prefix[:cut].rstrip(" ·-:,") or names[0]


def _job_stops(job: dict) -> list[tuple[str, str, float | None]]:
    out = []
    for step in job.get("steps") or []:
        name = station_name(step.get("name", ""))
        if name is None:
            continue
        out.append((name, state_of(step.get("status"), step.get("conclusion")),
                    seconds(step.get("started_at"), step.get("completed_at"))))
    if not out:  # a skipped or queued job has no steps: one station for the whole job
        name = station_name(job.get("name", "job")) or "job"
        out.append((name, state_of(job.get("status"), job.get("conclusion")),
                    seconds(job.get("started_at"), job.get("completed_at"))))
    return out


def build_network(data: dict) -> Network:
    """data: {"run": {...}, "jobs": [...]} with GitHub REST API field names."""
    if "jobs" not in data or "run" not in data:
        raise ValueError("Expected {'run': ..., 'jobs': [...]} as written by `metro-map fetch`")
    run = data["run"]
    jobs = sorted(data["jobs"], key=lambda j: (parse_time(j.get("started_at")) is None,
                                               parse_time(j.get("started_at")) or datetime.max.replace(tzinfo=timezone.utc),
                                               j.get("name", "")))
    # Group overlapping jobs into segments.
    segments_jobs: list[list[dict]] = []
    seg_end: datetime | None = None
    for job in jobs:
        start, end = parse_time(job.get("started_at")), parse_time(job.get("completed_at"))
        if segments_jobs and start and seg_end and start < seg_end:
            segments_jobs[-1].append(job)
            seg_end = max(seg_end, end or seg_end)
        else:
            segments_jobs.append([job])
            seg_end = end or start
    segments = []
    for group in segments_jobs:
        tracks: dict[tuple[str, ...], list[tuple[str, list]]] = {}
        for job in group:
            stops = _job_stops(job)
            tracks.setdefault(tuple(n for n, _, _ in stops), []).append((job.get("name", ""), stops))
        built = []
        for names, members in tracks.items():
            stops = [
                Stop(name, [m[1][i][1] for m in members],
                     max((m[1][i][2] for m in members if m[1][i][2] is not None), default=None))
                for i, name in enumerate(names)
            ]
            built.append(Track([m[0] for m in members], stops))
        segments.append(Segment(built))

    starts = [parse_time(j.get("started_at")) for j in data["jobs"] if j.get("started_at")]
    ends = [parse_time(j.get("completed_at")) for j in data["jobs"] if j.get("completed_at")]
    return Network(
        workflow=run.get("name", "Workflow"),
        run_number=run.get("run_number"),
        event=run.get("event", ""),
        sha=(run.get("head_sha") or "")[:7],
        branch=run.get("head_branch") or "",
        title=(run.get("display_title") or "").splitlines()[0] if run.get("display_title") else "",
        state=state_of(run.get("status"), run.get("conclusion")),
        started_at=parse_time(run.get("run_started_at")) or (min(starts) if starts else None),
        seconds=(max(ends) - min(starts)).total_seconds() if starts and ends else None,
        segments=segments,
    )


def duration(sec: float | None) -> str:
    if sec is None:
        return "—"
    sec = round(sec)
    if sec < 60:
        return f"{sec}s"
    m, s = divmod(sec, 60)
    if m < 60:
        return f"{m}m {s:02d}s"
    h, m = divmod(m, 60)
    return f"{h}h {m:02d}m"
