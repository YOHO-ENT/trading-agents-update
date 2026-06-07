"""HTTP API adapter for TradingAgents.

The API package intentionally stays outside the core ``tradingagents`` package:
it translates web requests and SSE events into calls to the existing graph
without changing the agent implementation.
"""

