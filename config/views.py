
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.shortcuts import redirect, render

from config.services.market_service import (
    MarketServiceError,
    get_company_market_data,
    get_market_watchlist_snapshots,
    is_valid_ticker,
)
from config.services.sec_service import (
    SECServiceError,
    get_company_filings,
    get_company_financials,
)


GLOSSARY = [
    ("Stock", "A share represents partial ownership in a company."),
    ("ETF", "An exchange-traded fund holds a collection of investments and trades on an exchange."),
    ("Liquidity", "How easily an asset can be bought or sold without materially affecting its price."),
    ("Order block", "A price area traders watch as a possible source of buying or selling interest."),
    ("Fair value gap", "A three-candle price imbalance some technical traders use in chart analysis."),
    ("Market structure", "The sequence of highs and lows used to describe a market's direction."),
]


def signup(request):
    form = UserCreationForm(request.POST or None)

    if form.is_valid():
        login(request, form.save())
        return redirect("home")

    return render(request, "signup.html", {"form": form})


@login_required
def adminpanel(request):
    if not request.user.is_staff:
        raise PermissionDenied

    return render(request, "adminpanel.html")


def practice(request):
    return render(
        request,
        "practice.html",
        {
            "glossary": GLOSSARY,
            "market_watchlist": _market_watchlist_display(),
        },
    )


def company_filings_view(request, ticker):
    form_type = request.GET.get("form")
    try:
        filings = get_company_filings(ticker.upper(), form_type=form_type, limit=12)
        return JsonResponse({"ticker": ticker.upper(), "filings": filings})
    except ValueError as error:
        return JsonResponse({"error": str(error)}, status=400)
    except SECServiceError as error:
        return JsonResponse({"error": str(error)}, status=502)


def _compact_number(value, currency=False):
    if value is None:
        return "—"
    prefix = "$" if currency else ""
    magnitude = abs(value)
    for divisor, suffix in ((1_000_000_000_000, "T"), (1_000_000_000, "B"), (1_000_000, "M")):
        if magnitude >= divisor:
            return f"{prefix}{value / divisor:,.2f}{suffix}"
    return f"{prefix}{value:,.2f}"


def _market_watchlist_display():
    watchlist = get_market_watchlist_snapshots()
    for company in watchlist:
        if "error" in company:
            continue
        company["price_display"] = _compact_number(company["price"], currency=True)
        change = company["change"]
        company["change_display"] = (
            f"{change:+,.2f}" if change is not None else "—"
        )
        percent = company["change_percent"]
        company["percent_display"] = (
            f"{percent:+.2f}%" if percent is not None else "—"
        )
        company["change_class"] = (
            "positive" if change > 0 else "negative" if change < 0 else "neutral"
        ) if change is not None else "neutral"
    return watchlist


@login_required
def home(request):
    return render(
        request,
        "home.html",
        {"market_watchlist": _market_watchlist_display()},
    )


def _chart_candles(chart):
    if not chart:
        return []
    width, height, padding = 760, 220, 12
    minimum = min(candle["low"] for candle in chart)
    maximum = max(candle["high"] for candle in chart)
    spread = maximum - minimum or 1
    spacing = (width - 2 * padding) / len(chart)
    candle_width = max(3, min(10, spacing * 0.62))

    def y_position(price):
        return height - padding - (price - minimum) * (height - 2 * padding) / spread

    candles = []
    for index, candle in enumerate(chart):
        open_y = y_position(candle["open"])
        close_y = y_position(candle["close"])
        body_height = max(abs(open_y - close_y), 1.5)
        center_x = padding + (index + 0.5) * spacing
        candles.append({
            "x": f"{center_x - candle_width / 2:.1f}",
            "center_x": f"{center_x:.1f}",
            "width": f"{candle_width:.1f}",
            "wick_top": f"{y_position(candle['high']):.1f}",
            "wick_bottom": f"{y_position(candle['low']):.1f}",
            "body_y": f"{min(open_y, close_y):.1f}",
            "body_height": f"{body_height:.1f}",
            "direction": "up" if candle["close"] >= candle["open"] else "down",
        })
    return candles


def _financial_display_rows(rows):
    display_rows = []
    for row in rows:
        display_rows.append({
            **row,
            "revenue_display": _compact_number(row.get("revenue"), currency=True),
            "net_income_display": _compact_number(row.get("net_income"), currency=True),
            "assets_display": _compact_number(row.get("assets"), currency=True),
            "eps_display": _compact_number(row.get("eps"), currency=True),
        })
    return display_rows


@login_required
def company_profile_view(request):
    ticker = request.GET.get("ticker", "").strip().upper()
    context = {"ticker": ticker, "searched": bool(ticker)}
    if not ticker:
        return render(request, "company_profile.html", context)
    if not is_valid_ticker(ticker):
        context["ticker_error"] = "Enter a valid ticker symbol."
        return render(request, "company_profile.html", context, status=400)

    try:
        market_data = get_company_market_data(ticker)
        context["market_data"] = market_data
        context["chart_candles"] = _chart_candles(market_data["chart"])
        if market_data["chart"]:
            context["chart_summary"] = {
                "first_date": market_data["chart"][0]["date"],
                "last_date": market_data["chart"][-1]["date"],
                "last_close": _compact_number(market_data["chart"][-1]["close"], currency=True),
            }
    except MarketServiceError as error:
        context["market_error"] = str(error)

    try:
        financial_data = get_company_financials(ticker)
        context["financials"] = financial_data["latest"]
        context["annual_financials"] = _financial_display_rows(financial_data["annual"])
        context["financial_display"] = {
            metric: _compact_number(value, currency=True)
            for metric, value in financial_data["latest"].items()
        }
        context["financial_year"] = (
            financial_data["annual"][-1]["year"] if financial_data["annual"] else None
        )
    except SECServiceError as error:
        context["financial_error"] = str(error)

    try:
        context["filings"] = get_company_filings(ticker)
    except SECServiceError as error:
        context["filings_error"] = str(error)

    if context.get("market_data"):
        snapshot = context["market_data"]["snapshot"]
        change = snapshot["change"]
        context["market_display"] = {
            "price": _compact_number(snapshot["price"], currency=True),
            "market_cap": _compact_number(snapshot["market_cap"], currency=True),
            "change": _compact_number(change, currency=True),
            "change_percent": (
                f"{snapshot['change_percent']:+.2f}%"
                if snapshot["change_percent"] is not None
                else "—"
            ),
            "change_class": (
                "positive" if change > 0 else "negative" if change < 0 else "neutral"
            ) if change is not None else "neutral",
        }

    return render(request, "company_profile.html", context)
