import pandas as pd
import pytest
import responses
from conftest import load_fixture
from responses.matchers import query_param_matcher

import pyafdc
from pyafdc._http import BASE_URL

STATIONS_URL = BASE_URL + "/alt-fuel-stations/v1.json"


# ---- get_stations ---------------------------------------------------------------


@responses.activate
def test_get_stations_returns_typed_dataframe(fake_key):
    responses.get(STATIONS_URL, json=load_fixture("stations_page1.json"))

    df = pyafdc.get_stations(state="RI", fuel_type="ELEC", limit=3, max_pages=1)

    assert isinstance(df, pd.DataFrame)
    assert len(df) == 3
    assert pd.api.types.is_datetime64_any_dtype(df["open_date"])
    assert pd.api.types.is_datetime64_any_dtype(df["updated_at"])
    assert pd.api.types.is_float_dtype(df["latitude"])


@responses.activate
def test_get_stations_keeps_zip_leading_zero(fake_key):
    responses.get(STATIONS_URL, json=load_fixture("stations_page1.json"))

    df = pyafdc.get_stations(state="RI", limit=3, max_pages=1)

    assert df["zip"].iloc[0] == "02896"  # not 2896


@responses.activate
def test_get_stations_joins_lists_and_drops_none(fake_key):
    # matcher only accepts this exact query: list joined with commas, None filters not sent
    expected = {"state": "TX", "fuel_type": "ELEC,HY", "limit": "3", "offset": "0"}
    responses.get(
        STATIONS_URL,
        json={"total_results": 0, "fuel_stations": []},
        match=[query_param_matcher(expected)],
    )

    pyafdc.get_stations(state="TX", fuel_type=["ELEC", "HY"], ev_network=None, limit=3)

    assert len(responses.calls) == 1


@responses.activate
def test_get_stations_passes_extra_filters(fake_key):
    expected = {"zip": "02896", "limit": "3", "offset": "0"}
    responses.get(
        STATIONS_URL,
        json={"total_results": 0, "fuel_stations": []},
        match=[query_param_matcher(expected)],
    )

    pyafdc.get_stations(zip="02896", limit=3)

    assert len(responses.calls) == 1


@responses.activate
def test_get_stations_empty_result_is_empty_dataframe(fake_key):
    responses.get(STATIONS_URL, json={"total_results": 0, "fuel_stations": []})

    df = pyafdc.get_stations(state="RI", fuel_type="HY")

    assert isinstance(df, pd.DataFrame)
    assert df.empty


# ---- get_station ----------------------------------------------------------------


@responses.activate
def test_get_station_returns_one_typed_row(fake_key):
    record = load_fixture("station_single.json")
    sid = record["alt_fuel_station"]["id"]
    responses.get(f"{BASE_URL}/alt-fuel-stations/v1/{sid}.json", json=record)

    df = pyafdc.get_station(sid)

    assert len(df) == 1
    assert df.loc[0, "id"] == sid
    assert pd.api.types.is_datetime64_any_dtype(df["open_date"])


@responses.activate
def test_get_station_unknown_id_raises_not_found(fake_key):
    responses.get(f"{BASE_URL}/alt-fuel-stations/v1/999999999.json", status=404)
    with pytest.raises(pyafdc.NotFoundError):
        pyafdc.get_station(999999999)


# ---- nearest_stations -----------------------------------------------------------


@responses.activate
def test_nearest_stations_sorted_by_distance(fake_key):
    body = load_fixture("nearest.json")
    body["fuel_stations"] = list(reversed(body["fuel_stations"]))  # scramble the order
    responses.get(f"{BASE_URL}/alt-fuel-stations/v1/nearest.json", json=body)

    df = pyafdc.nearest_stations(30.2672, -97.7431, radius=1, limit=3, max_pages=1)

    assert "distance" in df.columns
    assert df["distance"].is_monotonic_increasing


@pytest.mark.parametrize(
    "lat, lon, radius",
    [(300, 0, 5), (-91, 0, 5), (0, 181, 5), (0, -200, 5), (30, -97, 0), (30, -97, -1)],
)
def test_nearest_stations_rejects_bad_input_before_request(fake_key, lat, lon, radius):
    with responses.RequestsMock() as mock:  # fails if any request is sent
        with pytest.raises(ValueError):
            pyafdc.nearest_stations(lat, lon, radius=radius)
        assert len(mock.calls) == 0


# ---- electric_networks and last_updated -----------------------------------------


@responses.activate
def test_electric_networks_drops_all_row(fake_key):
    raw = load_fixture("electric_networks.json")
    responses.get(f"{BASE_URL}/alt-fuel-stations/v1/electric-networks.json", json=raw)

    df = pyafdc.electric_networks()

    assert "all" in [n["key"] for n in raw]  # the raw API data has it ...
    assert "all" not in df["key"].tolist()  # ... our result does not
    assert len(df) == len(raw) - 1
    assert pd.api.types.is_datetime64_any_dtype(df["date_added"])


@responses.activate
def test_last_updated_returns_timestamp(fake_key):
    responses.get(
        f"{BASE_URL}/alt-fuel-stations/v1/last-updated.json", json=load_fixture("last_updated.json")
    )

    ts = pyafdc.last_updated()

    assert isinstance(ts, pd.Timestamp)
    assert ts.tzinfo is not None  # UTC


# ---- charging_units (CSV) -------------------------------------------------------

from pyafdc.stations import _snake_case  # noqa: E402

UNITS_URL = f"{BASE_URL}/alt-fuel-stations/v1/ev-charging-units.csv"


@pytest.mark.parametrize(
    "raw, clean",
    [
        ("EV DC Fast Count", "ev_dc_fast_count"),
        ("EV CCS Power Output (kW)", "ev_ccs_power_output_kw"),
        ("CNG On-Site Renewable Source", "cng_on_site_renewable_source"),
        ("ZIP", "zip"),
        ("Plus4", "plus4"),
    ],
)
def test_snake_case(raw, clean):
    assert _snake_case(raw) == clean


@responses.activate
def test_charging_units_parses_csv(fake_key):
    responses.get(UNITS_URL, body=load_fixture("charging_units.csv"), content_type="text/csv")

    df = pyafdc.charging_units(state="RI")

    assert len(df) == 5  # the saved CSV has 5 units
    assert "ev_ccs_power_output_kw" in df.columns  # snake_case names
    assert not any("french" in c for c in df.columns)  # French duplicates dropped
    assert df["zip"].iloc[0] == "02896"  # leading zero kept
    assert pd.api.types.is_datetime64_any_dtype(df["open_date"])
    assert pd.api.types.is_float_dtype(df["ev_ccs_power_output_kw"])


@responses.activate
def test_charging_units_keeps_one_row_per_unit(fake_key):
    responses.get(UNITS_URL, body=load_fixture("charging_units.csv"), content_type="text/csv")

    df = pyafdc.charging_units(state="RI")

    # Anchor Nissan (42016) has two units: one Level 2, one 50 kW fast charger
    anchor = df[df["id"] == 42016]
    assert len(anchor) == 2
    assert anchor["ev_ccs_power_output_kw"].max() == 50.0


@responses.activate
def test_charging_units_empty_response(fake_key):
    responses.get(UNITS_URL, body="", content_type="text/csv")
    assert pyafdc.charging_units(state="RI").empty
