import pytest
import requests
import responses
from conftest import load_fixture

from responses.matchers import query_param_matcher

from pyafdc._http import BASE_URL, _get_api_key, _paginate, _request
from pyafdc.exceptions import (
    AFDCError,
    BadParameterError,
    InvalidKeyError,
    MissingKeyError,
    NotFoundError,
    TooManyRequestsError,
)

URL = BASE_URL + "/alt-fuel-stations/v1/last-updated.json"


# ---- _get_api_key -----------------------------------------------------------


def test_missing_key_raises(monkeypatch):
    monkeypatch.delenv("NLR_API_KEY", raising=False)
    monkeypatch.delenv("DATA_GOV_API_KEY", raising=False)
    with pytest.raises(MissingKeyError):
        _get_api_key()


def test_key_is_read(fake_key):
    assert _get_api_key() == "test-key-123"


# ---- _request ---------------------------------------------------------------


@responses.activate
def test_key_sent_in_header_not_url(fake_key):
    responses.get(URL, json=load_fixture("last_updated.json"), status=200)

    resp = _request("/alt-fuel-stations/v1/last-updated.json")

    assert resp.status_code == 200
    sent = responses.calls[0].request
    assert sent.headers["X-Api-Key"] == "test-key-123"
    assert "test-key-123" not in sent.url


@responses.activate
def test_403_raises_invalid_key(fake_key):
    responses.get(URL, json=load_fixture("error_403.json"), status=403)
    with pytest.raises(InvalidKeyError):
        _request("/alt-fuel-stations/v1/last-updated.json")


@responses.activate
def test_404_raises_not_found(fake_key):
    responses.get(URL, json={"error": "not found"}, status=404)
    with pytest.raises(NotFoundError):
        _request("/alt-fuel-stations/v1/last-updated.json")


@responses.activate
def test_422_raises_bad_parameter_with_api_message(fake_key):
    responses.get(URL, json=load_fixture("error_422.json"), status=422)
    with pytest.raises(BadParameterError, match="Invalid fuel types"):
        _request("/alt-fuel-stations/v1/last-updated.json")


@responses.activate
def test_500_raises_afdc_error(fake_key):
    responses.get(URL, body="server broke", status=500)
    with pytest.raises(AFDCError, match="500"):
        _request("/alt-fuel-stations/v1/last-updated.json")


@responses.activate
def test_no_network_raises_afdc_error(fake_key):
    responses.get(URL, body=requests.ConnectionError("wifi down"))
    with pytest.raises(AFDCError, match="Could not reach"):
        _request("/alt-fuel-stations/v1/last-updated.json")


# ---- 429 retry and rate-limit warning -----------------------------------------


@pytest.fixture
def fake_sleep(monkeypatch):
    """Replace time.sleep so tests don't really wait; record how long it would have waited."""
    waits = []
    monkeypatch.setattr("pyafdc._http.time.sleep", lambda s: waits.append(s))
    return waits


@responses.activate
def test_429_then_success_retries(fake_key, fake_sleep):
    responses.get(URL, status=429)
    responses.get(URL, json=load_fixture("last_updated.json"), status=200)

    resp = _request("/alt-fuel-stations/v1/last-updated.json")

    assert resp.status_code == 200
    assert len(responses.calls) == 2  # first try + one retry
    assert fake_sleep == [1]


@responses.activate
def test_429_every_time_raises_after_3_retries(fake_key, fake_sleep):
    for _ in range(4):
        responses.get(URL, status=429)

    with pytest.raises(TooManyRequestsError):
        _request("/alt-fuel-stations/v1/last-updated.json")

    assert len(responses.calls) == 4  # first try + 3 retries
    assert fake_sleep == [1, 2, 4]  # wait doubles each time


@responses.activate
def test_warns_when_few_requests_left(fake_key):
    responses.get(URL, json={}, status=200, headers={"X-RateLimit-Remaining": "5"})
    with pytest.warns(UserWarning, match="Only 5"):
        _request("/alt-fuel-stations/v1/last-updated.json")


@responses.activate
def test_no_warning_when_plenty_left(fake_key, recwarn):
    responses.get(URL, json={}, status=200, headers={"X-RateLimit-Remaining": "999"})
    _request("/alt-fuel-stations/v1/last-updated.json")
    assert len(recwarn) == 0


# ---- _paginate ----------------------------------------------------------------

STATIONS_URL = BASE_URL + "/alt-fuel-stations/v1.json"
LAWS_URL = BASE_URL + "/transportation-incentives-laws/v1.json"


def page_matcher(offset, limit=3, **params):
    """Only match a request that asks for this offset (so we know the offset really moved)."""
    return [query_param_matcher({**params, "limit": str(limit), "offset": str(offset)})]


@responses.activate
def test_paginate_steps_offset_and_stops_at_max_pages(fake_key):
    # saved pages were recorded with state=RI, fuel_type=ELEC, limit=3 (total 390)
    ri = {"state": "RI", "fuel_type": "ELEC"}
    responses.get(STATIONS_URL, json=load_fixture("stations_page1.json"), match=page_matcher(0, **ri))
    responses.get(STATIONS_URL, json=load_fixture("stations_page2.json"), match=page_matcher(3, **ri))

    pages = list(_paginate("/alt-fuel-stations/v1.json", ri, records_key="fuel_stations",
                           total_key="total_results", limit=3, max_pages=2))

    assert len(pages) == 2
    assert sum(len(p) for p in pages) == 6
    assert len(responses.calls) == 2  # stopped at max_pages, did not fetch page 3


@responses.activate
def test_paginate_stops_at_total(fake_key):
    # total is 5, limit 3: page 1 has 3 records, page 2 has 2, then stop
    responses.get(STATIONS_URL, json={"total_results": 5, "fuel_stations": [{}, {}, {}]}, match=page_matcher(0))
    responses.get(STATIONS_URL, json={"total_results": 5, "fuel_stations": [{}, {}]}, match=page_matcher(3))

    pages = list(_paginate("/alt-fuel-stations/v1.json", records_key="fuel_stations",
                           total_key="total_results", limit=3))

    assert [len(p) for p in pages] == [3, 2]
    assert len(responses.calls) == 2


@responses.activate
def test_paginate_stops_on_empty_page(fake_key):
    responses.get(STATIONS_URL, json={"total_results": 0, "fuel_stations": []}, match=page_matcher(0))

    assert list(_paginate("/alt-fuel-stations/v1.json", records_key="fuel_stations",
                          total_key="total_results", limit=3)) == []


@responses.activate
def test_paginate_works_with_laws_nested_total(fake_key):
    # laws keep their count in metadata -> total; saved page: TX, ELEC, limit 5 (total 19)
    tx = {"jurisdiction": "TX", "technology": "ELEC"}
    responses.get(LAWS_URL, json=load_fixture("laws_page1.json"), match=page_matcher(0, limit=5, **tx))

    pages = list(_paginate("/transportation-incentives-laws/v1.json", tx, records_key="result",
                           total_key="metadata.total", limit=5, max_pages=1))

    assert len(pages[0]) == 5


@pytest.mark.parametrize("bad_limit", [0, 201, 500])
def test_paginate_rejects_bad_limit_before_any_request(fake_key, bad_limit):
    with responses.RequestsMock() as mock:  # fails if any request is sent
        with pytest.raises(ValueError, match="limit"):
            next(_paginate("/alt-fuel-stations/v1.json", records_key="fuel_stations",
                           total_key="total_results", limit=bad_limit))
        assert len(mock.calls) == 0


def test_paginate_rejects_bad_max_pages(fake_key):
    with pytest.raises(ValueError, match="max_pages"):
        next(_paginate("/alt-fuel-stations/v1.json", records_key="fuel_stations",
                       total_key="total_results", max_pages=0))
