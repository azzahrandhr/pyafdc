"""Helpers that reshape data already downloaded. They make no API requests."""

import pandas as pd

ID_COLUMNS = [
    "id",
    "station_name",
    "city",
    "state",
    "latitude",
    "longitude",
    "open_date",
    "ev_network",
]
CONNECTOR_COLUMNS = [
    "unit",
    "charging_level",
    "unit_port_count",
    "connector_type",
    "connector_port_count",
    "power_kw",
]


def explode_connectors(stations: pd.DataFrame) -> pd.DataFrame:
    """Unpack the nested ``ev_charging_units`` column into one row per connector.

    Each station has a list of charging units, and each unit lists every connector
    type, most with ``port_count == 0``. This returns one row per station x unit x
    connector type that actually exists (``port_count > 0``).

    Parameters
    ----------
    stations : pandas.DataFrame
        Output of ``get_stations()``, ``get_station()``, or ``nearest_stations()``.
        Must contain the ``ev_charging_units`` column.

    Returns
    -------
    pandas.DataFrame
        Station identifiers (``id``, ``station_name``, ``city``, ``state``,
        ``latitude``, ``longitude``, ``open_date``, ``ev_network``, where present)
        plus:

        - ``unit``: the unit's number within its station (1, 2, ...)
        - ``charging_level``: ``"1"``, ``"2"``, or ``"dc_fast"``
        - ``unit_port_count``: how many vehicles the unit can charge at once
        - ``connector_type``: e.g. ``"J1772"``, ``"J1772COMBO"`` (CCS), ``"CHADEMO"``
        - ``connector_port_count``: ports with this connector type
        - ``power_kw``: rated power, often missing for Level 2

    Raises
    ------
    ValueError
        If ``ev_charging_units`` is not a column of ``stations``.

    Notes
    -----
    Do not sum ``connector_port_count`` to count ports. A unit with both a CCS and a
    CHAdeMO plug lists each connector with ``port_count`` 1, but it can charge only
    one car at a time (``unit_port_count`` is 1). To count ports, take
    ``unit_port_count`` once per ``(id, unit)``, as ``port_summary()`` does.

    Examples
    --------
    >>> stations = pyafdc.get_stations(state="RI", fuel_type="ELEC")  # doctest: +SKIP
    >>> connectors = pyafdc.explode_connectors(stations)  # doctest: +SKIP
    >>> connectors.groupby("connector_type")["power_kw"].max()  # doctest: +SKIP
    """
    if "ev_charging_units" not in stations.columns:
        raise ValueError(
            "stations has no 'ev_charging_units' column. Pass the output of "
            "get_stations(), get_station(), or nearest_stations()."
        )
    keep = [c for c in ID_COLUMNS if c in stations.columns]

    rows = []
    for station in stations[[*keep, "ev_charging_units"]].to_dict("records"):
        units = station.pop("ev_charging_units")
        if not isinstance(units, list):  # e.g. a non-EV station
            continue
        for unit_number, unit in enumerate(units, start=1):
            for connector_type, connector in (unit.get("connectors") or {}).items():
                if not connector.get("port_count"):  # skip empty slots
                    continue
                rows.append(
                    {
                        **station,
                        "unit": unit_number,
                        "charging_level": unit.get("charging_level"),
                        "unit_port_count": unit.get("port_count"),
                        "connector_type": connector_type,
                        "connector_port_count": connector["port_count"],
                        "power_kw": connector.get("power_kw"),
                    }
                )
    return pd.DataFrame(rows, columns=[*keep, *CONNECTOR_COLUMNS])


# station count column -> summary column
PORT_COLUMNS = {
    "ev_level1_evse_num": "level1_ports",
    "ev_level2_evse_num": "level2_ports",
    "ev_dc_fast_num": "dc_fast_ports",
}


def port_summary(stations: pd.DataFrame, by: str | list[str] = "state") -> pd.DataFrame:
    """Count stations and charging ports per group.

    Parameters
    ----------
    stations : pandas.DataFrame
        Output of ``get_stations()`` or ``nearest_stations()``.
    by : str or list of str, default "state"
        Column(s) to group by, e.g. ``"city"`` or ``["state", "ev_network"]``.

    Returns
    -------
    pandas.DataFrame
        One row per group, largest ``total_ports`` first, with columns:

        - the ``by`` column(s)
        - ``n_stations``: number of stations
        - ``level1_ports``, ``level2_ports``, ``dc_fast_ports``: ports by level
        - ``total_ports``: sum of the three
        - ``dc_fast_share``: ``dc_fast_ports / total_ports`` (``NaN`` if there are
          no ports)

    Raises
    ------
    ValueError
        If a ``by`` column or a port count column is missing.

    Notes
    -----
    In the API, a missing port count (``NaN``) means the station has no ports of
    that level, so it is counted as 0. Ports are counted from the station-level
    columns, which match the API's own totals (unlike summing
    ``explode_connectors()`` connector counts; see its Notes).

    Examples
    --------
    >>> stations = pyafdc.get_stations(state=["RI", "CT"], fuel_type="ELEC")  # doctest: +SKIP
    >>> pyafdc.port_summary(stations)  # doctest: +SKIP
    >>> pyafdc.port_summary(stations, by=["state", "ev_network"])  # doctest: +SKIP
    """
    by_cols = [by] if isinstance(by, str) else list(by)
    missing = [c for c in [*by_cols, *PORT_COLUMNS] if c not in stations.columns]
    if missing:
        raise ValueError(f"stations is missing column(s): {missing}")

    port_cols = list(PORT_COLUMNS.values())
    counts = stations[[*by_cols, *PORT_COLUMNS]].rename(columns=PORT_COLUMNS)
    counts[port_cols] = counts[port_cols].fillna(0).astype(int)  # NaN = no ports

    summary = (
        counts.groupby(by_cols, dropna=False)
        .agg(
            n_stations=("level2_ports", "size"),
            level1_ports=("level1_ports", "sum"),
            level2_ports=("level2_ports", "sum"),
            dc_fast_ports=("dc_fast_ports", "sum"),
        )
        .reset_index()
    )
    summary["total_ports"] = summary[port_cols].sum(axis=1)
    has_ports = summary["total_ports"] > 0
    summary["dc_fast_share"] = (summary["dc_fast_ports"] / summary["total_ports"]).where(has_ports)
    return summary.sort_values("total_ports", ascending=False, kind="stable").reset_index(drop=True)

