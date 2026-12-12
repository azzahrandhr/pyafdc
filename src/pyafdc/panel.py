"""Combine station openings and incentive laws into a state x year panel."""

import pandas as pd

from pyafdc.laws import get_laws
from pyafdc.stations import get_stations

# A law's date: try real policy dates first. significant_update_date is when AFDC
# edited its record, not when the policy started, so it is only a last resort.
LAW_DATE_ORDER = ["enacted_date", "amended_date", "status_date", "significant_update_date"]

# electric-drive technology codes (see law_categories("tech"))
EV_TECHNOLOGIES = {"ELEC", "PHEV", "HEV", "NEVS"}

PANEL_COLUMNS = [
    "state",
    "year",
    "new_stations",
    "new_l2_ports",
    "new_dcfc_ports",
    "cumulative_ports",
    "incentive_year",
    "incentive_law_id",
    "date_source",
    "post",
]


def _law_dates(laws: pd.DataFrame) -> pd.DataFrame:
    """Give each law one date (the first available in LAW_DATE_ORDER) and its source."""
    out = laws[["id", "state"]].copy()
    out["date"] = pd.NaT
    out["date_source"] = None
    for col in reversed(LAW_DATE_ORDER):  # later columns are overwritten by earlier ones
        if col in laws.columns:
            has = laws[col].notna()
            out.loc[has, "date"] = laws.loc[has, col]
            out.loc[has, "date_source"] = col
    return out.dropna(subset=["date"])


def _first_incentives(laws: pd.DataFrame, states: list[str]) -> pd.DataFrame:
    """One row per state: the year, id and date source of its earliest dated law."""
    dated = _law_dates(laws[laws["state"].isin(states)])
    first = dated.sort_values(["state", "date", "id"]).drop_duplicates("state")
    return pd.DataFrame(
        {
            "state": first["state"],
            "incentive_year": first["date"].dt.year.astype("Int64"),
            "incentive_law_id": first["id"].astype("Int64"),
            "date_source": first["date_source"],
        }
    )


def _yearly_openings(stations: pd.DataFrame, states: list[str]) -> pd.DataFrame:
    """Stations and ports opened per state and year (stations without open_date are skipped)."""
    opened = stations[stations["state"].isin(states) & stations["open_date"].notna()].copy()
    opened["year"] = opened["open_date"].dt.year
    opened["new_l2_ports"] = opened["ev_level2_evse_num"].fillna(0).astype(int)
    opened["new_dcfc_ports"] = opened["ev_dc_fast_num"].fillna(0).astype(int)
    return (
        opened.groupby(["state", "year"])
        .agg(
            new_stations=("year", "size"),
            new_l2_ports=("new_l2_ports", "sum"),
            new_dcfc_ports=("new_dcfc_ports", "sum"),
        )
        .reset_index()
    )


def build_state_panel(
    states: str | list[str],
    start_year: int,
    end_year: int,
    *,
    stations: pd.DataFrame | None = None,
    laws: pd.DataFrame | None = None,
    ev_only: bool = False,
    infrastructure_only: bool = False,
) -> pd.DataFrame:
    """Build a state x year table of new EV charging ports and incentive timing.

    The table has one row for every state and every year from ``start_year`` to
    ``end_year`` (years with no openings have 0s), ready for a before/after or
    difference-in-differences analysis. The package does no modeling.

    Parameters
    ----------
    states : str or list of str
        Two-letter state code(s), e.g. ``["TX", "OK", "NM"]``.
    start_year, end_year : int
        First and last year of the panel (inclusive).
    stations : pandas.DataFrame, optional
        Output of ``get_stations(state=states, fuel_type="ELEC")``. If ``None``, it
        is downloaded.
    laws : pandas.DataFrame, optional
        Output of ``get_laws(...)``, including expired laws. If ``None``, current
        and expired state EV incentives (``technology="ELEC"``,
        ``law_type="STATEINC"``) are downloaded.
    ev_only : bool, default False
        Only count laws whose technologies are all electric-drive (``ELEC``,
        ``PHEV``, ``HEV``, ``NEVS``). Excludes general alternative-fuel programs
        that merely include EVs.
    infrastructure_only : bool, default False
        Only count laws in the ``STATION`` category (alternative fuel
        infrastructure).

    Returns
    -------
    pandas.DataFrame
        One row per state and year, with columns:

        - ``state``, ``year``
        - ``new_stations``: stations opened that year
        - ``new_l2_ports``, ``new_dcfc_ports``: Level 2 and DC fast ports opened
        - ``cumulative_ports``: running total of Level 2 + DC fast ports opened so
          far, including years before ``start_year``
        - ``incentive_year``: year of the state's first dated EV incentive
          (``<NA>`` if none)
        - ``incentive_law_id``: id of that law (check it with ``get_law()``)
        - ``date_source``: which date column gave ``incentive_year``
        - ``post``: 1 if ``year >= incentive_year``, else 0

    Raises
    ------
    ValueError
        If ``start_year`` is after ``end_year``.

    Notes
    -----
    - **Law dates.** Each law gets the first available of ``enacted_date``,
      ``amended_date``, ``status_date``, ``significant_update_date``. Only about a
      third of laws have ``enacted_date``. ``significant_update_date`` is when AFDC
      edited its record, so when ``date_source`` is that column, ``incentive_year``
      may be later than the real start. Laws with no date at all are skipped.
    - **No text fallback.** Searching the law text for a year was tested and
      rejected: years in the text are often deadlines or references to older laws.
    - **Survivorship.** The Station Locator lists stations that exist today, so
      stations that closed are missing and early years are undercounted.
    - Stations without an ``open_date`` (e.g. planned stations) are skipped.
    - **Which laws count matters.** With the broad default, many states' first
      incentive is a general alternative-fuel program from the 2000s, so ``post`` is
      1 in every year of a recent panel. ``ev_only=True`` and/or
      ``infrastructure_only=True`` give later, more specific first-incentive years.

    Examples
    --------
    >>> panel = pyafdc.build_state_panel(["TX", "OK", "NM"], 2011, 2026)  # doctest: +SKIP
    >>> panel.groupby("post")["new_dcfc_ports"].mean()  # doctest: +SKIP
    >>> ev = pyafdc.build_state_panel(["TX", "OK", "NM"], 2011, 2026, ev_only=True)  # doctest: +SKIP
    """
    if start_year > end_year:
        raise ValueError(f"start_year ({start_year}) is after end_year ({end_year}).")
    needed = (["technologies"] if ev_only else []) + (["category_codes"] if infrastructure_only else [])
    if laws is not None and (missing := [c for c in needed if c not in laws.columns]):
        raise ValueError(f"laws is missing column(s) {missing}; pass the output of get_laws().")
    states = [states.upper()] if isinstance(states, str) else [s.upper() for s in states]

    if stations is None:
        stations = get_stations(state=states, fuel_type="ELEC")
    if laws is None:
        current = get_laws(jurisdiction=states, technology="ELEC", law_type="STATEINC")
        expired = get_laws(
            jurisdiction=states, technology="ELEC", law_type="STATEINC", expired=True
        )
        laws = pd.concat([current, expired], ignore_index=True).drop_duplicates("id")

    if ev_only:
        laws = laws[laws["technologies"].apply(lambda t: isinstance(t, list) and set(t) <= EV_TECHNOLOGIES)]
    if infrastructure_only:
        laws = laws[laws["category_codes"].apply(lambda c: isinstance(c, list) and "STATION" in c)]

    # every state x every year, starting early enough that cumulative_ports
    # includes ports opened before start_year
    openings = _yearly_openings(stations, states)
    first_year = min(start_year, int(openings["year"].min())) if len(openings) else start_year
    grid = pd.MultiIndex.from_product(
        [states, range(first_year, end_year + 1)], names=["state", "year"]
    ).to_frame(index=False)

    panel = grid.merge(openings, on=["state", "year"], how="left")
    count_cols = ["new_stations", "new_l2_ports", "new_dcfc_ports"]
    panel[count_cols] = panel[count_cols].fillna(0).astype(int)
    panel["cumulative_ports"] = (
        (panel["new_l2_ports"] + panel["new_dcfc_ports"]).groupby(panel["state"]).cumsum()
    )

    panel = panel.merge(_first_incentives(laws, states), on="state", how="left")
    panel["post"] = (panel["year"] >= panel["incentive_year"]).fillna(False).astype(int)

    panel = panel[panel["year"].between(start_year, end_year)]
    return panel[PANEL_COLUMNS].reset_index(drop=True)
