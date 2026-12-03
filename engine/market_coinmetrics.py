"""Opt-in BTC reference observations for non-commercial research (not exchange trades)."""
import argparse
import csv
import json
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .live_economic_data import number, time

API = "https://community-api.coinmetrics.io/v4/timeseries/asset-metrics"
SOURCE = "https://github.com/coinmetrics/product-docs/blob/master/docs/market-data/reference-rates-overview/reference_rate.md"
INSTRUMENT_ID = "Coin Metrics:btc:ReferenceRateUSD:1m"
ATTRIBUTION = "Coin Metrics Community ReferenceRateUSD"
MAX_BYTES = 500_000


def rows(payload, start, end):
    grouped = {}
    if not isinstance(payload.get("data"), list) or payload.get("next_page_token"):
        raise ValueError("Unexpected or incomplete Coin Metrics response")
    for row in payload["data"]:
        instant, rate = time(row["time"]), number(row["ReferenceRateUSD"])
        if (row["asset"] != "btc" or rate <= 0 or not start <= instant <= end
                or instant.second != 0 or instant.microsecond != 0):
            raise ValueError("Wrong instrument, invalid reference rate, or time outside requested window")
        if instant in grouped and grouped[instant] != rate:
            raise ValueError("Conflicting Coin Metrics reference rates")
        grouped[instant] = rate
    if not grouped:
        raise ValueError("No matching BTC reference rates in the Community window")
    return [{"instrument": "BTCUSD", "timestamp": ts.isoformat(), "price": grouped[ts],
             "source": SOURCE, "instrument_id": INSTRUMENT_ID, "kind": "composite_reference_rate",
             "attribution": ATTRIBUTION} for ts in sorted(grouped)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--non-commercial-research", required=True, action="store_true")
    parser.add_argument("--start", required=True, type=time)
    parser.add_argument("--end", required=True, type=time)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if not timedelta(0) < args.end - args.start <= timedelta(hours=2):
        parser.error("Use a positive window no longer than two hours in Community history")
    params = urlencode(dict(assets="btc", metrics="ReferenceRateUSD", frequency="1m",
                            start_time=args.start.isoformat().replace("+00:00", "Z"),
                            end_time=args.end.isoformat().replace("+00:00", "Z"), page_size=200))
    request = Request(API + "?" + params, headers={"Accept": "application/json"})
    with urlopen(request, timeout=30) as response:
        raw = response.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Coin Metrics response exceeds size limit")
    data = rows(json.loads(raw), args.start, args.end)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    tmp = args.output.with_name(args.output.name + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(data[0]))
        writer.writeheader()
        writer.writerows(data)
    tmp.replace(args.output)
    print(f"{len(data)} Coin Metrics BTC observations; composite reference, not exchange trades.")


if __name__ == "__main__":
    main()
