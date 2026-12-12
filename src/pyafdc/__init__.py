"""pyafdc: a Python client for the AFDC Station Locator and Laws & Incentives APIs."""

# read version from installed package
from importlib.metadata import version

from pyafdc.exceptions import (
    AFDCError,
    BadParameterError,
    InvalidKeyError,
    MissingKeyError,
    NotFoundError,
    TooManyRequestsError,
)
from pyafdc.tidy import explode_connectors, port_summary
from pyafdc.panel import build_state_panel
from pyafdc.laws import get_law, get_laws, law_categories
from pyafdc.stations import (
    charging_units,
    electric_networks,
    get_station,
    get_stations,
    last_updated,
    nearest_stations,
)

__version__ = version("pyafdc")

__all__ = [
    "get_stations",
    "get_station",
    "nearest_stations",
    "electric_networks",
    "last_updated",
    "charging_units",
    "get_laws",
    "get_law",
    "law_categories",
    "explode_connectors",
    "port_summary",
    "build_state_panel",
    "AFDCError",
    "BadParameterError",
    "InvalidKeyError",
    "MissingKeyError",
    "NotFoundError",
    "TooManyRequestsError",
]
