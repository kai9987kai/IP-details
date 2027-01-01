# IP Details

Look up your public IP, inspect a single address or host name, and compare two results on your desktop. The app starts without making a network request. It also includes a command-line interface.

[Download Windows x64](https://github.com/kai9987kai/IP-details/releases/download/v3.0.0/IP-Details-x64.exe) · [Download Windows ARM64](https://github.com/kai9987kai/IP-details/releases/download/v3.0.0/IP-Details-arm64.exe) · [Complete ZIP](https://github.com/kai9987kai/IP-details/releases/download/v3.0.0/IP-Details-3.0.0-Windows.zip)

The standalone Windows builds are unsigned. The [release page](https://github.com/kai9987kai/IP-details/releases/tag/v3.0.0) includes SHA-256 checksums and verification results. The ZIP contains both builds, the source code, licenses and fictional examples.

![IP Details dashboard showing a clearly labeled fictional result](docs/dashboard.png)

## Start the app

Use Python 3.10 or newer with Tk 8.6 and SQLite. The application uses the Python standard library. No pip packages or API key are needed for the default setup.

```powershell
python app.py
```

The Windows executables open the desktop app without installing Python. Choose `IP-Details-arm64.exe` for Windows on ARM or `IP-Details-x64.exe` for x64. Use Python for command-line output or to [build an executable](#build-on-windows).

If Tk is missing, check with `python -m tkinter`. On Debian and Ubuntu the Tk package is `python3-tk`. The CLI runs without Tk or a graphical display.

## A first lookup

- Choose **View sample** to explore a fictional result without going online, or **Try localhost** for local address analysis.
- Choose **My public IP** to request the address the provider sees for your connection. A VPN, proxy or shared gateway can affect this result.
- Enter an IPv4 address, IPv6 address or host name and press **Enter**. Pasted HTTP and HTTPS URLs are reduced to the host. URLs containing credentials are rejected.
- Open **Fields** for the complete normalized result or **JSON** for the original response when available. Click the IP or a field value to copy it. The star in the search box can save a host before you look it up.
- **Export** offers JSON, CSV and a self-contained HTML report you can print. Redacted JSON and HTML keep the source, address type, scope and broad geographic fields. Review a report before sharing it.

## What you can do

| View | Features |
| --- | --- |
| Dashboard | Look up one host, revisit recent searches, save favorites, refresh and copy results. |
| Map | Pan and zoom a bundled world atlas. **Load street map** requests only visible OpenStreetMap tiles. **Open in browser** passes the coordinates to OpenStreetMap. |
| Compare | Save a snapshot, look up another address and compare the fields. Open saved records offline, import JSON reports, filter changes, view both approximate locations, or export the comparison as JSON or CSV. |
| Tools | Calculate IPv4 and IPv6 subnet boundaries, test membership, inspect A and AAAA results or reverse names, and time one ping to a host you manage. |
| Settings | Choose a provider, pause history, manage favorites, import earlier lists, clear caches and toggle always-on-top. Dark, Light and System appearance are in the sidebar. |

**Refresh** bypasses the five-minute lookup cache. **My public IP** always makes a fresh request. Auto-refresh starts off and can repeat every 10 seconds, one minute or five minutes. Each online refresh can count against your provider quota. Use **Stop refresh** from any view. Editing the search, starting another lookup, going offline, changing providers, a failed lookup or closing the app also stops it.

When a result changes for the same target and source, **Review changes** compares it with the previous result in memory. An unchanged refresh leaves that comparison available. A changed lookup time or reordered DNS answers alone do not trigger a notice. Save a snapshot explicitly to retain a result after closing the app.

IP locations can represent a city or network. Coordinates, map markers and distances between markers are approximate. The connecting arc shows a geographic distance and says nothing about traffic routing. Small islands can be absent from the generalized atlas.

## Compare reports offline

1. In **Compare**, choose **Import JSON**. Try the [fictional Lisbon and Tokyo example](docs/sample-comparison.json), a dashboard **Full report (.json)**, a CLI lookup JSON file or a previously exported comparison.
2. Review the addresses and confirm to save the snapshots on this device. Identical saved results are reused. Opening the file does not perform a lookup or add to your search history.
3. Use **Changes only** to filter the rows and **Show map** to see both markers when coordinates are available. The app recomputes differences and distance from the two reports.

Imports accept files up to 512 KB. Redacted reports and original provider responses lack the normalized fields needed for a comparison. Imported results are labeled. The app checks the format and address fields, but it cannot verify the origin or accuracy of a report supplied by someone else.

![Offline comparison of two fictional results for one documentation address](docs/compare.png)

## Data and network access

- Use the **Online / Offline** menu to block new network requests from the desktop app. Offline mode supports numeric IPs, localhost, subnet math, saved comparisons and the local atlas. A request already sent may finish, but its canceled result is ignored.
- The default provider is [ipwho.is](https://ipwhois.io/documentation). Public lookups use HTTPS. For a host name, the system resolver selects the first address and the app lists all returned addresses. Only the selected public IP is sent to the provider. Private, loopback and special-use results are classified locally.
- For [ipstack](https://ipstack.com/json-ip-api/), set `IPSTACK_ACCESS_KEY` in the launching environment and select **ipstack** under Settings. Use a plan that accepts HTTPS. The app never retries over HTTP or switches providers on errors. Available fields and quotas depend on the provider.
- The **DNS lookup** tool uses the system resolver. **Ping check** needs the system `ping` command and sends one echo request per click. Its chart shows up to 40 checks for the selected host from a 100-entry session log. A missing timed reply can mean filtering, a timeout or an unsupported output format. CSV export leaves the numeric time blank for replies reported only as under one millisecond.
- The offline atlas uses [Natural Earth](assets/README.md). Optional street maps use [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) and follow the [tile usage policy](https://operations.osmfoundation.org/policies/tiles/). Street tiles can reveal the area being viewed and are cached on disk. Clear them in Settings.
- The desktop stores preferences, up to 100 unique successful search targets, favorites and explicitly saved snapshots in an unencrypted local SQLite database. **My public IP** history stores that label. A snapshot includes the actual address and normalized details. The lookup cache and previous-result comparison stay in memory.
- Settings displays the storage directory. The default on Windows is `%LOCALAPPDATA%\IP-Details`. Set `IP_DETAILS_HOME` before starting to use a different directory. Use **Import** on either list to merge an earlier UTF-8 `history.txt` or `favorites.txt` file. The source file is left intact. Pausing history leaves existing entries in place. Clearing history leaves snapshots and favorites intact.
- The CLI is independent of desktop preferences and writes no history. Pass `--offline` explicitly when you want local analysis.

## Command line

```powershell
python app.py lookup --me
python app.py lookup 1.1.1.1 --redacted
python app.py lookup example.org --format csv
python app.py lookup 2001:db8::1 --offline
python app.py lookup 192.168.1.1 --offline --format html > local-report.html
python app.py subnet 192.168.1.42/24 --contains 192.168.1.80
python app.py subnet 2001:db8::42/64 --format csv
```

Use `--provider ipstack` for ipstack. Output defaults to UTF-8 JSON. Lookup failures return exit code 1, and command-line syntax errors return 2. Subnet counts follow Python's `ipaddress.hosts()` conventions, including point-to-point and single-address prefixes. A prefilled /24 or /64 in Tools is an editable example.

## Keyboard shortcuts

| Shortcut | Action |
| --- | --- |
| Ctrl+L | Focus and select the search input |
| Ctrl+1 through Ctrl+5 | Switch views |
| Ctrl+D | Toggle favorite |
| Ctrl+S | Export the displayed result as JSON |
| F5 / Esc | Refresh / cancel lookup and stop auto-refresh |
| F1 | Show shortcuts and About |
| Arrow keys, +, −, Home | Pan, zoom or reset a focused map |

## Test and rebuild

```powershell
python -S -m unittest discover -s tests -v
```

The tests use temporary profiles and offline fixtures. Desktop tests open real Tk windows and skip when no display or Tk is available. With Ruff installed, run `ruff check .` and `ruff format --check .`. Rebuild the map only when needed with `python scripts/build_atlas.py`. It verifies a pinned source hash before writing.

The application icons are included. To regenerate them, install Pillow 12.1.1 and run `python scripts/build_icons.py`. Running or packaging the app uses the existing PNG and ICO files.

### Build on Windows

Use a Python interpreter for the target architecture. These build dependencies are separate from the application.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\scripts\build_windows.ps1 -Python .\.venv\Scripts\python.exe
```

The script names the executable from the interpreter's build architecture. Verify the resulting file on a compatible Windows desktop. The verifier launches a temporary copy with isolated storage, checks the window and profile, then closes that copy.

```powershell
python scripts/verify_windows.py dist/IP-Details-x64.exe
python scripts/verify_windows.py dist/IP-Details-arm64.exe
```

## License

[GNU General Public License v3.0](LICENSE). See [map provenance](assets/README.md) and [security reporting](SECURITY.md).
