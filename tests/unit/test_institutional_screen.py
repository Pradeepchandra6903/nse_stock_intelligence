"""Institutional scanner presets — pure engine behaviour."""

from __future__ import annotations

from dataclasses import replace

import pytest

from app.engines.institutional_screen import (
    PRESET_NAMES,
    GateConfig,
    StockFacts,
    evaluate_gates,
    is_bfsi,
    run_preset,
)

GOOD = {
    "sales_growth_3y": 18.0,
    "profit_growth_3y": 22.0,
    "profit_growth_5y": 20.0,
    "profit_growth_ttm": 15.0,
    "roe": 21.0,
    "roe_5y": 20.0,
    "roce": 26.0,
    "debt_to_equity_calc": 0.3,
    "promoter_pledging": 0.0,
    "promoter_holding": 55.0,
    "pe": 30.0,
    "pb": 5.0,
    "earnings_quality": 1.1,
    "fcf_to_pat": 0.8,
    "ocf_negative_years": 0,
    "institutional_holding": 30.0,
    "institutional_holding_change": 0.6,
    "institutional_holding_change_3y": 4.0,
    "fii_holding_change": 0.2,
    "dii_holding_change": 0.4,
}


def _facts(symbol: str = "ABC", sector: str = "Capital Goods", **overrides) -> StockFacts:
    fund = {**GOOD}
    for key, value in overrides.items():
        if value is None:
            fund.pop(key, None)
        else:
            fund[key] = value
    return StockFacts(
        symbol=symbol,
        sector=sector,
        fundamentals=fund,
        avg_daily_value=5e7,
        history_days=1200,
        data_vintage="2026-10-01",
        nse_available=True,
        delivery_pct=45.0,
    )


def test_preset_names_are_the_three_agreed_presets():
    assert PRESET_NAMES == ("quality_accumulation", "garp", "institutional_accumulation")


def test_bfsi_detection_covers_sector_names_and_nbfc_keywords():
    assert is_bfsi("Financial Services")
    assert is_bfsi("Housing Finance")
    assert not is_bfsi("Capital Goods")


def test_clean_industrial_passes_all_gates():
    gates, waived, missing = evaluate_gates("quality_accumulation", _facts(), GateConfig())
    assert all(gates.values()), gates
    assert waived == []
    assert missing == []


def test_negative_profit_growth_fails_its_gate_only():
    gates, _, _ = evaluate_gates("garp", _facts(profit_growth_3y=-4.0), GateConfig())
    assert gates["profit_growth_3y_positive"] is False
    assert gates["sales_growth_3y_positive"] is True


def test_missing_core_growth_fails_closed_and_is_reported():
    gates, _, missing = evaluate_gates("garp", _facts(sales_growth_3y=None), GateConfig())
    assert gates["sales_growth_3y_positive"] is False
    assert "sales_growth_3y" in missing


def test_roe_and_roce_thresholds_are_15_percent():
    gates, _, _ = evaluate_gates("garp", _facts(roe=14.9, roce=15.0), GateConfig())
    assert gates["roe_min"] is False
    assert gates["roce_min"] is True


def test_industrial_debt_to_equity_above_1_5_fails():
    gates, _, _ = evaluate_gates("garp", _facts(debt_to_equity_calc=1.6), GateConfig())
    assert gates["debt_to_equity_max"] is False


def test_explicit_debt_to_equity_preferred_over_calc():
    gates, _, _ = evaluate_gates(
        "garp", _facts(debt_to_equity=0.4, debt_to_equity_calc=9.0), GateConfig()
    )
    assert gates["debt_to_equity_max"] is True


def test_bfsi_waives_debt_to_equity_and_roce_gates():
    facts = _facts(sector="Financial Services", roce=7.0, debt_to_equity_calc=8.0)
    gates, waived, _ = evaluate_gates("garp", facts, GateConfig())
    assert "debt_to_equity_max" not in gates
    assert "roce_min" not in gates
    assert set(waived) == {"debt_to_equity_max", "roce_min"}
    assert gates["roe_min"] is True


def test_pledging_above_10_fails_and_missing_pledging_passes_but_is_reported():
    gates, _, _ = evaluate_gates("garp", _facts(promoter_pledging=10.5), GateConfig())
    assert gates["pledging_max"] is False
    gates, _, missing = evaluate_gates("garp", _facts(promoter_pledging=None), GateConfig())
    assert gates["pledging_max"] is True
    assert "promoter_pledging" in missing


def test_liquidity_and_history_gates_use_config_thresholds():
    thin = StockFacts("THIN", "Capital Goods", dict(GOOD), avg_daily_value=5e6, history_days=100)
    gates, _, _ = evaluate_gates("garp", thin, GateConfig())
    assert gates["liquidity_min"] is False
    assert gates["history_min"] is False
    unknown = StockFacts("UNK", "Capital Goods", dict(GOOD))
    gates, _, missing = evaluate_gates("garp", unknown, GateConfig())
    assert gates["liquidity_min"] is False and gates["history_min"] is False
    assert {"avg_daily_value", "history_days"} <= set(missing)


def test_garp_requires_positive_valuation_multiples():
    gates, _, _ = evaluate_gates("garp", _facts(pe=None), GateConfig())
    assert gates["valuation_available"] is False
    gates, _, _ = evaluate_gates("garp", _facts(pe=-5.0), GateConfig())
    assert gates["valuation_available"] is False
    gates, _, _ = evaluate_gates("quality_accumulation", _facts(pe=None), GateConfig())
    assert "valuation_available" not in gates


def test_quality_accumulation_requires_positive_ocf_and_3y_institutional_rise():
    gates, _, _ = evaluate_gates(
        "quality_accumulation", _facts(ocf_negative_years=1), GateConfig()
    )
    assert gates["ocf_positive_3y"] is False
    gates, _, _ = evaluate_gates(
        "quality_accumulation", _facts(institutional_holding_change_3y=-1.0), GateConfig()
    )
    assert gates["institutional_3y_rising"] is False
    bank = _facts(sector="Banks", ocf_negative_years=3)
    gates, waived, _ = evaluate_gates("quality_accumulation", bank, GateConfig())
    assert "ocf_positive_3y" in waived


def test_institutional_accumulation_requires_qoq_and_3y_rise_and_room_to_accumulate():
    preset = "institutional_accumulation"
    gates, _, _ = evaluate_gates(preset, _facts(institutional_holding_change=0.0), GateConfig())
    assert gates["institutional_qoq_rising"] is False
    gates, _, _ = evaluate_gates(preset, _facts(institutional_holding_change_3y=0.0), GateConfig())
    assert gates["institutional_3y_rising"] is False
    gates, _, _ = evaluate_gates(preset, _facts(institutional_holding=80.0), GateConfig())
    assert gates["institutional_not_saturated"] is False


def test_unknown_preset_raises():
    with pytest.raises(ValueError):
        run_preset("momentum", [_facts()])


def _universe() -> list[StockFacts]:
    sector_a = [
        _facts(f"A{i}", "Capital Goods", roe=15.0 + i, profit_growth_3y=10.0 + i * 2)
        for i in range(5)
    ]
    lone = _facts("LONE", "Textiles", roe=40.0)
    rejected = _facts("BAD", "Capital Goods", profit_growth_3y=-10.0)
    return [*sector_a, lone, rejected]


def test_run_preset_separates_eligible_and_rejected_with_reasons():
    results = run_preset("garp", _universe(), config=GateConfig(min_sector_peers=3))
    by_symbol = {r.symbol: r for r in results}
    assert by_symbol["BAD"].eligible is False
    assert by_symbol["BAD"].failed_gates == ["profit_growth_3y_positive"]
    assert by_symbol["BAD"].score is None and by_symbol["BAD"].rank is None
    assert by_symbol["A4"].eligible is True
    assert by_symbol["A4"].preset == "garp"


def test_sector_relative_scope_falls_back_to_universe_for_thin_sectors():
    results = run_preset("garp", _universe(), config=GateConfig(min_sector_peers=3))
    by_symbol = {r.symbol: r for r in results}
    assert by_symbol["A0"].scoring_scope == "sector"
    assert by_symbol["LONE"].scoring_scope == "universe"
    assert by_symbol["BAD"].scoring_scope is None


def test_ranking_is_dense_by_descending_score_over_eligible_only():
    results = run_preset("garp", _universe(), config=GateConfig(min_sector_peers=3))
    eligible = [r for r in results if r.eligible]
    assert [r.rank for r in eligible] == list(range(1, len(eligible) + 1))
    scores = [r.score for r in eligible]
    assert scores == sorted(scores, reverse=True)
    assert results[: len(eligible)] == eligible


def test_components_are_explainable_and_bounded():
    results = run_preset("garp", _universe(), config=GateConfig(min_sector_peers=3))
    top = results[0]
    assert set(top.components) == {"growth", "valuation", "quality"}
    assert all(0.0 <= v <= 100.0 for v in top.components.values())
    assert 0.0 <= top.score <= 100.0
    assert top.raw["pe"] == 30.0
    assert top.raw["peg_calc"] == pytest.approx(30.0 / top.raw["profit_growth_3y"])
    assert top.data_vintage == "2026-10-01"


def test_raw_always_reports_core_valuation_and_holding_context():
    results = run_preset("quality_accumulation", _universe(), config=GateConfig(min_sector_peers=3))
    top = results[0]
    for key in ("pe", "pb", "roe", "roce", "sales_growth_3y", "profit_growth_3y",
                "institutional_holding_change", "institutional_holding_change_3y"):
        assert key in top.raw, key


def test_better_fundamentals_rank_higher_within_sector():
    results = run_preset("garp", _universe(), config=GateConfig(min_sector_peers=3))
    sector = [r for r in results if r.eligible and r.sector == "Capital Goods"]
    assert sector[0].symbol == "A4"
    assert sector[-1].symbol == "A0"


def test_missing_component_metric_scores_neutral_and_is_reported():
    stocks = [_facts(f"S{i}", roe=16.0 + i) for i in range(4)]
    stocks.append(_facts("NOCASH", earnings_quality=None, fcf_to_pat=None))
    results = run_preset("quality_accumulation", stocks, config=GateConfig(min_sector_peers=3))
    nocash = next(r for r in results if r.symbol == "NOCASH")
    assert nocash.eligible is True
    assert nocash.components["cash_conversion"] == 50.0
    assert {"earnings_quality", "fcf_to_pat"} <= set(nocash.missing_fields)


def test_delivery_below_30_fails_and_a_missing_snapshot_waives_nse_gates():
    low, waived, _ = evaluate_gates("garp", replace(_facts(), delivery_pct=29.0), GateConfig())
    assert low["delivery_min"] is False
    assert "delivery_min" not in waived

    gates, waived, missing = evaluate_gates("garp", replace(_facts(), delivery_pct=None), GateConfig())
    assert "delivery_min" not in gates
    assert "delivery_min" in waived
    assert "delivery_pct" in missing

    gates, waived, _ = evaluate_gates(
        "quality_accumulation", replace(_facts(), nse_available=False), GateConfig()
    )
    assert set(waived) >= {"delivery_min", "bulk_block_not_net_sell", "short_selling_light"}
    assert all(name not in gates for name in waived)


def test_bulk_net_sell_fails_and_no_deals_pass():
    sold = replace(_facts(), bulk_net_shares=-1000.0, block_net_shares=100.0)
    gates, _, _ = evaluate_gates("garp", sold, GateConfig())
    assert gates["bulk_block_not_net_sell"] is False

    gates, _, missing = evaluate_gates("garp", _facts(), GateConfig())
    assert gates["bulk_block_not_net_sell"] is True
    assert "bulk_block_not_net_sell" not in missing


def test_short_selling_above_2_percent_of_delivery_fails():
    heavy = replace(_facts(), short_sell_qty=30.0, delivery_qty=1000.0)
    gates, _, _ = evaluate_gates("garp", heavy, GateConfig())
    assert gates["short_selling_light"] is False

    light = replace(_facts(), short_sell_qty=10.0, delivery_qty=1000.0)
    gates, _, _ = evaluate_gates("garp", light, GateConfig())
    assert gates["short_selling_light"] is True


@pytest.mark.parametrize("preset", PRESET_NAMES)
def test_every_preset_runs_end_to_end(preset):
    results = run_preset(preset, _universe(), config=GateConfig(min_sector_peers=3))
    assert len(results) == 7
    assert any(r.eligible for r in results)
