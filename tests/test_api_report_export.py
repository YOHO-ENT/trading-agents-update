from tradingagents_api.report_export import save_markdown_report


def test_save_markdown_report_writes_cli_style_tree(tmp_path):
    final_state = {
        "market_report": "Market body",
        "news_report": "News body",
        "trader_investment_plan": "Trader body",
        "final_trade_decision": "Final body",
        "investment_debate_state": {
            "bull_history": "Bull body",
            "judge_decision": "Research manager body",
        },
        "risk_debate_state": {
            "neutral_history": "Neutral body",
            "judge_decision": "Portfolio body",
        },
    }

    report_path = save_markdown_report(final_state, "SPY", "2026-06-07", str(tmp_path))

    assert report_path == tmp_path / "SPY" / "2026-06-07" / "reports" / "complete_report.md"
    assert report_path.read_text(encoding="utf-8").startswith("# Trading Analysis Report: SPY")
    assert (report_path.parent / "1_analysts" / "market.md").read_text(encoding="utf-8") == "Market body"
    assert (report_path.parent / "2_research" / "bull.md").read_text(encoding="utf-8") == "Bull body"
    assert (report_path.parent / "3_trading" / "trader.md").read_text(encoding="utf-8") == "Trader body"
    assert (report_path.parent / "4_risk" / "neutral.md").read_text(encoding="utf-8") == "Neutral body"
    assert (report_path.parent / "5_portfolio" / "decision.md").read_text(encoding="utf-8") == "Portfolio body"
