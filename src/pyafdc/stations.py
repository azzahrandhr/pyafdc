"""Functions for the AFDC Station Locator API (``/alt-fuel-stations/v1``)."""

import io
import re

import pandas as pd

from pyafdc._http import _build_params, _paginate, _request

STATIONS_PATH = "/alt-fuel-stations/v1"
DATE_COLUMNS = ["open_date", "date_last_confirmed", "expected_date", "updated_at"]


def _snake_case(name: str) -> str:
    """Clean a CSV header: "EV CCS Power Output (kW)" -> "ev_ccs_power_output_kw"."""
    name = re.sub(r"[^a-z0-9]+", "_", name.lower())  # any run of non-letters/digits -> "_"
    return name.strip("_")


def _stations_to_df(records: list[dict]) -> pd.DataFrame:
    """Turn station records into a DataFrame with proper types."""
    df = pd.DataFrame(records)
    for col in DATE_COLUMNS:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], errors="coerce")
    if "zip" in df.columns:
        df["zip"] = df["zip"].astype("string")  # text, so "02896" keeps its leading 0
    return df


def get_stations(
    state: str | list[str] | None = None,
    fuel_type: str | list[str] | None = None,
    ev_network: str | list[str] | None = None,
    ev_charging_level: str | list[str] | None = None,
    status: str | None = None,
    access: str | None = None,
    *,
    limit: int = 200,
    max_pages: int | None = None,
    **extra,
) -> pd.DataFrame:
    """Get alternative fuel stations as a DataFrame, one row per station.

    Every filter accepts a single value or a list (lists are sent to the API as
    comma-separated values). Filters left as ``None`` are not sent. All pages are
    fetched unless ``max_pages`` is set.

    Parameters
    ----------
    state : str or list of str, optional
        Two-letter state code(s), e.g. ``"TX"`` or ``["TX", "OK"]``.
    fuel_type : str or list of str, optional
        Fuel code(s): ``"ELEC"``, ``"HY"``, ``"CNG"``, ``"LNG"``, ``"LPG"``,
        ``"E85"``, ``"BD"``, ``"RD"``.
    ev_network : str or list of str, optional
        EV network key(s), e.g. ``"Tesla"``. See ``electric_networks()`` for keys.
    ev_charging_level : str or list of str, optional
        ``"1"``, ``"2"``, or ``"dc_fast"``.
    status : str, optional
        ``"E"`` (open), ``"P"`` (planned), or ``"T"`` (temporarily unavailable).
    access : str, optional
        ``"public"`` or ``"private"``.
    limit : int, default 200
        Records per request (1 to 200).
    max_pages : int, optional
        Stop after this many requests. ``None`` fetches everything.
    **extra
        Any other filter the API supports, e.g. ``zip="78701"``.

    Returns
    -------
    pandas.DataFrame
        One row per station. Date columns (``open_date``, ``date_last_confirmed``,
        ``expected_date``, ``updated_at``) are datetimes; ``zip`` is text.
        Nested columns such as ``ev_charging_units`` are kept as lists.

    Raises
    ------
    MissingKeyError
        If no API key is set.
    BadParameterError
        If the API rejects a filter value.
    ValueError
        If ``limit`` or ``max_pages`` is out of range.

    Examples
    --------
    >>> import pyafdc
    >>> ri_ev = pyafdc.get_stations(state="RI", fuel_type="ELEC")  # doctest: +SKIP
    >>> tx_fast = pyafdc.get_stations(state="TX", ev_charging_level="dc_fast")  # doctest: +SKIP
    """
    params = _build_params(
        state=state,
        fuel_type=fuel_type,
        ev_network=ev_network,
        ev_charging_level=ev_charging_level,
        status=status,
        access=access,
        **extra,
    )
    pages = _paginate(
        f"{STATIONS_PATH}.json",
        params,
        records_key="fuel_stations",
        total_key="total_results",
        limit=limit,
        max_pages=max_pages,
    )
    records = [station for page in pages for station in page]
    return _stations_to_df(records)


def get_station(station_id: int) -> pd.DataFrame:
    """Get one station by its AFDC id.

    Parameters
    ----------
    station_id : int
        The station's ``id``, as found in the ``id`` column of ``get_stations()``.

    Returns
    -------
    pandas.DataFrame
        A one-row DataFrame with the same columns and types as ``get_stations()``,
        so results can be combined with ``pd.concat``.

    Raises
    ------
    NotFoundError
        If no station has this id.

    Examples
    --------
    >>> pyafdc.get_station(42016)  # doctest: +SKIP
    """
    body = _request(f"{STATIONS_PATH}/{int(station_id)}.json").json()
    return _stations_to_df([body["alt_fuel_station"]])


def nearest_stations(
    latitude: float,
    longitude: float,
    radius: float = 5.0,
    fuel_type: str | list[str] | None = None,
    *,
    limit: int = 200,
    max_pages: int | None = None,
    **extra,
) -> pd.DataFrame:
    """Get stations near a point, closest first.

    Parameters
    ----------
    latitude : float
        Latitude of the point, between -90 and 90.
    longitude : float
        Longitude of the point, between -180 and 180.
    radius : float, default 5.0
        Search radius in miles. Must be greater than 0.
    fuel_type : str or list of str, optional
        Fuel code(s), as in ``get_stations()``.
    limit : int, default 200
        Records per request (1 to 200).
    max_pages : int, optional
        Stop after this many requests. ``None`` fetches everything.
    **extra
        Any other filter the API supports, e.g. ``ev_charging_level="dc_fast"``.

    Returns
    -------
    pandas.DataFrame
        Same columns as ``get_stations()``, plus ``distance`` (miles) and
        ``distance_km``.

    Raises
    ------
    ValueError
        If the coordinates or radius are out of range (checked before any request).

    Examples
    --------
    >>> austin = pyafdc.nearest_stations(30.2672, -97.7431, radius=2, fuel_type="ELEC")  # doctest: +SKIP
    """
    if not -90 <= latitude <= 90:
        raise ValueError(f"latitude must be between -90 and 90, got {latitude}.")
    if not -180 <= longitude <= 180:
        raise ValueError(f"longitude must be between -180 and 180, got {longitude}.")
    if radius <= 0:
        raise ValueError(f"radius must be greater than 0, got {radius}.")

    params = _build_params(
        latitude=latitude, longitude=longitude, radius=radius, fuel_type=fuel_type, **extra
    )
    pages = _paginate(
        f"{STATIONS_PATH}/nearest.json",
        params,
        records_key="fuel_stations",
        total_key="total_results",
        limit=limit,
        max_pages=max_pages,
    )
    df = _stations_to_df([station for page in pages for station in page])
    if "distance" in df.columns:  # the API's order is only approximately by distance
        df = df.sort_values("distance", kind="stable").reset_index(drop=True)
    return df


def electric_networks() -> pd.DataFrame:
    """Get the EV charging networks the AFDC tracks.

    Use the ``key`` column as the ``ev_network`` filter in ``get_stations()``.

    Returns
    -------
    pandas.DataFrame
        One row per network (``key``, ``name``, ``url``, import dates, ...). The
        API's ``"all"`` menu row is removed. Date columns are datetimes.

    Examples
    --------
    >>> nets = pyafdc.electric_networks()  # doctest: +SKIP
    >>> nets[["key", "name"]].head()  # doctest: +SKIP
    """
    df = pd.DataFrame(_request(f"{STATIONS_PATH}/electric-networks.json").json())
    df = df[df["key"] != "all"].reset_index(drop=True)
    for col in ["last_import_date", "date_added", "date_removed"]:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], errors="coerce")
    return df


def last_updated() -> pd.Timestamp:
    """Get when the AFDC station data was last refreshed.

    Also a quick way to check that your API key works.

    Returns
    -------
    pandas.Timestamp
        The time of the last update, in UTC.

    Examples
    --------
    >>> pyafdc.last_updated()  # doctest: +SKIP
    Timestamp('2026-12-10 04:00:04+0000', tz='UTC')
    """
    body = _request(f"{STATIONS_PATH}/last-updated.json").json()
    return pd.Timestamp(body["last_updated"])


def charging_units(
    state: str | list[str] | None = None,
    ev_network: str | list[str] | None = None,
    ev_charging_level: str | list[str] | None = None,
    status: str | None = None,
    access: str | None = None,
    **extra,
) -> pd.DataFrame:
    """Get EV charging units, one row per unit, with connector counts and power (kW).

    A station with several units (e.g. one Level 2 and one DC fast unit) appears in
    several rows with the same ``id``. This is the only endpoint that reports power
    output per connector type. The API sends CSV, which is parsed here.

    Parameters
    ----------
    state : str or list of str, optional
        Two-letter state code(s).
    ev_network : str or list of str, optional
        EV network key(s). See ``electric_networks()``.
    ev_charging_level : str or list of str, optional
        ``"1"``, ``"2"``, or ``"dc_fast"``.
    status : str, optional
        ``"E"`` (open), ``"P"`` (planned), or ``"T"`` (temporarily unavailable).
    access : str, optional
        ``"public"`` or ``"private"``.
    **extra
        Any other filter the API supports.

    Returns
    -------
    pandas.DataFrame
        One row per charging unit. Column names are snake_case (e.g.
        ``ev_ccs_power_output_kw``); French duplicate columns are dropped; ``zip``
        is text; date columns are datetimes.

    Examples
    --------
    >>> ri_units = pyafdc.charging_units(state="RI")  # doctest: +SKIP
    >>> ri_units.groupby("id")["ev_ccs_connector_count"].sum()  # doctest: +SKIP
    """
    params = _build_params(
        state=state,
        ev_network=ev_network,
        ev_charging_level=ev_charging_level,
        status=status,
        access=access,
        **extra,
    )
    text = _request(f"{STATIONS_PATH}/ev-charging-units.csv", params).text
    if not text.strip():
        return pd.DataFrame()

    # read codes as text so leading zeros survive ("02896", not 2896)
    df = pd.read_csv(io.StringIO(text), dtype={"ZIP": str, "Plus4": str, "Station Phone": str})
    df = df.loc[:, ~df.columns.str.contains(r"\(French\)")]  # drop French duplicates
    df.columns = [_snake_case(c) for c in df.columns]

    for col in [*DATE_COLUMNS, "snapshot_date"]:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], errors="coerce")
    return df


# TODO: stations_along_route (tier 3, cut if short on time)
