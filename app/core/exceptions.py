"""Domain exceptions."""


class NSEIntelligenceError(Exception):
    """Base exception."""


class FyersAuthError(NSEIntelligenceError):
    """Fyers authentication failed."""


class DataIncompleteError(NSEIntelligenceError):
    """Required data missing for symbol."""


class UniverseLoadError(NSEIntelligenceError):
    """Failed to load universe constituents."""
