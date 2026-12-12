import pandas as pd
import pytest

import pyafdc
from pyafdc import panel as panel_module

NaT = pd.NaT
nan = float("nan")


@pytest.fixture
def stations():
    return pd.DataFrame(
        {
            "state": ["TX", "TX", "TX", "TX", "OK", "CA"],
            "open_date": pd.to_datetime(
                ["2010-05-01", "2015-03-01", "2017-01-01", None, "2017-06-01", "2015-01-01"]
            ),
            "ev_level2_evse_num": [1, 2, 1, 9, nan, 50],
            "ev_dc_fast_num": [nan, nan, 4, 9, 2, 50],
        }
    )


@pytest.fixture
def laws():
    d = pd.to_datetime
    return pd.DataFrame(
        {
            "id": [1, 2, 3, 4, 5],
            "state": ["TX", "TX", "OK", "OK", "CA"],
            "enacted_date": [NaT, d("2016-06-01"), NaT, NaT, d("2000-01-01")],
            "amended_date": [NaT, NaT, NaT, NaT, NaT],
            "status_date": [d("2018-01-01"), NaT, NaT, NaT, NaT],
            "significant_update_date": [d("2019-01-01"), NaT, d("2020-02-02"), NaT, NaT],
            # law 1 is a broad program; law 2 is EV-only infrastructure
            "technologies": [["ELEC", "NG"], ["ELEC"], ["ELEC"], ["ELEC"], ["ELEC"]],
            "category_codes": [["GNT"], ["STATION"], ["GNT"], ["GNT"], ["STATION"]],
        }
    )


def build(stations, laws, **kwargs):
    return pyafdc.build_state_panel(["TX", "OK"], 2015, 2018, stations=stations, laws=laws, **kwargs)


def test_panel_is_balanced(stations, laws):
    p = build(stations, laws)
    assert len(p) == 2 * 4  # 2 states x 2015..2018
    assert p.groupby("state")["year"].apply(list).to_dict() == {
        "OK": [2015, 2016, 2017, 2018],
        "TX": [2015, 2016, 2017, 2018],
    }
    assert "CA" not in p["state"].tolist()  # other states ignored


def test_panel_counts_and_zero_years(stations, laws):
    tx = build(stations, laws).query("state == 'TX'").set_index("year")
    assert tx.loc[2015, ["new_stations", "new_l2_ports", "new_dcfc_ports"]].tolist() == [1, 2, 0]
    assert tx.loc[2016, ["new_stations", "new_l2_ports", "new_dcfc_ports"]].tolist() == [0, 0, 0]
    assert tx.loc[2017, ["new_stations", "new_l2_ports", "new_dcfc_ports"]].tolist() == [1, 1, 4]
    # the station with no open_date (9 + 9 ports) is never counted


def test_cumulative_includes_years_before_start(stations, laws):
    tx = build(stations, laws).query("state == 'TX'").set_index("year")
    # 2010 station (1 port) is before the panel but counts toward the running total
    assert tx["cumulative_ports"].tolist() == [3, 3, 8, 8]


def test_first_incentive_uses_date_order(stations, laws):
    p = build(stations, laws).drop_duplicates("state").set_index("state")
    # TX: law 1 -> status_date 2018 (no enacted/amended); law 2 -> enacted 2016. Earliest wins.
    assert p.loc["TX", "incentive_year"] == 2016
    assert p.loc["TX", "incentive_law_id"] == 2
    assert p.loc["TX", "date_source"] == "enacted_date"
    # OK: law 3 has only significant_update_date; law 4 has no date at all (skipped)
    assert p.loc["OK", "incentive_year"] == 2020
    assert p.loc["OK", "date_source"] == "significant_update_date"


def test_post_starts_in_incentive_year(stations, laws):
    tx = build(stations, laws).query("state == 'TX'").set_index("year")
    assert tx["post"].tolist() == [0, 1, 1, 1]  # incentive 2016 -> 2016 itself is post


def test_state_without_incentive_is_never_post(stations, laws):
    p = build(stations, laws[laws["state"] != "OK"])
    ok = p.query("state == 'OK'")
    assert ok["incentive_year"].isna().all()
    assert (ok["post"] == 0).all()


def test_ev_only_drops_broad_programs(stations, laws):
    # with law 2 removed, TX's only law is the broad program (ELEC + NG)
    p = build(stations, laws[laws["id"] != 2], ev_only=True)
    assert p.query("state == 'TX'")["incentive_year"].isna().all()


def test_infrastructure_only(stations, laws):
    p = build(stations, laws, infrastructure_only=True).drop_duplicates("state").set_index("state")
    assert p.loc["TX", "incentive_law_id"] == 2  # the STATION law
    assert pd.isna(p.loc["OK", "incentive_year"])  # OK has no STATION law


def test_filters_need_columns(stations, laws):
    with pytest.raises(ValueError, match="technologies"):
        build(stations, laws.drop(columns="technologies"), ev_only=True)


def test_bad_year_range(stations, laws):
    with pytest.raises(ValueError, match="start_year"):
        pyafdc.build_state_panel("TX", 2020, 2015, stations=stations, laws=laws)


def test_downloads_current_and_expired_laws_when_not_given(monkeypatch, stations, laws):
    calls = []

    def fake_get_laws(**kwargs):
        calls.append(kwargs)
        return laws

    monkeypatch.setattr(panel_module, "get_laws", fake_get_laws)
    monkeypatch.setattr(panel_module, "get_stations", lambda **kwargs: stations)

    p = pyafdc.build_state_panel("tx", 2015, 2018)  # lower case is accepted

    assert len(calls) == 2
    assert any(c.get("expired") is True for c in calls)  # expired laws are fetched too
    assert set(p["state"]) == {"TX"}
