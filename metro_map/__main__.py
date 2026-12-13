"""Command line.

    metro-map fetch --repo OWNER/REPO (--run-id ID | --workflow FILE [--branch main]) -o run.json
    metro-map render run.json --out-dir site/          → metro-light.svg + metro-dark.svg

`fetch` reads the token from GITHUB_TOKEN or GH_TOKEN (needed for private repos and higher rate limits).
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
from pathlib import Path

from .fetch import fetch_run, http_getter, latest_run_id, token_from_env
from .model import build_network, duration
from .render import THEMES, render_svg


def _fetch(args: argparse.Namespace) -> None:
    get = http_getter(token_from_env())
    run_id = args.run_id or latest_run_id(get, args.repo, args.workflow, args.branch)
    data = fetch_run(get, args.repo, int(run_id))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"Fetched run {run_id} of {args.repo}: {len(data['jobs'])} jobs -> {out}")


def _render(args: argparse.Namespace) -> None:
    data = json.loads(Path(args.run).read_text(encoding="utf-8"))
    net = build_network(data)
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    themes = list(THEMES) if args.theme == "both" else [args.theme]
    repo = args.repo if args.repo is not None else data.get("repository")
    for theme in themes:
        svg = render_svg(net, theme, title=args.title, kicker=args.kicker, repo=repo)
        (out / f"{args.prefix}-{theme}.svg").write_text(svg, encoding="utf-8", newline="\n")
    fail = net.first_failure()
    verdict = "arrived" if fail is None else f"stopped at {fail.name}"
    slow = net.slowest()
    print(f"{net.workflow} run #{net.run_number}: {verdict} in {duration(net.seconds)}, {len(net.stops)} stations"
          + (f", slowest {slow.name} {duration(slow.seconds)}" if slow else "")
          + f". Wrote {', '.join(f'{args.prefix}-{t}.svg' for t in themes)} to {out}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="metro-map", description="Draw a GitHub Actions run as an animated metro map.")
    sub = ap.add_subparsers(dest="command", required=True)

    f = sub.add_parser("fetch", help="save a run and its jobs from the GitHub API")
    f.add_argument("--repo", required=True, help="OWNER/REPO")
    which = f.add_mutually_exclusive_group(required=True)
    which.add_argument("--run-id", type=int, help="the run to fetch")
    which.add_argument("--workflow", help="workflow file name or id: fetch its latest completed run")
    f.add_argument("--branch", help="with --workflow: only runs on this branch")
    f.add_argument("-o", "--out", default="run.json")

    r = sub.add_parser("render", help="draw a saved run")
    r.add_argument("run", help="JSON written by `metro-map fetch`")
    r.add_argument("--out-dir", default=".")
    r.add_argument("--prefix", default="metro", help="file name prefix (default: metro → metro-light.svg)")
    r.add_argument("--theme", choices=[*THEMES, "both"], default="both")
    r.add_argument("--title", default="Pipeline Metro Map")
    r.add_argument("--kicker", default="CI PIPELINE · METRO MAP", help="small label in the top-left corner")
    r.add_argument("--repo", help="name shown under the title (default: the repository in the JSON)")

    args = ap.parse_args(argv)
    try:
        (_fetch if args.command == "fetch" else _render)(args)
    except urllib.error.HTTPError as exc:
        print(f"metro-map: GitHub API answered {exc.code} {exc.reason} for {exc.url}", file=sys.stderr)
        return 2
    except (OSError, ValueError, KeyError) as exc:
        print(f"metro-map: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
