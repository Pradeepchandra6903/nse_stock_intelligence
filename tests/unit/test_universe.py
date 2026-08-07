"""Universe loader tests."""

from app.engines.universe_loader import UniverseLoader


def test_load_single_universe():
    loader = UniverseLoader()
    stocks = loader.load(["A"])
    assert len(stocks) > 0
    assert stocks[0].fyers_symbol.startswith("NSE:")


def test_deduplicate_universes():
    loader = UniverseLoader()
    stocks = loader.load(["A", "B"])
    symbols = [s.symbol for s in stocks]
    assert len(symbols) == len(set(symbols))
