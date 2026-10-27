from __future__ import annotations


class DungeoryError(Exception):
    """Base error for expected, user-facing failures."""


class ConfigError(DungeoryError):
    """Invalid or missing configuration."""


class TransitionError(DungeoryError):
    """Illegal state machine transition."""


class StoreError(DungeoryError):
    """Missing or corrupt session data."""
