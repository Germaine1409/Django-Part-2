import logging
from datetime import date

import requests
from django.conf import settings
from django.core.cache import cache


logger = logging.getLogger(__name__)
SEC_BASE_URL = "https://data.sec.gov"
SEC_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SEC_ARCHIVES_URL = "https://www.sec.gov/Archives/edgar/data"
SUPPORTED_FORMS = {"10-K", "10-Q", "8-K"}


class SECServiceError(Exception):
    pass


def _request_json(url: str) -> dict:
    try:
        response = requests.get(
            url,
            headers={
                "User-Agent": settings.SEC_EDGAR_IDENTITY,
                "Accept-Encoding": "gzip, deflate",
            },
            timeout=10,
        )
        if response.status_code == 404:
            raise SECServiceError("The SEC has no matching company record.")
        response.raise_for_status()
        return response.json()
    except requests.RequestException as error:
        logger.exception("SEC request failed for %s", url)
        raise SECServiceError("SEC data is temporarily unavailable.") from error
    except ValueError as error:
        logger.exception("SEC returned invalid JSON for %s", url)
        raise SECServiceError("SEC returned an unreadable response.") from error


def get_company_cik(ticker: str) -> str:
    cache_key = "sec_company_tickers"
    companies = cache.get(cache_key)
    if companies is None:
        companies = _request_json(SEC_TICKERS_URL)
        cache.set(cache_key, companies, timeout=86400)

    normalized_ticker = ticker.upper()
    for company in companies.values():
        if company.get("ticker", "").upper() == normalized_ticker:
            return f"{company['cik_str']:010d}"
    raise SECServiceError(f"No SEC company record was found for {normalized_ticker}.")


def get_company_financials(ticker: str) -> dict:
    cik = get_company_cik(ticker)
    cache_key = f"sec_company_facts_{cik}"
    company_facts = cache.get(cache_key)
    if company_facts is None:
        company_facts = _request_json(
            f"{SEC_BASE_URL}/api/xbrl/companyfacts/CIK{cik}.json"
        )
        cache.set(cache_key, company_facts, timeout=3600)

    facts = company_facts.get("facts", {}).get("us-gaap", {})
    metric_specs = {
        "revenue": (("RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet"), "USD", False),
        "net_income": (("NetIncomeLoss", "ProfitLoss"), "USD", False),
        "assets": (("Assets",), "USD", True),
        "eps": (("EarningsPerShareBasic", "EarningsPerShareDiluted"), None, False),
    }
    series = {}
    for metric, (tags, unit, instant) in metric_specs.items():
        series[metric] = _annual_fact_values(facts, tags, unit, instant)

    years = sorted({year for values in series.values() for year in values})
    annual = [
        {"year": year, **{metric: series[metric].get(year) for metric in metric_specs}}
        for year in years[-5:]
    ]
    latest = {
        metric: next(
            (row[metric] for row in reversed(annual) if row[metric] is not None),
            None,
        )
        for metric in metric_specs
    }
    return {"annual": annual, "latest": latest}


def _annual_fact_values(
    facts: dict,
    tags: tuple[str, ...],
    unit: str | None,
    instant: bool,
) -> dict[int, float]:
    for tag in tags:
        fact = facts.get(tag)
        if not fact:
            continue
        units = fact.get("units", {})
        selected_unit = unit
        if selected_unit is None:
            selected_unit = next(
                (name for name in units if "USD" in name and "shares" in name.lower()),
                None,
            )
        entries = units.get(selected_unit, [])
        annual_entries = []
        for entry in entries:
            if entry.get("form") not in {"10-K", "10-K/A"} or entry.get("fp") != "FY":
                continue
            if not entry.get("end"):
                continue
            if not instant:
                start = entry.get("start")
                if not start:
                    continue
                duration = (
                    date.fromisoformat(entry["end"])
                    - date.fromisoformat(start)
                ).days
                if not 300 <= duration <= 380:
                    continue
            annual_entries.append(entry)

        if annual_entries:
            by_year = {}
            for entry in annual_entries:
                year = int(entry["end"][:4])
                filed = entry.get("filed", "")
                existing = by_year.get(year)
                if existing is None or filed > existing.get("filed", ""):
                    by_year[year] = entry
            return {year: float(entry["val"]) for year, entry in by_year.items()}
    return {}


def get_company_filings(ticker: str, form_type: str | None = None, limit: int = 12) -> list:
    if form_type is not None and form_type not in SUPPORTED_FORMS:
        raise ValueError("Unsupported SEC filing type.")

    cik = get_company_cik(ticker)
    cache_key = f"sec_filings_{cik}_{form_type or 'latest'}_{limit}"
    cached_data = cache.get(cache_key)
    if cached_data is not None:
        return cached_data

    submissions = _request_json(f"{SEC_BASE_URL}/submissions/CIK{cik}.json")
    recent = submissions.get("filings", {}).get("recent", {})
    results = []
    columns = ("accessionNumber", "filingDate", "form", "primaryDocument")
    for accession, filing_date, form, document in zip(
        *(recent.get(column, []) for column in columns)
    ):
        if form not in SUPPORTED_FORMS or (form_type and form != form_type):
            continue
        accession_path = accession.replace("-", "")
        document_path = document or ""
        results.append({
            "accession_number": accession,
            "form": form,
            "filing_date": filing_date,
            "url": (
                f"{SEC_ARCHIVES_URL}/{int(cik)}/{accession_path}/{document_path}"
                if document_path
                else f"{SEC_ARCHIVES_URL}/{int(cik)}/{accession_path}/"
            ),
        })
        if len(results) >= limit:
            break

    cache.set(cache_key, results, timeout=3600)
    return results
