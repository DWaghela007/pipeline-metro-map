# 🚇 Pipeline Metro Map

[![CI](https://github.com/DWaghela007/pipeline-metro-map/actions/workflows/ci.yml/badge.svg)](https://github.com/DWaghela007/pipeline-metro-map/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.10_→_3.13-3776AB?logo=python&logoColor=white)
![Dependencies](https://img.shields.io/badge/Dependencies-none-2EAD33)
![Input](https://img.shields.io/badge/Input-GitHub_Actions_run-2088FF?logo=githubactions&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-555)

**Draw a GitHub Actions run as an animated metro map.** Every job is a line and every step is a station.
A train rides the route and either **arrives** at the terminus or **stops at the red signal** of the first failed step.
Each station shows how long its step took, and the slowest stop is circled in red pen, since that's where the pipeline loses time.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="media/framework-dark.svg" />
    <img src="media/framework-light.svg" width="100%" alt="Metro map of a real run of playwright-typescript-framework: the E2E line passes 11 stations (checkout, setup node, install dependencies, install Playwright browsers, type check, run tests, setup python, grow the test garden, update the weather station, upload the HTML report, prepare the Pages report), meets an interchange and continues on the Publish report line to Deploy pages. Arrived in 2m 48s; slowest stop: Run tests, 1m 11s, 42% of the run." />
  </picture>
  <br /><sub><i>A real run of my <a href="https://github.com/DWaghela007/playwright-typescript-framework">Playwright framework</a>.</i></sub>
</p>

## Reading the map

| On the map | In the pipeline |
| --- | --- |
| 🚉 Station | A step. Bookkeeping steps (`Set up job`, `Post …`, `Complete job`) are left out |
| 〰️ Line | A job |
| 🛤️ Corridor of parallel lines | Matrix jobs that ran the same steps at the same time |
| ⊙ Interchange | One group of jobs hands over to the next (`needs:`) |
| 🚆 Train | The run itself: it rides the top route |
| 🔴 Red signal, ✕ station | The first failed step. The train stops here |
| ◌ Hollow station, dashed line | Skipped, or never reached |
| ⭕ Red-pen circle | The slowest stop, with its share of the whole run |

Matrix builds become a corridor of coloured lines. Here are the four `pytest` jobs (Python 3.10 and 3.13 on Ubuntu and Windows) of [Test Weather Station](https://github.com/DWaghela007/test-weather-station), merging into one line for the final check:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="media/matrix-dark.svg" />
  <img src="media/matrix-light.svg" width="100%" alt="Metro map of a real matrix run: four coloured pytest lines share a corridor through Checkout, Setup python, pip install and pytest, merge at an interchange, and continue as one line through the examples check. Arrived in 1m 04s; slowest stop: Setup python, 35s." />
</picture>

And this is how a failure looks. The run is a copy of the one above, edited so that `Type check` fails (it is not a real run):

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="media/demo-stopped-dark.svg" />
  <img src="media/demo-stopped-light.svg" width="100%" alt="Demo metro map of an edited run: the train stops at a red signal on Type check. Run tests and the Pages report are hollow and skipped, the line after the failure is dashed, and the Publish report line never left the interchange." />
</picture>

## Live

The map of my Playwright framework is redrawn after every CI run. A small workflow there runs `metro-map` when the test workflow finishes and pushes the SVGs to its `pipeline-map` branch:

<a href="https://github.com/DWaghela007/playwright-typescript-framework/actions"><picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/DWaghela007/playwright-typescript-framework/pipeline-map/metro-dark.svg" />
  <img src="https://raw.githubusercontent.com/DWaghela007/playwright-typescript-framework/pipeline-map/metro-light.svg" width="100%" alt="Live metro map of the latest playwright-typescript-framework CI run." />
</picture></a>

## Use it

```bash
pip install git+https://github.com/DWaghela007/pipeline-metro-map

export GITHUB_TOKEN=...   # or GH_TOKEN; e.g. GH_TOKEN=$(gh auth token)

# 1. Save a run (or the latest completed run of a workflow)
metro-map fetch --repo OWNER/REPO --run-id 1234567890 -o run.json
metro-map fetch --repo OWNER/REPO --workflow ci.yml --branch main -o run.json

# 2. Draw it: metro-light.svg + metro-dark.svg
metro-map render run.json --out-dir map
```

`fetch` keeps only the fields the map uses: names, states and times of the run, jobs and steps. The JSON is small and safe to commit.

| `render` option | Default | |
| --- | --- | --- |
| `--out-dir` / `--prefix` | `.` / `metro` | Writes `metro-light.svg` and `metro-dark.svg` |
| `--theme` | `both` | `light`, `dark` or `both` |
| `--title`, `--kicker` | `Pipeline Metro Map` | Text on the map |
| `--repo` | from the JSON | Name under the title |

### Redraw after every run (GitHub Actions)

A run can't draw its own final state while it is still running, so let a second workflow draw the first one once it has finished:

```yaml
name: Pipeline metro map
on:
  workflow_run:
    workflows: ["Tests"]   # the name of the workflow to draw
    types: [completed]
    branches: [main]
permissions:
  contents: write  # push the map
  actions: read    # read the run
jobs:
  map:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: actions/setup-python@v7
        with: { python-version: '3.13' }
      - run: |
          pip install git+https://github.com/DWaghela007/pipeline-metro-map
          metro-map fetch --repo "$GITHUB_REPOSITORY" --run-id "${{ github.event.workflow_run.id }}" -o run.json
          metro-map render run.json --out-dir map
        env:
          GITHUB_TOKEN: ${{ github.token }}
      - run: |  # one commit on an orphan branch, replaced each time
          cd map && git init -q -b pipeline-map && git add -A
          git -c user.name="github-actions[bot]" -c user.email="41898282+github-actions[bot]@users.noreply.github.com" commit -qm "Metro map"
          git push -qf "https://x-access-token:${{ github.token }}@github.com/$GITHUB_REPOSITORY" pipeline-map
```

Then show it anywhere with `https://raw.githubusercontent.com/OWNER/REPO/pipeline-map/metro-light.svg`.

## How it's built

- **Pure Python standard library.** No dependencies.
- **`fetch.py`** reads the run and every page of its jobs from the REST API.
- **`model.py`** turns them into a network. Overlapping jobs form one segment, segments follow each other, and jobs in a segment that share the same steps become one corridor.
- **`render.py`** writes the SVG by hand:
  - Lines draw themselves in.
  - The train follows the route with CSS `offset-path`, turning along the curves.
  - Failed stations pulse like a signal.
  - With *reduced motion* everything is still there, and the train waits where the run ended.
- **Tests:** 37 pytest cases. They cover step naming, every GitHub state, segments, corridors and rows, where the train stops (including a failure in a parallel job), escaping, the API client with pagination (no network needed), and the CLI. They run in CI on Ubuntu and Windows, Python 3.10 and 3.13.

```
metro_map/  fetch.py · model.py · render.py · __main__.py (CLI)
tests/      test_model.py · test_render.py
examples/   framework-run.json · matrix-run.json (real runs) · demo-stopped-run.json (edited)
tools/      make_examples.py
```

---

Built by **[Dhaval Vaghela](https://github.com/DWaghela007)**, QA Manager. The third piece next to **[Test Garden](https://github.com/DWaghela007/test-garden)** (one run) and **[Test Weather Station](https://github.com/DWaghela007/test-weather-station)** (the trend): this one shows the road the code travels.
