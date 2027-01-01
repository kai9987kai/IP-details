"""Shared local map geometry. Loading the atlas never contacts a server."""

import json
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def countries():
    path = Path(__file__).resolve().parents[1] / "assets" / "world.json"
    with path.open(encoding="utf-8") as file:
        return json.load(file)
