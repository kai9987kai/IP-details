"""Self-contained, printable lookup reports. No scripts or remote assets."""

from html import escape

from .api_client import coordinates
from .atlas import countries
from .reports import FIELDS, display, report


def _text(value):
    return escape(display(value))


def _map(data):
    point = coordinates(data)
    if not point:
        return ""
    lat, lon = point
    paths = []
    for code, _, _, _, _, polygons in countries():
        fill = "#69dbc0" if code == data.get("countryCode") else "#326079"
        for ring in polygons:
            points = " ".join(f"{x:.2f},{-y:.2f}" for x, y in ring)
            paths.append(f'<polygon points="{points}" fill="{fill}"/>')
    return f"""
    <svg viewBox="-192 -102 384 204" role="img" aria-label="Approximate IP location on a world map">
      <g stroke="#48758a" stroke-width=".3" stroke-linejoin="round">{"".join(paths)}</g>
      <circle cx="{lon}" cy="{-lat}" r="9" fill="#103144" stroke="#6bf6cf" stroke-width="1.5"/>
      <circle cx="{lon}" cy="{-lat}" r="4" fill="#6bf6cf"/>
    </svg>"""


def _fields(data, title, keys):
    names = {**FIELDS, "expanded": "Expanded address", "reverse": "Reverse name"}
    items = "".join(
        f"<div><dt>{names[key]}</dt><dd>{_text(data[key])}</dd></div>"
        for key in keys
        if data.get(key) not in (None, "", [])
    )
    if not items:
        return ""
    return f"<section><h2>{title}</h2><dl>{items}</dl></section>"


def render_html(data: dict, *, redacted=False) -> str:
    row = report(data, redacted=redacted)
    title = "Redacted summary" if redacted else _text(row.get("query"))
    origin = _text(row.get("source"))
    if row.get("imported"):
        origin = "Imported &nbsp; / &nbsp; " + origin
    stamp = row.get("fetchedAt")
    stamp = f" &nbsp; / &nbsp; {escape(stamp.replace('T', ' ').replace('Z', ' UTC'))}" if stamp else ""
    note = "IP locations are approximate. A map marker can represent a network or city."
    if row.get("source") == "Sample":
        note = "This example uses fictional data and a documentation address."
    elif row.get("source") == "Local":
        note = "The address was analyzed locally. No geolocation provider was queried."
    if redacted:
        note += " Address, host, network operator, time and detailed location have been omitted."
    blocks = _fields(row, "Address", ("target", "type", "scope", "block", "addresses", "expanded", "reverse"))
    blocks += _fields(row, "Network", ("isp", "org", "as"))
    blocks += _fields(
        row,
        "Location",
        (
            "continent",
            "country",
            "countryCode",
            "regionName",
            "region",
            "city",
            "zip",
            "timezone",
            "lat",
            "lon",
        ),
    )
    atlas = "" if redacted else _map(row)
    credit = " &nbsp; / &nbsp; Map data from Natural Earth" if atlas else ""
    return f"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
<title>IP Details · {title}</title>
<style>
{_STYLE}
</style></head>
<body><main>
<header><strong>IP Details</strong><span>Address report</span></header>
<article>
  <div class="profile">
    <span class="tag">{_text(row.get("type"))} &nbsp; / &nbsp; {_text(row.get("scope"))}</span>
    <h1>{title}</h1><p>{origin}{stamp}</p>
  </div>
  {atlas}
</article>
<div class="details">{blocks}</div>
<aside>{escape(note)}</aside>
<footer>IP Details &nbsp; / &nbsp; Offline report{credit}</footer>
</main></body></html>
"""


_STYLE = """
* {box-sizing:border-box}
body {margin:0;background:#f3f7fa;color:#14283e;font:15px/1.5 "Segoe UI",Arial,sans-serif}
main {max-width:990px;margin:auto;padding:32px 28px}
header,article,dl div {display:flex;align-items:center;justify-content:space-between;gap:14px}
header {padding-bottom:18px}
header strong {font-size:23px;letter-spacing:-.6px}
header span,dt,footer {color:#536b82}
article {background:#0d2132;color:white;border-radius:14px;padding:20px 28px;min-height:180px}
.profile {min-width:0;overflow-wrap:anywhere}
.tag {font-weight:600;color:#6ef1c8;font-size:14px}
h1 {margin:8px 0;font:600 clamp(23px,3.3vw,34px)/1.2 Consolas,monospace;letter-spacing:-.7px}
p {margin:0;color:#ccdfed;font-size:14px}
svg {width:43%;max-height:193px;flex:none}
.details {display:grid;grid-template-columns:repeat(auto-fit,minmax(min(250px,100%),1fr));gap:14px;margin:18px 0}
section {background:white;padding:18px;border-radius:12px;border:1px solid #d8e3eb;break-inside:avoid}
h2 {margin:0 0 10px;font-size:18px}
dl {margin:0;font-size:14px}
dl div {align-items:start;border-top:1px solid #e6edf3;padding:9px 0;gap:12px}
dt {max-width:46%}
dd {margin:0;text-align:right;font-weight:600;overflow-wrap:anywhere;min-width:0}
aside {border-left:3px solid #139c81;padding:4px 14px;color:#435a72;line-height:1.6}
footer {margin:24px 0 0;font-size:13px}
@media (max-width:640px) {
  main {padding:17px} article {padding:20px;display:block} svg {width:100%;margin-top:16px}
  .details {grid-template-columns:1fr}
}
@media print {
  @page {margin:13mm}
  body {background:white;font-size:11pt;print-color-adjust:exact;-webkit-print-color-adjust:exact}
  main {padding:0} article {display:flex;min-height:0} svg {width:40%;margin:0}
  .details {grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
  section {padding:12px} dl div {padding:5px 0} dl {font-size:10pt}
  section:last-child:nth-child(odd) {grid-column:1/-1}
}
"""
