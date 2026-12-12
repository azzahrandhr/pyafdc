import pandas as pd
import pytest
import responses
from conftest import load_fixture
from responses.matchers import query_param_matcher

import pyafdc
from pyafdc._http import BASE_URL
from pyafdc.laws import _parse_dates

LAWS = BASE_URL + "/transportation-incentives-laws/v1"
DATE_COLUMNS = ["enacted_date", "amended_date", "significant_update_date", "status_date"]


# ---- date parsing -----------------------------------------------------------------


def test_parse_dates_handles_all_three_formats():
    raw = pd.Series(["2009-06-19T00:00:00Z", "6/18/2018", "2017-06-12", None])

    parsed = _parse_dates(raw)

    assert parsed.tolist()[:3] == [
        pd.Timestamp("2009-06-19"),
        pd.Timestamp("2018-06-18"),  # month/day/year, not day/month
        pd.Timestamp("2017-06-12"),
    ]
    assert pd.isna(parsed.iloc[3])


# ---- get_laws -----------------------------------------------------------------------


@responses.activate
def test_get_laws_returns_typed_dataframe(fake_key):
    responses.get(f"{LAWS}.json", json=load_fixture("laws_page1.json"))

    df = pyafdc.get_laws(jurisdiction="TX", technology="ELEC", limit=5, max_pages=1)

    assert len(df) == 5
    for col in DATE_COLUMNS:
        assert pd.api.types.is_datetime64_any_dtype(df[col]), col
    assert {"text", "plaintext"} <= set(df.columns)  # both kept


@responses.activate
def test_get_laws_adds_category_codes(fake_key):
    raw = load_fixture("laws_page1.json")
    responses.get(f"{LAWS}.json", json=raw)

    df = pyafdc.get_laws(jurisdiction="TX", limit=5, max_pages=1)

    first_raw_codes = [c["code"] for c in raw["result"][0]["categories"]]
    assert df.loc[0, "category_codes"] == first_raw_codes
    assert "categories" in df.columns  # original kept too


@responses.activate
def test_get_laws_sends_lists_and_booleans_correctly(fake_key):
    expected = {"jurisdiction": "TX,OK", "expired": "true", "limit": "5", "offset": "0"}
    responses.get(
        f"{LAWS}.json",
        json={"metadata": {"total": 0}, "result": []},
        match=[query_param_matcher(expected)],
    )

    df = pyafdc.get_laws(jurisdiction=["TX", "OK"], expired=True, limit=5)

    assert df.empty
    assert len(responses.calls) == 1


# ---- get_law ------------------------------------------------------------------------


@responses.activate
def test_get_law_returns_one_row(fake_key):
    record = load_fixture("law_single.json")
    law_id = record["result"]["id"]
    responses.get(f"{LAWS}/{law_id}.json", json=record)

    df = pyafdc.get_law(law_id)

    assert len(df) == 1
    assert df.loc[0, "id"] == law_id
    assert "category_codes" in df.columns


@responses.activate
def test_get_law_finds_expired_law_on_retry(fake_key):
    record = load_fixture("law_single.json")
    responses.get(f"{LAWS}/6556.json", status=404, match=[query_param_matcher({})])
    responses.get(f"{LAWS}/6556.json", json=record, match=[query_param_matcher({"expired": "true"})])

    df = pyafdc.get_law(6556)

    assert len(df) == 1
    assert len(responses.calls) == 2  # normal try, then expired=true


@responses.activate
def test_get_law_unknown_id_raises_not_found(fake_key):
    responses.get(f"{LAWS}/999999999.json", status=404)  # 404 with and without expired=true
    with pytest.raises(pyafdc.NotFoundError):
        pyafdc.get_law(999999999)
    assert len(responses.calls) == 2


# ---- law_categories -----------------------------------------------------------------


@responses.activate
def test_law_categories_all(fake_key):
    raw = load_fixture("law_categories.json")
    responses.get(f"{LAWS}/category-list.json", json=raw, match=[query_param_matcher({})])

    df = pyafdc.law_categories()

    assert len(df) == raw["metadata"]["count"]
    assert {"code", "title", "category_type"} <= set(df.columns)


@responses.activate
def test_law_categories_sends_type_filter(fake_key):
    responses.get(
        f"{LAWS}/category-list.json",
        json={"metadata": {"count": 0}, "result": []},
        match=[query_param_matcher({"type": "incentive"})],
    )

    pyafdc.law_categories("incentive")

    assert len(responses.calls) == 1
