"""Draw a Network as an animated metro map (SVG + CSS, light "paper" or dark "ink" theme).

The train rides the top route and either arrives at the terminus or stops at the red
signal of the first failed step. Everything is visible by default: with reduced motion
the train simply waits where the run ended.
"""
from __future__ import annotations

from datetime import datetime, timezone
from xml.sax.saxutils import escape

from .model import Network, State, Stop, Track, duration

W = 1000
ML, MR = 56, 142           # first station x; room on the right for slanted labels
Y0 = 262                   # main line
ROW_GAP = 152              # extra rows (parallel jobs with different steps)
GAP_V = 5.5                # distance between lines sharing a corridor
LINE_W = 4

THEMES = {
    "light": {
        "sheet": "#FBFAF6", "ink": "#16181D", "muted": "#555B66", "faint": "#8A8F98", "rule": "#E6E1D5",
        "border": "#E2DDD1", "pen": "#D9412B", "tick": "#16834A",
        "lines": ["#2F6FDB", "#16834A", "#D98E04", "#7C5CD6", "#0E9AA7", "#C2417F"],
    },
    "dark": {
        "sheet": "#10151E", "ink": "#ECE9E2", "muted": "#A2A8B3", "faint": "#6E7582", "rule": "#273041",
        "border": "#283142", "pen": "#FF6A55", "tick": "#3DD68C",
        "lines": ["#5B93F5", "#3DD68C", "#FBBF24", "#A78BFA", "#2DD4BF", "#F472B6"],
    },
}

SERIF = "Georgia, 'Iowan Old Style', 'Palatino Linotype', 'Book Antiqua', 'Times New Roman', 'DejaVu Serif', serif"
SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', 'Helvetica Neue', Arial, 'DejaVu Sans', sans-serif"
MONO = "ui-monospace, SFMono-Regular, 'Cascadia Code', Consolas, 'Liberation Mono', 'DejaVu Sans Mono', monospace"
EASE = "cubic-bezier(.2,.7,.2,1)"
MONTHS = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()

CSS = f"""
  .serif{{font-family:{SERIF}}} .sans{{font-family:{SANS}}} .mono{{font-family:{MONO}}}
  @keyframes up{{from{{opacity:0;transform:translateY(14px)}}to{{opacity:1;transform:none}}}}
  @keyframes fade{{from{{opacity:0}}to{{opacity:1}}}}
  @keyframes pop{{0%{{opacity:0;transform:scale(.2)}}70%{{opacity:1;transform:scale(1.15)}}100%{{transform:scale(1)}}}}
  @keyframes draw{{from{{stroke-dashoffset:1.02}}to{{stroke-dashoffset:0}}}}
  @keyframes ping{{0%{{transform:scale(.7);opacity:.9}}100%{{transform:scale(2.4);opacity:0}}}}
  @keyframes ride{{0%{{offset-distance:0%;opacity:0}}5%{{opacity:1}}80%,95%{{offset-distance:100%;opacity:1}}100%{{offset-distance:100%;opacity:0}}}}
  .up{{animation:up .9s {EASE} both}} .fade{{animation:fade 1s ease both}}
  .draw{{fill:none;stroke-linecap:round;stroke-linejoin:round;stroke-dasharray:1 2;animation:draw 1.4s ease-in-out both}}
  .train{{offset-rotate:auto;offset-distance:100%;animation:ride 8s ease-in-out 2s infinite both}}
  @media (prefers-reduced-motion: reduce){{*{{animation:none!important}}}}
"""


def f1(n: float) -> str:
    return f"{n:.1f}".rstrip("0").rstrip(".")


def esc(s: str) -> str:
    return escape(str(s), {'"': "&quot;"})


def stamp(dt: datetime | None) -> str:
    if dt is None:
        return ""
    return f"{dt.day} {MONTHS[dt.month - 1]} {dt.year} · {dt:%H:%M} UTC"


def _stops_train(state: str) -> bool:
    return state in State.STOPS_TRAIN


def _travelled(states: list[str]) -> bool:
    return any(s in (State.PASSED, State.FAILED, State.RUNNING) for s in states)


class Layout:
    """Positions of every station, corridor line and interchange."""

    def __init__(self, net: Network):
        self.net = net
        units, u = [], 0
        for s in net.segments:
            units.append(u)
            u += s.columns + 1  # one empty unit for the interchange
        total = max(u - 2, 1)
        self.spacing = min(86.0, (W - ML - MR) / total)
        self.seg_unit = units
        self.rows = max(len(s.tracks) for s in net.segments)
        # One colour per line, in drawing order.
        self.colour_index: dict[tuple[int, int, int], int] = {}
        k = 0
        for si, seg in enumerate(net.segments):
            for ti, tr in enumerate(seg.tracks):
                for vi in range(len(tr.jobs)):
                    self.colour_index[(si, ti, vi)] = k
                    k += 1
        widest = max((len(t.jobs) for t in net.tracks), default=1)
        self.half_max = (widest - 1) / 2 * GAP_V
        self.height = int(Y0 + (self.rows - 1) * ROW_GAP + self.half_max + 46 + 66)

    def x(self, si: int, col: float) -> float:
        return ML + (self.seg_unit[si] + col) * self.spacing

    def junction(self, si: int) -> tuple[float, float]:
        """Interchange after segment si."""
        return self.x(si, self.net.segments[si].columns), Y0

    def y(self, ti: int, vi: int, n: int) -> float:
        return Y0 + ti * ROW_GAP + (vi - (n - 1) / 2) * GAP_V


def _curve(x1: float, y1: float, x2: float, y2: float) -> str:
    if abs(y1 - y2) < .01:
        return f"L{f1(x2)} {f1(y2)}"
    dx = (x2 - x1) / 2
    return f"C{f1(x1 + dx)} {f1(y1)} {f1(x2 - dx)} {f1(y2)} {f1(x2)} {f1(y2)}"


def _variant_pieces(lay: Layout, si: int, ti: int, vi: int, tr: Track) -> list[tuple[str, bool]]:
    """Path pieces of one line, each flagged travelled (solid) or not (dashed)."""
    n, seg_count = len(tr.jobs), len(lay.net.segments)
    y = lay.y(ti, vi, n)
    states = [s.states[vi] for s in tr.stops]
    moving = _travelled(states)
    xs = [lay.x(si, i) for i in range(len(tr.stops))]
    pieces: list[tuple[str, bool]] = []
    if si > 0:
        jx, jy = lay.junction(si - 1)
        pieces.append((f"M{f1(jx)} {f1(jy)} " + _curve(jx, jy, xs[0], y), moving))
    stopped = moving and _stops_train(states[0])
    for i in range(1, len(xs)):
        pieces.append((f"M{f1(xs[i - 1])} {f1(y)} L{f1(xs[i])} {f1(y)}", moving and not stopped))
        stopped = stopped or _stops_train(states[i])
    if si < seg_count - 1:
        jx, jy = lay.junction(si)
        pieces.append((f"M{f1(xs[-1])} {f1(y)} " + _curve(xs[-1], y, jx, jy), moving and not stopped))
    return pieces


def train_route(lay: Layout) -> tuple[str, Stop | None]:
    """The train's path along the top route, and the stop where it halts (None: it arrived)."""
    d: list[str] = []
    segs = lay.net.segments
    for si, seg in enumerate(segs):
        tr = seg.tracks[0]
        n = len(tr.jobs)
        vi = (n - 1) // 2
        y = lay.y(0, vi, n)
        states = [s.states[vi] for s in tr.stops]
        if not _travelled(states):
            return " ".join(d), None if d else tr.stops[0]
        if si == 0:
            d.append(f"M{f1(lay.x(0, 0))} {f1(y)}")
        else:
            jx, jy = lay.junction(si - 1)
            d.append(_curve(jx, jy, lay.x(si, 0), y))
        for i, stop in enumerate(tr.stops):
            if i:
                d.append(f"L{f1(lay.x(si, i))} {f1(y)}")
            if _stops_train(stop.states[vi]):
                return " ".join(d), stop
        if si < len(segs) - 1:
            nxt = segs[si + 1].tracks[0]
            if not _travelled([s.states[(len(nxt.jobs) - 1) // 2] for s in nxt.stops]):
                # The next line never left: a failure elsewhere in this segment held it.
                failing = next((s for t in seg.tracks for s in t.stops if s.state in (State.FAILED, State.CANCELLED)), None)
                return " ".join(d), failing
            jx, jy = lay.junction(si)
            d.append(_curve(lay.x(si, len(tr.stops) - 1), y, jx, jy))
    return " ".join(d), None


def _station(cx: float, cy: float, stop: Stop, n: int, colour: str, t: dict, at: float) -> str:
    half = (n - 1) / 2 * GAP_V
    state = stop.state
    style = f'style="animation:pop .6s {EASE} {f1(at)}s both;transform-origin:{f1(cx)}px {f1(cy)}px"'
    if state == State.FAILED or state == State.CANCELLED:
        ring, fill, width = t["pen"], (t["pen"] if state == State.FAILED else t["faint"]), 2.6
    elif state == State.SKIPPED or state == State.PENDING:
        ring, fill, width = t["faint"], t["sheet"], 1.8
    else:
        ring, fill, width = (t["ink"] if n > 1 else colour), t["sheet"], 2.8 if n > 1 else 3
    dash = ' stroke-dasharray="2.5 2.5"' if state in (State.SKIPPED, State.PENDING) else ""
    if n > 1:
        shape = (f'<rect x="{f1(cx - 7.5)}" y="{f1(cy - half - 7.5)}" width="15" height="{f1(2 * half + 15)}" rx="7.5" '
                 f'fill="{fill}" stroke="{ring}" stroke-width="{width}"{dash}/>')
    else:
        shape = f'<circle cx="{f1(cx)}" cy="{f1(cy)}" r="7" fill="{fill}" stroke="{ring}" stroke-width="{width}"{dash}/>'
    mark = ""
    if state == State.FAILED:
        mark = (f'<path d="M{f1(cx - 3)} {f1(cy - 3)} L{f1(cx + 3)} {f1(cy + 3)} M{f1(cx + 3)} {f1(cy - 3)} L{f1(cx - 3)} {f1(cy + 3)}" '
                f'stroke="{t["sheet"]}" stroke-width="2" stroke-linecap="round"/>')
    out = f"<g {style}>{shape}{mark}</g>"
    if state in (State.FAILED, State.RUNNING):
        signal = t["pen"] if state == State.FAILED else colour
        out += (f'<circle cx="{f1(cx)}" cy="{f1(cy)}" r="{f1(9 + half)}" fill="none" stroke="{signal}" stroke-width="2" opacity=".5" '
                f'style="animation:ping 1.6s ease-out {f1(at + .6)}s infinite;transform-origin:{f1(cx)}px {f1(cy)}px"/>')
    return out


def describe(net: Network) -> str:
    stops = net.stops
    head = f"Pipeline metro map of {net.workflow}" + (f" run #{net.run_number}" if net.run_number else "")
    trigger = f", triggered by {net.event}" if net.event else ""
    fail = net.first_failure()
    if net.state == State.PASSED:
        verdict = "The run arrived: every job passed"
    elif fail is not None:
        verdict = f"The run stopped at {fail.name} ({fail.state})"
    else:
        verdict = f"Run state: {net.state}"
    slow = net.slowest()
    lines = "; ".join(f"line {t.label}: " + " → ".join(f"{s.name} ({s.state}, {duration(s.seconds)})" for s in t.stops)
                      for t in net.tracks)
    total = f" in {duration(net.seconds)}" if net.seconds is not None else ""
    slowest = f" Slowest stop: {slow.name}, {duration(slow.seconds)}." if slow else ""
    return f"{head}{trigger}. {verdict}{total}, {len(stops)} stations on {sum(len(t.jobs) for t in net.tracks)} lines.{slowest} {lines}."


def render_svg(net: Network, theme: str = "light", *, title: str = "Pipeline Metro Map",
               kicker: str = "CI PIPELINE · METRO MAP", repo: str | None = None) -> str:
    if theme not in THEMES:
        raise ValueError(f"Unknown theme {theme!r}: use one of {', '.join(THEMES)}")
    if not net.segments:
        raise ValueError("This run has no jobs to draw")
    t = THEMES[theme]
    lay = Layout(net)
    H = lay.height
    el: list[str] = []
    add = el.append

    # Sheet + header
    add(f'<rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="16" fill="{t["sheet"]}" stroke="{t["border"]}"/>')
    add(f'<text class="mono fade" x="34" y="46" font-size="12" letter-spacing="2" fill="{t["faint"]}">{esc(kicker)}</text>')
    add(f'<text class="mono fade" x="{W - 34}" y="46" text-anchor="end" font-size="12" letter-spacing="1.5" fill="{t["faint"]}">{esc(stamp(net.started_at))}</text>')
    add(f'<text class="serif up" style="animation-delay:.1s" x="32" y="94" font-size="34" font-weight="700" letter-spacing="-.5" fill="{t["ink"]}">{esc(title)}</text>')
    bits = [esc(repo or net.workflow)]
    if repo:
        bits.append(esc(net.workflow))
    if net.run_number:
        bits.append(f"run #{net.run_number}")
    if net.event:
        bits.append(esc(net.event))
    sub = "  ·  ".join(bits)
    sha = f'  ·  <tspan class="mono" font-size="13.5" fill="{t["ink"]}">{esc(net.sha)}</tspan>' if net.sha else ""
    add(f'<text class="sans up" style="animation-delay:.2s" x="34" y="124" font-size="15" fill="{t["muted"]}">{sub}{sha}</text>')

    route, halt = train_route(lay)
    fail = net.first_failure()
    if net.state == State.PASSED:
        verdict, colour, mark = "Arrived", t["tick"], "✓"
    elif net.state == State.RUNNING or net.state == State.PENDING:
        verdict, colour, mark = "En route", t["muted"], "→"
    else:
        where = (halt or fail)
        verdict = ("Cancelled" if net.state == State.CANCELLED else "Stopped") + (f" at {where.name}" if where else "")
        colour, mark = t["pen"], "✕"
    add(f'<text class="serif up" style="animation-delay:.3s" x="{W - 34}" y="92" text-anchor="end" font-size="24" font-weight="700" fill="{t["ink"]}">'
        f'{esc(verdict)} <tspan fill="{colour}">{mark}</tspan></text>')
    lines_n = sum(len(tr.jobs) for tr in net.tracks)
    facts = f"{duration(net.seconds)} door to door  ·  {len(net.stops)} stations  ·  {lines_n} line{'s' if lines_n != 1 else ''}"
    add(f'<text class="sans up" style="animation-delay:.35s" x="{W - 34}" y="120" text-anchor="end" font-size="14" fill="{t["muted"]}">{esc(facts)}</text>')

    # Lines
    for si, seg in enumerate(net.segments):
        for ti, tr in enumerate(seg.tracks):
            for vi in range(len(tr.jobs)):
                c = t["lines"][lay.colour_index[(si, ti, vi)] % len(t["lines"])]
                for d, moving in _variant_pieces(lay, si, ti, vi, tr):
                    if moving:
                        add(f'<path d="{d}" pathLength="1" class="draw" stroke="{c}" stroke-width="{LINE_W}" '
                            f'style="animation-delay:{f1(.3 + si * .35)}s"/>')
                    else:
                        add(f'<path d="{d}" class="fade" fill="none" stroke="{t["faint"]}" stroke-width="2.4" '
                            f'stroke-dasharray="4 5" stroke-linecap="round" opacity=".8"/>')
            # Terminus bars
            n = len(tr.jobs)
            half = (n - 1) / 2 * GAP_V
            y = Y0 + ti * ROW_GAP
            if si == 0:
                x = lay.x(0, 0) - 16
                for vi in range(n):
                    c = t["lines"][lay.colour_index[(si, ti, vi)] % len(t["lines"])]
                    yy = lay.y(ti, vi, n)
                    add(f'<line class="fade" x1="{f1(x)}" y1="{f1(yy)}" x2="{f1(lay.x(0, 0))}" y2="{f1(yy)}" stroke="{c}" stroke-width="{LINE_W}"/>')
                add(f'<rect class="fade" x="{f1(x - 2.5)}" y="{f1(y - half - 11)}" width="5" height="{f1(2 * half + 22)}" rx="2.5" fill="{t["ink"]}"/>')
            if si == len(net.segments) - 1:
                x = lay.x(si, len(tr.stops) - 1) + 16
                last = tr.stops[-1]
                for vi in range(n):
                    c = t["lines"][lay.colour_index[(si, ti, vi)] % len(t["lines"])] if _travelled(last.states) else t["faint"]
                    yy = lay.y(ti, vi, n)
                    add(f'<line class="fade" x1="{f1(lay.x(si, len(tr.stops) - 1))}" y1="{f1(yy)}" x2="{f1(x)}" y2="{f1(yy)}" stroke="{c}" stroke-width="{LINE_W}"/>')
                add(f'<rect class="fade" x="{f1(x - 2.5)}" y="{f1(y - half - 11)}" width="5" height="{f1(2 * half + 22)}" rx="2.5" fill="{t["ink"]}"/>')

    # Interchanges
    for si in range(len(net.segments) - 1):
        jx, jy = lay.junction(si)
        add(f'<g style="animation:pop .6s {EASE} {f1(.6 + si * .35)}s both;transform-origin:{f1(jx)}px {f1(jy)}px">'
            f'<circle cx="{f1(jx)}" cy="{f1(jy)}" r="9.5" fill="{t["sheet"]}" stroke="{t["ink"]}" stroke-width="3"/>'
            f'<circle cx="{f1(jx)}" cy="{f1(jy)}" r="3" fill="{t["ink"]}"/></g>')

    # Stations, names and times
    slow = net.slowest()
    for si, seg in enumerate(net.segments):
        for ti, tr in enumerate(seg.tracks):
            n = len(tr.jobs)
            half = (n - 1) / 2 * GAP_V
            y = Y0 + ti * ROW_GAP
            c = t["lines"][lay.colour_index[(si, ti, 0)] % len(t["lines"])]
            for i, stop in enumerate(tr.stops):
                x = lay.x(si, i)
                at = .35 + si * .35 + i * .06
                add(_station(x, y, stop, n, c, t, at))
                name_fill = t["faint"] if stop.state in (State.SKIPPED, State.PENDING) else (t["pen"] if stop.state == State.FAILED else t["ink"])
                ly = y - half - 15
                add(f'<text class="sans fade" style="animation-delay:{f1(at + .2)}s" x="{f1(x + 2)}" y="{f1(ly)}" font-size="12.5" '
                    f'transform="rotate(-38 {f1(x + 2)} {f1(ly)})" fill="{name_fill}">{esc(stop.name)}</text>')
                is_slow = stop is slow
                time_fill = t["pen"] if is_slow else (t["faint"] if stop.state == State.SKIPPED else t["muted"])
                ty = y + half + 25
                label = "skipped" if stop.state == State.SKIPPED else duration(stop.seconds)
                weight = ' font-weight="700"' if is_slow else ""
                add(f'<text class="mono fade" style="animation-delay:{f1(at + .3)}s" x="{f1(x)}" y="{f1(ty)}" text-anchor="middle" '
                    f'font-size="10.5" fill="{time_fill}"{weight}>{esc(label)}</text>')
                if is_slow:
                    rx = len(label) * 3.6 + 9
                    add(f'<path pathLength="1" class="draw" stroke="{t["pen"]}" stroke-width="2" style="animation-delay:{f1(at + .9)}s" '
                        f'd="M{f1(x - rx)} {f1(ty - 3)} C{f1(x - rx)} {f1(ty - 15)} {f1(x + rx)} {f1(ty - 16)} {f1(x + rx + 1)} {f1(ty - 4)} '
                        f'C{f1(x + rx + 1)} {f1(ty + 8)} {f1(x - rx + 2)} {f1(ty + 9)} {f1(x - rx - 3)} {f1(ty - 6)}"/>')

    # The train
    if route:
        add(f'<g class="train" style="offset-path:path(\'{route}\');transform-origin:0 0">'
            f'<rect x="-13" y="-6" width="26" height="12" rx="6" fill="{t["ink"]}"/>'
            f'<rect x="-7" y="-2.5" width="5" height="5" rx="1.2" fill="{t["sheet"]}"/>'
            f'<rect x="1" y="-2.5" width="5" height="5" rx="1.2" fill="{t["sheet"]}"/>'
            f'<circle cx="10" cy="0" r="1.6" fill="{t["sheet"]}"/></g>')

    # Footer: legend + slowest stop
    fy = H - 30
    add(f'<line x1="34" y1="{H - 56}" x2="{W - 34}" y2="{H - 56}" stroke="{t["rule"]}"/>')
    slow_text = ""
    if slow is not None:
        share = f" ({round(100 * slow.seconds / net.seconds)}% of the run)" if net.seconds else ""
        slow_text = f"SLOWEST STOP · {slow.name} {duration(slow.seconds)}{share}"
        add(f'<text class="mono fade" style="animation-delay:1.2s" x="{W - 34}" y="{fy}" text-anchor="end" font-size="11.5" '
            f'letter-spacing=".5" fill="{t["pen"]}">{esc(slow_text)}</text>')
    room = W - 68 - (len(slow_text) * 7.4 + 24 if slow_text else 0)
    x = 34.0
    for si, seg in enumerate(net.segments):
        for ti, tr in enumerate(seg.tracks):
            n = len(tr.jobs)
            sw = 22
            label = tr.label
            need = sw + 8 + len(label) * 6.6 + 22
            if x + need > 34 + room:
                fit = int((34 + room - x - sw - 30) / 6.6)
                if fit < 6:
                    break
                label = label[: fit - 1].rstrip() + "…"
            g = []
            for vi in range(n):
                c = t["lines"][lay.colour_index[(si, ti, vi)] % len(t["lines"])]
                yy = fy - 4 + (vi - (n - 1) / 2) * 3.4
                g.append(f'<line x1="{f1(x)}" y1="{f1(yy)}" x2="{f1(x + sw)}" y2="{f1(yy)}" stroke="{c}" stroke-width="{3 if n == 1 else 2.4}" stroke-linecap="round"/>')
            add(f'<g class="fade" style="animation-delay:1.1s">{"".join(g)}'
                f'<text class="sans" x="{f1(x + sw + 8)}" y="{fy}" font-size="12.5" fill="{t["ink"]}">{esc(label)}</text></g>')
            x += sw + 8 + len(label) * 6.6 + 22

    label = describe(net)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-label="{esc(label)}">\n'
            f'<title>{esc(label)}</title>\n<style>{CSS}</style>\n' + "\n".join(el) + "\n</svg>\n")


def now_utc() -> datetime:
    return datetime.now(timezone.utc)
