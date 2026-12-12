"""Internal helpers shared by stations.py and laws.py."""

import os
import time
import warnings
from collections.abc import Iterator

import requests

from pyafdc.exceptions import (
    AFDCError,
    BadParameterError,
    InvalidKeyError,
    MissingKeyError,
    NotFoundError,
    TooManyRequestsError,
)

BASE_URL = "https://developer.nlr.gov/api"  # NOT developer.nrel.gov, which is dead
MAX_RETRIES = 3  # retries after a 429, waiting 1s, 2s, 4s
LOW_REMAINING = 50  # warn when fewer requests than this are left this hour
MAX_LIMIT = 200  # most records the API returns per page


def _join(value):
    """Turn a list like ["ELEC", "HY"] into the API's comma format "ELEC,HY"."""
    if isinstance(value, bool):
        return str(value).lower()  # API wants "true"/"false", not "True"/"False"
    if isinstance(value, (list, tuple, set)):
        return ",".join(str(v) for v in value)
    return value


def _build_params(**params) -> dict:
    """Drop filters the user left as None and join any lists."""
    return {key: _join(value) for key, value in params.items() if value is not None}


def _get_api_key() -> str:
    key = os.environ.get("NLR_API_KEY")
    if not key:
        key = os.environ.get("DATA_GOV_API_KEY")
    if not key:
        raise MissingKeyError(
            "No API key found. Set the NLR_API_KEY environment variable. "
            "Sign up for a free key at https://developer.nlr.gov/signup/"
        )
    return key


def _warn_if_low(resp: requests.Response) -> None:
    remaining = resp.headers.get("X-RateLimit-Remaining")
    if remaining is not None and remaining.isdigit() and int(remaining) < LOW_REMAINING:
        warnings.warn(
            f"Only {remaining} AFDC API requests left this hour (limit 1,000).",
            UserWarning,
            stacklevel=3,
        )


def _request(
    path: str, params: dict | None = None, max_retries: int = MAX_RETRIES
) -> requests.Response:
    key = _get_api_key()
    for attempt in range(max_retries + 1):
        try:
            resp = requests.get(
                BASE_URL + path,
                params=params,
                headers={"X-Api-Key": key},
                timeout=30,
            )
        except requests.exceptions.RequestException as err:
            raise AFDCError(f"Could not reach the AFDC API: {err}") from err

        if resp.status_code != 429:
            break
        if attempt == max_retries:
            raise TooManyRequestsError(
                f"Still rate limited (HTTP 429) after {max_retries} retries. "
                "Wait a while and try again."
            )
        time.sleep(2**attempt)  # 1s, 2s, 4s, ...

    _warn_if_low(resp)
    if resp.status_code == 403:
        raise InvalidKeyError(resp.text)
    if resp.status_code == 404:
        raise NotFoundError(resp.text)
    if resp.status_code == 422:
        raise BadParameterError(resp.text)
    if resp.status_code >= 400:
        raise AFDCError(f"AFDC API returned HTTP {resp.status_code}: {resp.text}")
    return resp


def _get_nested(body: dict, dotted_key: str):
    """Look up a key like "metadata.total" in nested dicts."""
    value = body
    for part in dotted_key.split("."):
        value = value[part]
    return value


def _paginate(
    path: str,
    params: dict | None = None,
    *,
    records_key: str,
    total_key: str,
    limit: int = MAX_LIMIT,
    max_pages: int | None = None,
) -> Iterator[list[dict]]:
    if not 1 <= limit <= MAX_LIMIT:
        raise ValueError(f"limit must be between 1 and {MAX_LIMIT}, got {limit}.")
    if max_pages is not None and max_pages < 1:
        raise ValueError(f"max_pages must be at least 1, got {max_pages}.")

    offset = 0
    pages = 0
    while True:
        body = _request(path, {**(params or {}), "limit": limit, "offset": offset}).json()
        records = body.get(records_key) or []
        if not records:  # stop: empty page
            return
        yield records

        pages += 1
        offset += limit
        if offset >= _get_nested(body, total_key):  # stop: reached the total
            return
        if max_pages is not None and pages >= max_pages:  # stop: user's page cap
            return
