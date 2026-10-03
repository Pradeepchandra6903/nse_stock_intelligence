"""Ranking output, CSV/PDF export, thesis generation."""

import csv
import logging
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
from fpdf import FPDF

from app.config import settings
from app.core.models.scan import RankedStock, ScanRequest, SectorHeatmapEntry
from app.engines.score_derivation import (
    momentum_score,
    multibagger_probability,
    risk_score,
    swing_probability,
    verdict,
)
from app.engines.strategy_weights import DISCLAIMER, REGIME_HINTS

logger = logging.getLogger(__name__)


class OutputEngine:
    def build_ranked_stocks(
        self,
        scores_df: pd.DataFrame,
        stock_meta: dict[str, Any],
        technicals: dict[str, dict],
        fundamentals: dict[str, dict],
        top_n: int,
        strategies: list[str],
        smc_data: dict[str, dict] | None = None,
        setups: dict[str, dict] | None = None,
        sentiments: dict[str, dict] | None = None,
        ml_scores: pd.Series | None = None,
        nse_by_symbol: dict[str, dict] | None = None,
        ml_multi: pd.Series | None = None,
        ml_swing: pd.Series | None = None,
    ) -> list[RankedStock]:
        smc_data = smc_data or {}
        setups = setups or {}
        sentiments = sentiments or {}
        ranked: list[RankedStock] = []
        top = scores_df.head(top_n)

        # Composite percentile within the full scored universe (0-100), used for
        # scan-relative verdicts so the call reflects how a stock ranks vs peers.
        pct_by_symbol: dict[str, float] = {}
        if not scores_df.empty and "composite_score" in scores_df.columns:
            ranks = scores_df["composite_score"].rank(pct=True) * 100
            pct_by_symbol = dict(zip(scores_df["symbol"], ranks))

        for _, row in top.iterrows():
            sym = row["symbol"]
            meta = stock_meta.get(sym, {})
            tech = technicals.get(sym, {})
            fund = fundamentals.get(sym, {})

            cmp = tech.get("cmp") or 0
            atr = tech.get("atr_14") or cmp * 0.02
            support = tech.get("support", cmp * 0.95)
            resistance = tech.get("resistance", cmp * 1.05)

            entry_low = support - 0.5 * atr
            entry_high = support + 0.5 * atr
            stop = entry_low - 1.5 * atr
            t1 = resistance
            t2 = cmp + 2 * atr
            rr = (t1 - cmp) / (cmp - stop) if cmp > stop else 0

            setup = setups.get(sym, {})
            smc = smc_data.get(sym, {})
            sent = sentiments.get(sym, {})

            thesis = self._build_thesis(row, fund, tech, setup, smc)
            risks = self._build_risks(fund, tech)
            warnings = self._build_warnings(fund)
            nse = (nse_by_symbol or {}).get(sym, {})
            catalysts = self._build_catalysts(fund, tech, nse)

            mom = momentum_score(tech, fund)
            risk = risk_score(tech, fund)
            swing_p = swing_probability(tech, {**setup, "smc_score": smc.get("smc_score", 50)})
            if ml_swing is not None and sym in ml_swing.index:
                swing_p = round((swing_p + float(ml_swing[sym])) / 2, 2)
            multi_p = multibagger_probability(fund, tech)
            if ml_multi is not None and sym in ml_multi.index:
                multi_p = round((multi_p + float(ml_multi[sym])) / 2, 2)
            inst_score = round(
                (sent.get("fii_net_30d", 0) > 0) * 25
                + (sent.get("dii_net_30d", 0) > 0) * 25
                + (sent.get("insider_buying", 0) * 25)
                + (smc.get("smc_score", 50) * 0.25),
                2,
            )
            v = verdict(
                float(row["composite_score"]), risk, warnings,
                percentile=pct_by_symbol.get(sym),
            )

            time_exit = None
            if "swing" in strategies:
                time_exit = "Exit if thesis not validated within 20 trading days"

            ranked.append(
                RankedStock(
                    rank=int(row.get("rank", 0)),
                    symbol=sym,
                    name=meta.get("name", sym),
                    sector=meta.get("sector", "Unknown"),
                    composite_score=float(row["composite_score"]),
                    fund_score=float(row["fund_score"]),
                    tech_score=float(row["tech_score"]),
                    sent_score=float(row["sent_score"]),
                    momentum_score=mom,
                    risk_score=risk,
                    swing_probability=swing_p,
                    multibagger_probability=multi_p,
                    institutional_score=inst_score,
                    smc_score=smc.get("smc_score"),
                    verdict=v,
                    setup_label=setup.get("label"),
                    setup_confidence=setup.get("confidence"),
                    cmp=round(cmp, 2) if cmp else None,
                    high_52w=tech.get("high_52w"),
                    low_52w=tech.get("low_52w"),
                    market_cap=None,
                    pe=fund.get("pe"),
                    roe=fund.get("roe"),
                    fcf_yield=fund.get("fcf_yield"),
                    entry_zone=f"Rs.{entry_low:.2f} - Rs.{entry_high:.2f}",
                    target_1=round(t1, 2),
                    target_2=round(t2, 2),
                    stop_loss=round(stop, 2),
                    risk_reward=round(rr, 2),
                    thesis=thesis,
                    risks=risks,
                    catalysts=catalysts,
                    warnings=warnings,
                    smc_signals=smc.get("signals", []),
                    time_exit_rule=time_exit,
                    factor_breakdown=row.get("factor_breakdown", {}),
                    delivery_pct=nse.get("delivery_pct"),
                    oi_change_pct=nse.get("oi_change_pct"),
                    bulk_net_shares=nse.get("bulk_net_shares"),
                    block_net_shares=nse.get("block_net_shares"),
                    short_sell_qty=nse.get("short_sell_qty"),
                    recent_corporate_action=nse.get("recent_corporate_action"),
                    recent_result=nse.get("recent_result"),
                )
            )
        return ranked

    def sector_heatmap(self, ranked: list[RankedStock]) -> tuple[list[SectorHeatmapEntry], str | None]:
        if not ranked:
            return [], None
        counts = Counter(r.sector for r in ranked)
        total = len(ranked)
        entries = [
            SectorHeatmapEntry(sector=s, count=c, pct=round(c / total * 100, 1))
            for s, c in counts.most_common()
        ]
        warning = None
        top = entries[0]
        if top.pct > 40:
            warning = f"Concentration risk: {top.sector} represents {top.pct}% of shortlist"
        return entries, warning

    def export_csv(self, ranked: list[RankedStock], strategy_tag: str) -> Path:
        date_str = datetime.now().strftime("%Y-%m-%d")
        path = settings.output_path / f"ranked_stocks_{date_str}_{strategy_tag}.csv"
        with path.open("w", newline="", encoding="utf-8") as f:
            fieldnames = [
                "rank", "symbol", "name", "sector", "composite_score",
                "fund_score", "tech_score", "sent_score",
                "momentum_score", "risk_score", "swing_probability",
                "multibagger_probability", "institutional_score", "smc_score",
                "verdict", "setup_label", "setup_confidence",
                "cmp", "high_52w", "low_52w", "market_cap",
                "pe", "roe", "fcf_yield",
                "entry_zone", "target_1", "target_2",
                "stop_loss", "risk_reward", "time_exit_rule",
                "delivery_pct", "oi_change_pct", "bulk_net_shares", "block_net_shares",
                "short_sell_qty", "recent_corporate_action", "recent_result",
            ]
            w = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
            w.writeheader()
            for r in ranked:
                w.writerow(r.model_dump())
        return path

    def export_incomplete(self, symbols: list[str]) -> Path | None:
        if not symbols:
            return None
        date_str = datetime.now().strftime("%Y-%m-%d")
        path = settings.cache_path / f"data_incomplete_{date_str}.csv"
        with path.open("w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["symbol"])
            for s in symbols:
                w.writerow([s])
        return path

    @staticmethod
    def _sanitize_for_pdf(text: str) -> str:
        """Replace non-latin-1 chars so FPDF Helvetica can render them."""
        replacements = {
            "\u2014": "-",   # em-dash
            "\u2013": "-",   # en-dash
            "\u2018": "'",   # left single quote
            "\u2019": "'",   # right single quote
            "\u201c": '"',   # left double quote
            "\u201d": '"',   # right double quote
            "\u20b9": "Rs.", # rupee sign
            "\u2026": "...", # ellipsis
        }
        for char, repl in replacements.items():
            text = text.replace(char, repl)
        return text.encode("latin-1", errors="replace").decode("latin-1")

    def export_pdf(self, ranked: list[RankedStock], meta: dict) -> Path:
        date_str = datetime.now().strftime("%Y-%m-%d")
        path = settings.output_path / f"summary_report_{date_str}.pdf"
        pdf = FPDF()
        pdf.add_page()
        pdf.set_font("Helvetica", "B", 14)
        pdf.cell(0, 10, "NSE Stock Intelligence Scan Report", ln=True)
        pdf.set_font("Helvetica", size=10)
        pdf.cell(0, 6, self._sanitize_for_pdf(
            f"Date: {date_str} | Universe: {meta.get('universes')} | Strategy: {meta.get('strategies')}"
        ), ln=True)
        pdf.cell(0, 6, self._sanitize_for_pdf(DISCLAIMER[:120]), ln=True)
        pdf.ln(4)
        for r in ranked[:15]:
            pdf.set_font("Helvetica", "B", 11)
            pdf.cell(0, 7, self._sanitize_for_pdf(
                f"#{r.rank} {r.symbol} - {r.name} (Score: {r.composite_score})"
            ), ln=True)
            pdf.set_font("Helvetica", size=9)
            pdf.cell(0, 5, self._sanitize_for_pdf(
                f"Sector: {r.sector} | CMP: {r.cmp} | PE: {r.pe} | ROE: {r.roe}"
            ), ln=True)
            for t in r.thesis[:3]:
                pdf.cell(0, 5, self._sanitize_for_pdf(f"  - {t[:90]}"), ln=True)
            pdf.ln(2)
        pdf.output(str(path))
        return path

    @staticmethod
    def detect_regime(nifty_above_ema200: bool, nifty_ret_3m: float) -> str:
        if nifty_above_ema200 and nifty_ret_3m > 0:
            return "bull"
        if not nifty_above_ema200 and nifty_ret_3m < -5:
            return "bear"
        return "sideways"

    @staticmethod
    def regime_hint(regime: str) -> dict[str, str]:
        return REGIME_HINTS.get(regime, REGIME_HINTS["sideways"])

    def log_run(self, request: ScanRequest, ranked: list[RankedStock]) -> None:
        path = settings.output_path / "scan_runs.log"
        top = ", ".join(f"{r.symbol}({r.composite_score})" for r in ranked[:5])
        line = (
            f"{datetime.now().isoformat()} | universes={request.universes} "
            f"| strategies={request.strategies} | top5={top}\n"
        )
        with path.open("a", encoding="utf-8") as f:
            f.write(line)

    def _build_thesis(
        self, row: pd.Series, fund: dict, tech: dict, setup: dict, smc: dict
    ) -> list[str]:
        bullets = []
        if fund.get("roe", 0) and fund["roe"] > 15:
            bullets.append(f"ROE {fund['roe']:.1f}% supports quality/fundamental case")
        if fund.get("pat_cagr_3y", 0) and fund["pat_cagr_3y"] > 10:
            bullets.append(f"PAT CAGR 3Y at {fund['pat_cagr_3y']:.1f}% indicates earnings growth")
        if tech.get("ret_6m", 0) and tech["ret_6m"] > 15:
            bullets.append(f"6M momentum {tech['ret_6m']:.1f}% — price leadership vs peers")
        if tech.get("proximity_52w_high", 0) and tech["proximity_52w_high"] > 85:
            bullets.append("Trading within 15% of 52-week high — momentum confirmation")
        if tech.get("breakout"):
            bullets.append("Volume-backed breakout pattern detected")
        if setup.get("label"):
            bullets.append(f"Setup: {setup['label']} (confidence {setup.get('confidence', 0):.0f})")
        for sig in (smc.get("signals") or [])[:2]:
            bullets.append(f"SMC signal: {sig}")
        if len(bullets) < 3:
            bullets.append(f"Composite score {row['composite_score']:.1f} ranks in top percentile of universe")
        return bullets[:5]

    def _build_risks(self, fund: dict, tech: dict) -> list[str]:
        risks = []
        if fund.get("debt_to_equity", 0) > 1.5:
            risks.append("Elevated leverage — monitor debt servicing")
        if fund.get("promoter_pledging", 0) > 25:
            risks.append(f"Promoter pledging at {fund['promoter_pledging']:.0f}%")
        if tech.get("atr_pct", 0) > 5:
            risks.append("High volatility — wider stops required")
        if not risks:
            risks.append("General market beta risk")
        return risks[:3]

    def _build_warnings(self, fund: dict) -> list[str]:
        w = []
        if fund.get("promoter_pledging", 0) > 40:
            w.append("HIGH PLEDGING WARNING")
        if fund.get("earnings_quality", 1) < 0.5:
            w.append("CFO/PAT mismatch — verify cash flow quality")
        return w

    def _build_catalysts(self, fund: dict, tech: dict, nse: dict | None = None) -> list[str]:
        c = []
        filed = (nse or {}).get("recent_result")
        action = (nse or {}).get("recent_corporate_action")
        if filed:
            c.append(f"Result filed: {filed}")
        if action:
            c.append(str(action))
        if tech.get("breakout"):
            c.append("Technical breakout in progress")
        if fund.get("pat_cagr_3y", 0) > 20:
            c.append("Earnings acceleration trend")
        c.append("Upcoming quarterly results — verify consensus")
        return c[:5]
