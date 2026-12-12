"""Functions for the AFDC Laws & Incentives API (``/transportation-incentives-laws/v1``)."""

import pandas as pd

from pyafdc._http import _build_params, _paginate, _request
from pyafdc.exceptions import NotFoundError

LAWS_PATH = "/transportation-incentives-laws/v1"
DATE_COLUMNS = ["enacted_date", "amended_date", "significant_update_date", "status_date"]


def _parse_dates(col: pd.Series) -> pd.Series:
    """Parse a column that mixes "2009-06-19T00:00:00Z", "6/18/2018" and "2017-06-12".

    ``format="mixed"`` lets pandas work out each value's format separately;
    ``utc=True`` is needed because some values have a time zone (the "Z") and some
    do not. The time zone is then dropped, since these are calendar dates.
    """
    parsed = pd.to_datetime(col, format="mixed", utc=True, errors="coerce")
    return parsed.dt.tz_localize(None)


def _laws_to_df(records: list[dict]) -> pd.DataFrame:
    """Turn law records into a DataFrame with proper types."""
    df = pd.DataFrame(records)
    for col in DATE_COLUMNS:
        if col in df.columns:
            df[col] = _parse_dates(df[col])
    if "categories" in df.columns:
        # [{"code": "GNT", ...}, {"code": "ELEC", ...}]  ->  ["GNT", "ELEC"]
        df["category_codes"] = df["categories"].apply(
            lambda cats: [c["code"] for c in cats] if isinstance(cats, list) else []
        )
    return df


def get_laws(
    jurisdiction: str | list[str] | None = None,
    technology: str | list[str] | None = None,
    incentive_type: str | list[str] | None = None,
    law_type: str | list[str] | None = None,
    keyword: str | None = None,
    *,
    limit: int = 200,
    max_pages: int | None = None,
    **extra,
) -> pd.DataFrame:
    """Get laws and incentives as a DataFrame, one row per law.

    Every filter accepts a single value or a list (lists are sent as comma-separated
    values). Filters left as ``None`` are not sent. All pages are fetched unless
    ``max_pages`` is set.

    Parameters
    ----------
    jurisdiction : str or list of str, optional
        Two-letter state code(s); ``"US"`` for federal laws, ``"DC"`` for Washington D.C.
    technology : str or list of str, optional
        Technology code(s), e.g. ``"ELEC"``, ``"HY"``, ``"PHEV"``.
        See ``law_categories("tech")`` for all codes.
    incentive_type : str or list of str, optional
        ``"GNT"`` (grants), ``"TAX"``, ``"LOANS"``, ``"RBATE"`` (rebates),
        ``"EXEM"`` (exemptions), ``"TOU"`` (time-of-use rates), ``"OTHER"``.
    law_type : str or list of str, optional
        e.g. ``"STATEINC"`` (state incentives), ``"LAWREG"`` (laws and regulations).
    keyword : str, optional
        Search the title and text.
    limit : int, default 200
        Records per request (1 to 200).
    max_pages : int, optional
        Stop after this many requests. ``None`` fetches everything.
    **extra
        Any other filter the API supports, e.g. ``expired=True`` or ``recent=True``.

    Returns
    -------
    pandas.DataFrame
        One row per law. The four date columns are datetimes (missing dates are
        ``NaT``). ``text`` is HTML and ``plaintext`` is the same text without tags.
        ``category_codes`` is a simple list of codes taken from ``categories``.

    Notes
    -----
    Paging uses the ``offset`` parameter, which works but is not listed in the Laws
    API documentation.

    Examples
    --------
    >>> tx_ev = pyafdc.get_laws(jurisdiction="TX", technology="ELEC")  # doctest: +SKIP
    >>> grants = pyafdc.get_laws(technology="ELEC", incentive_type="GNT")  # doctest: +SKIP
    """
    params = _build_params(
        jurisdiction=jurisdiction,
        technology=technology,
        incentive_type=incentive_type,
        law_type=law_type,
        keyword=keyword,
        **extra,
    )
    pages = _paginate(
        f"{LAWS_PATH}.json",
        params,
        records_key="result",
        total_key="metadata.total",
        limit=limit,
        max_pages=max_pages,
    )
    return _laws_to_df([law for page in pages for law in page])


def get_law(law_id: int) -> pd.DataFrame:
    """Get one law by its id, including expired laws.

    The API hides expired laws unless asked, so if the law is not found, the
    request is repeated once with ``expired=true``.

    Parameters
    ----------
    law_id : int
        The law's ``id``, as found in the ``id`` column of ``get_laws()``.

    Returns
    -------
    pandas.DataFrame
        A one-row DataFrame with the same columns and types as ``get_laws()``.

    Raises
    ------
    NotFoundError
        If no law, current or expired, has this id.

    Examples
    --------
    >>> pyafdc.get_law(5309)  # doctest: +SKIP
    >>> pyafdc.get_law(6556)  # an expired law  # doctest: +SKIP
    """
    path = f"{LAWS_PATH}/{int(law_id)}.json"
    try:
        body = _request(path).json()
    except NotFoundError:
        body = _request(path, {"expired": "true"}).json()  # raises NotFoundError if still missing
    return _laws_to_df([body["result"]])


def law_categories(category_type: str | None = None) -> pd.DataFrame:
    """Get the category codes used to classify laws.

    Parameters
    ----------
    category_type : str, optional
        Only return one kind: ``"incentive"``, ``"regulation"``, ``"tech"``,
        or ``"user"``. ``None`` returns all.

    Returns
    -------
    pandas.DataFrame
        One row per category, with ``code``, ``title``, ``category_type``,
        ``help_text``, and ``sort_order``.

    Examples
    --------
    >>> pyafdc.law_categories("incentive")  # doctest: +SKIP
    """
    body = _request(f"{LAWS_PATH}/category-list.json", _build_params(type=category_type)).json()
    return pd.DataFrame(body["result"])
