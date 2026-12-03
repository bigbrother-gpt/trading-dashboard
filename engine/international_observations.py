"""Small, attributed snapshots of official EU and Japanese observations, not release vintages."""
import argparse
import csv
import io
import json
import re
from datetime import date
from pathlib import Path
from urllib.request import Request, urlopen

from .live_economic_data import number

EUROSTAT = ("https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/"
            "prc_hicp_minr?lang=EN&freq=M&unit=RCH_A&coicop18=TOTAL&geo=EA21&lastTimePeriod=12")
ECB_KEY = "FM.B.U2.EUR.4F.KR.DFR.LEV"
ECB = ("https://data-api.ecb.europa.eu/service/data/FM/" + ECB_KEY.removeprefix("FM.") +
       "?format=csvdata&lastNObservations=20")
JAPAN = "https://www.stat.go.jp/data/cpi/2025/csv/zmi2025aa.csv"
LIMIT = 1_000_000


def observation(country, currency, series, value, unit, source, attribution, **extra):
    return {"country": country, "currency": currency, "series_id": series, "actual": number(value),
            "unit": unit, "source": source, "attribution": attribution,
            "release_timestamp": None, "verification": "official_observation", **extra}


def month(value):
    if re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", value) is None:
        raise ValueError("Invalid reference month")
    date.fromisoformat(value + "-01")
    return value


def eurostat(raw):
    obj = json.loads(raw)
    dims = obj["dimension"]
    expected = {"freq": "M", "unit": "RCH_A", "coicop18": "TOTAL", "geo": "EA21"}
    if (obj["id"] != [*expected, "time"] or obj["source"] != "ESTAT"
            or any(dims[key]["category"]["index"] != {value: 0} for key, value in expected.items())):
        raise ValueError("Unexpected Eurostat series")
    positions = dims["time"]["category"]["index"]
    if obj["size"] != [1, 1, 1, 1, len(positions)] or sorted(positions.values()) != list(range(len(positions))):
        raise ValueError("Unexpected Eurostat shape")
    status = obj.get("status", {})
    return sorted([
        observation("EA", "EUR", "HICP-EA21-ALL-YOY", obj["value"][str(index)], "percent", EUROSTAT,
                    "Eurostat, prc_hicp_minr", period=month(period), provider_status=status.get(str(index)))
        for period, index in positions.items() if str(index) in obj["value"]
    ], key=lambda row: row["period"])


def ecb(raw):
    out = {}
    for row in csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))):
        if (row["KEY"], row["UNIT"], row["UNIT_MULT"]) != (ECB_KEY, "PCPA", "0"):
            raise ValueError("Unexpected ECB deposit rate series or units")
        day = date.fromisoformat(row["TIME_PERIOD"]).isoformat()
        if day in out:
            raise ValueError("Duplicate ECB period")
        out[day] = observation("EA", "EUR", ECB_KEY, row["OBS_VALUE"], "percent", ECB,
                               "European Central Bank", period=day, effective_date=day,
                               provider_status=row.get("OBS_STATUS"))
    return [out[day] for day in sorted(out)]


def japan(raw):
    rows = list(csv.reader(io.StringIO(raw.decode("cp932"))))
    identity = next((i for i, row in enumerate(rows) if row and row[0] == "Group/Item"), -1)
    if identity < 0 or identity + 1 >= len(rows):
        raise ValueError("Missing Japan CPI series identity")
    columns = [i for i, (name, code) in enumerate(zip(rows[identity], rows[identity + 1]))
               if name == "All items" and code == "0001"]
    if len(columns) != 1:
        raise ValueError("Unexpected or ambiguous Japan CPI series code")
    index = columns[0]
    out = {}
    for row in rows[identity + 2:]:
        if not (row and re.fullmatch(r"[0-9]{6}", row[0])):
            continue
        period = month(row[0][:4] + "-" + row[0][4:])
        if period in out:
            raise ValueError("Duplicate CPI month")
        out[period] = observation("JP", "JPY", "SBJ-CPI-0001-2025", row[index], "index_2025_100",
                                  JAPAN, "Statistics Bureau of Japan, Consumer Price Index (総務省「消費者物価指数」)",
                                  period=period)
    return [out[period] for period in sorted(out)][-18:]


SOURCES = ((EUROSTAT, eurostat), (ECB, ecb), (JAPAN, japan))


def fetch(url):
    request = Request(url, headers={"User-Agent": "HERMES-economic-research/1.0"})
    with urlopen(request, timeout=25) as response:
        raw = response.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise ValueError("Observation response too large")
    return raw


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = []
    for url, parse in SOURCES:
        rows = parse(fetch(url))
        if not rows:
            raise ValueError(f"No validated observations: {url}")
        result.extend(rows)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_suffix(".tmp")
    temporary.write_text(json.dumps({"observations": result}, indent=2, allow_nan=False, ensure_ascii=False) + "\n",
                         encoding="utf-8")
    temporary.replace(args.output)
    print(f"Validated {len(result)} official Eurozone and Japan observations.")


if __name__ == "__main__":
    main()
