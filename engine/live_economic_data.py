"""Normalize official observations and join only explicitly evidenced release events."""
import argparse
import csv
import json
import math
import re
from collections import defaultdict
from datetime import timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

from . import bls_connector, economic_engine, impact_divergence, ons_connector

MONTHS = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()
WATCHLIST = frozenset("XAUUSD GBPUSD EURUSD EURGBP USDJPY NAS100 BTCUSD".split())
BLS_UNITS = {"CUUR0000SA0": "index", "LNS14000000": "percent"}
OFFICIAL_DOMAINS = ("bls.gov", "ons.gov.uk", "bea.gov", "federalreserve.gov",
                    "bankofengland.co.uk", "ec.europa.eu", "ecb.europa.eu",
                    "boj.or.jp", "stat.go.jp", "cao.go.jp")


def number(value):
    if isinstance(value, bool):
        raise ValueError("Boolean is not a numeric observation")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("Values must be finite")
    return result


def time(value):
    return impact_divergence.timestamp(value).astimezone(timezone.utc)


def source(value, official=False):
    parsed = urlparse(value)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username
            or parsed.password or any(c.isspace() for c in value)):
        raise ValueError("An HTTPS source URL is required")
    if official and not any(parsed.hostname == d or parsed.hostname.endswith("." + d)
                            for d in OFFICIAL_DOMAINS):
        raise ValueError("Release URL must use a supported official domain")
    return value


def period(value):
    value = value.strip().upper()
    if re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2]|Q[1-4])", value):
        return value
    if re.fullmatch(r"[0-9]{4} Q[1-4]", value):
        return value.replace(" ", "-")
    match = re.fullmatch(r"([0-9]{4}) ([A-Z]{3})", value)
    if match and match[2] in MONTHS:
        return f"{match[1]}-{MONTHS.index(match[2]) + 1:02d}"
    raise ValueError(f"Unsupported reporting period: {value!r}")


def key(row):
    fields = tuple(row[name].strip().upper() for name in ("country", "series_id", "unit"))
    if not all(fields):
        raise ValueError("Country, series ID and units are required")
    return (*fields, period(row["period"]))


def csv_rows(path, fields):
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames):
            raise ValueError(f"{path}: absent or duplicate CSV headers")
        if not set(fields).issubset(reader.fieldnames):
            raise ValueError(f"{path}: required columns: {', '.join(fields)}")
        for row in reader:
            if None in row or any(row[name] is None for name in fields):
                raise ValueError(f"{path}:{reader.line_num}: invalid column count")
            yield row


def observations(bls=None, ons=None, ons_csv=None, ons_source=None):
    rows = []
    for payload, country in ((bls, "US"), (ons, "GB")):
        for record in (payload or {}).get("observations", []):
            row = dict(record, country=country)
            if country == "US":
                row["period"] = f'{row["year"]}-{row["period"][1:]}'
                row["unit"] = BLS_UNITS[row["series_id"]]
            if isinstance(row["actual"], str) and row["actual"].strip() in {"", "-", ".."}:
                continue  # Official missing-observation markers are not numeric values.
            rows.append(row)
    if ons_csv:
        if not ons_source:
            raise ValueError("ONS CSV requires an official source URL")
        for row in csv_rows(ons_csv, ("series_id", "indicator", "period", "actual", "unit")):
            rows.append(dict(row, country="GB", source=ons_source))
    results = []
    for row in rows:
        country, sid, unit, month = key(row)
        results.append({"country": country, "series_id": sid, "unit": unit.lower(),
                        "period": month, "indicator": row["indicator"],
                        "actual": number(row["actual"]), "source": source(row["source"], official=True),
                        "release_timestamp": None, "forecast": None,
                        "verification": "observation_not_release_verified"})
    return sorted(results, key=lambda row: (*key(row), row["source"], row["actual"]))


def forecast_rows(path):
    grouped = defaultdict(dict)
    for row in csv_rows(path, ("country", "series_id", "unit", "period", "as_of", "forecast", "source", "kind")):
        kind = row["kind"].strip().lower()
        if kind not in {"market_consensus", "model_estimate"}:
            raise ValueError("Forecast kind must be market_consensus or model_estimate")
        match, instant = key(row), time(row["as_of"])
        entry = {"value": number(row["forecast"]), "as_of": instant.isoformat(),
                 "source": source(row["source"]), "kind": kind}
        if kind == "model_estimate":
            continue  # Never substitute a model estimate for market consensus.
        group = grouped[match]
        if instant in group and group[instant] != entry:
            raise ValueError("Conflicting forecasts for the same series and timestamp")
        group[instant] = entry
    return grouped


def price_rows(path):
    grouped = defaultdict(dict)
    for row in csv_rows(path, ("instrument", "timestamp", "price", "source", "instrument_id")):
        symbol = row["instrument"].strip().upper()
        instant, value = time(row["timestamp"]), number(row["price"])
        provider_id = row["instrument_id"].strip()
        if symbol not in WATCHLIST or not provider_id or value <= 0:
            raise ValueError("Invalid watchlist price or missing provider instrument ID")
        kind = (row.get("kind") or "unspecified_intraday_observation").strip()
        if kind not in {"unspecified_intraday_observation", "trade", "quote", "composite_reference_rate"}:
            raise ValueError("Unsupported intraday price observation kind")
        attribution = (row.get("attribution") or "").strip()
        if kind == "composite_reference_rate" and not attribution:
            raise ValueError("A composite reference rate requires attribution")
        venue = (source(row["source"]), provider_id, kind, attribution)
        group = grouped[symbol]
        if group and next(iter(group.values()))[1] != venue:
            raise ValueError(f"Multiple provider definitions for {symbol}")
        if instant in group and group[instant] != (value, venue):
            raise ValueError(f"Conflicting price for {symbol}")
        group[instant] = (value, venue)
    return grouped


def build(releases, forecasts, prices, window_minutes=30):
    if not isinstance(window_minutes, int) or not 1 <= window_minutes <= 1440:
        raise ValueError("Market window must be between 1 and 1440 minutes")
    window = timedelta(minutes=window_minutes)
    result, seen = [], set()
    for row in releases:
        match, release = key(row), time(row["release_timestamp"])
        event_id = row["event_id"].strip()
        if not event_id or event_id in seen:
            raise ValueError("Event IDs must be unique and nonempty")
        seen.add(event_id)
        official_url = source(row["source"], official=True)
        if row.get("verification") != "official_release_verified":
            raise ValueError("Verified release evidence is required; observations are not release events")
        event = dict(row, actual=number(row["actual"]), release_timestamp=release.isoformat())
        group = forecasts.get(match, {})
        eligible = [instant for instant in group if instant < release]
        forecast = group[max(eligible)] if eligible else None
        event.update({"forecast": forecast["value"] if forecast else None,
                      "forecast_evidence": forecast, "prices": {}, "price_evidence": {},
                      "impact": None, "status": "missing_pre_release_forecast"})
        event["expectations"] = dict(row.get("expectations", {}))
        event["theory"] = None
        if row.get("currency") in economic_engine.PAIRS and row.get("indicator") in economic_engine.INDICATORS:
            input_record = {"id": event_id, "official_url": official_url,
                            "period": match[-1], "released_at": event["release_timestamp"],
                            "indicator": event["indicator"], "currency": event["currency"],
                            "actual": event["actual"], "unit": event["unit"]}
            for field in ("previous", "previous_revised"):
                if field in event:
                    input_record[field] = event[field]
            if forecast:
                input_record.update(forecast=forecast["value"], forecast_asof=forecast["as_of"],
                                    forecast_source_url=forecast["source"])
            theory = economic_engine.analyse(input_record)
            event["theory"] = {"brief": economic_engine.compact(theory),
                               "method": "deterministic_conditional_heuristic",
                               "sessions": theory["sessions"]}
            if not event["expectations"]:
                event["expectations"] = {symbol: move["direction"]
                                         for symbol, move in theory["theoretical_movements"].items()}
        event["divergence_review"] = []
        for symbol in event["expectations"]:
            if symbol not in WATCHLIST:
                raise ValueError(f"Unknown watchlist instrument {symbol}")
            quotes = prices.get(symbol, {})
            before = [t for t in quotes if release - window <= t < release]
            after = [t for t in quotes if release < t <= release + window]
            if before and after:
                left, right = max(before), min(after)
                event["prices"][symbol] = {"before": quotes[left][0], "after": quotes[right][0],
                                           "before_timestamp": left.isoformat(), "after_timestamp": right.isoformat()}
                venue = quotes[left][1]
                url, provider_id = venue[:2]
                evidence = {"source": url, "instrument_id": provider_id,
                            "kind": venue[2] if len(venue) > 2 else "unspecified_intraday_observation"}
                if len(venue) > 3 and venue[3]:
                    evidence["attribution"] = venue[3]
                event["price_evidence"][symbol] = evidence
        if forecast and event["expectations"]:
            event["impact"] = impact_divergence.analyze(event)
            event["status"] = "analyzed" if event["prices"] else "missing_market_prices"
            for symbol, reaction in event["impact"]["instruments"].items():
                if reaction["status"] == "divergent":
                    event["divergence_review"].append({
                        "instrument": symbol, "status": "unexplained",
                        "expected_direction": reaction["expected_direction"],
                        "observed_direction": reaction["observed_direction"],
                        "release_source": official_url, "forecast_source": forecast["source"],
                        "price_evidence": event["price_evidence"][symbol],
                        "next_checks": ["overlapping release or news", "liquidity and session timing",
                                        "instrument definition and quote quality"],
                    })
        elif forecast:
            event["status"] = "missing_directional_hypothesis"
        event["source"] = official_url
        result.append(event)
    for event in result:
        if not event["divergence_review"]:
            continue
        stamp = time(event["release_timestamp"])
        nearby = []
        for candidate in result:
            if candidate["event_id"] == event["event_id"]:
                continue
            offset = time(candidate["release_timestamp"]) - stamp
            if abs(offset) <= timedelta(minutes=60):
                nearby.append((abs(offset), candidate["event_id"], {
                    "event_id": candidate["event_id"], "release_source": candidate["source"],
                    "offset_seconds": int(offset.total_seconds()), "status": "temporal_overlap_not_causation",
                }))
        links = [match[-1] for match in sorted(nearby)[:10]]
        for review in event["divergence_review"]:
            review["nearby_official_releases"] = links
            review["scope"] = "Only verified releases supplied to this run; absence is not evidence of no overlap."
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch-official-observations", action="store_true")
    parser.add_argument("--ons-csv")
    parser.add_argument("--ons-source")
    parser.add_argument("--releases")
    parser.add_argument("--forecasts")
    parser.add_argument("--prices")
    parser.add_argument("--window-minutes", type=int, default=30)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if bool(args.ons_csv) != bool(args.ons_source):
        parser.error("--ons-csv and --ons-source must be supplied together")
    bls = bls_connector.fetch_observations() if args.fetch_official_observations else None
    ons = ons_connector.parse(ons_connector.fetch()) if args.fetch_official_observations else None
    releases = json.loads(Path(args.releases).read_text(encoding="utf-8")) if args.releases else []
    if not isinstance(releases, list):
        parser.error("--releases must contain a JSON list")
    result = {"observations": observations(bls, ons, args.ons_csv, args.ons_source),
              "events": build(releases, forecast_rows(args.forecasts) if args.forecasts else {},
                              price_rows(args.prices) if args.prices else {}, args.window_minutes),
              "note": "CSV inputs are supplied evidence, not live feeds. Official observations do not verify release timestamps."}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_name(args.output.name + ".tmp")
    temporary.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(args.output)


if __name__ == "__main__":
    main()
