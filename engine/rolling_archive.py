"""Merge dated metadata snapshots into a bounded 30-day local archive."""
import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

MAX_BYTES = 5_000_000
MAX_RECORDS = 6000


def utc(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if not parsed.tzinfo:
        raise ValueError("Archive requires timezone-aware timestamps")
    return parsed.astimezone(timezone.utc)


def archive(current, prior=None):
    if current.get("schema_version") != 1 or not current.get("source_health", {}).get("ok"):
        raise ValueError("Archive requires a validated current news snapshot")
    now = utc(current["generated_at"])
    last = (prior or {}).get("generated_at")
    if last and utc(last) > now:
        raise ValueError("Current snapshot is older than the archive")
    rows = {}
    for snapshot in (prior or {"items": []}, current):
        for row in snapshot["items"]:
            # An undated headline is displayed in the current snapshot only.
            if not row.get("published"):
                continue
            stamp = utc(row["published"])
            if now - timedelta(days=30) <= stamp <= now and row.get("id"):
                rows[row["id"]] = row
    ordered = sorted(rows.values(), key=lambda row: (utc(row["published"]), row["id"]), reverse=True)
    result = {"schema_version": 1, "generated_at": now.isoformat(), "retention_days": 30, "items": []}
    bytes_used = len(json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8"))
    for row in ordered[:MAX_RECORDS]:
        size = len(json.dumps(row, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")) + 1
        if bytes_used + size > MAX_BYTES:
            break
        result["items"].append(row)
        bytes_used += size
    return result


def read(path):
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 2)
    if len(raw) > MAX_BYTES + 1:
        raise ValueError("Archive input exceeds size limit")
    return json.loads(raw)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--current", type=Path, required=True)
    parser.add_argument("--prior", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = archive(read(args.current), read(args.prior) if args.prior else None)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temp = args.output.with_name(args.output.name + ".tmp")
    temp.write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n",
                    encoding="utf-8")
    temp.replace(args.output)
    print(f"Rolling news archive: {len(result['items'])} dated metadata records")


if __name__ == "__main__":
    main()
