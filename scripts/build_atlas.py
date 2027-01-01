"""Rebuild the small offline world map from a pinned Natural Earth release."""

import hashlib
import json
from pathlib import Path
from urllib.request import urlopen

URL = (
    "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/"
    "v5.1.2/geojson/ne_110m_admin_0_countries.geojson"
)
SHA256 = "6866c877d39cba9c357620878839b336d569f8c662d3cfab4cb1dbe2d39c977f"
OUTPUT = Path(__file__).resolve().parents[1] / "assets" / "world.json"


def build():
    with urlopen(URL, timeout=20) as response:
        source = response.read(1_000_000)
    if hashlib.sha256(source).hexdigest() != SHA256:
        raise ValueError("Natural Earth file differs from the pinned release")
    rows = []
    for feature in json.loads(source)["features"]:
        info, shape = feature["properties"], feature["geometry"]
        polygons = shape["coordinates"]
        if shape["type"] == "Polygon":
            polygons = [polygons]
        rings = []
        for polygon in polygons:
            ring = [[round(x, 3), round(y, 3)] for x, y in polygon[0]]
            rings.append(ring)
        rows.append(
            [
                info["ISO_A2_EH"],
                info["NAME"],
                round(info["LABEL_X"], 3),
                round(info["LABEL_Y"], 3),
                info["LABELRANK"],
                rings,
            ]
        )
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    data = ",\n".join(json.dumps(row, separators=(",", ":")) for row in rows)
    OUTPUT.write_text(f"[\n{data}\n]\n", encoding="utf-8", newline="\n")
    print(f"Wrote {len(rows)} map features to {OUTPUT}")


if __name__ == "__main__":
    build()
