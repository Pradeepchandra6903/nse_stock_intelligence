"""Parse and normalize fundamental data from Screener — deep PnL, BS, CF analysis."""

import logging
from typing import Any

import numpy as np

from app.utils import cagr, safe_float

logger = logging.getLogger(__name__)


class FundamentalEngine:
    def parse(self, fundamentals: dict[str, Any]) -> dict[str, float]:
        if not fundamentals:
            return {}

        ratios = fundamentals.get("ratios", {})
        sh = fundamentals.get("shareholding", {})

        out: dict[str, float] = {
            "pe": self._ratio(ratios, ["stock_p/e", "stock_p.e", "p/e", "pe"]),
            "pb": self._ratio(ratios, ["price_to_book", "p/b", "pb", "book_value"]),
            "roe": self._ratio(ratios, ["roe", "return_on_equity"]),
            "roce": self._ratio(ratios, ["roce"]),
            "debt_to_equity": self._ratio(ratios, ["debt_to_equity", "debt / equity"]),
            "dividend_yield": self._ratio(ratios, ["dividend_yield", "dividend yield"]),
            "current_ratio": self._ratio(ratios, ["current_ratio"]),
            "promoter_holding": self._sh(sh, ["promoters", "promoter"]),
            "promoter_pledging": self._sh(sh, ["pledged", "promoter_pledge"]),
            "fcf_yield": self._ratio(ratios, ["fcf_yield"]),
            "ev_ebitda": self._ratio(ratios, ["ev/ebitda", "ev_ebitda"]),
            "peg": self._ratio(ratios, ["peg_ratio", "peg"]),
        }

        pnl = fundamentals.get("pnl", [])
        rev_vals: list[float] = []
        pat_vals: list[float] = []
        ebitda_vals: list[float] = []
        interest_vals: list[float] = []

        if pnl:
            rev_vals = self._extract_series(pnl, ["Sales", "Revenue", "Net Sales"])
            pat_vals = self._extract_series(pnl, ["Net Profit", "PAT", "Profit after tax"])
            ebitda_vals = self._extract_series(pnl, ["Operating Profit", "EBITDA", "PBDIT"])
            interest_vals = self._extract_series(pnl, ["Interest", "Finance Cost", "Finance Costs"])

            if rev_vals:
                out["revenue_latest"] = rev_vals[-1]
            if pat_vals:
                out["pat_latest"] = pat_vals[-1]

            if len(rev_vals) >= 2:
                out["revenue_cagr_3y"] = (
                    cagr(rev_vals[-4:], 3) * 100
                    if len(rev_vals) >= 4
                    else cagr(rev_vals, len(rev_vals) - 1) * 100
                )
            if len(pat_vals) >= 2:
                out["pat_cagr_3y"] = (
                    cagr(pat_vals[-4:], 3) * 100
                    if len(pat_vals) >= 4
                    else cagr(pat_vals, len(pat_vals) - 1) * 100
                )
            if len(ebitda_vals) >= 2:
                out["ebitda_cagr_3y"] = (
                    cagr(ebitda_vals[-4:], 3) * 100
                    if len(ebitda_vals) >= 4
                    else cagr(ebitda_vals, len(ebitda_vals) - 1) * 100
                )
            if len(pat_vals) >= 3:
                out["pat_volatility"] = (
                    float(np.std(pat_vals[-5:])) if len(pat_vals) >= 5 else float(np.std(pat_vals))
                )

            if rev_vals and ebitda_vals and len(rev_vals) == len(ebitda_vals) and rev_vals[-1] > 0:
                out["ebitda_margin"] = round(ebitda_vals[-1] / rev_vals[-1] * 100, 2)
            if rev_vals and pat_vals and len(rev_vals) == len(pat_vals) and rev_vals[-1] > 0:
                out["net_margin"] = round(pat_vals[-1] / rev_vals[-1] * 100, 2)

            if ebitda_vals and interest_vals and len(ebitda_vals) == len(interest_vals):
                interest_latest = interest_vals[-1]
                if interest_latest and interest_latest > 0:
                    out["interest_coverage"] = round(ebitda_vals[-1] / interest_latest, 2)

        bs = fundamentals.get("balance_sheet", [])
        if bs:
            self._parse_balance_sheet(bs, out)

        cf = fundamentals.get("cash_flow", [])
        if cf:
            ocf_vals = self._extract_series(cf, ["Operating", "Cash from Operations", "Cash from Operating"])
            invest_vals = self._extract_series(cf, ["Investing", "Cash from Investing"])

            if ocf_vals:
                out["ocf_latest"] = ocf_vals[-1]
                out["ocf_negative_years"] = sum(1 for v in ocf_vals[-3:] if v < 0)

                capex = 0.0
                if invest_vals:
                    capex = abs(invest_vals[-1]) if invest_vals[-1] < 0 else invest_vals[-1]
                    out["capex_latest"] = capex

                fcf = ocf_vals[-1] - capex
                out["fcf_computed"] = fcf

                if pat_vals and pat_vals[-1] != 0:
                    out["fcf_to_pat"] = round(fcf / abs(pat_vals[-1]), 2)

                if rev_vals and rev_vals[-1] > 0:
                    out["ocf_to_sales"] = round(ocf_vals[-1] / rev_vals[-1] * 100, 2)

        if "ocf_latest" in out and pat_vals:
            pat_last = pat_vals[-1] if pat_vals[-1] != 0 else 1
            out["earnings_quality"] = round(out["ocf_latest"] / max(abs(pat_last), 1), 2)
        elif "ocf_latest" not in out:
            pass

        return {k: v for k, v in out.items() if v is not None and not (isinstance(v, float) and np.isnan(v))}

    def _parse_balance_sheet(self, bs: list[dict], out: dict[str, float]) -> None:
        debt_vals = self._extract_series(bs, ["Borrowings", "Total Debt", "Long Term Borrowing"])
        equity_vals = self._extract_series(bs, ["Equity", "Net Worth", "Share Capital"])
        cash_vals = self._extract_series(bs, ["Cash", "Cash Equivalents", "Investments"])
        ca_vals = self._extract_series(bs, ["Current Assets", "Other Current Assets", "Total Current Assets"])
        cl_vals = self._extract_series(bs, ["Current Liabilities", "Other Current Liabilities", "Total Current Liabilities"])
        reserves_vals = self._extract_series(bs, ["Reserves"])

        if debt_vals:
            out["total_debt"] = debt_vals[-1]
        if equity_vals:
            out["net_worth"] = equity_vals[-1]
        elif reserves_vals:
            out["net_worth"] = reserves_vals[-1]
        if cash_vals:
            out["cash_and_equivalents"] = cash_vals[-1]
        if ca_vals:
            out["current_assets"] = ca_vals[-1]
        if cl_vals:
            out["current_liabilities"] = cl_vals[-1]
        if ca_vals and cl_vals and cl_vals[-1] > 0:
            out["current_ratio_calc"] = round(ca_vals[-1] / cl_vals[-1], 2)
        if ca_vals and cl_vals:
            out["working_capital"] = ca_vals[-1] - cl_vals[-1]

    def _ratio(self, ratios: dict, keys: list[str]) -> float:
        lowered = {str(rk).lower(): rv for rk, rv in ratios.items()}
        # Exact key match first (handles normalized Screener keys cleanly).
        for k in keys:
            if k in lowered:
                return safe_float(lowered[k])
        # Then substring match, guarding the short "pe" key against "peg".
        for k in keys:
            for rk, rv in lowered.items():
                if k == "pe" and "peg" in rk:
                    continue
                if k in rk:
                    return safe_float(rv)
        return float("nan")

    def _sh(self, sh: dict, keys: list[str]) -> float:
        for k in keys:
            for sk, sv in sh.items():
                if k in sk.lower():
                    return safe_float(sv)
        return float("nan")

    def _extract_series(self, records: list[dict], row_names: list[str]) -> list[float]:
        if not records:
            return []
        for rec in records:
            first_key = list(rec.keys())[0] if rec else None
            if first_key and any(n.lower() in str(rec.get(first_key, "")).lower() for n in row_names):
                vals = []
                for k, v in rec.items():
                    if k == first_key:
                        continue
                    fv = safe_float(v, default=np.nan)
                    if not np.isnan(fv):
                        vals.append(fv)
                return vals
        return []
