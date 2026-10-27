from __future__ import annotations


class FactoryError(Exception):
    """Base error for expected, user-facing failures."""


class ConfigError(FactoryError):
    """Invalid or missing configuration."""


class TransitionError(FactoryError):
    """Illegal state machine transition."""


class StoreError(FactoryError):
    """Missing or corrupt session data."""
