from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any


def save_markdown_report(final_state: dict[str, Any], ticker: str, trade_date: str, results_dir: str) -> Path:
    """Save a CLI-style markdown report tree for web-triggered analyses."""
    save_path = Path(results_dir).expanduser() / ticker / trade_date / "reports"
    save_path.mkdir(parents=True, exist_ok=True)
    sections: list[str] = []

    analysts_dir = save_path / "1_analysts"
    analyst_parts: list[tuple[str, str]] = []
    for key, filename, label in (
        ("market_report", "market.md", "Market Analyst"),
        ("sentiment_report", "sentiment.md", "Sentiment Analyst"),
        ("news_report", "news.md", "News Analyst"),
        ("fundamentals_report", "fundamentals.md", "Fundamentals Analyst"),
    ):
        content = _clean_section(final_state.get(key))
        if content:
            analysts_dir.mkdir(exist_ok=True)
            (analysts_dir / filename).write_text(content, encoding="utf-8")
            analyst_parts.append((label, content))
    if analyst_parts:
        content = "\n\n".join(f"### {label}\n{body}" for label, body in analyst_parts)
        sections.append(f"## I. Analyst Team Reports\n\n{content}")

    debate = final_state.get("investment_debate_state") or {}
    research_dir = save_path / "2_research"
    research_parts: list[tuple[str, str]] = []
    for key, filename, label in (
        ("bull_history", "bull.md", "Bull Researcher"),
        ("bear_history", "bear.md", "Bear Researcher"),
        ("judge_decision", "manager.md", "Research Manager"),
    ):
        content = _clean_section(debate.get(key))
        if content:
            research_dir.mkdir(exist_ok=True)
            (research_dir / filename).write_text(content, encoding="utf-8")
            research_parts.append((label, content))
    if research_parts:
        content = "\n\n".join(f"### {label}\n{body}" for label, body in research_parts)
        sections.append(f"## II. Research Team Decision\n\n{content}")

    trader_plan = _clean_section(final_state.get("trader_investment_plan"))
    if trader_plan:
        trading_dir = save_path / "3_trading"
        trading_dir.mkdir(exist_ok=True)
        (trading_dir / "trader.md").write_text(trader_plan, encoding="utf-8")
        sections.append(f"## III. Trading Team Plan\n\n### Trader\n{trader_plan}")

    risk = final_state.get("risk_debate_state") or {}
    risk_dir = save_path / "4_risk"
    risk_parts: list[tuple[str, str]] = []
    for key, filename, label in (
        ("aggressive_history", "aggressive.md", "Aggressive Analyst"),
        ("conservative_history", "conservative.md", "Conservative Analyst"),
        ("neutral_history", "neutral.md", "Neutral Analyst"),
    ):
        content = _clean_section(risk.get(key))
        if content:
            risk_dir.mkdir(exist_ok=True)
            (risk_dir / filename).write_text(content, encoding="utf-8")
            risk_parts.append((label, content))
    if risk_parts:
        content = "\n\n".join(f"### {label}\n{body}" for label, body in risk_parts)
        sections.append(f"## IV. Risk Management Team Decision\n\n{content}")

    portfolio_decision = _clean_section(risk.get("judge_decision") or final_state.get("final_trade_decision"))
    if portfolio_decision:
        portfolio_dir = save_path / "5_portfolio"
        portfolio_dir.mkdir(exist_ok=True)
        (portfolio_dir / "decision.md").write_text(portfolio_decision, encoding="utf-8")
        sections.append(f"## V. Portfolio Manager Decision\n\n### Portfolio Manager\n{portfolio_decision}")

    header = (
        f"# Trading Analysis Report: {ticker}\n\n"
        f"Trade Date: {trade_date}\n\n"
        f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n"
    )
    report_path = save_path / "complete_report.md"
    report_path.write_text(header + "\n\n".join(sections), encoding="utf-8")
    return report_path


def _clean_section(value: Any) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    return text
