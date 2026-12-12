# pyafdc

[![ci](https://github.com/azzahrandhr/pyafdc/actions/workflows/ci.yml/badge.svg)](https://github.com/azzahrandhr/pyafdc/actions/workflows/ci.yml)
[![Documentation Status](https://readthedocs.org/projects/pyafdc/badge/?version=latest)](https://pyafdc.readthedocs.io/en/latest/?badge=latest)

A Python client for the U.S. Department of Energy's Alternative Fuels Data Center (AFDC)
**Station Locator** and **Laws & Incentives** APIs, maintained by the National Laboratory of
the Rockies (NLR).

The Station Locator covers every public and private alternative fuel station in the U.S.
(EV chargers, hydrogen, CNG, propane, biodiesel, E85). `pyafdc` turns the APIs' raw
responses into ready-to-use pandas tables, including a state × year panel that can be used
to analyze policy. I used AFDC data in my Texas Triangle EV charging-gap project, and this
package makes that data much easier to collect and process.

- One function call returns a tidy pandas DataFrame instead of paged, nested JSON.
- The API key is read from an environment variable and never appears in code or URLs.
- Errors, rate limits, and pagination are handled for you.
- `build_state_panel()` combines station openings with incentive dates into a table ready
  for a before/after or difference-in-differences analysis (done outside the package; the
  package does no modeling).

Documentation: <https://pyafdc.readthedocs.io>

## Installation

`pyafdc` is published on TestPyPI. Its dependencies (pandas, requests) come from PyPI:

```bash
$ pip install --index-url https://test.pypi.org/simple/ --extra-index-url https://pypi.org/simple/ pyafdc
```

## Getting an API key

1. Sign up for a free key at <https://developer.nlr.gov/signup/>. It arrives instantly.
2. Store it in an environment variable, for example in `~/.zshrc` or `~/.bashrc`:

   ```bash
   export NLR_API_KEY="your-key-here"
   ```

`pyafdc` reads `NLR_API_KEY` (or `DATA_GOV_API_KEY` as a fallback) and sends it in the
`X-Api-Key` header. Never put the key in your code. A key allows 1,000 requests per hour.

## Usage

```python
import pyafdc

pyafdc.last_updated()                                   # check your key works

tx = pyafdc.get_stations(state="TX", fuel_type="ELEC")  # all Texas EV stations
pyafdc.port_summary(tx, by="ev_network")                # ports per network

near = pyafdc.nearest_stations(30.2672, -97.7431, radius=2, ev_charging_level="dc_fast")

laws = pyafdc.get_laws(jurisdiction="TX", technology="ELEC")

panel = pyafdc.build_state_panel(["TX", "OK", "NM"], 2011, 2026, ev_only=True)
```

See the [vignette](https://pyafdc.readthedocs.io/en/latest/vignette.html) for every
function and a short case study of EV charging in Texas.

## Functions

| Function | What it returns |
|---|---|
| `get_stations(state, fuel_type, ev_network, ev_charging_level, status, access, **extra)` | All matching stations, one row per station (all pages fetched) |
| `get_station(station_id)` | One station, as a one-row DataFrame |
| `nearest_stations(latitude, longitude, radius, ...)` | Stations near a point, closest first, with distances |
| `electric_networks()` | EV charging networks (keys for the `ev_network` filter) |
| `charging_units(state, ...)` | One row per charging unit, with connector counts and power (kW), from the CSV endpoint |
| `last_updated()` | When the station data was last refreshed (`pandas.Timestamp`) |
| `get_laws(jurisdiction, technology, incentive_type, law_type, keyword, **extra)` | Laws and incentives, with parsed dates and `category_codes` |
| `get_law(law_id)` | One law, current or expired |
| `law_categories(category_type)` | Category codes used to classify laws |
| `explode_connectors(stations)` | One row per station × charging unit × connector |
| `port_summary(stations, by="state")` | Stations and Level 1 / Level 2 / DC fast ports per group |
| `build_state_panel(states, start_year, end_year, ...)` | State × year table of new ports and incentive timing |

Filters accept a single value or a list (`state=["TX", "OK"]`). Any filter the API supports
can be passed by name.

### Errors

All errors inherit from `pyafdc.AFDCError`:

| Error | When |
|---|---|
| `MissingKeyError` | No key in the environment (raised before any request) |
| `InvalidKeyError` | The API rejects the key (HTTP 403) |
| `BadParameterError` | The API rejects a filter value (HTTP 422); includes the API's message |
| `NotFoundError` | No record with that id (HTTP 404) |
| `TooManyRequestsError` | Still rate limited (HTTP 429) after 3 retries, waiting 1, 2, then 4 seconds |

`pyafdc` also warns when fewer than 50 requests are left in the current hour. Out-of-range
input (e.g. `limit=500`, `latitude=300`) raises `ValueError` before any request is sent.

## Known limitations

- **Survivorship.** The Station Locator lists stations that exist today; closed stations are
  missing, so early years are undercounted.
- **Law dates.** Only about a third of laws have an `enacted_date`. `build_state_panel()`
  falls back to `amended_date`, `status_date`, then `significant_update_date` (when AFDC
  last edited the record) and reports which one it used in `date_source`.
- **No text fallback for dates.** Extracting a year from the law text with a regular
  expression was tested and rejected: none of the 19 undated state EV incentives mentions a
  year, and years in law texts are often deadlines or references to older laws.
- **"First incentive" depends on the definition.** With all EV-eligible laws, many states'
  first incentive is a general alternative-fuel program from the 2000s. Use
  `ev_only=True` or `infrastructure_only=True` in `build_state_panel()` for EV-specific dates.
- **Undocumented paging.** The Laws API accepts `offset` for paging, but its documentation
  does not list it.
- **Old address.** The API moved from `developer.nrel.gov` to `developer.nlr.gov` in
  December 2025. Most examples online still use the old address, which no longer works.

## Development

```bash
$ uv sync                       # create .venv and install the package with its dev and docs groups
$ uv run pytest                 # run the tests (offline, no key needed)
$ uv run make html -C docs      # build the documentation
$ uv build                      # build the sdist and wheel into dist/
```

Tests use saved API responses in `tests/fixtures/` and the `responses` library, so they run
without a network connection or an API key. To refresh the saved responses (needs a key):

```bash
$ uv run python scripts/record_fixtures.py --force
```

## Data source

Data come from the [Alternative Fuels Data Center](https://afdc.energy.gov) of the U.S.
Department of Energy, served by the NLR developer network
(<https://developer.nlr.gov/docs/transportation/>). `pyafdc` is not affiliated with or
endorsed by the Department of Energy or NLR.

## License

`pyafdc` was created by Nadhira Azzahra Hendra. It is licensed under the terms of the MIT
license.
