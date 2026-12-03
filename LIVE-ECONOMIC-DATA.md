# Live economic data integration

Requires Python 3.11 or later; there are no third-party packages. From the repository root:

```sh
python -m unittest discover -s tests -v
python -m engine.live_economic_data \
  --fetch-official-observations --output /tmp/hermes-official-observations.json
```

The online command calls the existing BLS and ONS connectors. The resulting observations
have no release timestamps or forecast values. They are not verified release events.

For the reproducible offline example, all inputs below are synthetic. Do not publish
their output as market or economic data.

```sh
python -m engine.live_economic_data \
  --ons-csv tests/fixtures/live_economic/ons.csv --ons-source https://www.ons.gov.uk/ \
  --releases tests/fixtures/live_economic/releases.json \
  --forecasts tests/fixtures/live_economic/forecasts.csv \
  --prices tests/fixtures/live_economic/prices.csv \
  --output /tmp/hermes-offline-example.json
```

Use the fixture headers as the input contract. Releases must independently be verified
against the source. The program validates the declared status and official domain but
does not authenticate a claim by fetching or interpreting its release page. Periods
are YYYY-MM or YYYY-Qn, or an English ONS month such as 2025 JAN. Forecasts must
match country, series, period and unit, and be recorded strictly before the release.
Market quotes must use one provider/instrument definition per symbol and bracket the
release within 30 minutes on each side by default. All timestamps require an offset.
No eligible evidence means no forecast, market reaction or causal claim is invented.

On GitHub, run **HERMES Live Economic Data Offline Test** for the test suite. It
has no deployment step. A separate **HERMES UK ONS Integration Test** exercises the
existing official ONS connector. Forecast CSV and price CSV imports are not live
feeds. This stage does not change the website or the Pages deployment workflow.

## Supplemental UK observations and archival release verification

```sh
python -m engine.uk_observations --output /tmp/hermes-uk-observations.json
python -m engine.verified_releases \
  --bls-cpi-url https://www.bls.gov/news.release/archives/cpi_02122025.htm \
  --output /tmp/hermes-releases.json
python -m engine.live_economic_data --releases /tmp/hermes-releases.json \
  --output /tmp/hermes-intelligence.json
```

The **HERMES Official Economic Evidence Test** workflow exercises these sources
without deploying or uploading data. The UK extension covers ONS MGSX quarterly
unemployment, ONS IHYQ real quarterly GDP growth, and Bank of England Bank Rate
effective dates. It deliberately does not convert an effective date or a data
series update into an announcement timestamp.

The BLS verifier accepts only explicitly selected CPI archive URLs. It records
the release ID, timezone-aware original publication timestamp, reporting period,
source checksum, original published value and the previous value if stated in a
supported form. It refuses unrecognized formats. A previous value from an
archive is not silently reconciled with later API revisions. A wider release
calendar and other original release formats are not implemented by this verifier.

Forecast CSV rows must declare `kind` as `market_consensus` or `model_estimate`.
Model estimates are never substituted for consensus. Where supported the existing
economic engine supplies conditional direction hypotheses and local session
context. A detected divergence retains the evidence and starts as unexplained;
possible contributing factors are checks, not asserted causes. No model is run
by the integration.

### Historical release replay

The test fixture is the original U.S. Bureau of Labor Statistics HTML response,
downloaded 2026-12-03 from https://www.bls.gov/news.release/archives/cpi_02122025.htm
and stored compressed for testing, not published by Pages. Its uncompressed
SHA-256 is `f10245cf69dc14d8d05398fe68b4b5d50f9a1f4b00dc87ae3a40ec447d12864e`.
CI checks the replay and tests direct BLS archive access separately; HTTP 403
is reported and never relabelled as a live fetch.
