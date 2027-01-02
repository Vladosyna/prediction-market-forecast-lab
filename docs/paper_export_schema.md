# Paper replication export schema

`lab export --paper --out <path>` writes two files:

- `<path>` — one JSON object per line (JSONL), one row per resolved forecast
  from every model. Reuses the same paired forecast+resolution+market query
  `lab eval` scores on (`eval/run.py::resolved_forecast_rows`), including its
  forward-only challenger filter (a versioned model never leaks rows from
  before its own `registered_ts`) and its `resolutions.disputed = 0`
  exclusion — this export is provably consistent with what was actually
  scored, not a separate reconstruction.
- `<path>.meta.json` — a manifest: the exact code version and schema version
  that produced the export, when it was generated, and how many rows it
  contains, so a reviewer can verify what they are re-analyzing. Note what it
  does **not** contain: no field hashes the payload's bytes, so the manifest is
  a provenance record, not a tamper seal. Re-compressing or re-serialising a
  file leaves no signature in it.

No PII exists anywhere in this schema (there are no user/account records at
all), so "anonymized" here means exactly one thing: internal/operational
fields (`cost_usd`, `evidence_run_id`, `inputs_hash`, and anything from
`evidence_runs`, which holds scraped article text) are excluded — nothing
else needs redacting.

## Row fields

| Field | Type | Meaning |
|---|---|---|
| `condition_id` | string | Market key (synthesized `{venue}:{native_id}` for non-Polymarket rows). |
| `venue` | string | `polymarket`, `kalshi`, `metaculus`, `manifold`. |
| `category` | string | Internal taxonomy category (`data/categories.yaml`). |
| `tier` | string | `liquid`, `tail`, or `ignored` **as recorded in the `markets` table when the export ran** — not at forecast time. Tiering is rewritten by every universe sync and the forecast row does not freeze it, so a market re-tiered after its forecast exports under the newer value. (Corrected 2026-09-08; this line previously said "at forecast time", which the join does not support.) |
| `model_id` | string | Forecaster identity, e.g. `m0_market`, `m1_hier@kalshi`, `m3_evidence@deepseek`. |
| `forecast_ts` | string (ISO 8601 UTC) | When this forecast was frozen in the ledger. |
| `p_yes` | float (0,1) | The model's forecast probability. |
| `p_market_at_ts` | float (0,1) | The market's own price at the same freeze moment. |
| `spread_at_ts` | float or null | Bid/ask spread at freeze time, if available. |
| `resolved_ts` | string (ISO 8601 UTC) | When the market resolved. |
| `payout_yes` | float (0.0 or 1.0) | The resolved outcome. |
| `event_id` | string or null | Cross-venue/negRisk event cluster id, for event-level clustering (null if this market was never linked to one). |
| `m3_randomized` | int (0 or 1) | Phase 15 boundary-randomization tag: 1 iff this M3 forecast was a coin-flip member of the K-10..K+10 liquidity band. Always 0 for non-M3 models. |
| `m3_random_seed` | string or null | The seed used, when `m3_randomized = 1`; null otherwise. |
| `depth_covariate` | float or null | Top-of-book depth in USD (bid + ask) from the snapshot that supplied `p_market_at_ts`. **Null on every row frozen before 2026-08-10** — Phase 15's covariates are populated going forward and never reconstructed, so a null here means "not measured", never "measured as zero". |
| `volume_24h` | float or null | The venue's own 24-hour volume for the market, captured at universe sync (Gamma `volume24hr`, Kalshi `volume_24h_fp`). Same forward-only rule and same null semantics as `depth_covariate`. |
| `trades_24h` | int or null | **Null throughout.** Neither venue reports a 24-hour trade count on the objects the collector already fetches, and a per-market Data API call was not added at the collector's sustained request rate. Present in the schema so the column's absence is explicit rather than silent; reported as not collected, not as missing data. |
| `hour_utc` | int (0–23) or null | Hour of day, UTC, at freeze time. Derivable from `forecast_ts`, stored because CLAUDE.md §5's schema names it. Null before 2026-08-10. |
| `end_date_iso` | string or null | The market's end date **as recorded when the export ran** (venues occasionally move it). Used for H1's primary horizon strata on rows that predate `days_to_resolution_at_ts` — stated horizon = `end_date_iso` − `forecast_ts`. |
| `days_to_resolution_at_ts` | float or null | Days from the forecast to the market's stated end date, **frozen at forecast time** — the horizon the model itself used. Null on every row frozen before 2026-09-25 (forward-only; fall back to `end_date_iso`). H1's primary strata use this stated horizon, never the realized one (resolution time minus forecast time), which conditions on the outcome — see PAP 9.31. |
| `venue_resolved_ts` | string or null | The venue's **own** resolution/settlement time (Kalshi `settlement_ts`, Gamma `closedTime`), normalised to UTC. Null on every resolution recorded before 2026-09-25. Distinct from `resolved_ts`, which is when the lab's watcher *recorded* the outcome and trails the venue by days when the watcher is behind (p90 16 days on Polymarket, measured 2026-09-25). Prefer this one for any timing analysis where it exists. |

## Manifest fields (`<path>.meta.json`)

| Field | Meaning |
|---|---|
| `code_version` | `process_guard.code_version()` — a deterministic sha1 (first 12 hex chars) over every `.py` file under `src/lab` plus `config.yaml`. Identical across two checkouts with identical bytes; changes whenever the code that produced the export changes. |
| `schema_version` | The database schema version (`meta.schema_version`) at export time. |
| `generated_at` | ISO 8601 UTC timestamp of the export run. |
| `row_count` | Number of rows in the JSONL file. |
| `rows_sha256` | **Present from 2026-09-08 only.** sha256 over the newline-joined canonical rows — each row as sorted-key compact JSON, the same convention `docs/ledger_commitments.jsonl` uses. Verify with `python scripts/verify_paper_export.py <path>`. The exports published 2026-07-10 … 2026-08-30 carry no such field and are checkable only by line count; the verifier says so out loud rather than passing quietly. |
| `fields` | The exact field list above, for a quick sanity check against this document. |
| `parts` | **Weekly snapshots from 2027-01-03 only.** The dataset's files in order, each as `{"file", "rows"}`. `row_count` and `rows_sha256` cover all parts together. |

**What the digest proves, and what it does not.** It proves the file is the file
that was written. It does **not** prove the rows are immutable: `event_id`,
`tier` and `category` are re-derived from the live `markets` table on every
dump, so two exports a week apart can legitimately differ on rows whose
forecasts never moved. Immutability of the forecast ledger itself is what
`docs/ledger_commitments.jsonl` attests — this manifest is a provenance record
for one artifact, not a second ledger.

Row order is deterministic from the same date (models in name order, rows
within a model by their own canonical serialisation), which is what makes the
digest reproducible. That ordering deliberately lives in the export alone and
not in the shared `eval/run.py::resolved_forecast_rows` query — see that
function's callers before adding an `ORDER BY` there.

## Automated weekly snapshot

Since v2.8, a dated snapshot (+ matching `.meta.json`) is produced
automatically every week under `docs/paper_exports/` and committed to this
public repo, using the exact schema and manifest fields documented above. The
deployed schedule is `paper_export.cron` in `config.yaml`, currently
`"0 11 * * sun"` (Sundays, 11:00 UTC). See `src/lab/paper_export.py`.

**The container changed twice, and the dates matter when you read these
files:**

| Dates | File |
|---|---|
| `2026-07-10` … `2026-08-30` | `YYYY-MM-DD.jsonl` + `YYYY-MM-DD.jsonl.meta.json` |
| `2026-09-13` … `2026-12-27` | `YYYY-MM-DD.jsonl.gz` + `YYYY-MM-DD.jsonl.gz.meta.json` |
| `2027-01-03` onward | `YYYY-MM-DD.part01.jsonl.gz`, `.part02…` + `YYYY-MM-DD.meta.json` |

A consumer globbing `*.jsonl` therefore gets a **silent partial read** of the
series, and one part is not a dataset: read every file the manifest's `parts`
lists, in order (`zcat YYYY-MM-DD.part*.jsonl.gz` does exactly that). Parts are
cut between rows, so each is also readable alone. To check a snapshot:
`python scripts/verify_paper_export.py docs/paper_exports/YYYY-MM-DD.meta.json`.
Decompress with
`gzip.open(path, "rt", encoding="utf-8")` (Python) or `zcat` (shell); each
line is the same JSON object documented above, and the schema is unchanged.

Both switches were forced, not stylistic. The parts (each under 50 MB, PAP
9.55) came when the single file, 66.6 MB on 2026-12-20, was heading for the
same limit again. The first: the snapshot is a full cumulative
re-dump, so it grew from 0.67 MB (2026-07-10) to 115 MB (2026-09-06) and
crossed GitHub's 100 MB per-file hard limit, at which point the pre-receive
hook refused the whole push. Earlier files stay plain and stay published —
this repo's history is a pre-registration record and is not rewritten. The
gzip stream is written with `mtime=0` and a fixed internal filename, so two
exports of identical rows are byte-identical.

The CLI's manual `lab export --paper --out <path>` flow is unaffected and
still writes plain JSONL — unless you name a path ending in `.gz`, in which
case it gzips with the same settings.

## Pre-registered analysis windows (apply these yourself)

The export is the complete record: it deliberately **includes** rows that the
pre-analysis plan excludes from its statistics, because exclusion is an
analysis decision and the record should not pre-empt it. To reproduce the
lab's own numbers, apply exactly these rules (they live in code as
`lab.eval.run.CONFIRMATORY_START` and `KALSHI_EXCLUSION_WINDOWS`):

- **Confirmatory sample** (`docs/pre_analysis_plan.md` §6): `forecast_ts >= 2026-07-06`.
- **Kalshi exclusion windows** — drop `venue = "kalshi"` rows whose
  `forecast_ts` date falls in any of (inclusive): 2026-08-11..2026-08-16
  (PAP 9.17), 2026-08-30 and 2026-09-02..2026-09-07 (PAP 9.26),
  2026-09-18..2026-09-25 (PAP 9.30). They apply to every Kalshi statistic,
  the null control included; Polymarket rows are unaffected.
- **Disputed resolutions** are already absent from the primary export (the
  query applies `disputed = 0`); the lab's `_disputed_inclusive` robustness
  rows are computed separately.
- **Stated-end censoring** (PAP 9.35, `lab.eval.run.SCORING_LAG_DAYS`): a row
  is scored only once its stated end date plus 7 days is on or before your
  analysis date. The stated end date is `forecast_ts + days_to_resolution_at_ts`
  where that field is set, else `end_date_iso`; rows with neither are not
  scored. Without this, markets still inside their stated window appear only
  if they resolved early — which for "by date" markets means YES. The lab
  orders its confidence sequence by entry time, the later of the recorded
  resolution and stated end + 7 days.

- **The confirmatory analysis instant** (PAP 9.40,
  `lab.eval.run.CONFIRMATORY_AS_OF`): 2027-01-31T00:00:00Z. Keep rows with
  `resolved_ts <= 2027-01-31T00:00:00Z`, censor at that instant (stated end
  plus 7 days on or before it), and read only `forecast_ts <= 2026-12-31T23:59:59Z`
  for the confirmatory sample. The weekly export of that day is the dataset.

The first three rules were enforced in the lab's own evaluation from
2026-09-25, the censoring from 2026-09-29; eval rows written before those
dates do not apply them.
