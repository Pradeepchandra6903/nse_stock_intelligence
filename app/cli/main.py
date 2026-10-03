"""Typer CLI for NSE Stock Intelligence."""

import asyncio
import json

import typer
from rich.console import Console
from rich.table import Table

from app.core.models.scan import ScanRequest
from app.core.scan_orchestrator import ScanOrchestrator
from app.utils import setup_logging

app = typer.Typer(name="nse-scan", help="NSE Stock Intelligence CLI")
console = Console()


@app.command()
def scan(
    universes: str = typer.Option("A", help="Comma-separated universe codes: A,B,C,D"),
    strategies: str = typer.Option("momentum", help="Comma-separated strategy keys"),
    top_n: int = typer.Option(15, help="Number of top stocks"),
    output_json: bool = typer.Option(False, "--json"),
) -> None:
    """Run a stock scan."""
    setup_logging()
    req = ScanRequest(
        universes=[u.strip().upper() for u in universes.split(",")],
        strategies=[s.strip().lower() for s in strategies.split(",")],
        top_n=top_n,
    )
    orchestrator = ScanOrchestrator()
    result = asyncio.run(orchestrator.run(req))

    if output_json:
        console.print_json(json.dumps(result.model_dump(), default=str))
        return

    table = Table(title="NSE Stock Intelligence — Top Picks")
    table.add_column("Rank", style="cyan")
    table.add_column("Symbol", style="green")
    table.add_column("Score", justify="right")
    table.add_column("Sector")
    table.add_column("CMP", justify="right")

    for r in result.ranked:
        table.add_row(
            str(r.rank), r.symbol, f"{r.composite_score:.1f}",
            r.sector, str(r.cmp or "-"),
        )
    console.print(table)
    console.print(f"\n[dim]{result.disclaimer}[/dim]")
    console.print(f"CSV: {result.export_paths.get('csv')}")
    if result.concentration_warning:
        console.print(f"[yellow]Warning: {result.concentration_warning}[/yellow]")


@app.command()
def deep_value(
    universes: str = typer.Option("A,B", help="Comma-separated universe codes: A,B,C,D"),
    min_correction: float = typer.Option(30.0, help="Min %% correction from 5-year high"),
    required: int = typer.Option(5, min=1, max=5, help="Criteria required to pass (N of 5)"),
    show_near_misses: bool = typer.Option(
        True, help="Also list stocks failing by exactly one criterion"
    ),
) -> None:
    """Deep-value screen: PE below historical median, quarterly YoY growth,
    >=30% off the 5-year high, rising FII+DII holding, growth+ROCE quality."""
    import csv
    from datetime import datetime
    from pathlib import Path

    from app.config import settings
    from app.services.deep_value_runner import run_deep_value_screen

    setup_logging()
    codes = [u.strip().upper() for u in universes.split(",")]
    results = asyncio.run(
        run_deep_value_screen(codes, min_correction_pct=min_correction, required_criteria=required)
    )

    passed = [r for r in results if r.passed]
    near = [
        r for r in results if not r.passed and len(r.failed_criteria) == (5 - required) + 1
    ]

    def _render(title: str, rows: list, style: str) -> None:
        table = Table(title=title)
        table.add_column("Symbol", style=style)
        table.add_column("% Off High", justify="right")
        table.add_column("Corrected")
        table.add_column("PE OK")
        table.add_column("Qtr YoY")
        table.add_column("Instl.")
        table.add_column("Scope")
        for r in sorted(rows, key=lambda x: -(x.correction_pct or 0)):
            c = r.criteria
            table.add_row(
                r.symbol,
                f"{r.correction_pct:.1f}%" if r.correction_pct is not None else "-",
                *("Y" if c[k] else "N" for k in (
                    "corrected_from_high", "pe_attractive", "quarterly_growth",
                    "institutional_rising", "future_scope",
                )),
            )
        console.print(table)

    console.print(
        f"\nScreened {len(results)} stocks — {len(passed)} passed "
        f"(>= {required} of 5 criteria, correction >= {min_correction:.0f}%)"
    )
    if passed:
        _render("Deep Value Screen — PASSED", passed, "green")
    if show_near_misses and near:
        _render("Near misses (one criterion short)", near, "yellow")

    out_dir = Path(settings.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / f"deep_value_{datetime.now():%Y%m%d_%H%M}.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            "symbol", "passed",
            "current_price", "price_date",
            "high_5y", "high_5y_date", "correction_pct",
            "passed_criteria", "failed_criteria",
        ])
        for r in sorted(results, key=lambda x: (not x.passed, len(x.failed_criteria))):
            writer.writerow([
                r.symbol,
                r.passed,
                f"{r.current_price:.2f}" if r.current_price is not None else "",
                r.price_date or "",
                f"{r.period_high:.2f}" if r.period_high is not None else "",
                r.period_high_date or "",
                f"{r.correction_pct:.2f}" if r.correction_pct is not None else "",
                ";".join(r.passed_criteria),
                ";".join(r.failed_criteria),
            ])
    console.print(f"\nFull results: {csv_path}")


@app.command()
def institutional_screen(
    preset: str = typer.Option(
        "quality_accumulation",
        help="quality_accumulation | garp | institutional_accumulation",
    ),
    universes: str = typer.Option("A", help="Comma-separated universe codes: A,B,C,D"),
    min_sector_peers: int = typer.Option(
        5, min=1, help="Eligible peers needed before sector-relative percentiles are used"
    ),
    show_rejected: int = typer.Option(
        15, min=0, help="How many rejected names to print with their failed gates"
    ),
    csv: bool = typer.Option(True, "--csv/--no-csv", help="Write the detailed CSV to outputs/"),
) -> None:
    """Institutional scanner presets: conservative safety gates + sector-relative ranking."""
    from app.engines.institutional_screen import PRESET_NAMES, GateConfig
    from app.services import institutional_screen_runner as runner_mod

    if preset not in PRESET_NAMES:
        raise typer.BadParameter(f"preset must be one of {', '.join(PRESET_NAMES)}")
    setup_logging()
    codes = [u.strip().upper() for u in universes.split(",") if u.strip()]
    config = GateConfig(min_sector_peers=min_sector_peers)
    run = asyncio.run(runner_mod.run_institutional_screen(preset, codes, config, export_csv=csv))
    _print_institutional_run(run, show_rejected)


def _print_institutional_run(run, show_rejected: int) -> None:
    eligible, rejected = run.eligible, run.rejected
    console.print(
        f"\n[bold]{run.preset}[/bold] on {','.join(run.universes)}: "
        f"{len(run.results)} screened, {len(eligible)} eligible, "
        f"{len(rejected)} rejected, {len(run.skipped)} skipped (no data)"
    )
    if eligible:
        table = Table(title=f"Eligible — ranked ({run.preset})")
        for col in ("Rank", "Symbol", "Sector", "Score", "Scope", "Components", "Missing"):
            table.add_column(col)
        for r in eligible:
            comps = " ".join(f"{k}={v:.0f}" for k, v in r.components.items())
            table.add_row(
                str(r.rank), r.symbol, r.sector, f"{r.score:.1f}", r.scoring_scope or "",
                comps, ";".join(r.missing_fields),
            )
        console.print(table)
    if rejected and show_rejected:
        table = Table(title=f"Rejected (first {min(show_rejected, len(rejected))}) — failed gates")
        table.add_column("Symbol", style="yellow")
        table.add_column("Sector")
        table.add_column("Failed gates")
        for r in rejected[:show_rejected]:
            table.add_row(r.symbol, r.sector, ";".join(r.failed_gates))
        console.print(table)
    if run.csv_path:
        console.print(f"\nFull results: {run.csv_path}")


@app.command()
def universes() -> None:
    """List available universes."""
    from app.engines.universe_loader import UniverseLoader

    for u in UniverseLoader().universe_info():
        console.print(f"[{u['code']}] {u['name']} — {u['stock_count']} stocks")


if __name__ == "__main__":
    app()
