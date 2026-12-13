"""Pipeline Metro Map: draw a GitHub Actions run as an animated metro map."""
from .fetch import fetch_run, latest_run_id
from .model import Network, State, build_network, duration, station_name
from .render import render_svg

__all__ = ["Network", "State", "build_network", "duration", "fetch_run", "latest_run_id", "render_svg", "station_name"]
__version__ = "1.0.0"
