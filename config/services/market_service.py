import logging
import math
import re

import yfinance as yf
from django.core.cache import cache


logger = logging.getLogger(__name__)
TICKER_PATTERN = re.compile(r"[A-Z0-9][A-Z0-9.-]{0,9}\Z")
MARKET_WATCHLIST = (
    ("Apple Inc.", "AAPL"),
    ("Microsoft Corporation", "MSFT"),
    ("NVIDIA Corporation", "NVDA"),
)


class MarketServiceError(Exception):
    pass


def is_valid_ticker(ticker: str) -> bool:
    return bool(TICKER_PATTERN.fullmatch(ticker.upper()))


def _number(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _snapshot_from_info(info: dict) -> dict:
    price = _number(info.get("currentPrice") or info.get("regularMarketPrice"))
    change = _number(info.get("regularMarketChange"))
    change_percent = _number(info.get("regularMarketChangePercent"))
    previous_close = _number(info.get("regularMarketPreviousClose"))
    if change is None and price is not None and previous_close is not None:
        change = price - previous_close
    if change_percent is None and change is not None and previous_close:
        change_percent = change / previous_close * 100
    return {
        "price": price,
        "change": change,
        "change_percent": change_percent,
    }


def get_market_watchlist_snapshots() -> list[dict]:
    cache_key = "market_watchlist_snapshots"
    cached_watchlist = cache.get(cache_key)
    if cached_watchlist is not None:
        return cached_watchlist

    watchlist = []
    for name, ticker in MARKET_WATCHLIST:
        try:
            info = yf.Ticker(ticker).info
        except Exception:
            logger.exception("Market watchlist quote request failed for %s", ticker)
            watchlist.append({"name": name, "ticker": ticker, "error": "Quote unavailable"})
            continue

        if not isinstance(info, dict):
            logger.error("Market provider returned invalid quote data for %s", ticker)
            watchlist.append({"name": name, "ticker": ticker, "error": "Quote unavailable"})
            continue

        snapshot = _snapshot_from_info(info)
        if snapshot["price"] is None:
            watchlist.append({"name": name, "ticker": ticker, "error": "Quote unavailable"})
        else:
            watchlist.append({"name": name, "ticker": ticker, **snapshot})

    if all("error" not in company for company in watchlist):
        cache.set(cache_key, watchlist, timeout=300)
    return watchlist


def get_company_market_data(ticker: str) -> dict:
    if not is_valid_ticker(ticker):
        raise ValueError("Enter a valid stock ticker.")

    normalized_ticker = ticker.upper()
    try:
        stock = yf.Ticker(normalized_ticker)
        info = stock.info
        history = stock.history(period="1y", interval="1wk")
    except Exception as error:
        logger.exception("Market data request failed for %s", normalized_ticker)
        raise MarketServiceError("Market data is temporarily unavailable.") from error

    if not isinstance(info, dict):
        raise MarketServiceError("The market provider returned invalid company data.")
    if not hasattr(history, "empty") or not hasattr(history, "__getitem__"):
        raise MarketServiceError("The market provider returned invalid historical data.")

    snapshot = _snapshot_from_info(info)

    chart = []
    columns = ("Open", "High", "Low", "Close")
    if not history.empty and all(column in history for column in columns):
        for date, row in history.iterrows():
            candle = {column.lower(): _number(row[column]) for column in columns}
            if all(value is not None for value in candle.values()):
                chart.append({"date": date.strftime("%Y-%m-%d"), **candle})

    return {
        "name": info.get("longName") or info.get("shortName") or normalized_ticker,
        "exchange": info.get("exchange"),
        "sector": info.get("sector"),
        "industry": info.get("industry"),
        "snapshot": {
            **snapshot,
            "market_cap": _number(info.get("marketCap")),
        },
        "chart": chart,
    }
