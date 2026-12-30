from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from unittest.mock import patch

from config.services.sec_service import (
    SEC_TICKERS_URL,
    _annual_fact_values,
    get_company_cik,
    get_company_filings,
)


PAGES = ["home", "practice", "news", "portfolio", "banking", "company_profiles"]


class SiteTests(TestCase):
    def test_pages_need_login(self):
        for name in PAGES:
            self.assertEqual(self.client.get(reverse(name)).status_code, 302)

    @patch(
        "config.views.get_market_watchlist_snapshots",
        return_value=[
            {
                "name": "Apple Inc.",
                "ticker": "AAPL",
                "price": 4500.0,
                "change": 0.75,
                "change_percent": 0.02,
            },
            {"name": "Microsoft Corporation", "ticker": "MSFT", "error": "Quote unavailable"},
        ],
    )
    def test_home_has_company_search_and_clickable_market_watchlist(self, market_watchlist):
        self.client.force_login(User.objects.create_user("viewer", password="pass"))

        response = self.client.get(reverse("home"))

        self.assertContains(response, "Search public companies")
        self.assertContains(response, 'list="public-company-options"')
        self.assertContains(response, f'action="{reverse("company_profiles")}"')
        self.assertContains(response, 'name="ticker"')
        self.assertContains(response, 'value="AAPL" label="Apple Inc."')
        self.assertNotContains(response, ">Companies</a>")
        self.assertContains(response, "Market watchlist preview")
        self.assertContains(
            response,
            f'href="{reverse("company_profiles")}?ticker=AAPL"',
        )
        self.assertContains(response, "4,500.00")
        self.assertContains(response, "+0.75 (+0.02%)")
        self.assertContains(response, "Quote unavailable")
        market_watchlist.assert_called_once_with()

    @patch("config.views.get_market_watchlist_snapshots", return_value=[])
    def test_signup_and_logout(self, market_watchlist):
        password = "Candle-amber-42!"
        data = {"username": "sam", "password1": password, "password2": password}
        self.assertRedirects(self.client.post(reverse("signup"), data), reverse("home"))
        for name in PAGES:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200)
        self.assertRedirects(self.client.post(reverse("logout")), reverse("logged_out"))
        market_watchlist.assert_called()

    def test_admin_panel_is_staff_only(self):
        self.client.post(reverse("signup"), {
            "username": "member",
            "password1": "Candle-amber-42!",
            "password2": "Candle-amber-42!",
        })
        self.assertEqual(self.client.get(reverse("adminpanel")).status_code, 403)
        self.client.logout()
        staff = User.objects.create_user("staff", password="Candle-amber-42!", is_staff=True)
        self.client.force_login(staff)
        self.assertEqual(self.client.get(reverse("adminpanel")).status_code, 200)

    @patch("config.views.get_company_filings")
    @patch("config.views.get_company_financials")
    @patch("config.views.get_company_market_data")
    def test_company_profile_displays_market_sec_and_filing_data(
        self, market_data, financials, filings
    ):
        self.client.force_login(User.objects.create_user("viewer", password="pass"))
        market_data.return_value = {
            "name": "Example Corporation",
            "exchange": "NASDAQ",
            "sector": "Technology",
            "industry": "Software",
            "snapshot": {
                "price": 125.5,
                "change": 2.5,
                "change_percent": 2.03,
                "market_cap": 1_000_000_000,
            },
            "chart": [
                {
                    "date": "2025-01-02",
                    "open": 99.0,
                    "high": 102.0,
                    "low": 98.0,
                    "close": 100.0,
                },
                {
                    "date": "2025-12-30",
                    "open": 128.0,
                    "high": 130.0,
                    "low": 123.0,
                    "close": 125.5,
                },
            ],
        }
        financials.return_value = {
            "annual": [{
                "year": 2025,
                "revenue": 5_000_000,
                "net_income": 1_000_000,
                "assets": 9_000_000,
                "eps": 2.5,
            }],
            "latest": {
                "revenue": 5_000_000,
                "net_income": 1_000_000,
                "assets": 9_000_000,
                "eps": 2.5,
            },
        }
        filings.return_value = [{
            "form": "10-K",
            "filing_date": "2026-02-01",
            "url": "https://www.sec.gov/Archives/edgar/data/1/example",
            "accession_number": "0000000001-26-000001",
        }]

        response = self.client.get(reverse("company_profiles"), {"ticker": "EXM"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Example Corporation")
        self.assertContains(response, "Market snapshot")
        self.assertContains(response, "Annual financial trends")
        self.assertContains(response, "Annual report")
        self.assertContains(response, "125.50")
        self.assertContains(response, "EXM weekly candlestick stock chart")
        self.assertContains(response, "candlestick-up")
        self.assertContains(response, "candlestick-down")

    def test_company_profile_rejects_invalid_ticker(self):
        self.client.force_login(User.objects.create_user("viewer", password="pass"))

        response = self.client.get(reverse("company_profiles"), {"ticker": "INVALID/TICKER"})

        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "Enter a valid ticker symbol.", status_code=400)

    @patch(
        "config.views.get_market_watchlist_snapshots",
        return_value=[{
            "name": "Apple Inc.",
            "ticker": "AAPL",
            "price": 339.98,
            "change": -3.42,
            "change_percent": -1.00,
        }],
    )
    def test_practice_watchlist_shows_quote_and_company_profile_link(self, watchlist):
        self.client.force_login(User.objects.create_user("viewer", password="pass"))

        response = self.client.get(reverse("practice"))

        self.assertContains(response, "$339.98")
        self.assertContains(response, "-3.42 (-1.00%)")
        self.assertContains(
            response,
            f'href="{reverse("company_profiles")}?ticker=AAPL"',
        )
        self.assertNotContains(response, "Quote not connected")
        watchlist.assert_called_once_with()

    def test_sec_annual_facts_ignore_quarterly_periods(self):
        facts = {
            "Revenue": {
                "units": {
                    "USD": [
                        {
                            "form": "10-K",
                            "fp": "FY",
                            "start": "2024-01-01",
                            "end": "2024-12-31",
                            "filed": "2025-02-01",
                            "val": 100,
                        },
                        {
                            "form": "10-Q",
                            "fp": "Q3",
                            "start": "2024-07-01",
                            "end": "2024-09-30",
                            "filed": "2024-11-01",
                            "val": 30,
                        },
                    ]
                }
            }
        }

        self.assertEqual(_annual_fact_values(facts, ("Revenue",), "USD", False), {2024: 100.0})

    @patch("config.services.sec_service._request_json")
    def test_company_cik_uses_sec_ticker_mapping(self, request_json):
        cache.delete("sec_company_tickers")
        request_json.return_value = {
            "0": {"ticker": "AAPL", "cik_str": 320193, "title": "Apple Inc."}
        }

        self.assertEqual(get_company_cik("aapl"), "0000320193")
        request_json.assert_called_once_with(SEC_TICKERS_URL)

    @patch("config.services.sec_service._request_json")
    def test_latest_filings_include_10k_10q_and_8k(self, request_json):
        cache.clear()
        request_json.return_value = {
            "filings": {
                "recent": {
                    "accessionNumber": [
                        "0000000001-26-000003",
                        "0000000001-26-000002",
                        "0000000001-26-000001",
                    ],
                    "filingDate": ["2026-03-01", "2026-02-01", "2026-01-01"],
                    "form": ["8-K", "10-Q", "10-K"],
                    "primaryDocument": ["current.htm", "quarter.htm", "annual.htm"],
                }
            }
        }

        with patch("config.services.sec_service.get_company_cik", return_value="0000000001"):
            filings = get_company_filings("EXM")

        self.assertEqual([filing["form"] for filing in filings], ["8-K", "10-Q", "10-K"])
        self.assertIn("/1/000000000126000003/current.htm", filings[0]["url"])
