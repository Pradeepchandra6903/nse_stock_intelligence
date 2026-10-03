"""Full scan pipeline orchestrator (Steps 1-13)."""

import logging
import uuid
from datetime import datetime

import pandas as pd

from app.config import settings
from app.core.models.scan import MacroSnapshot, ScanRequest, ScanResponse
from app.engines.alert_engine import AlertEngine
from app.engines.data_fetcher import DataFetcher
from app.engines.filter_engine import FilterEngine
from app.engines.fundamental_engine import FundamentalEngine
from app.engines.macro_engine import MacroEngine
from app.engines.output_engine import OutputEngine
from app.engines.scoring_engine import ScoringEngine
from app.engines.sector_rotation_engine import SectorRotationEngine
from app.engines.sentiment_engine import SentimentEngine
from app.engines.setup_engine import classify_setup
from app.engines.smc_engine import SMCEngine
from app.engines.strategy_weights import DISCLAIMER
from app.engines.technical_engine import TechnicalEngine
from app.engines.universe_loader import UniverseLoader
from app.ml.feature_builder import FeatureBuilder
from app.ml.scoring_model import MLScoringEngine
from app.services.scan_store import ScanStore

logger = logging.getLogger(__name__)


class ScanOrchestrator:
    def __init__(self) -> None:
        self.universe_loader = UniverseLoader()
        self.data_fetcher = DataFetcher()
        self.tech_engine = TechnicalEngine()
        self.fund_engine = FundamentalEngine()
        self.sent_engine = SentimentEngine()
        self.smc_engine = SMCEngine()
        self.filter_engine = FilterEngine()
        self.scoring_engine = ScoringEngine()
        self.output_engine = OutputEngine()
        self.sector_rotation = SectorRotationEngine()
        self.macro_engine = MacroEngine()
        self.ml_engine = MLScoringEngine()
        self.scan_store = ScanStore()
        self.alert_engine = AlertEngine()

    async def run(self, request: ScanRequest) -> ScanResponse:
        scan_id = str(uuid.uuid4())
        started = datetime.utcnow()

        stocks = self.universe_loader.load(request.universes)
        universe_size = len(stocks)

        # Fundamentals are fetched for the whole universe when deep_fundamentals
        # is on (default). They are skipped only if the caller opts out, so that
        # mid/small/micro caps still get a real fundamental score.
        skip_screener = not request.deep_fundamentals
        symbol_data = await self.data_fetcher.fetch_all(stocks, skip_screener=skip_screener)

        macro_raw = await self.macro_engine.fetch_snapshot(
            india_vix_change_pct=self.data_fetcher.snapshot.india_vix_change_pct,
            india_vix=self.data_fetcher.snapshot.india_vix,
            participant_oi=self.data_fetcher.snapshot.participant_oi,
        )
        macro = MacroSnapshot(
            risk_on_score=macro_raw["risk_on_score"],
            regime_label=macro_raw["regime_label"],
            usdinr_change_pct=macro_raw.get("usdinr"),
            crude_change_pct=macro_raw.get("crude_usd"),
            vix_change_pct=macro_raw.get("india_vix_proxy"),
            india_vix=macro_raw.get("india_vix"),
            participant_oi=macro_raw.get("participant_oi") or {},
            fetched_at=macro_raw.get("fetched_at"),
        )

        technicals: dict[str, dict] = {}
        smc_data: dict[str, dict] = {}
        setups: dict[str, dict] = {}
        fundamentals: dict[str, dict] = {}
        sentiments: dict[str, dict] = {}
        stock_meta: dict[str, dict] = {}

        for sd in symbol_data:
            sym = sd.meta.symbol
            stock_meta[sym] = {
                "name": sd.meta.name,
                "sector": sd.meta.sector,
            }
            if not sd.price_df.empty:
                technicals[sym] = self.tech_engine.compute(sd.price_df)
                smc_data[sym] = self.smc_engine.analyze(sd.price_df)
                setups[sym] = classify_setup(technicals[sym], smc_data[sym])
            fundamentals[sym] = self.fund_engine.parse(sd.fundamentals)
            sentiments[sym] = self.sent_engine.compute(
                self.data_fetcher.market_flows,
                fundamentals[sym],
                technicals.get(sym, {}),
                oi_change=self.data_fetcher.snapshot.oi_change_pct.get(sym),
            )

        snap = self.data_fetcher.snapshot
        ban_list = set(snap.ban_symbols) if snap.available() else set()
        passed, excluded = self.filter_engine.apply(
            symbol_data, technicals, fundamentals, request.strategies, ban_list
        )

        symbols = [sd.meta.symbol for sd in passed]

        scores_df = self.scoring_engine.score_universe(
            symbols, fundamentals, technicals, sentiments,
            request.strategies, request.strategy_blend,
        )

        if len(request.strategies) > 1 and not scores_df.empty:
            frames = []
            for strat in request.strategies:
                df = self.scoring_engine.score_universe(
                    symbols, fundamentals, technicals, sentiments,
                    [strat], request.strategy_blend, primary_strategy=strat,
                )
                if not df.empty:
                    frames.append(df.set_index("symbol")["composite_score"])
            if frames:
                blend = pd.concat(frames, axis=1).mean(axis=1)
                scores_df["composite_score"] = scores_df["symbol"].map(blend).fillna(scores_df["composite_score"])
                scores_df = scores_df.sort_values("composite_score", ascending=False).reset_index(drop=True)
                scores_df["rank"] = range(1, len(scores_df) + 1)

        sector_rotation = self.sector_rotation.rank_sectors(stock_meta, technicals, fundamentals)
        sector_weights = self.sector_rotation.sector_weights_for_scoring(sector_rotation)

        if not scores_df.empty and sector_weights:
            mult = scores_df["symbol"].map(
                lambda s: sector_weights.get(stock_meta.get(s, {}).get("sector", ""), 1.0)
            )
            scores_df["composite_score"] = (scores_df["composite_score"] * mult).clip(0, 100)
            scores_df = scores_df.sort_values("composite_score", ascending=False).reset_index(drop=True)
            scores_df["rank"] = range(1, len(scores_df) + 1)

        features = FeatureBuilder().build(fundamentals, technicals, sentiments)
        ml_scores = self.ml_engine.predict_scores(features) if not features.empty else pd.Series(dtype=float)
        ml_multi = self.ml_engine.multibagger_probability(features) if not features.empty else pd.Series(dtype=float)
        ml_swing = self.ml_engine.swing_probability(features) if not features.empty else pd.Series(dtype=float)

        ranked = self.output_engine.build_ranked_stocks(
            scores_df, stock_meta, technicals, fundamentals,
            request.top_n, request.strategies,
            smc_data=smc_data,
            setups=setups,
            sentiments=sentiments,
            ml_scores=ml_scores,
            ml_multi=ml_multi,
            ml_swing=ml_swing,
            nse_by_symbol={sd.meta.symbol: snap.symbol_view(sd.meta.symbol) for sd in symbol_data},
        )

        heatmap, concentration = self.output_engine.sector_heatmap(ranked)
        regime = self._detect_market_regime(technicals, macro.risk_on_score)
        regime_hint = self.output_engine.regime_hint(regime)

        strategy_tag = "_".join(request.strategies[:2])
        csv_path = self.output_engine.export_csv(ranked, strategy_tag)
        pdf_path = self.output_engine.export_pdf(
            ranked, {"universes": request.universes, "strategies": request.strategies}
        )
        self.output_engine.export_incomplete(self.data_fetcher.incomplete)
        self.output_engine.log_run(request, ranked)

        response = ScanResponse(
            scan_id=scan_id,
            created_at=started,
            universes=request.universes,
            strategies=request.strategies,
            universe_size=universe_size,
            processed_count=len(symbol_data),
            excluded_count=len(excluded),
            scored_count=len(symbols),
            data_incomplete_count=len(self.data_fetcher.incomplete),
            regime=regime,
            regime_hint=regime_hint,
            ranked=ranked,
            sector_heatmap=heatmap,
            sector_rotation=sector_rotation,
            macro=macro,
            concentration_warning=concentration,
            export_paths={"csv": str(csv_path), "pdf": str(pdf_path)},
            disclaimer=DISCLAIMER,
            data_vintage=datetime.utcnow().isoformat() + "Z",
        )

        await self.scan_store.save(response)

        if settings.alerts_on_scan:
            await self.alert_engine.notify(response)

        return response

    def _detect_market_regime(self, technicals: dict[str, dict], risk_on: float) -> str:
        if not technicals:
            return "sideways"
        rets = [t.get("ret_6m", 0) or 0 for t in technicals.values()]
        above = sum(1 for t in technicals.values() if t.get("above_ema_200"))
        avg_ret = sum(rets) / len(rets) if rets else 0
        base = self.output_engine.detect_regime(
            above > len(technicals) / 2,
            avg_ret / 2,
        )
        if risk_on >= 60 and base == "sideways":
            return "bull"
        if risk_on <= 40 and base == "sideways":
            return "bear"
        return base
