"""Record real API responses into tests/fixtures/ so the test suite runs offline.

This is a development tool, not part of the package. Run it once (or again whenever you
want fresh data) from the repository root:

    uv run python scripts/record_fixtures.py            # skips files that already exist
    uv run python scripts/record_fixtures.py --force    # re-record everything

It reads the key from NLR_API_KEY or DATA_GOV_API_KEY (falling back to the public, heavily
rate-limited DEMO_KEY). The key is sent only in the X-Api-Key header, and every saved body
is checked so that the key never ends up in the repository.
"""

import json
import os
import sys
from pathlib import Path

import requests

BASE = "https://developer.nlr.gov/api"
STATIONS = f"{BASE}/alt-fuel-stations/v1"
LAWS = f"{BASE}/transportation-incentives-laws/v1"
OUT = Path(__file__).resolve().parent.parent / "tests" / "fixtures"

KEY = os.environ.get("NLR_API_KEY") or os.environ.get("DATA_GOV_API_KEY") or "DEMO_KEY"

# name -> (url, params). Kept small on purpose: a few records per file is enough for tests.
RI_EV = {"state": "RI", "fuel_type": "ELEC", "limit": 3}
REQUESTS = {
    "last_updated.json": (f"{STATIONS}/last-updated.json", {}),
    "stations_page1.json": (f"{STATIONS}.json", {**RI_EV, "offset": 0}),
    "stations_page2.json": (f"{STATIONS}.json", {**RI_EV, "offset": 3}),
    "nearest.json": (
        f"{STATIONS}/nearest.json",
        {"latitude": 30.2672, "longitude": -97.7431, "radius": 1, "fuel_type": "ELEC", "limit": 3},
    ),
    "electric_networks.json": (f"{STATIONS}/electric-networks.json", {}),
    "laws_page1.json": (f"{LAWS}.json", {"jurisdiction": "TX", "technology": "ELEC", "limit": 5}),
    "law_categories.json": (f"{LAWS}/category-list.json", {}),
    "error_422.json": (f"{STATIONS}.json", {"fuel_type": "NOT_A_FUEL", "limit": 1}),
}


def save(name: str, resp: requests.Response, max_csv_rows: int | None = None) -> None:
    text = resp.text
    if max_csv_rows is not None:
        text = "\n".join(text.splitlines()[: max_csv_rows + 1]) + "\n"
    if KEY != "DEMO_KEY" and KEY in text:
        sys.exit(f"Refusing to save {name}: the response body contains the API key.")
    if name.endswith(".json"):
        text = json.dumps(resp.json(), indent=2, ensure_ascii=False) + "\n"
    (OUT / name).write_text(text, encoding="utf-8")
    print(f"saved {name:28s} HTTP {resp.status_code}  remaining={resp.headers.get('X-RateLimit-Remaining')}")


def get(url: str, params: dict, key: str = KEY) -> requests.Response:
    resp = requests.get(url, params=params, headers={"X-Api-Key": key}, timeout=30)
    if resp.status_code == 429:
        sys.exit("Rate limited (429). Wait an hour or set NLR_API_KEY, then run again.")
    return resp


def main() -> None:
    force = "--force" in sys.argv
    OUT.mkdir(parents=True, exist_ok=True)
    todo = lambda name: force or not (OUT / name).exists()  # noqa: E731

    for name, (url, params) in REQUESTS.items():
        if todo(name):
            save(name, get(url, params))

    # Records that need an id taken from an earlier fixture.
    if todo("station_single.json"):
        sid = json.loads((OUT / "stations_page1.json").read_text())["fuel_stations"][0]["id"]
        save("station_single.json", get(f"{STATIONS}/{sid}.json", {}))
    if todo("law_single.json"):
        lid = json.loads((OUT / "laws_page1.json").read_text())["result"][0]["id"]
        save("law_single.json", get(f"{LAWS}/{lid}.json", {}))

    # CSV endpoint: keep only the header and five rows.
    if todo("charging_units.csv"):
        save("charging_units.csv", get(f"{STATIONS}/ev-charging-units.csv", {"state": "RI"}), max_csv_rows=5)

    # What the API gateway returns for a bad key (the fake key is not a secret).
    if todo("error_403.json"):
        save("error_403.json", get(f"{STATIONS}/last-updated.json", {}, key="NOT_A_REAL_KEY"))

    print(f"done (key source: {'DEMO_KEY' if KEY == 'DEMO_KEY' else 'environment'})")


if __name__ == "__main__":
    main()
