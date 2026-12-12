"""Exceptions raised by pyafdc."""


class AFDCError(Exception):
    """Base error for pyafdc. Catch this to handle any error from the package."""


class MissingKeyError(AFDCError):
    """Raised when no API key is found in the environment, before any request is sent."""


class InvalidKeyError(AFDCError):
    """Raised when the API rejects the key (HTTP 403)."""


class BadParameterError(AFDCError):
    """Raised when the API rejects a parameter (HTTP 422), with the API's own message."""


class NotFoundError(AFDCError):
    """Raised when the requested record does not exist (HTTP 404)."""


class TooManyRequestsError(AFDCError):
    """Raised when the API still returns HTTP 429 (rate limit) after all retries."""
