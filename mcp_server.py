"""Read-only Search Console MCP tools for Gemini CLI."""
import json
import os
from datetime import date, timedelta

from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP
from app.gsc_client import query_search_analytics

load_dotenv()
mcp = FastMCP("Google Search Console SEO")


@mcp.tool()
def gsc_performance(site_url: str, start_date: str, end_date: str,
                    dimension: str = "query", row_limit: int = 100) -> str:
    """Get Search Console clicks, impressions, CTR and position by query/page/date/device/country."""
    allowed = {"query", "page", "date", "device", "country"}
    if dimension not in allowed:
        return f"Invalid dimension. Choose one of: {', '.join(sorted(allowed))}"
    rows = query_search_analytics(
        site_url, start_date, end_date, [dimension], min(max(row_limit, 1), 1000)
    )
    return json.dumps(rows, ensure_ascii=False)


@mcp.tool()
def gsc_summary(site_url: str, days: int = 28) -> str:
    """Get a 28-day (or chosen number of days) Search Console summary and top queries/pages."""
    end = date.today() - timedelta(days=3)
    start = end - timedelta(days=max(1, min(days, 90)) - 1)
    total = query_search_analytics(site_url, start, end, [], 1)
    queries = query_search_analytics(site_url, start, end, ["query"], 30)
    pages = query_search_analytics(site_url, start, end, ["page"], 30)
    return json.dumps({
        "site": site_url, "start": str(start), "end": str(end),
        "totals": total, "top_queries": queries, "top_pages": pages
    }, ensure_ascii=False)


if __name__ == "__main__":
    mcp.run()
