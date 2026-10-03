"""API route and CLI command for the institutional scanner presets (no network)."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from app.api.v1 import institutional
from app.engines.institutional_screen import PRESET_NAMES, ScreenOutcome
from app.services.institutional_screen_runner import ScreenRun


def _outcome(symbol: str, eligible: bool) -> ScreenOutcome:
    return ScreenOutcome(
        symbol=symbol,
        sector="Industrials",
        preset="garp",
        eligible=eligible,
        gates={"roe_min": eligible, "pledging_max": True},
        waived_gates=[],
        missing_fields=["promoter_pledging"],
        raw={"pe": 30.0, "roe": 21.0},
        components={"growth": 70.0, "valuation": 40.0, "quality": 60.0} if eligible else {},
        score=56.5 if eligible else None,
        rank=1 if eligible else None,
        scoring_scope="sector" if eligible else None,
        data_vintage="fundamentals=2026-09-30; price=2026-10-01",
    )


class FakeRunner:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def run(self, preset, universe_codes, config=None, output_dir=None, export_csv=True) -> ScreenRun:
        self.calls.append({"preset": preset, "universes": universe_codes, "config": config, "export_csv": export_csv})
        return ScreenRun(
            preset=preset,
            universes=universe_codes,
            run_at="2026-10-03T10:00:00",
            results=[_outcome("GOODCO", True), _outcome("BADCO", False)],
            skipped=[{"symbol": "NODATA", "reason": "no_fundamentals"}],
            csv_path=Path("outputs/institutional_garp_A_20261003_1000.csv") if export_csv else None,
        )


@pytest.fixture
def client() -> tuple[TestClient, FakeRunner]:
    api = FastAPI()
    api.include_router(institutional.router, prefix="/v1")
    fake = FakeRunner()
    api.dependency_overrides[institutional.get_institutional_runner] = lambda: fake
    return TestClient(api), fake


def test_presets_endpoint_documents_gates_components_and_weights(client):
    http, _ = client
    resp = http.get("/v1/institutional-screen/presets")
    assert resp.status_code == 200
    body = resp.json()
    assert [p["name"] for p in body["presets"]] == list(PRESET_NAMES)
    garp = next(p for p in body["presets"] if p["name"] == "garp")
    assert "valuation_available" in garp["gates"]
    assert set(garp["weights"]) == {"growth", "valuation", "quality"}
    assert body["gate_config"]["min_roe"] == 15.0


def test_post_screen_returns_explainable_eligible_and_rejected(client):
    http, fake = client
    resp = http.post("/v1/institutional-screen", json={"preset": "garp", "universes": ["a"]})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert fake.calls[0]["universes"] == ["A"]
    assert body["preset"] == "garp"
    assert body["counts"] == {"screened": 2, "eligible": 1, "rejected": 1, "skipped": 1}
    good = body["eligible"][0]
    assert good["symbol"] == "GOODCO" and good["rank"] == 1 and good["score"] == 56.5
    assert good["components"]["valuation"] == 40.0
    assert good["raw"]["pe"] == 30.0
    assert good["missing_fields"] == ["promoter_pledging"]
    bad = body["rejected"][0]
    assert bad["failed_gates"] == ["roe_min"]
    assert bad["score"] is None
    assert body["skipped"][0]["symbol"] == "NODATA"
    assert body["csv_path"].endswith(".csv")
    assert "not investment advice" in body["disclaimer"].lower()


def test_post_screen_rejects_unknown_preset_and_bad_universe(client):
    http, _ = client
    assert http.post("/v1/institutional-screen", json={"preset": "momentum", "universes": ["A"]}).status_code == 422
    assert http.post("/v1/institutional-screen", json={"preset": "garp", "universes": ["Z"]}).status_code == 422
    assert http.post("/v1/institutional-screen", json={"preset": "garp", "universes": []}).status_code == 422


def test_post_screen_passes_overrides_to_gate_config(client):
    http, fake = client
    resp = http.post(
        "/v1/institutional-screen",
        json={"preset": "garp", "universes": ["A", "B"], "min_sector_peers": 3, "export_csv": False},
    )
    assert resp.status_code == 200
    call = fake.calls[0]
    assert call["config"].min_sector_peers == 3
    assert call["export_csv"] is False
    assert resp.json()["csv_path"] is None


def test_main_app_mounts_the_institutional_route():
    from app.main import app as main_app

    paths = {route.path for route in main_app.routes}
    assert "/v1/institutional-screen" in paths
    assert "/v1/institutional-screen/presets" in paths


def test_cli_institutional_screen_prints_summary_and_csv(monkeypatch: pytest.MonkeyPatch):
    import app.services.institutional_screen_runner as runner_mod
    from app.cli.main import app as cli_app

    fake = FakeRunner()

    async def _fake_run(preset, universe_codes, config=None, export_csv=True):
        return await fake.run(preset, universe_codes, config, export_csv=export_csv)

    monkeypatch.setattr(runner_mod, "run_institutional_screen", _fake_run)
    result = CliRunner().invoke(cli_app, ["institutional-screen", "--preset", "garp", "--universes", "A,B"])
    assert result.exit_code == 0, result.output
    assert fake.calls[0]["universes"] == ["A", "B"]
    assert "GOODCO" in result.output
    assert "roe_min" in result.output
    assert "institutional_garp_A_20261003_1000.csv" in result.output


def test_cli_rejects_unknown_preset():
    from app.cli.main import app as cli_app

    result = CliRunner().invoke(cli_app, ["institutional-screen", "--preset", "nope", "--universes", "A"])
    assert result.exit_code != 0
