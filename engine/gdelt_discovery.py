"""Opt-in GDELT DOC discovery. Not a publisher, corroboration source or publishing stage."""
import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

API = "https://api.gdeltproject.org/api/v2/doc/doc"
QUERY = '("central bank" OR inflation OR tariffs)'
MAX_BYTES = 500_000
MAX_ARTICLES = 40


def build(payload, now):
    if not isinstance(payload, dict) or not isinstance(payload.get("articles"), list):
        raise ValueError("Unexpected GDELT ArticleList response")
    found = {}
    for entry in payload["articles"][:MAX_ARTICLES]:
        if not isinstance(entry, dict):
            continue
        url, seen = entry.get("url"), entry.get("seendate")
        if not isinstance(url, str) or len(url) > 1600 or any(c.isspace() for c in url):
            continue
        try:
            target = urlsplit(url)
            stamp = datetime.strptime(seen, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
            if (target.scheme not in ("https", "http") or not target.hostname or target.username
                    or target.password or not (now - timedelta(days=2) <= stamp <= now + timedelta(minutes=5))):
                continue
        except (ValueError, TypeError):
            continue
        found.setdefault(target._replace(fragment="").geturl(), {
            "url": target._replace(fragment="").geturl(),
            "observed_at": stamp.isoformat(),
            "publisher_domain": target.hostname,
            "language": str(entry.get("language") or "")[:40],
            "coverage_country": str(entry.get("sourcecountry") or "")[:60],
            "discovery_source": "GDELT DOC 2.0",
            "verification": "unverified",
        })
    return {"generated_at": now.isoformat(), "mode": "discovery links, not publication time or corroboration",
            "articles": sorted(found.values(), key=lambda row: row["observed_at"], reverse=True)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    params = urlencode(dict(query=QUERY, mode="artlist", format="json", maxrecords=MAX_ARTICLES, timespan="1d"))
    request = Request(API + "?" + params, headers={"User-Agent": "HERMES-research/1.0", "Accept": "application/json"})
    with urlopen(request, timeout=30) as response:
        raw = response.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("GDELT response exceeds size limit")
    payload = build(json.loads(raw), datetime.now(timezone.utc))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    tmp = args.output.with_name(args.output.name + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    tmp.replace(args.output)
    print(f"GDELT pilot: {len(payload['articles'])} unverified discovery links")


if __name__ == "__main__":
    main()
