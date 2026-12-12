import pandas as pd
import pytest
from conftest import load_fixture

import pyafdc
from pyafdc.stations import _stations_to_df


@pytest.fixture
def ri_stations():
    """3 Rhode Island EV stations from the saved response (no network)."""
    return _stations_to_df(load_fixture("stations_page1.json")["fuel_stations"])


# ---- explode_connectors -------------------------------------------------------------


def test_explode_connectors_one_row_per_real_connector(ri_stations):
    c = pyafdc.explode_connectors(ri_stations)

    # 42016: unit 1 J1772; unit 2 CHADEMO + J1772COMBO  -> 3 rows
    # 42423: 5 units with one J1772 each                -> 5 rows
    # 43760: 1 unit with one J1772                      -> 1 row
    assert c.groupby("id").size().to_dict() == {42016: 3, 42423: 5, 43760: 1}
    assert (c["connector_port_count"] > 0).all()  # empty slots dropped


def test_explode_connectors_columns(ri_stations):
    c = pyafdc.explode_connectors(ri_stations)

    for col in ["id", "station_name", "state", "unit", "charging_level",
                "unit_port_count", "connector_type", "connector_port_count", "power_kw"]:
        assert col in c.columns
    assert "ev_charging_units" not in c.columns  # nested column is gone


def test_dual_plug_unit_is_one_port_not_two(ri_stations):
    c = pyafdc.explode_connectors(ri_stations)
    anchor = c[c["id"] == 42016]

    assert anchor["connector_port_count"].sum() == 3  # naive sum double counts
    assert anchor.drop_duplicates(["id", "unit"])["unit_port_count"].sum() == 2  # real ports


def test_explode_connectors_skips_stations_without_units():
    df = pd.DataFrame({"id": [1, 2], "ev_charging_units": [None, []]})
    out = pyafdc.explode_connectors(df)
    assert out.empty
    assert "connector_type" in out.columns  # still has the right columns


def test_explode_connectors_needs_the_nested_column():
    with pytest.raises(ValueError, match="ev_charging_units"):
        pyafdc.explode_connectors(pd.DataFrame({"id": [1]}))


# ---- port_summary -------------------------------------------------------------------


@pytest.fixture
def small_stations():
    nan = float("nan")
    return pd.DataFrame(
        {
            "state": ["TX", "TX", "OK", "OK"],
            "ev_network": ["Tesla", "ChargePoint", "Tesla", "Tesla"],
            "ev_level1_evse_num": [nan, nan, nan, nan],
            "ev_level2_evse_num": [2, 4, nan, nan],
            "ev_dc_fast_num": [8, nan, nan, nan],
        }
    )


def test_port_summary_counts_and_treats_nan_as_zero(small_stations):
    s = pyafdc.port_summary(small_stations)

    tx = s[s["state"] == "TX"].iloc[0]
    assert tx["n_stations"] == 2
    assert tx["level2_ports"] == 6
    assert tx["dc_fast_ports"] == 8
    assert tx["total_ports"] == 14
    assert tx["dc_fast_share"] == pytest.approx(8 / 14)
    assert pd.api.types.is_integer_dtype(s["total_ports"])  # whole numbers, not floats


def test_port_summary_sorted_biggest_first(small_stations):
    s = pyafdc.port_summary(small_stations)
    assert s["state"].tolist() == ["TX", "OK"]


def test_port_summary_share_is_nan_when_no_ports(small_stations):
    s = pyafdc.port_summary(small_stations)
    ok = s[s["state"] == "OK"].iloc[0]
    assert ok["total_ports"] == 0
    assert pd.isna(ok["dc_fast_share"])  # no division by zero


def test_port_summary_by_several_columns(small_stations):
    s = pyafdc.port_summary(small_stations, by=["state", "ev_network"])
    assert len(s) == 3  # TX-Tesla, TX-ChargePoint, OK-Tesla
    assert {"state", "ev_network"} <= set(s.columns)


def test_port_summary_matches_fixture_totals(ri_stations):
    s = pyafdc.port_summary(ri_stations)
    cols = ["ev_level1_evse_num", "ev_level2_evse_num", "ev_dc_fast_num"]
    assert s["total_ports"].sum() == ri_stations[cols].sum().sum()


def test_port_summary_missing_column_raises(small_stations):
    with pytest.raises(ValueError, match="city"):
        pyafdc.port_summary(small_stations, by="city")
