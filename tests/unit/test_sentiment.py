"""Sentiment inputs: open-interest change is scored only when a future exists."""

from __future__ import annotations

from app.engines.sentiment_engine import SentimentEngine


def test_oi_change_is_kept_when_supplied_and_omitted_when_absent():
    engine = SentimentEngine()
    assert engine.compute({}, {}, {}, oi_change=12.5)["oi_change"] == 12.5
    assert "oi_change" not in engine.compute({}, {}, {})
