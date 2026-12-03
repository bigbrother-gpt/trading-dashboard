"""Bounded observation fetch for UK unemployment, GDP and Bank Rate; not releases."""
import argparse
import json
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.request import Request, urlopen

from .live_economic_data import number, period

EMPLOYMENT = ("MGSX", "Unemployment rate", "https://www.ons.gov.uk/employmentandlabourmarket/peoplenotinwork/unemployment/timeseries/mgsx/lms/data")
GDP = ("IHYQ", "Real GDP growth, quarter-on-quarter", "https://www.ons.gov.uk/economy/grossdomesticproductgdp/timeseries/ihyq/data")
BANK_RATE = "https://www.bankofengland.co.uk/boeapps/database/Bank-Rate.asp"
LIMIT = 2_500_000


def fetch(url, accept):
    with urlopen(Request(url, headers={"User-Agent": "HERMES-economic-research/1.0", "Accept": accept}),
                 timeout=25) as response:
        if response.url != url:
            raise ValueError(f"Unexpected redirect from {url}")
        body = response.read(LIMIT + 1)
    if len(body) > LIMIT:
        raise ValueError(f"Observation response exceeded limit: {url}")
    return body


def record(series_id, indicator, source, value, **extra):
    return {"series_id": series_id, "indicator": indicator, "country": "GB", "currency": "GBP",
            "actual": number(value), "unit": "percent", "source": source, "forecast": None,
            "release_timestamp": None, "verification": "observation_not_release_verified", **extra}


def parse_ons(payload, specification):
    series_id, indicator, url = specification
    description = payload["description"]
    if description["cdid"].upper() != series_id or description["unit"] != "%":
        raise ValueError("Unexpected ONS series or unit")
    rows = [record(series_id, indicator, url, row["value"], period=period(row["date"]))
            for row in payload["quarters"] if str(row["value"]).strip() not in ("", "-", "..")]
    if not rows:
        raise ValueError(f"No observations for ONS {series_id}")
    return rows


class Table(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.active = False
        self.cell = None
        self.row = []
        self.rows = []

    def handle_starttag(self, tag, attrs):
        if tag == "table" and dict(attrs).get("id") == "stats-table":
            self.active = True
        if self.active and tag in {"td", "th"}:
            self.cell = []

    def handle_endtag(self, tag):
        if not self.active:
            return
        if tag in {"td", "th"} and self.cell is not None:
            self.row.append("".join(self.cell).strip())
            self.cell = None
        if tag == "tr" and self.row:
            self.rows.append(self.row)
            self.row = []
        if tag == "table":
            self.active = False

    def handle_data(self, data):
        if self.active and self.cell is not None:
            self.cell.append(data)


def parse_bank_rate(body, as_of=None):
    today = as_of or datetime.now(timezone.utc).date()
    table = Table()
    table.feed(body.decode("utf-8"))
    if not table.rows or table.rows[0] != ["Date Changed", "Rate"]:
        raise ValueError("Bank Rate table not recognized")
    rows, previous = [], today
    for date_text, rate in table.rows[1:]:
        day = datetime.strptime(date_text, "%d %b %y").date()
        if day > previous or today.year - day.year > 30:
            break  # Limit two-digit-year history to the recent contiguous window.
        rows.append(record("IUDBEDR", "Official Bank Rate", BANK_RATE, rate, effective_date=day.isoformat()))
        previous = day
    if not rows:
        raise ValueError("No current Bank Rate observations")
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = []
    for spec in (EMPLOYMENT, GDP):
        result.extend(parse_ons(json.loads(fetch(spec[2], "application/json")), spec))
    result.extend(parse_bank_rate(fetch(BANK_RATE, "text/html")))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({"observations": result}, indent=2, allow_nan=False) + "\n",
                           encoding="utf-8")


if __name__ == "__main__":
    main()
