"""Reproduce an original BLS CPI release vintage from an explicit archive URL."""
import argparse
import gzip
import hashlib
import json
import re
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from .live_economic_data import MONTHS

URL_PATTERN = re.compile(r"https://www\.bls\.gov/news\.release/archives/cpi_([0-9]{8})\.htm")
LIMIT = 2_500_000


class Blocks(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.text = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.hidden += 1
        if tag in {"p", "div", "br", "pre", "td"}:
            self.text.append(" ")

    def handle_endtag(self, tag):
        if tag in {"script", "style"} and self.hidden:
            self.hidden -= 1
        if tag in {"p", "div", "pre", "td"}:
            self.text.append(" ")

    def handle_data(self, value):
        if not self.hidden:
            self.text.append(value)


def extract_bls_cpi(url, raw):
    match = URL_PATTERN.fullmatch(url)
    if not match or len(raw) > LIMIT:
        raise ValueError("Expected bounded content from a canonical BLS CPI archive URL")
    parser = Blocks()
    parser.feed(raw.decode("utf-8"))
    text = " ".join("".join(parser.text).split())
    release_id = re.search(
        r"embargoed until\s+(\d{1,2}:\d{2})\s*(a\.m\.|p\.m\.)\s*\(ET\)\s*"
        r"(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),\s*"
        r"([A-Za-z]+\s+\d{1,2},\s+\d{4})\s*(USDL-\d{2}-\d+)", text, re.I)
    title = re.search(r"CONSUMER PRICE INDEX\s*[-–—]\s*([A-Z]+)\s+(\d{4})(?!\d)", text, re.I)
    if not release_id or not title:
        raise ValueError("BLS archive has no recognized release identity or timestamp")
    clock, half, stamp, identifier = release_id.groups()
    parsed = datetime.strptime(stamp + " " + clock + " " + half.replace(".", "").upper(),
                               "%B %d, %Y %I:%M %p").replace(tzinfo=ZoneInfo("America/New_York"))
    if parsed.strftime("%m%d%Y") != match[1]:
        raise ValueError("URL date and release header disagree")
    month = MONTHS.index(title[1][:3].upper()) + 1
    period = f"{title[2]}-{month:02d}"
    value = re.search(r"Consumer Price Index for All Urban Consumers\s*\(CPI-U\)\s*"
                      r"(increased|rose|decreased|fell|declined)\s+([0-9.]+)\s+percent\s+"
                      r"on a seasonally adjusted basis", text[title.end():], re.I)
    if not value:
        raise ValueError("BLS archive lacks an unambiguous supported CPI-U monthly value")
    direction = -1 if value[1].lower() in {"decreased", "fell", "declined"} else 1
    previous = re.match(r" in [A-Za-z]+, after (rising|increasing|falling|decreasing|declining) "
                        r"([0-9.]+) percent in [A-Za-z]+", text[title.end() + value.end():], re.I)
    previous_at_release = None
    if previous:
        previous_direction = -1 if previous[1].lower() in {"falling", "decreasing", "declining"} else 1
        previous_at_release = previous_direction * float(previous[2])
    return {"event_id": identifier + "-CPI-U-MOM-SA", "country": "US", "currency": "USD",
            "indicator": "cpi", "series_id": "CPI-U-MOM-SA", "period": period,
            "actual": direction * float(value[2]), "previous": previous_at_release, "unit": "percent",
            "release_timestamp": parsed.isoformat(), "source": url,
            "source_sha256": hashlib.sha256(raw).hexdigest(),
            "verification": "official_release_verified", "vintage": "original_archive"}


def fetch_bls_cpi(url):
    if not URL_PATTERN.fullmatch(url):
        raise ValueError("Not a canonical BLS CPI archive URL")
    request = Request(url, headers={"User-Agent": "HERMES-economic-research/1.0", "Accept": "text/html"})
    with urlopen(request, timeout=30) as response:
        if response.url != url:
            raise ValueError("Unexpected release archive redirect")
        return extract_bls_cpi(url, response.read(LIMIT + 1))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bls-cpi-url", action="append", required=True)
    parser.add_argument("--archive-gzip", type=Path)
    parser.add_argument("--archive-sha256")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.archive_gzip or args.archive_sha256:
        if not (args.archive_gzip and args.archive_sha256 and len(args.bls_cpi_url) == 1):
            parser.error("Replay requires one archive URL, a gzip file and the raw SHA-256")
        with gzip.open(args.archive_gzip, "rb") as stream:
            raw = stream.read(LIMIT + 1)
        if hashlib.sha256(raw).hexdigest() != args.archive_sha256:
            raise ValueError("Archived response failed SHA-256 validation")
        releases = [dict(extract_bls_cpi(args.bls_cpi_url[0], raw), retrieval="checked_in_archive")]
    else:
        releases = [dict(fetch_bls_cpi(url), retrieval="live_archive_http")
                    for url in dict.fromkeys(args.bls_cpi_url)]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(releases, indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
