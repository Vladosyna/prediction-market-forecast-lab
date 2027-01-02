# Pre-Analysis Plan

**Committed:** 2026-07-06 (UTC). **Status:** primary document — first version, no addenda yet.

This document is dated and committed once, before the confirmatory window it defines opens. It is
never edited after commitment: any later change to hypotheses, outcomes, or exclusion rules is
appended below as a dated addendum (§9), never a silent rewrite — the same append-only discipline
the forecast ledger itself follows (`CLAUDE.md` guardrail 5).

Its evidentiary weight rests on [`docs/ledger_commitments.jsonl`](ledger_commitments.jsonl): a
nightly sha256 commitment over each closed day's appended `forecasts` rows, pushed to this public
repo (see [`src/lab/ledger_commitment.py`](../src/lab/ledger_commitment.py)). Together, the two
files let a reviewer confirm both *what* was predicted and *when* the hypotheses below were fixed,
without trusting the author's word for either.

## 1. Purpose

This project (`CLAUDE.md` §1) asks one question: can probability estimates for Polymarket event
outcomes be produced that are better calibrated than the market price itself, measured after
resolution. This plan fixes, in advance, which claims from that broader research program count as
confirmatory versus exploratory.

## 2. Primary hypotheses

- **H1 — Long-horizon underconfidence recalibration edge.** Polymarket prices are systematically
  underconfident far from resolution (calibration slope > 1 at long horizons, converging toward 1
  near resolution). `m1_debiased` and its hierarchical successor `m1_hier@polymarket` (`CLAUDE.md`
  §6, Phase 2 and Phase 12) are predicted to beat the market baseline (`m0_market`) on paired Brier
  skill in the ≥30-day horizon buckets.
- **H2 — Recalibration skill net of costs, P1/P2 categories.** Restricted to the two categories the
  edge research identifies as most model-drivable (`CLAUDE.md` §3 universe policy) — P1 (economic
  data releases and central-bank decisions) and P2 (weather markets) — the recalibration and
  structural models (`m1_debiased`/`m1_hier`, `m5_nowcast`) are predicted to show positive skill.
  "Net of costs" here means net of the shadow portfolio's simulated slippage and sizing frictions
  (`CLAUDE.md` §8); the dedicated fee-schedule/net-of-cost report line described in the broader
  Phase 15 task list is a later addition and does not gate this hypothesis's current confirmatory
  test — the shadow portfolio's existing simulated fill/slippage model is the net-of-cost proxy
  until that line ships.
- **H3 — Cross-venue lead-lag.** `m7_crossvenue`'s external-venue log-odds pool (Kalshi and
  Metaculus, `CLAUDE.md` §6) is predicted to show CLV-style predictive value — i.e., Polymarket's
  own price moves toward the external pool's view more often than the reverse — ahead of, not
  merely coincident with, Polymarket's own price adjustment.

## 3. Primary outcome measure

Paired Brier skill, `skill = mean(brier_market − brier_model)` over resolved, paired forecast rows,
per venue and category (`CLAUDE.md` §7). The **sole confirmatory claim statistic** is the
event-clustered, time-uniform anytime-valid confidence sequence
(`WSR asymptotic CS — [`src/lab/eval/anytime.py`](../src/lab/eval/anytime.py)`): a hypothesis is
supported only when this interval excludes zero in the predicted direction, at the honesty tier
appropriate to `n` (`CLAUDE.md` §7: n < 200 insufficient, 200 ≤ n < 500 preliminary, n ≥ 500
standard). The precision-weighted stratified skill estimator
(`[`src/lab/eval/stratified.py`](../src/lab/eval/stratified.py)`) must agree in direction and also
exclude zero as a required secondary check — it does not on its own establish a claim, per
`CLAUDE.md` §7's own framing of it as a check against the primary CS, not an independent test.
The paired-scoring machinery both statistics run on top of lives in
[`src/lab/eval/scoring.py`](../src/lab/eval/scoring.py).

## 4. Secondary / exploratory outcomes

Explicitly non-confirmatory, reported for context but not gating any hypothesis above: log loss,
CLV-style price-drift signal ahead of resolution, reliability-diagram calibration curves, and the
wealth-ledger's sleeping-expert-normalized cumulative log-growth (`cum_log_wealth / n_forecasts`,
`CLAUDE.md` §6/Phase 14). The shadow MWU ensemble-weighting challenger (Phase 14.1) is likewise
exploratory until it clears its own promotion gate.

## 5. Exclusion rules

Verbatim from `CLAUDE.md` §3's universe policy:

- **Structurally unforecastable, excluded as forecast targets:** all crypto/equity price-target
  markets at any horizon (the market price *is* the forecast for a martingale underlying);
  "will X say/tweet Y"-style novelty markets and anything with ambiguous resolution wording.
- **Tail-priced markets** (≥ 0.95 or ≤ 0.05) are excluded as forecast *targets* — residual edge
  there is dominated by oracle/dispute tail risk — but are **retained** in calibration statistics.
- **Null control:** a small random sample of sports markets, forecast by the cheap models only, is
  scored identically to every other category and shown in the same report table. A statistically
  significant "skill" finding there does not support any hypothesis above — it instead invalidates
  the run pending investigation into a broken harness (`CLAUDE.md` §3/§7).
- **Venue/provenance exclusions** (`CLAUDE.md` guardrail 16): Manifold (play money) is excluded
  from all skill claims — event mapping and M2 base rates only. Historical archives (GJP,
  PredictIt, the HF bootstrap dataset) feed M2 base rates only, never a skill claim for H1–H3.

## 6. Confirmatory window

This is the part most prone to being gotten wrong, so it is stated precisely:

- M1/M2/M5's parameters (recalibration curves, base rates, error distributions) were **fit** on the
  pre-existing historical bootstrap (`CLAUDE.md` Phase 2, walk-forward split, allowed under §7 —
  "statistical models may be backtested"). That fitting is not itself under test.
- What **is** confirmatory for H1/H2 is whether those already-fit, already-frozen model versions
  beat the market on forecasts made **after this document's commitment date (2026-07-06)**.
  Forecasts made and resolved before that date, using the same model versions, are exploratory —
  useful for monitoring, not for the claim.
- H3 (`m7_crossvenue`) follows the same rule as H1/H2 above — confirmatory only for forecasts made
  after 2026-07-06 — with one simplification in its favor: M7 is deterministic at forecast time (no
  LLM call, `CLAUDE.md` §6) and was never fit on the historical bootstrap the way M1/M2/M5 were, so
  there is no separate "already-fit" caveat to track for it.
- LLM-based models (M3/M3b) carry no primary hypothesis in §2, but the same confirmatory logic
  applies to them with an extra, stricter rule: guardrail 15 forbids ever backtesting an LLM model
  on pre-cutoff history, so their skill accrues *only* from forecasts made after each specific model
  version's own `registered_ts` — never retroactively, regardless of this document's date.
- A challenger version registered after 2026-07-06 (any `model_id@vN` promoted via the champion/
  challenger machinery, `CLAUDE.md` §6/§7.1) inherits this same confirmatory-window logic relative
  to its own `registered_ts`, not this document's date — each model version's track record starts
  when it starts, per guardrail 18.

## 7. Historical gap note

`docs/ledger_commitments.jsonl`'s first entry covers 2026-07-05 (the most recent fully-elapsed UTC
day as of this feature's deployment). Forecasts and resolutions recorded in the database before
that date exist and are used for the exploratory/monitoring purposes above, but were **not**
contemporaneously hash-committed — retroactively hashing them would carry no pre-registration
value and is deliberately not attempted (see the commit history of
[`src/lab/ledger_commitment.py`](../src/lab/ledger_commitment.py) for the reasoning). This is a
documented limitation, not a gap papered over.

## 8. Deviation policy

Any change to §2–§6 after 2026-07-06 — a new primary hypothesis, a changed exclusion rule, a
different primary outcome statistic — is recorded as a new, dated, appended section below (§9+),
never as an edit to §2–§7 above. A reviewer can always reconstruct exactly what was pre-registered
at any point in time by reading this file's own git history.

## 9. Addenda

**Addendum 9.1 (2026-07-09).** The confirmatory analysis window for H1–H3 closes at 2026-12-31
23:59 UTC. Forecasts frozen on or before that timestamp, resolving at any later date, remain in
the confirmatory set; forecasts frozen after it are exploratory for this paper and may seed a
future pre-registered window. Primary analyses will be executed once, after the freeze, exactly
as specified in §2–§6; the honesty-tier label corresponding to realized n will be reported as-is,
whatever it turns out to be.

**Addendum 9.2 (2026-07-09).** Two corrections surfaced by an independent verification audit
cross-checking this plan and `CLAUDE.md` against the actual codebase:

- (a) §3's reference to "WSR asymptotic CS" was a citation error. The confirmatory statistic
  (`src/lab/eval/anytime.py`) implements the normal-mixture uniform boundary of Howard, Ramdas,
  McAuliffe & Sekhon (2021, *Annals of Statistics* 49(2):1055-1080, arXiv:1810.08240), not
  Waudby-Smith & Ramdas (2020)'s distinct betting-based construction. This is a citation
  correction only — the statistic itself, its time-uniform coverage guarantee, and its role as
  the sole confirmatory claim statistic for H1–H3 are unchanged.
- (b) A pre-specified robustness check, implicit in the exclusion rules (§5) but not previously
  stated explicitly: primary analyses for H1–H3 will be re-run excluding forecasts on markets
  where `resolutions.disputed = 1`, reported as a named robustness check alongside the primary
  result — not a new primary outcome, and not a gate on any hypothesis in §2.

**Addendum 9.3 (2026-07-10).** Motivated by Gebele & Matthes (2026, arXiv 2605.31431), which shows
that a substantial share of apparent long-horizon underconfidence in near-certain prediction-market
contracts reflects settlement-induced discounting (delayed, collateral-locked redemption) rather
than belief miscalibration: as a pre-specified robustness check on H1 (not a change to its primary
specification), the confirmatory analysis will additionally report M1/M1.x skill separately for
(a) negRisk vs. non-negRisk markets, and (b) venues/periods with active collateral-yield programs
(e.g., Kalshi's APY, Polymarket's holding-rewards-eligible markets) vs. without — both mitigate the
settlement wedge per the cited mechanism (Gebele & Matthes §5.3: negRisk conversion compresses it,
yield-bearing collateral flattens its term structure). This stratification is exploratory relative
to the frozen primary hypotheses but is committed now, before any confirmatory data exists,
specifically to prevent this becoming a post hoc excuse in either direction if H1 resolves cleanly
or resolves to null.

**Addendum 9.4 (2026-07-30).** H3's pre-registered external pool (§2) names Kalshi *and*
Metaculus. Metaculus access will not be obtained: on 2026-07-29 Metaculus declined this project's
researcher data request for recent data, offering access only to a 2023-and-earlier archive. That
archive cannot serve a design that scores *live* community predictions against contemporaneous
market prices as questions resolve, so the offer was not a partial fit but a non-fit. H3's realized
external pool is therefore **Kalshi-only for the entire confirmatory window**, and the paper will
report it as such rather than describing a two-venue pool it never had.

Nothing else changes: not the claim statistic, not the honesty tiers, not the exclusion rules, not
any hypothesis in §2. This addendum records an external constraint on realized data scope — a fact
about what could be collected — and is deliberately *not* a revision of the analysis plan. It is
filed under the same discipline as 9.1: a dated fact, not a specification changed after seeing how
the data behaved.

Two consequences worth stating now rather than at write-up. First, `m1_hier@metaculus` (the bare
recalibration call that would have fed a Metaculus quote into M7) will never be exercised on live
data; the M1.x family's realized scope is Polymarket and Kalshi. Second, M1.x's documented
limitation — that it trains on a Polymarket-only historical bootstrap and that between-venue
variance components are weakly identified with so few groups — stops being a caveat about a future
state and becomes a permanent property of this study, to be stated in those terms.

**Addendum 9.5 (2026-08-06).** A five-day operational incident materially changed the *shape* of
the forecast ledger, and this addendum records it before any confirmatory analysis is run.

**What happened.** From 2026-08-02T16:18 to 2026-08-06T16:15 the orchestrator was OOM-killed on a
~62-minute cycle (19 restarts; full technical account in `docs/OPERATIONS.md`). The nightly bundle
completed its forecast step on each attempt and died later, before recording success, so the hourly
missed-run catch-up re-ran it every hour. §6's forecast cadence is "once per market per day per
model, plus an extra forecast when |24h price move| > 0.10" — and that second clause carried no
minimum spacing, because under a once-daily bundle it cannot fire more than once a day. Running
hourly, it fired hourly.

**Measured effect.** In 2026-08-02..06 the ledger received 144,282 rows, of which **54,634 are
beyond one per (market, model, day)** — 38% of that window and **10.0% of the all-time ledger** at
the time of writing. Up to 25 forecasts landed on a single market-model-day (maximum 1 on every day
through 2026-08-01). The excess is concentrated on **1,030 of 5,562 markets (19%)** — and not at
random: the trigger selects markets whose price moved more than 0.10 in 24 hours, so the
over-represented rows are precisely the high-information, high-volatility market-days.

**Why nothing is retracted.** Every one of those rows is individually valid: written at its own
timestamp, paired with its own contemporaneous `p_market_at_ts` (guardrail 13's freshness check
applied unchanged), with no look-ahead. The ledger is append-only (§5) and its daily hashes are
already committed in `docs/ledger_commitments.jsonl`; deleting rows to tidy the record is exactly
the act that discipline exists to make detectable. They stay.

**What this plan commits to instead.** The primary outcome is unchanged: paired Brier skill with
event-clustered anytime-valid confidence sequences, over all resolved forecasts, exactly as
pre-registered. Clustering already absorbs the *dependence* these rows introduce (they are the same
markets), but it does not absorb the *weighting* — a row-weighted mean gives a 25×-duplicated
market-day 25× the influence. Therefore, as a pre-specified robustness check committed here before
the analysis window closes: the confirmatory analysis will additionally report the identical
model × venue × category × window matrix computed on a **deduplicated ledger — the first forecast
per (market, model, UTC day), which is the pre-registered cadence** — reported alongside, never
replacing, the primary result. A material disagreement in sign or in CS exclusion between the two
is itself the finding and will be reported as such.

This is the same construction as 9.2(b)'s disputed-market check and uses the same mechanism (a
parallel `window_label` suffix, never overwriting primary rows). It is filed under 9.1's discipline:
a dated operational fact and a robustness check specified before seeing its result — not a primary
specification changed after seeing how the data behaved.

**Forward fix, for completeness.** `forecast.price_move_min_hours` (default 6h) now gates the
price-move trigger. It is inert under the intended daily bundle — by the time that runs, the last
forecast is ~24h old — and exists solely so a catch-up storm cannot re-fire the same 24-hour move.
The incident window is bounded and closed; no data after 2026-08-06T16:15 is affected.

**Addendum 9.6 (2026-08-06).** M3's coverage parameter `forecast.m3_top_k` is raised from 20 to
120, effective this date. This is a deliberate, dated change to a **collection** parameter, made
before the confirmatory window closes and recorded here rather than discovered in the data.

**Why.** Measured on this date: M3 had accumulated **4 resolved event clusters** — 32 resolved rows
from 694 forecasts, a 4.6% resolution yield, because the priority-category liquid pool it draws
from is 92% longer than 30 days to resolution (921 of 1,001 candidates). At that rate two things
specified in this project reach the 2026-12-31 freeze with nothing to report: the Phase 7 M3
**aggregator** walk-forward refit, gated at `learn.m3_min_resolved: 150` resolved M3 forecasts and
never once triggered; and the Phase 15 **boundary-randomization experiment**, which has assigned
311 randomized and 383 non-randomized forecasts but has almost no resolved outcomes to identify a
marginal effect from. Cost was never the binding constraint: at $0.00081 per evidence run, K=120
costs ~$0.097/day against a $5.00/day cap.

**What this does not do.** It does not make an M3 skill claim reachable. 200 resolved event
clusters — this plan's own INSUFFICIENT boundary (§7) — is out of range for M3 under any K, and
**M3 and M3b will be reported at whatever honesty tier their realized n earns, which on present
evidence is INSUFFICIENT.** This addendum is filed to improve two *secondary* instruments, not to
rescue a primary claim, and it must not be read at write-up as having done the latter.

**Comparability, stated up front.** M3's covered population changes composition on this date: from
2026-08-06 it includes markets ranked 21..120 by the same deterministic liquidity ordering, which
are systematically less liquid than the first 20. The confirmatory analysis will therefore report
M3 results **split at 2026-08-06** as well as pooled, and will not present a pooled M3 figure
without that split alongside it. The ordering rule itself is unchanged — still liquidity-DESC
within priority categories, still no editorial judgment (guardrail 12) — and the randomization band
continues to sit at K±10, now 110..130.

Nothing else changes: not the primary outcome, not the claim statistic, not the honesty tiers, not
any hypothesis in §2. Filed under 9.1's discipline: a dated operational decision with its
consequences stated before its results are seen.

**Addendum 9.7 (2026-08-09).** The shadow portfolio's entry evaluation is restored from weekly to
**daily**, the cadence `CLAUDE.md` §8 has specified since inception ("Entry rule (evaluated daily on
liquid tier, using M4)"). This is recorded here because H2 names the shadow portfolio's simulated
slippage and sizing frictions as its net-of-cost proxy, and that proxy is computed from *realized*
trades — so how often entries are evaluated is load-bearing for a pre-registered hypothesis, not an
interpretability detail.

**What was found.** On this date the portfolio held 14 positions total — 3 resolved, 11 open —
after a month of operation. Three compounding causes, all operational:
(i) `schedule.shadow_cron` was weekly, not daily, from the start: a 7× reduction in entry
opportunities against the specified rule;
(ii) most of even those weekly firings never happened — every analytics cron job carried
APScheduler's 1-second default `misfire_grace_time`, so a firing landing on a busy event loop was
discarded silently (fixed the same day). Positions were opened on three dates only — 2026-07-09,
07-20 and 07-27 — and the latter two are Mondays, i.e. catch-up firings after the 168-hour control
window expired rather than scheduled runs;
(iii) exits are hold-to-resolution and the book is long-horizon by construction: of the 11 open
positions one resolves 2026-08-13 and the rest run to 2026-10-31, 11-30, 12-31 (four), 2027-01-03
and 2027-12-31. The entry rule requires |p_M4 − p_market| ≥ 0.05, and that disagreement concentrates
in exactly the long-horizon markets where the recalibration edge is hypothesised to live.

Capital was never the constraint: 25.5% of the simulated bankroll was deployed, the largest category
at 9.2% of its 20% cap.

**What changes and what does not.** Only the evaluation cadence, back to what §8 already said; the
entry filter, sizing, slippage model, fee schedule and hold-to-resolution exit are all untouched.
No hypothesis, outcome, statistic or honesty tier changes.

**Stated plainly, because it is the honest reading:** this does not retroactively create the trades
that were not opened between 2026-07-09 and 2026-08-09, and it cannot undo (iii). H2's net-of-cost
proxy will therefore rest on a trade population that is thin in absolute terms and thinner still in
*resolved* trades before the 2026-12-31 freeze, since most positions opened from here will not have
resolved by then. H2 will be reported at whatever honesty tier its realized resolved-trade count
earns, and if that count cannot support the net-of-cost comparison, the paper will say so rather
than report a P&L figure that reads as evidence. Filed under 9.1's discipline: a dated operational
correction with its limits stated before its results are seen.

**Addendum 9.8 (2026-08-09).** Kalshi's tier assignment is rekeyed, and Kalshi order-book depth is
collected for the first time. Both change the composition of the tradeable universe, so both are
recorded here before any confirmatory analysis runs.

**What was found.** Every one of the 4,822 Kalshi markets this lab tracks was assigned to the
`tail` tier, and none had ever been `liquid`. The cause is that `assign_kalshi_tier` gated the
liquid tier on Kalshi's own `liquidity_dollars` field, which reads **0.0 for every market Kalshi
publishes** — verified on this date across all 4,822 collected and against a live API sample. The
threshold could therefore never be met. Two consequences followed silently:
(i) the shadow portfolio scans the liquid tier only, so the entire Kalshi venue — including 2,092
markets resolving within seven days — was structurally excluded from it; and
(ii) `bid_depth_usd`/`ask_depth_usd` were written NULL for every Kalshi snapshot (167,564 rows on
this date, none with depth), so even had the tier been right, §8's own entry filter (top-of-book
depth ≥ $500) would have rejected every Kalshi market on a null.

This matters because H2's net-of-cost proxy is computed from *realized* shadow trades, and the
short-horizon stream that could produce resolved trades before the freeze is overwhelmingly
Kalshi's: Polymarket's liquid tier carried six candidates under 30 days to resolution on this date,
out of 481.

**What changes.** Kalshi tiers on traded volume and open interest, which are populated
(`min_volume: 5000`, `min_open_interest: 100`, chosen from the live distribution: volume > 5,000
selects 788 of 4,822 markets). Top-of-book depth is now recorded from `yes_bid_size_fp`/
`yes_ask_size_fp`, which arrive with the market object the collector already fetches — no extra
request — as price × size, the same USD notional the Polymarket depth columns hold. A missing quote
stays NULL and never becomes 0.0.

**What this is expected to yield, measured rather than hoped.** Kalshi books are far thinner at the
top than Polymarket's: across the 60 highest-volume Kalshi markets, median non-zero top-of-book
depth is **$16** against **$415** for Polymarket's liquid tier, and only 6.7% (bid) / 13.3% (ask)
clear §8's $500 threshold, against 48% on Polymarket. The realistic effect is therefore on the order
of dozens of newly eligible Kalshi markets, not thousands — but dozens of *short-horizon* ones,
against the current zero. No filter, threshold or sizing rule in §8 is relaxed to achieve this; if
Kalshi markets do not clear the same $500 bar Polymarket markets face, they are not traded.

**Watch item, recorded now.** `tier` also selects the price-freshness bound (guardrail 13: 15 min
for liquid, 90 for tail), while the tier-wide Kalshi snapshot round runs every 15 minutes. Kalshi
markets promoted to `liquid` therefore sit near that bound, and if the round lengthens, forecasts on
them would be skipped as stale rather than paired against an old price — the safe direction, but a
coverage loss. Kalshi forecast counts will be checked against their pre-change level, and this
addendum amended if the bound has to move.

**Addendum 9.9 (2026-08-10).** Kalshi's tier assignment moves onto the lab's own measured
order-book depth, using the same thresholds already applied to Polymarket. This supersedes the
volume/open-interest keys introduced one day earlier in 9.8, which are retained only as a fallback
for markets not yet snapshotted.

**Why now, and why this rather than tuning the proxies.** `CLAUDE.md` Phase 17 item 2 already
requires tiering on collected depth rather than venue-reported fields, and Polymarket was moved to
it on 2026-07-07. Kalshi could not follow because no depth was collected for it; that changed on
2026-08-09 (addendum 9.8). With depth in hand, keeping Kalshi on volume and open interest would
have left the two venues on different definitions of the same word — and the proxies are the weaker
signal in both directions: lifetime volume says nothing about whether anyone is quoting now, and a
market can be deeply quoted with no volume recorded at all.

**One bar, both venues.** The measured distributions are close enough to share the existing
`universe.tiers.*.min_depth_usd` thresholds rather than inventing venue-specific ones: on
2026-08-10, per-market top-of-book depth was p25 $10 / p50 $45 on Kalshi against p25 $9 / p50 $66 on
Polymarket. At the shared liquid bar ($250) this selects 484 of 4,803 Kalshi markets, against 26
under 9.8's open-interest rule. Polymarket's assignment is unchanged — verified by differential
comparison against the previous implementation across every depth × liquidity × volume combination
tested, with zero mismatches.

**A contract defect found and fixed in the same pass.** `_depth_lookup` documents that a market with
no depth data is *absent* from its result, so tiering falls back rather than treating it as $0. The
implementation summed `fill_null(0)` over both columns, so a row whose quote had no size on either
side became a measured $0 and tiered `ignored`. This was unobservable while Polymarket was the only
venue with depth (every row has it); on Kalshi 1,715 of 4,803 markets were in exactly that state,
and shipping the change without this fix would have excluded all of them from the universe. The
implementation now matches its documented contract for both venues.

**Also closed here:** Kalshi universe exclusions were never written to `universe_log`, though this
venue carries roughly 80% of the lab's daily forecast rows. Phase 15's commitment — that "why isn't
X in the ledger" is answerable for every considered market — now holds for Kalshi too.

**What this does not change.** No hypothesis, outcome, statistic or honesty tier. The shadow
portfolio's entry filters (§8) are untouched: a Kalshi market still has to clear the same $500
top-of-book depth, the same 0.03 spread and the same 0.05 edge as a Polymarket one. Widening the
liquid tier changes which markets are *considered*, never the bar they must clear.

**Watch items.** The liquid tier drives one order-book-ladder request per market per 15-minute
round, so 484 markets adds ~0.5 req/s against Kalshi's ~10 (guardrail 8) -- the round's duration
will be checked and this addendum amended if it crowds. And 9.8's freshness watch item stands:
`tier` also selects the price-freshness bound, and a much larger liquid tier is a much larger
exposure to it. Kalshi forecast counts have not dropped so far (11,164 → 13,507 across 08-07..08-10)
and will keep being compared against that level.

**Addendum 9.10 (2026-08-10).** Measured consequences of 9.9, recorded before the reassignment
takes effect rather than after, and one decision stated explicitly so it cannot be re-read later as
convenient.

Applying the shared depth bar to the 4,808 live Kalshi markets moves them as follows: **444 to
`liquid`** (from 26), 1,865 to `tail`, **649 to `ignored`**, and 1,876 fall through to the
volume/open-interest fallback because they have no measured depth yet. Twenty-two of the 26 markets
9.8's open-interest rule had made liquid stay liquid; eleven drop to `tail` and eleven to `ignored`
on their actual books, which is the point of preferring measurement to a proxy.

**The 649 exclusions are the part that costs something.** They are all `economics`, and 154 of them
(24%) resolve within seven days — a *higher* short-horizon share than the 444 being promoted (5%).
Short-horizon resolved observations are this study's scarcest resource, so this cuts against the
direction 9.7–9.9 were working in. Two facts about them: their measured top-of-book depth is below
$10, and none of the 649 has ever produced a resolved forecast to date.

**The exclusion stands, and the reason is not n.** A market with under $10 of top-of-book depth has
no price anyone is meaningfully making, and this study's entire claim is skill measured *against the
market price*. Pairing a forecast with a quote that thin does not produce a weak observation; it
produces a comparison whose baseline is noise, in both directions. The same bar applies to
Polymarket and lands at the same place in each venue's own distribution (roughly p25: $9 on
Polymarket, $10 on Kalshi), so this is not a venue-specific harshness either. Choosing a laxer bar
for Kalshi after seeing that it would retain more short-horizon markets would be fitting the
specification to the sample — the precise move the pre-analysis discipline exists to prevent — and
is therefore not made.

Realized Kalshi forecast volume will be reported before and after this change, so the coverage cost
appears in the paper as a number rather than as an absence.

**Addendum 9.11 (2026-08-10).** A defect in Kalshi's universe sync put forecasts into the ledger on
markets that had already ended. This addendum records it, its measured effect, and a pre-specified
robustness check — before the confirmatory analysis is run.

**What happened.** `sync_kalshi_universe` bounded each cycle at `max_series_per_sync` (40) but
walked a fixed category and API order and simply stopped at the cap. The same head of the list was
re-synced every hour and the tail was never reached at all. Because only a sync refreshes a market's
`active`/`closed` flags, markets in the starved tail stayed flagged open indefinitely. Measured on
2026-08-10 across 5,009 Kalshi markets in ~285 series: **82% had not been re-synced in over three
days**, and **1,772 were still flagged active with an end date in the past**.

Those markets stayed in the forecast-eligible set, so **39,583 forecasts were written on Kalshi
markets already past their end date at the moment of writing** — across 549 distinct markets, and
all 39,583 have since resolved, so all are in the scoring population. That is **38% of Kalshi's
resolved rows** (8,028 of 21,356 for `m1_debiased`).

**Why it matters, and in which direction.** A market past its end date has stopped trading and its
outcome is determined; the price we pair against is a frozen last quote. Both the model and the
market baseline therefore sit on the known answer and the paired Brier difference collapses toward
zero. This is dilution, not inflation — measured on the live data, excluding these rows moves Kalshi
skill *away* from zero in every case:

| model | all rows | past-dated only | live-only |
|---|---|---|---|
| `m1_debiased` | −0.001852 | −0.000759 | **−0.002510** |
| `m1_hier@kalshi` | −0.001380 | −0.000773 | **−0.001747** |
| `m4_ensemble` | +0.000935 | +0.001201 | **+0.000779** |

The bias is conservative for a positive skill claim, but it is still a specification defect, and it
inflates n — this study's binding constraint — by 38% on its largest venue with rows that carry
almost no information. The honesty tiers (§7) are computed on that n.

**What is committed.** The rows stay: the ledger is append-only and their hashes are already in
`docs/ledger_commitments.jsonl`. As a pre-specified robustness check, the confirmatory analysis will
report the identical model × venue × category × window matrix **excluding forecasts written on or
after their market's end date**, alongside — never replacing — the primary result. This is the same
construction as 9.5's deduplicated-ledger check and 9.2(b)'s disputed-market check, and uses the
same parallel `window_label` mechanism.

**Forward fixes, both landed today.** The forecast loop now refuses any market past its own end date,
independent of how fresh the sync is. And the sync's cap became a rotation: series are ordered
least-recently-synced first (never-synced ahead of all), so the bound stays a politeness limit
rather than a permanent cutoff. The incident window is closed as of 2026-08-10.

**Addendum 9.12 (2026-08-10).** Phase 15's microstructure covariates on the forecast ledger begin
today. They were specified in `CLAUDE.md` §5 and in Phase 15's own acceptance criteria ("covariate
columns populate on live forecasts") when the phase was written, and were never implemented: an
audit on this date found only `spread_at_ts`, which predates Phase 15, and a code comment recording
the rest as "a separate sub-task" that was then never picked up.

From 2026-08-10, every forecast row carries `depth_covariate` (top-of-book depth in USD, from the
same snapshot that supplies `p_market_at_ts`), `volume_24h` (the venue's own 24-hour volume, from the
market object the universe sync already fetches), and `hour_utc`, alongside the `spread_at_ts` that
was already there. `trades_24h` remains NULL: neither venue returns a 24-hour trade count on the
objects the collector already fetches, and adding a per-market Data API call is not free at the
collector's current load. The paper will report it as not collected rather than as missing data.

**Consequence to state plainly.** The brief requires these to be "populated going forward, never
backfilled by reconstruction", and that rule is kept. Forecast rows written before today therefore
have NULL covariates, and the heterogeneity analyses that use them — the pre-registered exclusion
and stratification work is unaffected, but any depth-, volume- or hour-conditioned split is not —
run on the window from 2026-08-10 to the 2026-12-31 freeze, not on the full collection period. That
window is stated with each such result rather than left implicit, and no covariate is reconstructed
for earlier rows even where the archive would technically permit it: a reconstructed covariate is a
different measurement from a frozen one, and mixing them silently is the failure this rule exists to
prevent.

Nothing else changes: no hypothesis, outcome, statistic, honesty tier or exclusion rule.

**Addendum 9.13 (2026-08-10).** H1's primary statistic was never being computed, and its realized
sample size is far smaller than this plan assumed. Both facts are recorded here, before the
confirmatory analysis, because the second is the one that matters for what this paper can claim.

**The measurement gap.** §2 states H1 over horizon buckets — `m1_debiased` and `m1_hier@polymarket`
beating `m0_market` "on paired Brier skill in the ≥30-day horizon buckets". `run_eval`'s dimensions
were model × venue × category × window, with no horizon dimension at all, so no row in `eval_runs`
has ever corresponded to H1's stated stratification. Everything downstream that keys off an
`eval_runs` row — the anytime-valid confidence sequence, event-cluster counts, honesty tiers, the
report — therefore never covered the primary hypothesis either. Fixed on this date: horizon buckets
are scored through the same machinery as every other cell, under `window_label` suffixes
(`all_time_h_30to90d` and so on) that sit alongside primary rows and never overwrite them.

**What computing it revealed.** Resolved paired forecasts on Polymarket, by M1's own horizon
buckets, in **event clusters** (the unit §7's honesty tiers count):

| model | <7d | 7–30d | **30–90d** | **>90d** |
|---|---|---|---|---|
| `m1_debiased` | 993 | 316 | **33** | **22** |
| `m1_hier@polymarket` | 771 | 267 | **13** | **18** |

H1's pre-registered stratum holds **13–33 clusters against this plan's own 200-cluster INSUFFICIENT
floor** — roughly an order of magnitude short, while the short-horizon buckets it is *not* stated
over are well populated. The cause is structural rather than operational: a forecast enters the
≥30-day stratum only once its market resolves, which for that stratum is by construction ≥30 days
later, and the confirmatory window closes 2026-12-31.

**What this plan commits to.** No change to H1, its statistic, or the honesty tiers: the discipline
that matters here is reporting the tier the realized n earns. On present trajectory **H1 will be
reported as INSUFFICIENT DATA in its own pre-registered stratum**, and the paper will say so plainly
rather than substituting the well-populated short-horizon buckets, which test a different claim —
substituting them after seeing which strata filled would be precisely the specification-fitting this
plan exists to prevent. The horizon-bucket table will be reported in full, including the
short-horizon cells, so the reader sees both the result and why the stratum H1 names is thin.

Recorded now rather than at write-up so that the shortfall is a pre-registered expectation, not a
post-hoc discovery. Had the statistic been computed when the pipeline was built, this would have
been visible months earlier.

**Addendum 9.14 (2026-08-10).** Correcting addendum 9.13's projection, filed the same day. 9.13
concluded that "on present trajectory H1 will be reported as INSUFFICIENT DATA in its own
pre-registered stratum". That conclusion was reached by reading a stock of resolved observations
without checking how old the stratum was, how fast it was filling, or how many open markets could
still enter it. All three were measurable, and all three say otherwise.

**The stratum is ten days old, not starved.** The earliest Polymarket forecast in the ledger is
2026-07-02. A forecast can enter the ≥30-day stratum only once its market resolves at least thirty
days after it was written, so the first such observation could not exist before about 2026-08-01.
In the ten days since, the stratum has accrued **79 event clusters** — roughly eight per day.

**The pipeline is large enough.** Polymarket markets currently in the forecastable universe whose
end dates fall at least thirty days from now and before the freeze number **1,159 event clusters**
— 611 that would land in the 30–90d bucket and 548 in >90d. Both exceed this plan's 200-cluster
INSUFFICIENT floor several times over, and the daily accrual rate is consistent with that pipeline.

**Two corrections of record, not of specification.** First, 9.13's per-bucket table (13–33 clusters)
was computed with `end_date_iso − forecast_ts`, while the statistic actually implemented and stored
in `eval_runs` buckets on `resolved_ts − forecast_ts`, matching `m1_resolved_rows`. The stored
statistic is the one this plan refers to; 9.13's table is superseded and should not be quoted.
Second, the expectation 9.13 recorded is withdrawn: on present measurement H1 is expected to clear
the 200-cluster floor in both ≥30-day buckets well before 2026-12-31.

**What does not change, and is the point of filing this rather than editing 9.13.** The commitment
stands exactly as written: H1 is reported at whatever honesty tier its realized n earns, with no
substitution of the well-populated short-horizon buckets, whichever way the n turns out. This
addendum revises a *sample-size forecast* on better measurement, before any skill result in the
stratum has been examined — not a specification, and not a threshold.

**The residual risk is timing, not sample size.** Those 1,159 clusters count only if their markets
resolve on or before 2026-12-31, and prediction-market end dates slip. Accrual against this ceiling
will be tracked monthly and reported with the result, so a shortfall appears as a measured slippage
rather than as an unexplained thin cell.

**Addendum 9.15 (2026-08-11).** Phase 15's crowd-size covariates, audited and partly closed.

The phase lists three — "Metaculus forecaster counts, Polymarket holder counts (Data API), Kalshi
open interest — stored with snapshots" — and none was being stored. Their status now:

- **Kalshi open interest: collected from today.** The collector already fetches the field (it tiers
  on it since addendum 9.8), so storing it in the snapshot rows costs no request. Forward-only,
  like every other Phase 15 covariate: earlier partitions keep NULL and nothing is reconstructed.
- **Metaculus forecaster counts: will never exist.** Addendum 9.4 records that Metaculus access was
  declined; this covariate goes with it.
- **Polymarket holder counts: not collected, and this is a decision rather than an oversight.** They
  require a per-market Data API call, and the collector sustains ~9.6 req/s against its budget
  already. The paper will report them as not collected rather than as missing data — the same
  treatment `trades_24h` gets under addendum 9.12.

**Consequence.** Any crowd-size-conditioned analysis is Kalshi-only, on the window from 2026-08-11
to the freeze, and will be reported with that scope stated rather than implied. No hypothesis,
outcome, statistic, honesty tier or exclusion rule changes.

Recorded because the audit that found this also found `m3b_direct` — the §6 experiment comparing
deterministic aggregation against a direct LLM probability — has produced zero forecasts to date. It
is specified as optional and is not part of any pre-registered hypothesis, so its absence changes
nothing in this plan; it is noted here so that its absence is on the record rather than discovered
at write-up.

**Addendum 9.16 (2026-08-11).** `m3b_direct` begins producing forecasts today. §6 of `CLAUDE.md`
specifies it as an optional experiment — the same LLM states a probability directly instead of the
deterministic aggregator computing one from extracted evidence — and describes the comparison as "a
genuinely useful result either way". It had been fully implemented and never wired into the model
list, so it had produced zero forecasts since the project began.

**What makes it a clean comparison.** M3b runs on the *same* markets as M3 (it shares M3's target
list), reads the *same* dossier M3 has just written for that market, and calls the *same* model. The
arms therefore differ in one thing only: whether the final probability comes from
`news/aggregate.py`'s deterministic log-odds arithmetic or from the LLM stating a number. It is
appended after M3 in the model list so it reads today's dossier rather than a stale one, and it is
not in `POOLABLE` — a comparison arm must not feed the ensemble that is partly being compared.

**Standing under this plan.** M3b gates no pre-registered hypothesis and is not a primary or
secondary outcome; it is an exploratory comparison reported as such. Like any new `model_id`
(`CLAUDE.md` §6's forward-only rule), it earns skill only from forecasts written after today and is
never scored against history that predates it — the append-only ledger enforces that mechanically.

**Cost and scope, stated because they bound what it can show.** One additional completion per M3
target, about 120 a day, with no additional retrieval; combined M3 + M3b spend is on the order of
$0.15/day against a $5.00 cap. Starting today, it has roughly 142 days to the freeze, so its
resolved-forecast count will be small — on M3's own observed resolution yield, plausibly tens of
event clusters rather than hundreds. It will be reported at whatever honesty tier that earns, and a
null result on this comparison is a reportable result, not a failed experiment.
**Addendum 9.17 (2026-08-18).** Kalshi's forecast coverage collapsed for six consecutive days,
2026-08-11 through 2026-08-16 inclusive, and is disclosed here rather than repaired.

**The measurement.** Distinct Kalshi markets receiving at least one forecast per day: 2,676 on
08-10, then **15, 20, 20, 20, 21, 23** on 08-11 through 08-16, then 2,021 on 08-17 and 1,936 on
08-18. Under one percent of the venue's normal coverage, for six days. It took the rest of the
pipeline with it: the models that forecast the whole eligible universe under guardrail 12
(`m0_market`, `m1_debiased`, `m2_baserate`) fell from ~3,300 rows a day to ~500, and
**`m5_nowcast` wrote exactly zero forecasts on all six days** — 5,167 of its 5,554 lifetime rows
are Kalshi, so the venue *is* that model's population, and `CLAUDE.md` §6 calls its class the
highest-conviction edge in the design.

**The cause, established by elimination rather than assumed.** Four candidate mechanisms were
measured and cleared. Universe membership: `universe_log` records 0 to 15 Kalshi exclusions a day
across the window, so nothing was being excluded at sync time. Snapshot availability: 3,242 to
3,538 distinct Kalshi markets were snapshotted on each of those days. Snapshot freshness: the last
Kalshi round before the 02:00 UTC forecast pass was stamped 01:58 on **every** day in the window,
an age of two minutes. Price validity: zero null `mid` values, with 2,164 to 2,458 markets inside
`forecast_price_bounds` daily.

What did change is the end-date guard added to `eligible_market_states` on 2026-08-10 — addendum
9.11's own remedy for forecasts written on already-ended Kalshi markets. Kalshi's universe sync was
still starving at that point (9.11: 82% of markets un-resynced for over three days), so
`end_date_iso` was stale across most of the venue and recorded dates that had already passed. **A
correct guard fired on incorrect data.** The survivors prove it: of the 20 Kalshi markets forecast
on 2026-08-14, 9 were `liquid` and 11 `tail`, and every one carries an end date between 2026-09 and
2029-11 — exactly the markets whose stale end dates had not yet elapsed. The same tier split on
2026-08-18 is 12 `liquid` and 1,911 `tail`. Coverage returned when the sync-rotation fix reached
this host on 2026-08-17; no forecastable Kalshi market carries a past end date today (0 of 3,920).

**Why it stayed invisible for six days.** The guard counts and logs its own exclusions
(`forecast: skipped markets already past their end date`). Nothing reads that counter, and the
host's journal retention is roughly sixteen hours under the collector's log volume, so by the time
anyone looked the evidence of the first five days was gone. This is a monitoring gap, not a
measurement one, and it is recorded here because the same shape will recur.

**Standing under this plan.** Not repairable. The ledger is append-only and forecasts cannot be
written retroactively without destroying freeze semantics — the point of the ledger. The window
**2026-08-11 to 2026-08-16 inclusive is therefore an exclusion window for any Kalshi-population
statistic**, excluded rather than down-weighted. The forecasts written inside it are not themselves
suspect — each was frozen against a fresh price like any other — but the ~20 markets a day that
survived are a *long-dated* subset selected by the very defect under discussion, so they must never
be read as a random sample of the venue. Kalshi's accrual toward H1 and H2 loses six days; the
realized counts will be reported as they stand, at whatever honesty tier they earn, with this
window shown rather than smoothed over.

**Addendum 9.18 (2026-08-18).** The M4 ensemble silently produced almost nothing on three days, and
its pairing timestamp changes from today. Both are disclosed here; neither is repaired.

**The measurement.** The ratio of `m4_ensemble` rows to `m0_market` rows is exactly 1.00 on every
day since 2026-07-29 except three: 2026-08-11 (173 against 733, 0.24), 2026-08-14 (7 against 524,
0.01) and 2026-08-16 (12 against 499, 0.02). On those days the ensemble has, for practical
purposes, no forecasts at all.

**The cause.** `run_forecast_job` makes two passes — the base models, then the ensemble — with M3's
LLM calls and the M6/M7 scans between them, 13 to 18 minutes. The second pass re-derived its own
eligibility, which re-applied guardrail 13's 15-minute liquid freshness window to prices the first
pass had already frozen. On days when the collector landed no snapshot round inside that gap, the
ensemble was offered almost no markets. This is a defect of the pipeline, not of the model: M4
pools rows the base pass has already written, so it must be offered the same markets and paired
against the same price those rows were paired against.

**A second finding of the same shape, affecting every day rather than three.** Because each pass
stamped its own timestamp, M4's `p_market_at_ts` was read up to 18 minutes after the prices its own
members had been pooled from. Every M4 row is internally consistent as written, but its paired
baseline was not the baseline its inputs saw — a quiet instance of exactly the pairing corruption
`CLAUDE.md` §7 calls the worst failure class in the system. The magnitude is bounded by 18 minutes
of price drift and is not estimated here; it is disclosed, not corrected in the ledger.

**What changes from 2026-08-18.** Both passes now share one eligibility view and one freeze
timestamp. M4 rows written from today therefore carry the base pass's timestamp and its price;
rows written before today carry their own write time and a price up to 18 minutes younger than
their inputs. **This is a declared discontinuity in the M4 series at 2026-08-18.** A robustness
check re-running M4's paired skill on post-2026-08-18 forecasts alone is committed here, alongside
the primary estimate over the full window.

**Consequences beyond M4.** §8's shadow portfolio evaluates its entry rule on M4, so 2026-08-11,
08-14 and 08-16 produced no simulated entries either. Those three days are excluded from any
per-day shadow-portfolio statistic for the same reason as 9.17's window: the absence is a pipeline
artifact, not a decision not to trade.
**Addendum 9.19 (2026-08-18).** Kalshi's liquid tier is collected on its own five-minute cadence
from today. This restores markets to the forecast population that were being dropped silently, so
it is a population change recorded before it takes effect.

**What was wrong.** One snapshot job covered the whole Kalshi venue on one interval, so the liquid
tier inherited the tail's cadence. Measured 2026-08-17, a full round took about sixty minutes for
3,966 markets plus 461 order books — 1.2 requests/second against a configured ceiling of 8 — so
APScheduler dropped every second firing of the nominal thirty-minute interval and the realized grid
was hourly. Guardrail 13 allows a liquid-tier price fifteen minutes of age before a forecast may
not be paired against it. The two numbers are irreconcilable: measured on 2026-08-18, the median
snapshot age across Kalshi's 464 liquid markets was 50.2 minutes and **443 of the 464 failed the
freshness gate**, every night, silently. Those 464 are exactly the markets addenda 9.9 and 9.10
promoted onto the measured-depth bar — the subset this plan argued was the venue's most
informative.

**Why the round was slow, and what changed.** It was latency-bound, not rate-bound: every request
awaited the previous one, so the round reached 15% of the rate the limiter already permitted.
Snapshot rounds now issue bounded-concurrent requests (8 in flight for Kalshi), and the venue is
split into a five-minute liquid round and a thirty-minute tail round. **Politeness is unchanged and
is not a matter of judgement here:** the per-venue token bucket caps the request *rate* exactly as
before, so guardrail 8 holds identically at any concurrency; what changed is only how much of the
already-permitted rate a round can reach. Expected round costs at the 8 req/s ceiling: ~928
requests (~2 min) for the liquid round, ~3,500 (~7.3 min) for the tail — each inside its interval,
with headroom.

**Standing under this plan.** Two effects, both declared. First, Kalshi's liquid-tier snapshot grid
becomes 5-minute from 2026-08-18, against a ~60-minute grid before it; any analysis using
Kalshi snapshot spacing — H3's lead-lag work in particular — must treat 2026-08-18 as a grid
discontinuity and not pool across it. Second, and larger, roughly 443 Kalshi liquid markets a day
re-enter the forecastable population from today, having been absent since the tier was created.
Their absence was not random: they are the venue's deepest-book markets, so the pre-2026-08-18
Kalshi forecast population is biased *away* from its own liquid tier. Kalshi skill estimates
spanning the boundary must report this, and a robustness check restricted to post-2026-08-18
Kalshi forecasts is committed here alongside the primary estimate.

**Not applied to Polymarket.** The same latency-bound pattern exists there (the liquid round takes
~300s for 1,179 markets, 3.9 req/s against a ceiling of 10, which starves the tail to a ~7-hour
realized cadence with 1,508 of 2,393 tail markets past guardrail 13's 90-minute bound and 831
carrying no snapshot at all). The mechanism is now in place but its concurrency is left at 1 —
today's exact behaviour — pending a deliberate decision, which will get its own addendum. Recording
the measurement here so that the decision, whichever way it goes, is on the record before it is
made rather than after.
**Addendum 9.20 (2026-08-18).** The collector was discarding most of its own scheduled firings, and
the Polymarket tail's realized cadence was therefore about seven hours against a configured sixty
minutes. Fixed today; recorded because it changes the observation grid and the forecastable
population, not because the configuration changed.

**The measurement.** Over a 10h45m window on 2026-08-18 the collector completed **146 liquid
snapshot rounds and exactly one tail round**, against roughly eleven scheduled tail firings, with an
APScheduler misfire warning for each of the rest — and for every other collector job as well.
Consequences at forecast time, measured the same day: the median snapshot age across Polymarket's
2,393 forecastable tail markets was **410 minutes** against guardrail 13's 90-minute bound, 1,508 of
them failed that bound, and 844 carried no snapshot at all in the preceding two days. Those 844 are
not marginal: they include markets with $32M, $12M and $4M of recorded volume, and 485 of them had
been re-synced that same morning, so they were live and tracked and simply never reached.

**The cause.** APScheduler's default `misfire_grace_time` is one second: a firing whose scheduled
moment passes while the event loop is busy is discarded rather than delayed. A snapshot round issues
back-to-back requests for minutes at a time, so the loop is busy essentially always. The same defect
had already been found and fixed for the hourly `health_check` job in a 2026-07-14 audit, whose
comment states it exactly — "without an explicit override every firing was silently discarded as a
misfire" — but the fix was never generalized to the collector's own jobs. Every collector interval
job now carries a grace of one full period with `coalesce`, so a firing may run late but never
outlives its successor or replays a backlog.

**Standing under this plan.** Two declared effects, both from 2026-08-18. First, Polymarket's
tail-tier snapshot grid moves from a ~7-hour realized spacing to its configured 60 minutes; any
analysis of snapshot spacing, and H3's lead-lag work in particular, must treat this as a grid
discontinuity and not pool across it. Second, on the order of 1,500 Polymarket tail markets a day
re-enter the forecastable population, having been excluded by the freshness gate rather than by any
rule in this plan. Their absence was not random — it fell on whichever markets the starved tail
round happened not to reach — so the pre-2026-08-18 Polymarket tail population is a convenience
sample of itself. A robustness check restricted to post-2026-08-18 Polymarket forecasts is committed
here alongside the primary estimate, matching the commitments in 9.18 and 9.19.

**What was NOT changed.** `collect.snapshot_concurrency` remains 1. The round is latency-bound (3.9
req/s against a permitted 10), so raising it would cut the tail round further, but the misfire fix
alone restores the configured cadence, and the concurrency choice is left as a separate, deliberate
decision rather than folded into a defect fix.
**Addendum 9.21 (2026-08-18).** Polymarket snapshot rounds become concurrent today. This is a margin
decision, not a rescue, and it is filed separately from 9.20 because it is a choice rather than a
defect fix.

**Why it is being made.** 9.20's misfire fix restored the Polymarket tail to its configured
sixty-minute cadence, and the result was measured four hours later: median tail snapshot age fell
from 410 minutes to 71.4, and the share past guardrail 13's ninety-minute bound fell from 63% (1,508
of 2,393) to 2% (35). That is inside the bound but with very little to spare, because the round
itself still takes about twelve minutes at one request in flight — a market snapshotted early in a
round is already twelve minutes older than one snapshotted late, on top of the sixty-minute spacing.
A single slow or skipped round therefore pushes a large share of the tail past the bound and out of
the forecast population, which is precisely the failure mode 9.17 and 9.20 document. Raising
in-flight requests to eight brings the round to roughly five minutes and restores the margin.

**Politeness is unchanged, and this is not a judgement call.** The per-venue token bucket caps the
request *rate* exactly as before, so guardrail 8 holds identically; concurrency changes only how
much of the already-permitted rate a latency-bound round can reach. Measured sequential throughput
was 3.9 req/s against a configured ceiling of 10, so the ceiling — not the loop — becomes the
binding constraint after this change, which is the intended state.

**Standing under this plan.** The effect is a further tightening of the Polymarket snapshot grid on
the same date as 9.19 and 9.20. **All three changes land on 2026-08-18, so the analysis faces one
boundary rather than three**: any estimate whose population or grid depends on snapshot freshness —
H3's lead-lag work most directly — should treat 2026-08-18 as a single discontinuity and not pool
across it. The post-2026-08-18 robustness checks already committed in 9.18, 9.19 and 9.20 cover this
change as well; no additional check is introduced, because a fourth restriction to the same date
would report the same rows.
**Addendum 9.22 (2026-08-22).** M7's confirmed cross-venue pairs were mostly unusable, and the
repair grows that model's population. Recorded before the repair runs.

**The measurement.** `data/markets_map.yaml` holds 192 human-confirmed Polymarket-Kalshi pairs.
M7 has been producing forecasts on **101 markets a day** — and the gap is not selection, it is a
write defect. 113 of the 192 confirmed Kalshi legs (59%) exist in `markets` only as stubs: category
NULL, `active = 0`, `tier = 'ignored'`. `tracked_kalshi_markets` selects on `active = 1`, so those
legs were never snapshotted, and a pair whose external leg has no price cannot contribute an
external quote to the pool.

**The cause.** The confirmation path's `backfill_kalshi_metadata` wrote four columns with a bare
`UPDATE` — question, description, end_date_iso, last_synced_ts — while the collector's own path
writes the full row through `kalshi_market_row` plus a tier assignment. The two write paths drifted,
and the backfill's early return (`skip if question is set`) then made the half-written state
permanent: once its own partial write had filled `question`, every later call left the row alone.
The same NULL category is what crashed the monthly `lab learn` on this date (see the fix committed
alongside).

**What changes.** The backfill now writes the same full row through the same builder, gating on
`category` rather than `question` so a genuinely collector-synced leg is still left untouched while
a stub gets completed. A bounded repair pass over already-confirmed pairs runs inside the existing
twice-daily pmxt-verify job, ahead of its LLM step, so it costs no tokens and drains the backlog
over successive runs rather than in one burst.

**Standing under this plan.** M7's population grows from roughly 101 markets a day toward the
confirmed set of 192, phased over the days the bounded repair takes. **This is recovery of coverage
that was always confirmed, never a change to the matching rule** — no pair is added, removed or
re-judged here; `markets_map.yaml` is untouched, and the propose-then-confirm contract (guardrail
16, §6 M7) is unchanged. The pairs entering the pool are exactly those a human had already
confirmed, in the order the repair reaches them, which is not a research-relevant ordering.

Two consequences to carry into the analysis. First, M7's coverage is **not comparable across
2026-08-22**: its per-day n roughly doubles, so any M7 statistic pooling across that date mixes two
coverage regimes. Second, the 113 recovered pairs have **no external price history before their
repair date**, so M7 forecasts on them begin then — H3's lead-lag work, which needs both legs'
histories, gains these pairs only forward. A robustness check restricted to post-2026-08-22 M7
forecasts is committed here alongside the primary estimate, matching 9.18-9.21.
**Addendum 9.23 (2026-08-22).** The null-control restriction now binds on every write path. This
removes markets from two models' populations, so it is recorded with the exclusion rule it implies.

**The measurement.** §3 keeps "a small random sample of sports markets in the ledger, forecast by
the cheap models only" — a seeded sample of 30, because sports are near-efficient and exist here as
a falsification check. That restriction was implemented in `eligible_market_states` and nowhere
else, and two models write outside it. Over the week to 2026-08-22, `m6_consistency` had written on
**62** sports markets and `m7_crossvenue` on **31**, against a sample of 30 — and **59 and 29 of
those respectively were markets the filtered path had never produced**, so they were not a superset
drawn the same way; they were unfiltered.

It showed up asymmetrically in scoring, which is how the two failures differ. M6's sports forecasts
land in the `null_control` window with **n = 420**, against roughly 170 for every model that goes
through the filter — a control population two and a half times too large and selected by the
coherence scanner rather than by the seed. M7 does not appear in that window at all despite 241
sports rows, so its sports forecasts were being scored in the ordinary per-category tables instead.

**Why M7's case is the graver one.** Its markets come from `markets_map.yaml`, i.e. from pairs a
human confirmed. Editorial selection reaching the null control is precisely what guardrail 12
exists to forbid, and the null control is the one place where an uncontrolled population destroys
the instrument rather than merely widening it: a control whose membership is not controlled is not a
control.

**What changes.** A single predicate, `drop_null_control_outsiders`, now sits beside the sample it
consults and is applied by all three write paths. Non-sports markets are untouched, so the change is
a no-op on the overwhelming majority of every batch.

**Standing under this plan.** M6 and M7 lose sports markets outside the sample from 2026-08-22
onward. The rows already written stay in the ledger — it is append-only, and this plan repairs
nothing retroactively — but they are **excluded from every reported statistic**: sports-category
forecasts from `m6_consistency` and `m7_crossvenue` dated before 2026-08-22 are pooled neither with
the null control nor with the main per-category tables. This is an exclusion, not a robustness
check, because the population they were drawn from is not one this plan ever specified.

**Read alongside 9.22, same date, opposite direction.** 9.22 recovers confirmed cross-venue pairs
and grows M7's population; this shrinks it by the sports markets that should never have been in it.
They are independent — one is coverage that was always confirmed, the other is coverage that was
never sanctioned — and the net effect on M7's per-day n is the sum of both, so neither should be
read as explaining the other.
**Addendum 9.24 (2026-08-25).** H3 is reclassified from a primary hypothesis (§2) to an exploratory
outcome (§4). The decision is made on realized statistical power alone, filed before the
confirmatory window closes rather than reported as a failed test after it.

**The measurement.** H3 asks whether `m7_crossvenue`'s external pool leads Polymarket's own price.
Scored the way §3 requires — resolved, paired, clustered on `event_id` — M7 holds **1,594 rows that
compress to 13 event clusters**. The clustering is not a defect here; it is the plan working as
specified, because the same underlying event listed on two venues is one observation of the world.

**Why more time does not fix it.** This is a ceiling, not slow accrual. M7 forecasts roughly 101
markets a day drawn from 192 human-confirmed pairs (up from ~79 usable after 9.22's repair), and
those pairs concentrate onto few distinct events. The §7 floor for even a preliminary claim is 200
clusters. Eighteen weeks at the observed rate does not close a gap of that size, and neither would
doubling the confirmed-pair set — the binding constraint is distinct events, not pairs.

**What this decision is, and is not, based on.** It rests on `n` and nothing else. **No H3 skill
estimate was consulted in reaching it.** That statement needs one qualification to be accurate
rather than merely reassuring: M7 skill rows have been computed nightly into `eval_runs` since
2026-08-01 and are rendered in the weekly report, so the estimates exist and were available. The
claim here is the narrower and checkable one — the reclassification is a function of the cluster
count, which was knowable in August and is stated above, and not of any outcome. A reader who
doubts that can verify the arithmetic without reference to any skill number.

**What changes and what does not.** §2 and §4 are not edited; this plan is append-only and this
addendum governs. H3 continues to be computed, reported, and shown in the same tables as everything
else, at whatever honesty tier its realized `n` earns — which on present trajectory is INSUFFICIENT.
It simply no longer gates a confirmatory claim, and no H3 result will be presented as one. The
cross-venue collection behind it (Phase 10, the markets_map propose-then-confirm flow, guardrail 16)
is unaffected and continues.

**Why file it now.** The power was knowable on 2026-08-23, when it was measured. Reporting a failed
confirmatory test at the freeze, on a hypothesis whose insufficiency was established four months
earlier and left standing, would be a worse account of what happened than this one.
**Addendum 9.25 (2026-08-26).** Kalshi had no event clustering at all, so every confidence interval
computed for that venue was computed over an inflated `n`. Corrected today, in the direction of
LESS power, before the confirmatory window closes.

**What was wrong.** §3 makes the event cluster the unit of analysis, and `CLAUDE.md` §7 states the
reason plainly: "clustering by venue-market would overstate n. Naive CIs would lie." Polymarket has
complied since Phase 16 — `universe.py::_link_negrisk_legs` groups a negRisk event's legs into one
shared `event_id` at sync time, and 72.8% of its resolved scored rows carry one. **Kalshi carried
one on 2 rows out of 28,634.** It had no equivalent mechanism: `KalshiMarket.event_ticker` is parsed
from every market response and appears exactly once in the whole codebase, in the field declaration.
It was never stored and never used.

This matters because Kalshi markets are overwhelmingly mutually-exclusive legs of ONE question:
`KXUSPPIYOY-26AUG13` is 24 threshold buckets of a single PPI release, all sharing one question
string; `KXPRESPERSON-28` is 18 candidates in one election. Each leg was counted as an independent
observation of the world.

**Magnitude, measured on the confirmatory window.**

| | as reported | correctly clustered | |
|---|---|---|---|
| Kalshi, all resolved | 1,649 (STANDARD) | **243** (PRELIMINARY) | ×6.8 |
| **Kalshi, H1's ≥30-day bucket** | 193 | **22** | ×8.8 |
| Polymarket, all resolved | 1,058 | 1,058 | ×1.0 |
| Polymarket, ≥30-day | 43 | 43 | ×1.0 |

**Verification, because a correction this large should not rest on a heuristic.** Three independent
checks. The grouping is semantically one event (identical question text across threshold legs; one
election across candidate legs). The asymmetry is structural, not incidental — Polymarket's 72,617
linked markets resolve to 6,445 events, of which all but 7 come from negRisk grouping. And the
derivation `SERIES-EVENT` from the ticker was checked against the live Kalshi API on **40 randomly
sampled tickers drawn from markets this lab has actually forecast: 40 matches, 0 mismatches**. That
last check is what licenses backfilling already-resolved markets, which the universe sync will never
revisit and whose grouping therefore could not be corrected later.

**Consequences for this plan.** H1's realized power is lower than any previous statement of it.
Kalshi's ≥30-day bucket is 22 event clusters, and its in-flight pipeline of ~606 markets is ~69
events, so that venue cannot reach even the preliminary tier by the freeze. **H1 now rests entirely
on Polymarket** — the venue the hypothesis actually names — where the counts are unchanged because
they were always correct. Kalshi remains useful at 243 clusters across the full window, which is a
legitimate preliminary tier; it is simply not what it appeared to be.

**Superseded results.** Every `eval_runs` row for a Kalshi venue written before today used the
inflated clustering, in `n`, in the cluster bootstrap and in the anytime-valid confidence sequence.
Those rows are superseded, not deleted — the table is a record of what was computed when. Any Kalshi
figure quoted from before 2026-08-26 must be recomputed before it appears in the paper, and no
Kalshi interval from that period should be read as valid.

**Direction, stated because it is the whole defence of this addendum.** This correction removes
power. It was found by auditing whether the study can answer its own questions, it makes the answer
worse, and it is filed before the freeze rather than discovered afterwards. A correction that moved
the other way would deserve far more suspicion than this one.

**Addendum 9.26 (2026-09-07).** Kalshi's forecast coverage collapsed again, this time because the
football season listed more sports markets than the venue's snapshot round could carry. From today
the venue-wide Kalshi rounds no longer snapshot sports markets outside the null-control sample. The
lost days are disclosed as an exclusion window; the change to what is collected is declared here
before it takes effect.

**The measurement.** Distinct Kalshi markets receiving at least one forecast per day ran 1,936 to
2,774 through 2026-08-29. Then: **10** on 08-30, 2,744 on 08-31, 2,384 on 09-01, and **12, 10, 12,
12, 33, 10** on 09-02 through 09-07 — under half a percent of normal coverage for six of the last
nine days. Forecast rows for the venue fell from ~12,000/day to 50–165.

**The cause, measured rather than inferred.** Kalshi listed **13,290 new sports markets between
2026-08-20 and today** — `KXCYCLINGSTAGE` (1,000), `KXNCAAFCFPPOLL` (360), `KXMLBTEAMTOTAL` (315),
`KXNCAAFTOPCFPPOLL` (300), `KXNFLRACE` (240) and their season-mates, median volume 0. Sports is now
**11,625 of the 16,673 Kalshi markets in the snapshotted tiers, 69.7%**. The tail round grew with
it and stopped fitting its own cadence: the last three rounds covered 16,046–16,181 markets and
completed at 23:42, 01:08 and 02:39, **~86 minutes apart against a configured 30-minute interval**,
so APScheduler skipped two of every three firings (`max_instances=1`) and the realized grid sits at
guardrail 13's 90-minute tail bound with no margin at all. The forecast pass of 2026-09-07 02:00
duly logged **4,959 markets skipped on stale prices** and ran on 1,571 eligible markets across both
venues. The starved markets are economics and politics: `eligible_market_states` applies the sports
filter before the freshness check, so not one of those 4,959 was a sports market.

**Why this is a policy failure rather than a capacity failure.** Under §3 sports is the null
control — "a small random sample of sports markets in the ledger, forecast by the cheap models
only", 30 markets, seeded. The other 11,595 can never receive a forecast: the eligibility filter
drops them first, and addendum 9.23 closed the two write paths that had been reaching them anyway.
The venue's snapshot budget was therefore spending ~70% of itself on a population this plan
excludes by construction, and the cost of that was paid by the population it studies.

**The change.** From today the venue-wide Kalshi snapshot rounds (`liquid` and `tail`) collect only
markets that can become forecast targets: everything except sports markets outside the sample. The
tail round drops from ~16,050 markets to ~4,400, which at the throughput just measured (3.1
markets/s) is ~24 minutes — inside its 30-minute interval. Reversible in configuration
(`universe.null_control.snapshot_unsampled: true` restores the previous behaviour exactly).

Three scope limits, stated because each was a live alternative:

- **The per-pair high-frequency job is not filtered.** Phase 17 item 3's confirmed cross-venue
  pairs are snapshotted from an explicit id list, and their value is the price series itself (H3's
  lead-lag, now exploratory under 9.24), not any forecast written against it. A confirmed sports
  pair keeps both legs at full cadence.
- **The resolution watcher is not filtered.** It still polls every Kalshi market, sports included,
  so outcomes keep accruing for M1/M1.x recalibration fits and M2 base rates. That dilutes the
  watcher's round-robin by the same ~70%; it is measured, left alone, and named here rather than
  bundled into a change whose research consequences would be different in kind.
- **Polymarket is unchanged.** Its rounds are not budget-bound after addendum 9.21 (tail median
  snapshot age 34.4 min against a 90-minute bound), so the same filter would buy nothing there —
  and it would cost something. Tiering falls back to venue-reported figures when a market has no
  recent snapshot to measure depth from, and Polymarket's fallback tail bar is real
  (`min_liquidity` 1000 / `min_volume` 5000), so an unsampled sports market could drop out of
  `tier IN ('liquid','tail')`, leave the pool the control samples from, and never be drawable
  again. Kalshi's fallback tail bar is `min_volume: 0, min_open_interest: 0`, which every market
  clears, so on that venue the pool after this change is the pool before it. **The null control's
  sampling frame is unchanged, and a test asserts the config fact that makes that true.**

**What is lost.** Snapshot history for ~11,600 Kalshi sports markets stops today and cannot be
recovered later; a future study of sports-market microstructure on this venue would not find it
here. That is the trade being made, and it is made in favour of the population this plan exists to
measure. One second-order effect is bounded and disclosed: when a market enters the null-control
sample as an older one resolves, it carries no fresh snapshot until the next round, so its first
forecast may be skipped under guardrail 13 — at most one round (5 or 30 minutes) per market
entering the sample.

**Standing under this plan.** Not repairable, for the same reason 9.17 was not: the ledger is
append-only and forecasts cannot be written retroactively without destroying freeze semantics.
**2026-08-30 and 2026-09-02 to 2026-09-07 inclusive are exclusion windows for any
Kalshi-population statistic**, excluded rather than down-weighted. The 10–33 markets a day that
survived are not suspect individually — each was frozen against a fresh price — but they are
whichever markets the starved round happened to reach in time, a subset selected by the defect
itself, and must never be read as a random sample of the venue. Kalshi loses seven days of accrual
toward H1 and H2, on top of 9.17's six.

**On the monitoring gap 9.17 predicted would recur.** It recurred, and this time the instrument
saw it: the coverage watchdog added on 2026-08-26 fired on 2026-09-02, its first real day, naming
six model/venue series at 0% of their own fourteen-day median. What it could not do is tell anyone
— §12 forbids this lab from notifying, and the watchdog writes to the log and to `lab status`,
which a travelling operator reads when they read it. Five of the seven lost days are that gap, not
a detection failure. The dead-man heartbeat of Phase 18 covers a dead collector; nothing covers a
collector that is alive and collecting the wrong markets.

**Direction.** This change removes data (sports snapshots) and the disclosure removes power (seven
more days of Kalshi). Both were found by auditing whether the study can still answer its own
questions, both make the answer worse before they make it better, and both are filed before the
freeze.

**Addendum 9.27 (2026-09-08).** The Kalshi universe sync's rotation was not slow, it was stalled,
and had been re-walking the same dead series while the ones carrying live markets went unvisited
for a measured median of sixteen days. The rotation is repaired today. This is a research-population
change and is declared before it takes effect.

**The measurement.** 837 Kalshi series are known to this lab; 606 of them carry at least one open
market. Hours since that series was last synced, over those 606: **p25 209, p50 383, p75 543,
p90 770, max 1,199**. The configured rotation — `max_series_per_sync: 40` hourly, of which ~32 go
to known series — implies a **26-hour** worst case. The realized median is **14.7× that**, and
three consecutive cycles on 2026-09-07 (12:05, 13:05, 14:05 UTC) logged `markets_seen: 0`.

**The mechanism, established in code rather than inferred.** `_series_sync_order` ordered known
series by `MAX(last_synced_ts)` taken from that series' market rows, but `sync_kalshi_universe`
fetches `markets_for_series(status="open")` and upserts only what comes back. A series that returns
no open markets therefore advances nothing at all: its key stays frozen, it remains the oldest, and
because Python's sort is stable it is handed back at the head of every subsequent cycle. With 231
dead series against ~32 known slots the known half of the rotation was not merely slow — it was
**fixed**. The fetch-failure path had the same shape: `continue` with nothing stamped.

**The change.** A dedicated cursor table (`kalshi_series_sync`) records what the sync *attempted*,
stamped for every series it walks — productive, empty, or failed alike — and the rotation orders on
that. This is the identical rule `collect/resolutions.py` adopted on 2026-07-25 after the same class
of wedge, whose own docstring says a candidate must rotate to the back whether or not the fetch
achieved anything. The cursor deliberately does **not** re-key the known/unseen partition: doing so
would migrate every discovery-touched series into `known`, growing it from 837 toward the venue's
11,547 — which is precisely the never-seen-first rotation `_series_sync_order`'s own docstring
records shipping and failing on 2026-08-10. A test asserts the partition stays derived from the
markets table alone. `SCHEMA_VERSION` moves 13 → 14 for the added table; the change is additive, so
nothing in §13's forecast contract breaks, but the value is carried in every paper-export manifest
and is bumped rather than left drifting.

Two companion defects of the same class are fixed alongside, because restoring the rotation feeds
both: `unresolved_kalshi_markets` had `LIMIT` with no `ORDER BY` and `watch_kalshi_resolutions`
stamped nothing, i.e. exactly the head-of-scan wedge the Gamma watcher was cured of in July; and
`unresolved_closed_markets` had never been narrowed to Polymarket after Phase 10, so it was
fetching — and stamping `resolution_checked_ts` on — rows from venues Gamma has never heard of.

**Population effects, in order of how much they matter.**

1. **Discovery, and this is the one that matters.** A series unvisited for a median of 383 hours
   contributes no newly listed market to the universe at all. Those markets are not excluded by any
   rule in this plan; they were never seen. The size of that omission **cannot be quantified from
   our own data** — we cannot count what we never observed — which is itself the honest statement
   to record. From today the worst case is bounded at ~26 hours.
2. **Re-admission through fresh end dates.** `end_date_iso` freshness gates the hard end-date
   exclusion in `eligible_market_states`, the guard whose firing on stale dates produced the
   six-day blackout of 9.17. Measured today the affected population is **48 markets** (39 sports,
   9 other) and the nightly counter reads 156 — small, and declared anyway, because it is the
   mechanism rather than the current magnitude that earned 9.17.
3. **Re-tiering.** `tier` is written only by this sync, and it selects the snapshot round, whether
   a book is fetched, guardrail 13's freshness bound, shadow-portfolio eligibility, M3's top-K
   frame and M7's proposal set. Kalshi markets whose tier has been frozen for weeks will move on
   the changeover date; expect a step change in shadow entries.
4. **A pre-registered covariate changes staleness, not meaning.** `volume_24h` is frozen verbatim
   into every forecast row. Its staleness falls from a ~383-hour median to a ~26-hour worst case.
   It is *not* becoming a true 24-hour figure — no achievable rotation delivers that — and any
   heterogeneity analysis conditioning on it is discontinuous here.
5. **Silent horizon re-bucketing.** Current end dates will select different M1/M1.x recalibration
   curves through the horizon buckets, with no counter firing anywhere.
6. **Null-control cohort churn.** `null_control_ids` re-draws its seeded sample over the whole
   sorted eligible pool, so any pool change rotates the forward cohort on that date. Historical
   scoring is unaffected: `null_control_ids_by_venue` reads membership off the ledger.
7. **Scoring accrues marginally faster.** Narrowing the Gamma watcher returns 1,009 of its 10,944
   candidate rows (961 Manifold, 48 Kalshi) to Polymarket — 9.2% of each cycle. The `lab status`
   backlog figure drops by that amount on the changeover date: **that is the number becoming true,
   not the backlog draining.**

**Two numbers corrected before they entered this record.** An intermediate analysis put the Gamma
watcher's foreign-venue pollution at 18,079 rows and the stale-end-date population at 215. Measured
against the live database on 2026-09-08 they are **1,009** and **48**. The defects are real; those
magnitudes were not, and the smaller ones are what this addendum asserts.

**What was deliberately not done.** `max_series_per_sync` was not raised in the same change — the
cursor fix alone restores the designed ~26-hour rotation, and buying below 24 hours is a guardrail-8
politeness decision that needs the newly measured `cycle_seconds` in hand first; v2.12 held
`snapshot_concurrency` at 1 through five fixes for exactly this reason. Sports series were not
deprioritised to buy rotation speed: the sync is the only path by which a Kalshi market enters the
universe at all, so starving it would starve the pool the null control samples from, and a series
visited every ~80 hours would ingest only the markets open at that instant — length-biasing the
placebo toward long-horizon markets, which is 9.17's own reasoning turned on the control itself.
The discovery half of the rotation is wedged the same way on a key we do not control (unseen series
ordered by the venue's `last_updated_ts`); fixing it would sweep ~10,700 dormant series and expand
the universe, so it is recorded as measured-and-unchanged rather than folded in here.

**Direction.** This one cuts the other way from 9.26 and 9.17: it *adds* observations rather than
removing them, which is exactly why the discontinuity is declared in advance and in this much
detail. A change that quietly increases n is more dangerous to a pre-registered study than one that
reduces it.

**Addendum 9.28 (2026-09-08).** The 2026-09-06 ledger commitment was committed on time and
published late. This is a disclosure, not a change to any hypothesis, exclusion rule or statistic.

**What happened.** The weekly replication export (`docs/paper_exports/YYYY-MM-DD.jsonl`, §15's
"replication export", automated since v2.8) is a full cumulative re-dump of every resolved
forecast, so it has grown roughly linearly: 0.67 MB on 2026-07-10, 52.7 MB on 08-10, 95.9 MB on
08-30, and **115.1 MB on 09-06**. GitHub rejects any file over 100 MB with a pre-receive hook, and
that hook scans **every blob in the pushed range** — so the oversized export inside commit
`5ae68dc` refused the entire push, taking with it the M7 markets-map commit and, the point of this
note, the **ledger commitment for 2026-09-06**. `config.yaml` states in as many words that an
unpushed commitment on a public repo verifies nothing, and §7 of this plan sets the precedent that
gaps in the commitment record are documented rather than papered over. The value of a
pre-registration is its timestamp, so the lapse is recorded here: committed 2026-09-06, published
2026-09-08, cause as above.

The failure was silent for the same structural reason v2.12's ledger-push defect was:
`gitutil._is_non_fast_forward` matches on the literal `[rejected]` plus a divergence reason, and
GitHub's `! [remote rejected] … (pre-receive hook declined)` is a different rejection class, so the
job logged `pushed: false` and returned normally. That is the same "logs it and returns" shape
recorded three times before in this project; it is named again here rather than treated as new.

**What changes.** From 2026-09-13 the weekly snapshot is written as `YYYY-MM-DD.jsonl.gz` with a
matching `.jsonl.gz.meta.json`. Measured on the 2026-08-30 export, gzip -9 gives **16.5×**
(96.1 MB → 5.8 MB), which stays inside the limit through the 2026-12-31 freeze even at the highest
weekly growth rate yet observed (+30.3 MB over 08-10→08-18). The **dataset is unchanged** — same
rows, same fields, same query, same manifest; only the container differs, and a test asserts the
gzip round-trips to exactly the uncompressed row stream. The stream is written with `mtime=0` and a
fixed internal filename so two exports of identical rows are byte-identical, which §15's
re-derivability claim requires.

**Everything through 2026-08-30 stays plain `.jsonl` and stays published, unrewritten.** This
repository's history *is* the pre-registration record; rewriting published commits to tidy a file
extension would damage the thing the record exists to provide. The consequence is a split series,
and it is stated in `docs/paper_export_schema.md` with its date because a consumer globbing
`*.jsonl` would otherwise get a silent partial read.

**Not done, deliberately.** Parquet compresses this data far harder than gzip (~70× on a measured
sample) and was rejected anyway: it changes the artifact type that §13/§15 committed to and that
every already-published file embodies, where gzip changes only the container. Git LFS was rejected
on this project's own 2026-08-25 policy — LFS is for what plain git cannot carry, GitHub never
garbage-collects LFS objects, and on a public repo every stranger's clone bills the maintainer's
bandwidth. Incremental exports and any narrowing of the export's row scope were rejected outright:
the first changes the dataset contract, the second would be a research-population change smuggled
in as a size fix.

**One defect found while doing this and deliberately left open.** The manifest has no content
digest — `paper_export_manifest` returns only `{code_version, schema_version, generated_at,
row_count, fields}` — so a published export is verifiable today only by counting its lines, and
Phase 15's own acceptance criterion ("the `--paper` export round-trips through a validation
script") has no such script in the repository. Adding a digest is not a one-line change and must
not be folded into a size fix: it requires a deterministic sort *inside the paper export only*,
never in the shared `resolved_forecast_rows`, whose row order feeds an **unstable** `argsort` in the
per-cluster resolution ordering — so a well-meaning `ORDER BY` there could move the pre-registered
anytime-valid confidence sequence with no change in data. It is filed here so it is not lost, and
so that the current, weaker verifiability of the published exports is on the record.

**Addendum 9.29 (2026-09-08).** The other half of the Kalshi rotation is unwedged today, and it
expands the observed universe. Filed separately from 9.27 because that was a defect fix and this is
a choice, taken with the numbers 9.27's own instrumentation produced.

**What was wrong.** 9.27 repaired the ordering of *known* series. The discovery slice — 20% of each
cycle, reserved for series we have never seen — was wedged the same way on a key we do not own:
unseen series were ordered by the venue's `last_updated_ts` alone, so a series that yielded nothing
kept whatever position that key gave it forever and the slice re-walked the same head every cycle.
The pool it exists to sweep is ~10,700 series (Kalshi lists 11,564; 837 are known to us). The
attempt cursor now orders that half too: never-attempted series first, keeping their recency
ordering among themselves; already-walked ones rotate to the back.

**Why this needs an addendum when 9.27's half arguably did not.** No configured policy changes —
the 20% discovery budget, the category map, the exclusions and the tiering thresholds are all
untouched, and this only makes an existing allocation function. But the *effect* is that markets
which were never observed will now be observed, and a pre-registered study does not get to call
that a mere bug fix. **The universe grows, gradually, from today.**

**Scale, so the growth is not mistaken later for a data anomaly.** With `max_series_per_sync` at
48 (below), 9 discovery slots per hourly cycle sweep ~10,700 unseen series in roughly **50 days** —
so the first full pass completes near the end of October, against a 2026-12-31 freeze. Most of that
pool is dormant: this venue lists ~10,500 series against the ~285 that were carrying open markets
when the rotation was first studied, so the great majority of those cycles will return nothing.
Newly discovered markets are forward-only by construction — they receive forecasts from their
discovery date and are never backfilled — so any time-trend analysis must treat discovery date as a
covariate rather than assume a stationary population.

**`max_series_per_sync` 40 → 48**, in the same change and stated as its own decision. This is a
guardrail-8 politeness question, not a defect, and it was deliberately not folded into 9.27 —
v2.12 held `snapshot_concurrency` at 1 through five consecutive fixes for exactly this reason. It
is taken now because 9.27's new `cycle_seconds` counter answered the only open question: the first
measured cycle completed 40 series in **61 seconds** against a 3,600-second interval, so runtime
was never the binding constraint. 48 gives ~39 known slots, i.e. a **~21.5-hour** worst-case
rotation over 837 known series instead of ~26. In request terms this is 48 an hour, about 0.013
req/s against a ceiling of 8 — the limiter cannot notice.

**A third, smaller correction, and it moves 9.27's own arithmetic.** The first post-fix cycle
logged `series: 40` but stamped only **33** distinct series: a series returned under more than one
configured category appeared twice in the candidate list and was fetched twice. So the cap was
budgeting *slots*, not series, and the "~26-hour rotation" 9.27 asserts was really ~31. Candidates
are now deduplicated before partitioning, which restores the arithmetic that addendum states.

**What to watch, named in advance.** The snapshot round is the constraint this touches: the Kalshi
tail is 4,551 markets and ~15–27 minutes against a 30-minute interval after 9.26, and newly
discovered non-sports markets add to it. 9.26's filter protects against a repeat of the sports
flood — unsampled sports are never snapshotted whatever discovery finds — but a large economics or
politics discovery could still crowd the round, and the coverage watchdog plus the new sync-rotation
line in `lab status` are where that would show.

**Direction.** Like 9.27 and unlike 9.26, this one adds observations. That is the direction that
deserves more suspicion, not less, in a study whose claims rest on a pre-registered population —
hence the scale estimate, the completion date, and the forward-only caveat stated here rather than
discovered in the data later.

**Addendum 9.30 (2026-09-25).** Kalshi's third coverage blackout, 2026-09-18 to 2026-09-25
inclusive, declared an exclusion window; with it, the collection failures an audit found running
concurrently, because they compound one another and the window cannot be understood without them.

**The measurement.** Distinct Kalshi markets receiving forecasts averaged **3,684 a day** from
2026-09-08 to 09-17 (18,464 rows a day). Across the eight days 09-18 to 09-25 the venue received
**856 rows on 56 distinct markets in total** — under one percent of normal volume. The 2026-09-25
02:00 forecast pass skipped **7,914** Kalshi markets on stale prices and **1,686** past their end
date (156 on 2026-09-07). The coverage watchdog of 2026-08-26 fired on 09-22 (ERROR for
`m4_ensemble` and `m5_nowcast`); as 9.26 already recorded, nothing carries that signal off the host.

**The causes, each measured.**

1. **The snapshot rounds outgrew the venue's rate budget.** Every Kalshi snapshot cost one request
   per market. The liquid tier had grown to ~1,800 non-sports markets at two requests each (market
   and order book) every five minutes — on its own roughly the whole 8 req/s allowance — and the
   ~8,200-market tail round starved behind it: about an hour per round against a 30-minute interval,
   94 of 187 firings skipped. The growth is largely the universe expansion this plan itself declared
   in **9.29**: ~9,000 non-sports Kalshi markets first seen since 2026-09-08. 9.29 named the snapshot
   round as the constraint to watch; it was exceeded within about ten days, and nobody was watching.
2. **The universe sync failed 84 of 94 runs** on `database is locked`, so end dates went stale again —
   9.17's mechanism, behind the 1,686 past-end skips. The analytics writers held write transactions
   open across slow work (the forecast pass across M3's LLM calls and M5's network requests; eval
   across every bootstrap for a model), and collector jobs died at `busy_timeout` behind them.
3. **From 2026-09-24 17:10 the orchestrator was OOM-killed roughly hourly**, interrupting rounds
   mid-flight: the weekly report had outgrown memory, the catch-up re-ran it every hour, and systemd's
   default `OOMPolicy=stop` turned each child OOM into a full orchestrator stop.

**The fixes, none of which changes the observed population.** Snapshot rounds now fetch market
objects about a hundred per request (`/markets?tickers=`), verified field by field against the
per-market endpoint on the live API — same markets, same fields, same token bucket, so guardrail 8
is untouched and the change is one of cost, not of what is collected. Any ticker a bulk response
omits is fetched singly as before. First measurement: the liquid round went from about ten minutes
to **3 minutes 37 seconds** for 1,802 markets. The forecast pass now closes any open transaction
before each model's work, eval commits each row as written, the report is excluded from the hourly
catch-up, batch children are the kernel's preferred OOM victim, and the unit carries
`OOMPolicy=continue`.

**Standing under this plan.** Not repairable, for 9.17's and 9.26's reason: the ledger is
append-only. **2026-09-18 to 2026-09-25 inclusive is an exclusion window for any Kalshi-population
statistic**, excluded rather than down-weighted — the 56 markets that received forecasts are
whichever ones a starved round and a failing sync happened to leave fresh, a subset selected by the
defects. Snapshot history for the Kalshi tail over these days is sparse and cannot be recovered.

**Cumulative cost, stated plainly.** Kalshi has now lost **21 of the 81 days** from this plan's
confirmatory start (2026-07-06) to this addendum — 08-11..16, 08-30, 09-02..07, 09-18..25 — about a
quarter of the window, on the venue that carries most of H2's P1/P2 population.

**A correction to 9.29.** That addendum called the discovery expansion something that "adds
observations", which it does, and named the snapshot budget as the thing to watch, which was right.
What it did not do was bound the expansion by the budget. An expansion of the observed universe must
come with the collection capacity to observe it; this one did not, and the result was the opposite of
its stated direction for eight days.

**Addendum 9.31 (2026-09-25).** H1's horizon strata change from the realized horizon to the stated
horizon at forecast time, and three pre-registered rules the code had never applied are now enforced.
This changes how H1's primary statistic is stratified, so the reasons are given in full, and the old
definition is kept as a named sensitivity analysis rather than dropped.

**What H1's strata were.** §2 states H1 over "the ≥30-day horizon buckets" without defining the
horizon. The evaluation computed it as resolution time minus forecast time — the *realized* horizon.
That conditions on the outcome. A "will X happen by date" market resolves early precisely when X
happens, so the realized horizon of a YES market is systematically shorter than its stated one, and
the long realized buckets are enriched for NO. Measured on Polymarket `m0_market` rows since
2026-07-06: markets stated as >90 days out that resolved early were **87–91% YES** at prices near
0.65; the ≥30-day bucket showed price minus outcome **+0.026** under the realized definition and
**−0.009** under the stated one. The realized definition manufactures a miscalibration in the
direction H1 predicts. It also inherits operational noise: `resolved_ts` is when the lab's watcher
*recorded* an outcome, not when the venue resolved it — on Polymarket NO resolutions the recorded time
trails the end date by p50 0.8 days, p75 7.3, p90 16.2 — so bucket membership depended on the
watcher's queue position, and on its failures (~80% of watcher runs failed on write locks in the week
to 2026-09-25).

**What they are now.** The primary strata use the **stated** horizon — days from the forecast to the
market's stated end date — which is the only horizon knowable when the forecast was made and the one
M1 itself used to choose its curve. From 2026-09-25 each forecast freezes it
(`forecasts.days_to_resolution_at_ts`); older rows fall back to the market's recorded end date, a
proxy that differs only where a venue moved the date after the forecast. Rows are labelled
`<window>_hs_<bucket>`; the realized definition continues as `confirmatory_hr_<bucket>`, reported
beside the primary as a sensitivity analysis. The ambiguous `_h_` label is no longer written; its
historical rows keep their realized meaning.

**Why this is not outcome-shopping, stated because it is the obvious objection.** The measurement
that motivated the change is the *market's* calibration gap under each definition, not any model's
skill; M1's skill under the stated definition had not been computed when this addendum was written.
The argument is one of validity — a stratum must not be defined by the outcome it is used to score —
and it would stand whatever either definition showed. Both are reported.

**What the models learned from.** The active M1 curves (`m1_curves` v1, promoted 2026-07-03) were fit
on the historical bootstrap using each market's `end_date` minus the observation time — the stated
horizon — so the model in production has no train/serve skew. The lab's own refit path
(`learn/loop.py`, which would fit future challengers) used the realized horizon; it now uses the
stated one. No M1 or M1.x challenger has been promoted since July, so no live forecast was affected.

**Three rules the code had not applied, now enforced (from 2026-09-25's evaluation onward).** (1) The
confirmatory sample of §6 — forecasts made on or after 2026-07-06 — did not correspond to any
evaluated window; `confirmatory` is added beside `all_time` and `trailing_90d`, and H1's primary
statistic is its `_hs_` strata. (2) The Kalshi exclusion windows of 9.17, 9.26 and 9.30 were not
applied to any statistic; they now bind every Kalshi row, the null control included. (3) Both rules
are constants in code rather than configuration. The paper export remains the complete record and
documents which windows to apply. Evaluation rows written before 2026-09-25 apply none of this.

**How H1 will be reported, given its realized power.** H1's confirmatory stratum held ~268 event
clusters for `m1_debiased` on 2026-09-25, with a confidence sequence of roughly ±0.05 around a point
estimate of −0.003; the >90-day stratum had no resolved clusters at all, which a study of this length
cannot fix. At the projected size by the freeze the sequence will span roughly ±0.035. H1 remains the
pre-registered hypothesis with its decision rule unchanged (§3). In addition, and committed here
before the confirmatory analysis is run, the paper will report the confidence sequence at the freeze
as a **bound** on long-horizon recalibration skill — the range of effects the data rule out — since
that is the question these data can actually answer.

**Addendum 9.32 (2026-09-25).** The confidence sequence becomes a deterministic function of the
data. 9.28 recorded this defect and left it open; it is closed here, before the confirmatory analysis.

The anytime-valid CS (§3, the sole confirmatory statistic) consumes one mean paired difference per
event cluster, in order of each cluster's first resolution. That order was produced by
`np.argsort(resolved_ts)` — quicksort, which is unstable — over rows the database returns in no
defined order. Resolution timestamps have one-second resolution and the watchers record many
outcomes in the same second, so tied clusters came out in SQLite's physical row order, and the
sequence, hence the CS path and its final interval, could change after a VACUUM, a new index or a
restore from backup with no change in the data. Ties are now broken by cluster id
(`np.lexsort((cluster_id, resolved_ts))`). Resolution-time order is untouched; the estimator,
its boundary and its variance plug-in are unchanged. A test asserts that permuting the input rows
leaves the per-cluster sequence and the interval identical. Intervals computed before this date
may differ from a recomputation in their tie-breaking, and only there.

The fix deliberately does **not** add an `ORDER BY` to the shared resolved-forecast query: making
the statistic independent of row order is the property that matters, and it now holds whatever
order the rows arrive in.

**Addendum 9.33 (2026-09-25).** Polymarket's event clustering is corrected the way 9.25 corrected
Kalshi's, with a smaller effect. Declared, measured and applied the same day; it removes power.

**What was wrong.** §7 clusters by `event_id` because "the same underlying event ... is still ONE
observation of the world". On Polymarket, only negRisk events were ever linked. Every other
multi-market Gamma event — date ladders ("by March" / "by June" / "by December", whose outcomes are
nested), per-person or per-item events ("who will Trump speak to in September") — counted as that
many independent observations. The code also asserted, wrongly, that Gamma's grouping disappears
once a market closes, which is why nothing tried to repair resolved markets: checked against the
live API on 2026-09-25, a closed market's object still carries its event, and all 2,708 resolved
Polymarket markets forecast since 2026-07-06 returned one.

**Magnitude, measured before applying.** Over resolved Polymarket markets forecast since
2026-07-06, clusters fall from **1,690 to 1,355 (−19.8%)**, from 104 multi-market non-negRisk
events. In H1's confirmatory stratum — `m1_debiased`, stated horizon 30–90 days (9.31) — from
**169 to 150 (−11.2%)**. The earlier heuristic estimate of about 12% for that stratum (from
question-template matching) is confirmed by the venue's own grouping.

**The change.** The universe sync now links the legs of every multi-market Gamma event, and a
one-off backfill (`lab link-events`) links the closed markets the sync will never see again.
Over-clustering can only widen an interval; under-clustering is what overstates n, so the
direction of any error left is the safe one. Phase 16's RPS keeps its own guard — an event is
scored as a distribution only when exactly one leg resolves YES and every leg parses as a numeric
bucket — so nested ladders and per-person events do not enter it.

**Consequence, stated plainly.** With the stated horizon of 9.31, the confirmatory window of §6 and
this clustering, H1's primary stratum holds **~150 event clusters** — below the plan's 200-cluster
INSUFFICIENT threshold. That is the honest size of the primary test. It strengthens 9.31's
commitment to report H1 at the freeze as a bound on the effect as well as a test.

**Direction.** Like 9.25, this correction removes power and was found by auditing whether the study
can answer its own question. Any Polymarket interval computed before this date is narrower than it
should have been.

**Addendum 9.34 (2026-09-25).** The sports null control is drawn per venue and five times larger.
§5's null control is unchanged in purpose — near-efficient markets on which any significant
"skill" invalidates the run — and this addendum changes only its sample.

**Why it had stopped working.** The control was one seeded draw of 30 from the pooled eligible
sports markets of both venues. After Kalshi's football listings (9.26), that pool held **42,222
Kalshi markets against 952 on Polymarket**, so Polymarket's expected share of the sample was **0.66
of a market**: the flood on one venue silently emptied the other venue's control, and Polymarket's
null-control accrual effectively stopped. And 30 was too few to test anything. On 2026-09-25 the
realized control spanned ±0.067 Brier on Polymarket (162 clusters, accumulated through turnover)
and ±0.12 on Kalshi (52) — able to detect only harness bias far larger than any plausible real
effect, i.e. a placebo that could not fail.

**The change.** 150 per venue, each venue with its own seeded draw (seed `42:<venue>`), so no
venue's pool size can crowd another out and adding a venue never reshuffles an existing sample.
Cheap models only, as before: M3 and M3b forecast their own target lists, which exclude sports, so
no LLM cost is added. Expected accrual by the freeze brings each venue's null-control interval to
roughly ±0.02–0.03. Forward-only; the cohort re-draws on deployment, and historical null-control
scoring is unaffected because membership is read off the ledger.

**A correction to the audit that proposed this.** The audit of 2026-09-25 suggested strengthening
the control with a permutation test on shuffled outcomes. That is not a valid null for paired Brier
skill: with outcomes independent of both forecasts, the expected paired difference depends on the
two forecasts' marginal distributions and is not zero in general — a recalibration model that
extremizes would be expected to lose, not tie. A larger known-zero sample is the honest way to add
power to a placebo, so that is what is done.

**Addendum 9.35 (2026-09-29).** A forecast enters any statistic only once its market's stated end
date is seven days past. This changes which resolved forecasts every statistic is computed on, H1's
primary one included, so the reasons are given in full, and the previous rule is kept as a named
sensitivity analysis.

**What was still wrong after 9.31.** 9.31 moved H1's strata from the realized horizon to the stated
one, because a "will X happen by date" market resolves early precisely when X happens. That fixed how
a stratum is *defined*. It did not fix which forecasts are *in* it: every statistic was computed over
"everything resolved by tonight", and a market still inside its stated window is resolved by tonight
only if it went YES — its NO siblings, which resolve on the date, are not in yet. Measured on
2026-09-28 16:00 UTC over Polymarket `m0_market` rows in the confirmatory window (market-side
quantities only, as in 9.31): the stated ≥30-day stratum held **193 event clusters, 53.8% YES, price
minus outcome −0.031**; the **45 clusters whose stated date had not yet arrived were 79% YES
(−0.196)**; under the rule below, which also defers 9 clusters whose date passed less than seven
days earlier, **145 clusters remain, 42.0% YES, +0.047**. The stated >90-day stratum consisted of
nothing but such markets (37–38 clusters, 79–80% YES, −0.21 depending on the hour measured).
*(Corrected the same day, before any result was read: the first version of this sentence gave "50
clusters ... 80% YES", subtracting two counts taken at different hours and quoting the >90-day
rate; the figures above come from one query at one reference time.)* Pooled over all Polymarket horizons, 7.3% of resolved rows
were early resolutions of markets whose date had not come (81% YES). Kalshi carried none: every
resolved Kalshi market in the sample had passed its stated close.

**The rule.** A forecast is scoreable once its **stated end date plus seven days** has passed. The
stated end date is the forecast time plus the horizon frozen in the row
(`forecasts.days_to_resolution_at_ts`, from 2026-09-25), else the market's recorded end date — the
same proxy 9.31 uses. A row with no stated end date does not enter at all: it cannot be censored, and
an open-ended market's resolution time is outcome-driven by construction (21 of 13,450 confirmatory
Polymarket rows). The anytime-valid confidence sequence consumes clusters in **entry order** — the
later of the recorded resolution and the stated end plus seven days — so each night's sequence
extends the previous one instead of inserting observations into its past (it previously used
resolution order, which for early resolutions is itself outcome-dependent).

**Why seven days.** It is set by the recording lag, measured on the same sample: of Polymarket
markets forecast in the confirmatory window, the share with a recorded outcome was 79.5% 0–3 days
after the stated date, 97.0% at 3–7 days and 95.7–98.7% thereafter (about 2% never resolve in the
ledger), and the lag is the same for both outcomes (median 1.3 days for YES and for NO). The YES
share among recorded outcomes is 51% at 0–3 days — the transient where early YES resolutions are
all in and on-date NO ones are still arriving — and 38–41% from the first week on. Kalshi records
faster (median 0.3 days), so seven days costs it only a week of recency.

**Scope.** Every row `lab eval` writes — all windows, the `_hs_`/`_hr_` strata, the null control,
every robustness check — and the report's MDE, which now also applies the Kalshi exclusion windows it
had omitted. The learning loop reads the same censored sample: `m1_resolved_rows` (the walk-forward
holdout promotions and rollbacks are decided on), `m3_`/`m4_`/`m7_resolved_rows`, the M4 weight fit
and the MWU replay. The wealth ledger admits rows under the rule from this date; rows appended
before it are left as written, since the table is derived and a rebuild would re-sequence every
running sum. **Not** applied to the paper export, which stays the complete record and already
carries `forecast_ts`, `days_to_resolution_at_ts` and `end_date_iso`, so a replicator applies the
rule at analysis time; nor to descriptive readers (post-mortems, the CLV validity diagnostic, the
dashboard).

**The sensitivity analysis.** `lab eval --robustness` gains `uncensored`: the full matrix under the
rule every row was scored under until today, written as `<label>_uncensored`. Both are reported.

**Why this is not outcome-shopping.** As in 9.31, the measurement that motivated the change is the
*market's* outcome rate and calibration gap in the affected subset, not any model's skill; no model's
skill under either rule was computed before this addendum was written. The argument is one of
validity — membership of a scored set must not depend on the outcome being scored — and it would
stand whatever the result.

**What it does to the confirmatory analysis.** 9.1 keeps forecasts frozen on or before 2026-12-31 in
the confirmatory set "resolving at any later date". That is unchanged: they remain in the set, and
each is scored once its stated date is seven days past the date the analysis is run. Forecasts on
markets stated to end later than that are censored, not dropped for cause, and the paper will report
how many. At today's sizes H1's stated ≥30-day stratum is **145 event clusters** (the 30–90-day
bucket) and the >90-day bucket is empty until the first markets stated more than ninety days out
from 2026-07-06 reach their dates in October. This is the same power problem 9.31 and 9.33 stated —
it strengthens the commitment to report H1 at the freeze as a bound — and the >90-day bucket's
earlier clusters were never evidence about long horizons, only about which markets happen early.

**A limitation recorded, not measured.** The historical bootstrap the active M1 curves were fit on
(`m1_curves` v1) contains the markets resolved by that dataset's end-of-2025 cut, so its long-horizon
buckets have the same inclusion structure. It has not been measured here and the curves in
production are unchanged; it is recorded as a limitation of M1's prior for the paper.

**Discontinuity.** `eval_runs` rows written after this rule was deployed (2026-09-29) apply it;
earlier rows do not, and the `_uncensored` check reproduces them.

**Addendum 9.36 (2026-09-29).** The null control's sample is drawn so that membership is a property
of each market, not of the pool it was drawn from. Purpose, size and venues are unchanged from 9.34;
this corrects how the draw is made, because the draw as implemented had stopped Kalshi's control
from running.

**What was found.** In the three days after 9.34 raised the control to 150 per venue, Kalshi's
null-control forecasts fell to **56, 7 and 2 markets a day**. The decay was older than 9.34: from
2026-09-07, the day 9.26 stopped snapshotting unsampled sports markets, Kalshi's daily count ran 28,
18, 0, 14, 14, 13, 5, 4, 0. The sample was `random.sample` over the currently eligible pool, and
that draw is a function of the pool's size and order — one market listing or settling re-deals the
whole sample. Kalshi's pool (44,947 sports markets on 2026-09-28) changes every hour, so the snapshot
round, which since 9.26 collects only sampled sports markets, and the forecast pass minutes to hours
later drew different samples, and the forecast pass found its own sample's prices stale. 9.26 stated
that on Kalshi "the sampling frame after the change is the sampling frame before it"; that held for
the frame and not for the draw. Polymarket, which snapshots every sports market, was spared the
staleness, but its cohort was re-dealt daily, so a sampled market was forecast on scattered days
rather than followed.

**The change.** Each venue's sample is the 150 eligible markets with the smallest
`sha256("<seed>:<venue>:<condition_id>")` (seed 42, as before). That is a uniform random sample
without replacement from the eligible pool at any moment, and a market's rank never changes, so the
sample moves only at its margin — when a market of lower rank lists, or a member leaves the pool —
instead of being re-dealt. The Kalshi snapshot round collects a sample 25% wider than the control,
so a market entering at the margin before the forecast pass already has a price. Cheap models only;
no LLM cost; forward-only, with the cohort re-drawn once on deployment.

**What stays valid.** Null-control rows written before this date remain in the ledger and in the
control's scoring, whose membership is read off the ledger. Which markets they cover was decided by
the coincidence of two seeded draws, neither of which depends on outcomes, so they are valid placebo
observations — there are simply far fewer of them on Kalshi than 9.26 and 9.34 intended.

**Addendum 9.37 (2026-09-29).** The distributional secondary outcome (RPS, Phase 16) was computed on
an invalid set of events; every RPS value written before this date is withdrawn, and a statement in
9.33 about it is corrected. Binary Brier remains the sole primary outcome; nothing about H1–H3
changes.

**What was wrong.** An event entered RPS when its legs shared a `markets.event_id`, exactly one of
its *forecast* legs resolved YES, and every leg's question contained a number. Over `m0_market`'s
full history that admitted 847 events, and each condition failed differently:
(i) `event_id` is a clustering key, not a mutual-exclusivity guarantee — **276** of the 847 were
Kalshi events (linked for clustering in August), which include cumulative "above X" ladders whose
buckets overlap, and 18 were plain multi-market Polymarket events linked from 9.33; only a
Polymarket negRisk group is mutually exclusive by construction.
(ii) "Exactly one forecast leg won" selects on the outcome: legs priced outside the forecast bounds
are never forecast, so an event won by such a leg had no winner among its forecast legs and dropped
out, while otherwise-identical events won by a forecast leg stayed in.
(iii) **321** events had the same number in every question — categorical events whose questions
share a year — and were scored as ordered buckets in arbitrary order.
Separately, the RPS on each `eval_runs` row was recomputed from all of the model's resolved
forecasts, ignoring the row's own venue, window, exclusions and horizon stratum.

**The correction to 9.33.** 9.33 stated that RPS "keeps its own guard ... so nested ladders and
per-person events do not enter it". That was not checked and is false: a ladder in which exactly one
threshold was crossed passes that guard, as do per-person events with a shared year.

**The rule from this date.** An RPS observation is a Polymarket negRisk event whose every leg (every
leg the event had at forecast time) was forecast in the same pass, whose legs' questions yield
distinct numbers, and which has exactly one winning leg; it is scored on its latest complete pass.
Completeness is decided before the outcome is known, which removes (ii). Events are assembled from
exactly the rows the row's Brier statistic uses, so RPS inherits its venue, category, window,
exclusions and the censoring of 9.35.

**What it leaves.** Under this rule, `m0_market`'s whole history holds **22** qualifying events —
fewer than the report's 20-event floor for any single category. RPS will very likely be reported as
insufficient data at the freeze, and the paper will say so rather than cite the withdrawn values,
which remain in `eval_runs` as written.

**Addendum 9.38 (2026-09-29).** Two forecast-writing rules brought into line with what this plan and
the brief already state. Neither changes a hypothesis, a statistic or the population; both are
disclosed because they changed which rows exist.

**(a) M3's evidence is bounded by the row's own timestamp.** Guardrail 11 requires every evidence
item's `published_ts` to precede the forecast timestamp. The pass freezes one timestamp for every
row it writes, but M3 retrieves news minutes into the pass (median 7, maximum 29 minutes after the
frozen time) and bounded evidence at that later moment. Across all 6,956 M3 rows with evidence,
**6 rows carried one item each published after the row's timestamp** — by 14 seconds to 12
minutes: forecast ids 651980, 1015211, 1252168, 1290364, 1363154 and 1408752, all
`m3_evidence@deepseek`. `m3b_direct` reads the same dossier's headlines, so its rows on those
market-days saw the same articles. The rows remain in the append-only ledger. From this date the
pass passes its frozen timestamp to M3, articles dated after it are dropped before the LLM sees
them, and each dossier records the retrieval time and how many articles were dropped.

**(b) "Once per market per day" is a calendar rule.** It was implemented as "at least 24 hours
since the last forecast", which on a fixed 02:00 cron costs a whole day whenever a pass runs late:
after the OOM-killed pass of 2026-09-25 was re-run at 03:14, the 02:00 pass on 2026-09-26 found
those markets 22.8 hours old and did not forecast them — **583 Polymarket markets** went without a
forecast from any model that day (855 distinct markets against ~1,500). A market is now due when
the pass falls on a later UTC day than its last forecast, subject to the same six-hour minimum
spacing the price-move trigger uses (9.5), so a late-evening catch-up and the next morning's pass
still cannot both write. Normal operation is unchanged.

**Addendum 9.39 (2026-09-30).** A one-day loss of most of Kalshi's liquid tier, disclosed; no
exclusion window. Kalshi's liquid snapshot round fetched a full order-book ladder for every liquid
market, one request each; as the tier grew to 2,516 snapshotted markets the round took 5m20s against
its 5-minute interval, APScheduler skipped every second firing, and each snapshot is stamped with its
round's start rounded down to the interval. At the 02:00 freeze on 2026-09-30 the newest complete
liquid snapshot was therefore 15m03s old — three seconds past guardrail 13's bound — for the whole
tier: 2,510 markets were skipped as stale, and Kalshi's distinct forecast markets fell from 6,669
(09-29) to 5,663, the liquid tier from 1,650 to 77. The guardrail did what it is for: no forecast was
paired against a stale price. From 2026-09-30 each liquid round fetches ladders for one market in
three, rotating, so every market's ladder is refreshed every 15 minutes while its price and
top-of-book depth still arrive every 5; the round falls to about two minutes. No price, covariate or
statistic in this plan reads the ladder, so nothing scored changes. No exclusion window is declared:
the markets lost are a whole tier, a forecast-time property rather than anything the outcome
decides; that day's tail-tier forecasts are complete; and the lost markets are forecast on the days
either side. A sensitivity analysis that drops Kalshi rows with `forecast_ts` on 2026-09-30 needs
nothing beyond the export.

**Addendum 9.40 (2026-09-30).** The confirmatory analysis is computed as of **2027-01-31 00:00 UTC**,
fixed here before any confirmatory result has been read; and a statement in 9.33 about H1's size is
corrected.

**Why a date has to be fixed.** 9.1 says the primary analyses "will be executed once, after the
freeze" and names no date. Under 9.35 a forecast is scored only once its market's stated end date is
seven days past the moment of analysis, so the date decides which long-horizon forecasts can be
scored at all, and left open it would be a choice available after the data are in. Measured on
2026-09-30 over Polymarket `m1_debiased` forecasts frozen since 2026-07-06: **1,640 event clusters**
already carry a forecast made thirty or more days before their market's stated end date. The number
whose stated end date would be at least seven days before the analysis is **905** for an analysis on
2026-12-31, **1,407** on 2027-01-15, **1,433** on 2027-01-31, 1,458 on 2027-02-28 and 1,473 on
2027-03-31. The jump in January is one block: 436 clusters state an end date in January 2027, most
of them "by the end of 2026" markets that close on 1 January.

**The date, and why this one.** 2027-01-31 takes in that block with the seven-day lag and about two
further weeks for outcomes to be recorded; waiting two more months would add about forty clusters and
delay the analysis by as much. The choice uses only the distribution of stated end dates, which is
known when a forecast is made; no outcome, and no model's skill, was computed for it.

**What "as of" means.** The confirmatory statistics are computed with `lab eval --as-of
2027-01-31T00:00:00+00:00` (the constant `CONFIRMATORY_AS_OF` in `lab.eval.run`), and the
pre-registered robustness checks with the same flag: censoring at that instant, only outcomes the lab
had recorded by it, nothing frozen after the freeze in the confirmatory window. Rows are written
under an `_asof_20270131` suffix beside the nightly ones, and recomputing them later gives the same
result. The weekly paper export of that day (a Sunday) is the replication dataset; a replicator
applies `resolved_ts <= 2027-01-31T00:00:00Z` together with the rules of 9.35.

**A bound the code did not enforce.** The confirmatory window had no upper bound in code: from
January every nightly "confirmatory" row would have included forecasts frozen after the freeze, which
9.1 makes exploratory. It now ends at 2026-12-31 23:59:59 UTC.

**Correction to 9.33 (and to the brief's v2.16 summary).** 9.33 said that H1's primary stratum
"holds ~150 event clusters — below the plan's 200-cluster INSUFFICIENT threshold. That is the honest
size of the primary test." It was not. About 150 was the number scoreable on that day; the test is
computed at the analysis date, when most long-horizon markets now in the ledger will have reached
their stated ends. From forecasts already made, H1's stratum at 2027-01-31 is projected at about
**1,430 clusters** — a lower bound on what is forecast, since forecasts continue to the freeze, and
an upper bound on what is scored, since some markets will not resolve or will be disputed. Scaling the
sequence measured on 2026-09-25 (about ±0.05 at 268 clusters) by the square root of the cluster
counts gives roughly ±0.02 at that size, against the ±0.035 9.31 projected — a rough projection,
but enough to say H1 is a test with real power rather than only a bound. 9.31's commitment to also report the sequence as a bound
on the effect stands; it costs nothing.

**Addendum 9.41 (2026-09-30).** H2's "net of costs" gains a secondary statistic computed on every
scored forecast, because the proxy §2 named for it will not have data. Registered before any value
of it has been computed.

**Why.** §2 defines H2's cost adjustment through the shadow portfolio (§8): "the shadow portfolio's
existing simulated fill/slippage model is the net-of-cost proxy". By 2026-09-30 that portfolio had
opened 20 trades since July and closed 6. Its entry filter — an M4 edge of at least 0.05, a spread
of at most 0.03, $500 of depth — almost never fires, so H2's net-of-cost question would reach the
analysis with nothing to answer it, as 9.7 already anticipated. The shadow portfolio stays as §2
defines it and is reported at whatever tier its trades earn.

**The statistic.** For every forecast H2 is about — `m1_debiased`, `m1_hier@polymarket`,
`m1_hier@kalshi` and `m5_nowcast`, in the P1/P2 categories `economics` and `weather` — take the bet
§8 would take on the model's side and price it as a taker pays: the touch (the forecast's recorded
mid plus half its recorded spread; all 294,551 such forecasts made since 2026-07-06 carry a spread)
marked up by the venue's taker fee in force that day under the versioned `data/fee_schedule.yaml`.
Size it as §8 sizes a trade — 0.2 × Kelly on that cost-inclusive price, capped at 5% of bankroll —
hold it to resolution, and score the log of the bankroll multiple. When the edge does not survive
the costs no bet is placed and the forecast scores exactly zero, so the market itself scores zero
and so does any model that merely agrees with it. The statistic is the mean over event clusters,
computed on exactly the rows the primary Brier statistic uses (the windows, the exclusions of
9.17/9.26/9.30, the censoring of 9.35, the analysis instant of 9.40), with the same anytime-valid
confidence sequence in the same entry order. It is written on every `eval_runs` row (`net_growth`,
its sequence, and the share of forecasts that placed a bet) and tabulated in the report for H2's
rows.

**Decision rule (secondary).** H2's net-of-cost claim is supported for a model, venue and category
when this statistic's confidence sequence at the 9.40 instant lies wholly above zero, in addition to
H2's Brier-skill leg. Both legs and the shadow portfolio are reported side by side; neither
replaces the other. As with the Brier statistics, a sequence wholly above zero on the sports null
control would indicate a harness problem rather than an edge.

**What it leaves out**, stated so it cannot be read as more than it is: slippage beyond the touch (it
prices the first unit of the bet at the quoted price; §8's depth haircut needs a dollar bankroll,
which a per-forecast statistic does not have), exposure caps across a category, and compounding —
each forecast's bet is scored on its own. It is therefore an upper bound on what a real taker could
have achieved, and a negative or zero result is the more informative outcome.

**What was seen before this was written.** No value of this statistic had been computed. The restore
drill earlier the same day computed the pooled Brier statistics of three models as of 2026-09-26 to
check the backup reproduced them; those are the same numbers the nightly evaluation already
publishes, they are not this statistic, and they were not broken down by category.

**Addendum 9.42 (2026-10-09).** Polymarket's null control becomes the whole eligible pool. Its
purpose is unchanged (§5, 9.34); this changes Polymarket's sample size and nothing else. Kalshi's
stays at 150.

**Why.** 9.34 projected that 150 markets per venue would bring each venue's control to roughly
±0.02–0.03 by the freeze. On Polymarket that projection assumed the sampled markets would be
forecast, and most of them are not. On 2026-10-09 at about 15:50 UTC, of the 150 sampled Polymarket
markets, **38** had a price the forecast pass accepts: 47 were stale, 32 had no snapshot in two
days, 23 were priced outside (0.05, 0.95) and 10 were past their end date. Sports books close while
a game is played and while a market waits for its result, so on any given day much of the pool has
no usable price. Since 9.34 took effect the control had added **8** scoreable Polymarket clusters
(66 in all since 2026-07-06; Kalshi 49 and 105). At that rate it would reach about **175** at the 9.40
instant, under §7's 200-cluster floor, on the venue H1 is about.

**The change.** From the forecast pass of 2026-10-10, Polymarket's sample size is 1,000. That is
above the whole pool, which held **719** open sports markets in the snapshotted tiers on 2026-10-09,
so the control is every eligible Polymarket sports market. If the pool ever outgrows it, 9.36's
ranking decides which 1,000. Measured the same afternoon, **164** of the 719 had an accepted price.
35 of those end within 30 days, against 9 in the old sample, so the daily cohort is about four
times larger, which projects to roughly **500** scoreable clusters at the 9.40 instant. That
projection comes from one afternoon's prices and is stated as such.

It remains cheap models only. Every Polymarket sports market is already snapshotted (9.26 left
Polymarket's rounds unfiltered), so no requests are added. It adds roughly 600 forecast rows a day.

**What follows from 9.23.** The predicate 9.23 applies to M6 and M7 admits a sports market when it is
in the sample. With the whole pool in the sample, M6 and M7 now write on every Polymarket sports
market they structurally cover, including sports pairs a human confirmed. 9.23's principle was that
no model and no person decides the control's membership, and it still holds: membership is now
simply everything eligible. M6's and M7's rows within it are their structural scope, as they are
everywhere else, and each model's null-control row is scored separately.

**What stays valid.** Forward-only. Null-control rows written before this date remain valid placebo
observations, because their membership came from seeded draws that do not depend on outcomes.
Scoring reads membership off the ledger (9.34), so the control extends without being re-drawn.
Kalshi is unchanged at 150 and projects to roughly 850 scoreable clusters at the 9.40 instant.

**What was seen before this was written.** Only counts were looked at:
- how many sampled markets had an accepted price, and why the rest did not;
- the size of the pool;
- the number of resolved, scoreable null-control clusters per venue.

No null-control skill estimate, Brier value or confidence sequence was consulted.

**Addendum 9.43 (2026-10-11).** Polymarket's tail tier was skipped as stale at the 02:00 forecast
pass on 2026-10-10 and 2026-10-11. This records the loss, its cause and the fix. No exclusion window
is declared, for the reason 9.39 gave.

**What happened.** A tail snapshot row is labelled with the hour its round started in, and guardrail
13 measures a snapshot's age from that label. The Polymarket tail round runs once an hour and takes
about ten minutes. Its minute within the hour was whatever minute the collector process had last
started at. A restart at 15:58 on 2026-10-09, made to deploy a change, put the round at :58. At the
02:00 pass on 10-10 and 10-11 a round was still running (01:58–02:08 and 01:58–02:07), so the newest
complete round carried the 00:00 label. By guardrail 13's clock that was 120 minutes against a
90-minute bound; in fact it was about 62.

The pass skipped **1,281** and **1,286** markets as stale. Polymarket's non-sports daily coverage
fell from 1,346 markets on 10-09 to **619** on 10-10 and **636** on 10-11. 9.39 recorded the same
mechanism for Kalshi's liquid tier.

The 896 markets skipped as stale at the 10-09 pass are not attributed here: that night's round
finished before the pass read, and most of those markets were forecast by the automatic catch-up
pass at 06:06 the same day.

**The fix.** From 04:59 UTC on 2026-10-11 the Polymarket tail round is anchored at five minutes past
each hour, whenever the process started. With rounds of about ten minutes, the newest complete round
is never labelled more than about 75 minutes back. The same day, after the 05:05 round, a single
catch-up pass at 05:13 UTC skipped 38 markets as stale, against 1,286 that night. It forecast
1,029 markets that had not yet been forecast on 10-11 (4,134 rows), under the ordinary
calendar-day rule (9.38) and as the automatic catch-up after a restart does. 10-10 cannot be
recovered.

**A second finding from that pass.** The core models respect the calendar-day rule. M6 and M7
do not: their write paths have no due check, so any second pass in a day writes them again. The
catch-up wrote second same-day forecasts for **179** markets under M7 and **37** under M6. The
automatic catch-up passes after restarts did the same on 10-07 (M7 49, M6 30) and 10-09 (M7 49,
M6 43), so the defect predates this addendum. These rows are individually valid, each with its
own timestamp and its own paired price. 9.5's `dedup_daily` robustness check, the first forecast
per market, model and UTC day, already removes them, and it is reported beside the primary
statistics.

**Standing under this plan.** Whether a market was skipped depended on its tier and on the clock, not
on any outcome. The forecasts that were written are valid and stay in every statistic. As in 9.39,
no exclusion window is declared. On 10-10 the Polymarket tail markets are simply absent, which costs
observations rather than validity. On 10-11 they were forecast about three hours later than the rest
of the venue. Nothing in this addendum rests on any outcome or skill estimate.

**Addendum 9.44 (2026-10-11).** M6 and M7 now follow the calendar-day rule, and M6 computes
coherence only over events whose every open leg is freshly priced. Both changes are forward-only,
from the forecast pass of 2026-10-12. None of H1–H3 rests on M6. H3's model is M7, which changes
only in cadence.

**Cadence.** 9.38 made "once a day" a calendar rule for the forecast pass. M6 and M7 write through
their own paths, which had no due check, so a second pass on the same day wrote them again. That
happened after the automatic catch-up passes of 10-07 and 10-09 (M7 on 49 and 49 markets, M6 on 30
and 43) and after the manual pass of 10-11 that 9.43 records (179 and 37). Both models now apply the
same rule as every other model. The rows already written stay in the ledger, and 9.5's
`dedup_daily` check covers them.

**M6's prices.** M6 summed each negRisk event's YES prices from the latest snapshot of each leg in
the last two days. It applied no freshness bound, and it left out any leg it had no price for. A
missing leg lowers the sum by that leg's own probability. M6 read the shortfall as incoherence and
corrected it by raising every remaining leg.

Measured on 2026-10-11 over the 38 negRisk events in Gamma's top 100 by volume:
- **Old rule.** 33 events were scanned, and **25 of them left at least one open leg out of the sum**.
  **14** were flagged incoherent, with **51** corrections.
- **New rule.** Every open leg must be priced within guardrail 13's bound for its tier. Closed legs
  are left out, because they cannot win. Any other gap skips the event. Under this rule **7** events
  are scanned, and **none** is incoherent.

M6 also now pairs each row against the price its coherent value was computed from, rather than a
later re-read of the archive, as 9.18 made M4 do.

**What this means for M6's record.** M6's forecasts before this date came mostly from incomplete
sums. Their corrections were driven by legs that had no price, or only a stale one, and not by
incoherence among prices that existed. They stay in the ledger and in M6's statistics, and those
statistics should be read with this caveat. M4 pools M6 on the markets M6 wrote, so M4's record
carries a small share of the same effect. No pre-registered hypothesis depends on M6.

**What was seen before this was written.** Only counts were looked at: the events scanned, flagged
and corrected under each rule, and the same-day duplicates. No skill statistic of M6, M7 or M4 was
consulted.

**Addendum 9.45 (2026-10-14).** Until the 9.40 analysis instant (2027-01-31), the monthly learning
loop is applied only to models that no hypothesis rests on. It is first applied today, to
`m2_baserates`, `m4_weights` and `m3_params`.

**Why.** `CLAUDE.md` §6 has `lab learn` propose and a human apply, and nothing had been applied
since 2026-08-02: the runs of 09-01 and 10-01 were dry runs. That leaves two aims pulling against
each other.
- Learning exists to improve the forecasts.
- §6 of this plan rests the confirmatory claims for H1 and H2 on "already-fit, already-frozen" model
  versions, and starts each new version's track record at its own `registered_ts`.

A new version of a hypothesis model therefore restarts that model's confirmatory record weeks
before the analysis. The models carrying hypotheses are `m1_curves` and `m1_hier_curves` (H1, H2),
`m5_macro_sd` (H2) and M7's extremization (H3). They stay at their current versions until the
analysis instant.

The dry run of 2026-10-14 would not have changed most of them in any case:
- `m1_curves` and `m1_hier_curves` failed their own promotion gate, with the challenger-vs-champion
  sequence covering zero.
- `m4_extremization`'s interval covered zero.
- `m7_extremization` had too little data.

The one hypothesis model held back by this rule rather than by its gate is `m5_macro_sd`, which
promotes without a gate.

**What is applied.**
- `m2_baserates`: M2's category base rates.
- `m4_weights`: the ensemble's weights.
- `m3_params`: the M3 aggregator's first fit, k = 0.08, τ = 3 days, cap 1.2, walk-forward on 770
  resolved runs.

None of M2, M3 or M4 carries a hypothesis. Forecasts from the pass of 2026-10-15 use the new
versions, and each version's record starts at its own `registered_ts` (§6, guardrail 18). M4's
series and the shadow portfolio, which trades on M4, therefore change at that date. Their P&L and
skill should not be read across it unmarked. The rollback circuit breaker still watches the applied
keys. Post-mortems, which cost LLM budget, are left to a full `--apply`.

**How.** `lab learn --apply --only <keys>` writes only the named keys and leaves everything else a
dry run. Any further application before 2027-01-31 uses the same three keys or a subset of them.

**What was seen before this was written.** The dry run prints each challenger's comparison with its
champion on the holdout the gate uses. Those comparisons are between versions of one model, not
skill against the market, and the rule above follows from which models carry hypotheses, not from
those numbers. No market-skill statistic was consulted.

**Addendum 9.46 (2026-10-14).** The monthly learning run applies 9.45's three keys on its own.
`CLAUDE.md` §6 has a human apply each cycle. From 2026-11-01 the scheduled run (`lab-learn.timer`,
the 1st at 08:30 UTC) is `lab learn --apply --only m2_baserates,m4_weights,m3_params`. That is the
set 9.45 applied by hand: the models no hypothesis rests on.

**What does not change.**
- The run still computes and logs every model's proposed refit, the frozen ones included. Each cycle
  therefore stays reviewable after the fact, in the service's journal.
- The rollback circuit breaker still watches every applied key.
- `m3_params` now has an incumbent, so its later refits pass the CI gate like any challenger.
  `m2_baserates` and `m4_weights` promote without a gate, as §6 has always had them.
- `lab learn` on the command line still defaults to a dry run.

**The guard.** Before the 9.40 analysis instant the CLI refuses `--only` for `m1_curves`,
`m1_hier_curves`, `m5_macro_sd` and `m7_extremization`, the models H1–H3 rest on. Neither a
mistyped key list nor a hurried manual run can restart a hypothesis's confirmatory record.

**What it touches.** H1–H3's statistics are untouched. M2 and M3 are members of M4, so each monthly
application moves M4's forecasts, and with them the shadow portfolio that 9.41 reports beside H2
(outside H2's decision rule). Every application has a `registered_ts` in `model_versions`, so each
of those breaks is dated, and their series should be read with those dates marked.

**Addendum 9.47 (2026-10-18).** Kalshi's liquid tier was skipped as stale at the 02:00 forecast pass
on 2026-10-18 and was recovered the same morning. This records the loss, its cause, the fix and the
recovery. No exclusion window is declared, for the reason 9.39 and 9.43 gave.

**What happened.** A Kalshi liquid snapshot row is labelled with the 5-minute bucket its round
started in, and guardrail 13 allows 15 minutes from that label. The round takes 200-330 seconds
against its 300-second interval, so about one firing in four is skipped while the previous round is
still running; this was the same before and after the 2026-10-17 changes (median 202-227 s on
10-14..10-18). The round's phase was the second the collector process had last started at. A restart
at 18:18:35 on 2026-10-17, made to deploy a memory fix, put the rounds at :x3:35 and :x8:35. Before
the 02:00 pass the 01:53:35 firing was skipped and the 01:58:35 round was still running, so the
newest complete bucket was 01:45: 15.2 minutes old against a 15-minute bound.

The pass skipped **4,624** markets as stale (30-145 on the nights of 10-15..10-17). Kalshi's liquid
tier received forecasts on **68** markets, against 3,247 on 10-17. Every other venue and tier was
within its usual range.

**The fix.** From 05:27 UTC on 2026-10-18 the Kalshi liquid round starts five seconds past each
5-minute boundary, whatever second the process started at, as 9.43 did for the Polymarket tail.
At 02:00 the newest complete bucket is then 01:50, ten minutes old, unless two rounds in a row
overrun. A shorter round would widen that margin, but it changes what is collected (the order-book
ladder rotation 9.39 set) and is not taken here.

**The recovery.** A single pass at 05:38 UTC, after the nightly bundle had finished, skipped 21
markets as stale. It forecast the **3,466** markets that had not yet been forecast on 10-18
(13,921 rows; 3,186 of the markets in Kalshi's liquid tier), under the ordinary calendar-day rule
(9.38), as the 10-11 recovery in 9.43 did. Kalshi's liquid tier finished the day with 3,267 markets
forecast, against 3,265 on 10-17. Those forecasts carry timestamps of 05:38-07:22 rather than 02:00.

**A layout change in the same deployment, disclosed for readers of the raw snapshots.** From 18:18
UTC on 2026-10-17 each date partition is written as one file per UTC hour of the row's bucket
(`date=YYYY-MM-DD/snapshots-HH.parquet`) instead of one `snapshots.parquet` per day; that day's
earlier rows stay in its `snapshots.parquet`. Rows, columns and the (ts, condition_id) deduplication
are unchanged, and §5's layout was always `date=YYYY-MM-DD/*.parquet`. A reader that opens
`snapshots.parquet` by name sees no row written after that moment.

**Standing under this plan.** Whether a market was skipped depended on its tier and on the clock, not
on any outcome. The forecasts that were written are valid and stay in every statistic, and the
recovered ones are ordinary forecasts made about four hours later than the rest of the night's. As
in 9.39 and 9.43, no exclusion window is declared. Nothing in this addendum rests on any outcome or
skill estimate.

**Addendum 9.48 (2026-12-08).** From 2026-10-19 to 2026-12-08 the nightly bundle (forecast, then
eval) did not once complete on schedule, and on twelve days in November no forecast was written at
all. This records the loss, its causes, two rule changes made while fixing it, and a 13-hour loss of
Kalshi snapshots on 2026-12-08. No exclusion window is declared, for the reason 9.39, 9.43 and 9.47
gave.

**What was lost.** No forecast from any model on 2026-11-06, 11-08, 11-09, 11-11, 11-12 and
11-14..11-20. On the other days of the period the forecast step ran from the hourly catch-up rather
than at 02:00, often more than once a UTC day, and some of those runs were killed partway and
completed by a later run the same day. Forecasts therefore carry timestamps across the day rather
than at 02:00. Distinct markets forecast by `m0_market` per day were 12,500-13,856 on Kalshi and
1,494-1,671 on Polymarket from 10-19 to 11-03, and 8,933-10,193 and 1,211-1,757 from 11-04 to
12-07. The lower Kalshi level from 11-04 is not a partial-pass artifact: the 12-08 pass, which
completed and was recorded as complete, forecast 8,284 Kalshi markets. The ledger alone cannot
show whether every earlier day's runs together reached every eligible market. A pass walks the
eligible markets in the `markets` table's storage order, which is listing order and does not
depend on any outcome.

**Why.** The forecast and eval children were killed by the kernel for memory, at different steps on
different days: the 24-hour price-move read, the eval's per-model resolved rows, and the eval's CLV
validity check, which read the null control's snapshots for the whole archive. The forecast pass
also took 7-10 hours on some days: its due check read every earlier forecast of each market from
disk, which is slow whenever the database is not in memory, and a pass that long ran into the next
night. The coverage watchdog runs at the end of
the forecast step, so a step killed before its end raised nothing. Each cause was fixed and deployed
by 2026-12-08 16:33 UTC; the 12-08 bundle completed (forecast 03:24-03:37, eval to 08:34). None of
these fixes changes which forecasts are written or how a statistic is computed: the rows read, their
order and every result are the same. Two operational changes go with them and change no row: the
orchestrator's swap allowance was raised, and a covering index was added for the due check (schema
18). A new hourly check raises a data-health alarm when no bundle has completed for 30 hours, which
turns the collector's heartbeat into a `/fail` carrying the reason (§12 carve-out).

**Rule change 1: a catch-up retries eval alone once the forecast step has succeeded that UTC day**
(from 2026-12-08 16:33 UTC). Until then a catch-up after a failed eval re-ran the forecast step too.
This is the mechanism 9.5 recorded. Under the calendar-day rule (9.38) that second pass wrote
forecasts for markets not yet forecast that day, and price-move forecasts for markets whose 24-hour
move exceeded 0.10. How many such rows a day
received therefore depended on how many times that day's eval had failed. Now a day gets the same
passes whether eval fails or not: markets that become eligible after the day's successful pass wait
for the next day's pass, as they always did on a night with no failure. This is the shape the
forecast cadence of §6 describes. The rows such re-runs added on earlier days stay in the ledger and
in every statistic; 9.5's `dedup_daily` check, the first forecast per market, model and UTC day, is
unaffected by them.

**Rule change 2: the collector cannot keep its database connection inside a failed transaction**
(from 2026-12-08 16:33 UTC). From 03:24 to 16:32 UTC on 2026-12-08 every write by the collector
failed. A write that failed with "database is locked" left the collector's connection inside an open
transaction. The next read pinned a database snapshot in it, and after the next commit by another
process every later write on that connection failed too. Two consequences matter for this plan.
First, every Kalshi liquid and tail snapshot round that saw a closed market (146 liquid, 27 tail)
failed before writing its snapshots. Kalshi's archive for those hours holds about 5,900 rows an hour,
from the matched-pair job, which was unaffected, against about 83,000 on 12-07. These snapshots
cannot be recovered. Second, Kalshi universe syncs and resolution recording made in those hours were
lost, so outcomes that settled then were recorded after 16:33. That delays `resolved_ts`, which is
the lab's recording time; `venue_resolved_ts` is unaffected, and censoring (9.35) reads the stated
end date, not either. The 12-08 pass read its prices at 03:24:27, 23 seconds before the first
failed round, and H3's matched-pair series is complete. Phase 17's gap rule does not register this
loss: it counts a bucket as covered when any market of the tier has a row, and the matched-pair legs
kept theirs. The CLV drift statistic is exploratory (§7), and no correction is made to it. The
collector now ends any transaction a job leaves open, and a Kalshi round writes its snapshots before
its closure flags.

**Standing under this plan.** Whether a forecast was written or a snapshot was kept depended on
memory, the clock and database locks, not on any outcome. The forecasts that were written are valid
and stay in every statistic. As in 9.39, 9.43 and 9.47, no exclusion window is declared. Nothing in
this addendum rests on any outcome or skill estimate.

**Addendum 9.49 (2026-12-09).** Five confirmed cross-venue pairs were not cross-venue: both sides
were the same Kalshi market, or two different Kalshi markets. They were withdrawn from `confirmed`
on 2026-12-09. This records how they got there, what they wrote, and how they are treated.

**Cause.** M7's LLM match proposer (§6) chose "our" side from the `markets` table with no venue
filter. Since Phase 10 that table holds Kalshi as well, so the proposer offered Kalshi's own liquid
markets and matched them against Kalshi. Every proposal is confirmed by a human, and these five were
confirmed between 2026-09-07 and 2026-10-09 among several hundred genuine pairs. Nine more were still
pending on 2026-12-09 and were rejected. The proposer has selected Polymarket markets only since
2026-12-09 (473c2c0). Pairs proposed through pmxt were never affected: their Polymarket side comes
from Polymarket itself.

**The five pairs.** Three matched a market to itself: `KXOSCARPIC-27-ODY` (The Odyssey, Best
Picture), `KXLARGECUT-26` (a Fed cut larger than 25 bp in 2026) and `KXHURCAT-26EDOUARD-T1`. Two
matched different questions: `KXHIGHAUS-26SEP13-B99.5` with the same bucket on 2026-09-14, and
`KXHURCAT-26FAY-T1` (Fay reaches Category 1) with `KXHURRICANENAMES-26DEC01ATL-FAY` (a storm named
Fay). They wrote **174** `m7_crossvenue` rows on Kalshi markets, 0.8% of all M7 rows: 80, 74, 15, 5
and 0 respectively. On a self-matched market M7's forecast is that market's own price, so its paired
skill is zero up to timing; on the two mismatched markets it is another question's price.

**What changes.** M7 writes no forecast on these markets from 2026-12-09, and they are no longer in
the confirmed pair set that H3 and the matched-pair collection read. Their high-frequency snapshot
history stays in the archive. The `event_id` of all seven markets involved is the venue's own event
grouping, which the Kalshi sync re-derives, so no event clustering was affected.

**Standing under this plan.** The 174 rows stay in the append-only ledger and in every statistic;
no exclusion is declared. All of them are on Kalshi markets. Every statistic is computed per venue
against that venue's own price (§7), and H3 is stated over Polymarket's price, so H3's Polymarket
cells contain none of these rows. They enter only M7's Kalshi cells, where the self-matched rows
pull skill toward zero and the mismatched ones add noise. The error was in which markets were
paired, not in any outcome. Nothing in this addendum rests on any outcome or skill estimate.

**Addendum 9.50 (2026-12-24).** The fee schedule behind H2's net-of-cost statistic (9.41) was out
of date for Polymarket and is corrected before the freeze.

**What was wrong.** `data/fee_schedule.yaml` held the rates fetched on 2026-07-09. The venue has
changed them twice since. Its changelog gives both: the sports rate rose from 0.03 to 0.05 at
midnight UTC on 2026-07-10, and at 23:59 UTC on 2026-11-20 every category moved to 0.01 or 0.05,
with geopolitics still free. Economics, weather, culture and non-election politics are at 0.01;
elections, sports, tech, finance and the general category are at 0.05. The fee formula is unchanged.

**What changes.** Dated entries were added for both changes; earlier entries stay. `net_growth`
prices each forecast at the rate in force when it was made, so Polymarket forecasts from 2026-11-21
in economics and weather, the P1 and P2 categories H2 is stated over, are charged 0.01 instead of
0.05. **This lowers their cost and so works in H2's favour.** Sports, the null control, is charged
more from 2026-07-10. Kalshi's entries were checked the same day and stand at 0.07.

**Assumptions.** This taxonomy has one `politics` category where the venue has two. It is charged
0.05, the elections rate: 59 of 60 tracked politics markets sampled on 2026-12-24 carried it. Other
politics markets are overcharged, never undercharged. Within economics and weather a few markets
carry the general 0.05 (5 of 60 and 1 of 55 sampled) and are undercharged. Kalshi's entry begins on
2026-07-07, so forecasts of 2026-07-06, the first confirmatory day, are priced without a fee there.

**Standing under this plan.** The rule of 9.41, touch plus the venue's fee, is unchanged; this
supplies the fee the venue actually charged. Rows of `eval_runs` written earlier keep the values
computed at the old rates, and the confirmatory analysis (9.40) recomputes every value from the
ledger. The error was found by reading the venue's changelog. No value of `net_growth` was looked at
before or while making this correction.

**Addendum 9.51 (2026-12-24).** Two groups of settled markets had no recorded outcome.

**Disputed Polymarket markets.** The watcher read finality out of Gamma's `umaResolutionStatuses`,
which is a history and does not gain a "resolved" entry when a disputed market settles; the current
state is a separate field. A market that had ever been disputed therefore usually stayed without an
outcome. On 2026-12-24, 52 markets this lab had forecast were final at 0 or 1 on Gamma and had none
here. They are now recorded, with `disputed = 1`. Every primary and secondary statistic excludes
disputed markets (§5), so **none of them changes**. What changes is the check of 9.2(b), which
re-runs them with disputed markets included: it had 30 disputed resolutions in all to work with, and
could have shown no effect only because the disputed markets were missing.

**Markets settled at a fraction.** Kalshi settles a voided market at a fair value, and Polymarket
settles some 50-50. Neither has a YES or NO outcome, so no Brier score is defined, and this plan did
not say what happens to forecasts on them. They stay in the ledger and enter no statistic, as has
been the case throughout: `resolutions` admits only 0 and 1. From 2026-12-24 the settlement value is
kept in `markets.nonbinary_payout`, so that their number can be reported beside the results. In a
sample of 30 of the 299 Kalshi markets that had forecasts and an overdue outcome, 24 were of this
kind; on Polymarket 7 forecast markets were.

**Late outcomes.** Kalshi moves a market to a separate archive some weeks after settlement, and the
watcher had asked only the live listing. It now asks the archive as well. Outcomes recorded late
carry a late `resolved_ts`; censoring (9.35) reads the stated end date and `venue_resolved_ts` the
venue's own time, so neither depends on it.

**Standing under this plan.** Which outcomes were missing depended on a status field and on the
venue's archive, not on the direction of any forecast. No skill estimate was consulted.

**Addendum 9.52 (2026-12-26).** The confidence sequence that decides every hypothesis is scaled
wrongly, and is about twenty times wider than the data warrant for the recalibration models. The
scale is corrected here. The interval as originally coded is reported beside it. The correction does
not make H1 easy to support, and this addendum says how far from it.

**What is wrong.** `eval/anytime.py` uses the normal-mixture boundary of Howard et al. (2021),
`u(v) = sqrt((v + rho) log((v + rho) / (alpha^2 rho)))`, where `v` is the variance process: `t`
times the sample variance. Their Proposition 3(a) chooses `rho` for a target value of `v`. The code
passes it the number of clusters. The two agree only if a paired Brier difference has variance 1. In
H1's stratum its design standard deviation is about 0.012, so `rho` is about 7,000 times too large,
`v` is negligible beside it, and the half-width is close to `0.85 / sqrt(n)` whatever the data are.
At 268 clusters that gives ±0.052, the "roughly ±0.05" of 9.31; the ±0.02 that 9.40 projected, and
its statement that H1 "is a test with real power", rest on the same formula. The unit test did not
catch it because its simulated differences have a standard deviation of 0.17, not 0.012: it checks
that the interval covers zero, which an interval that is too wide always does.

**What it does.** No claim already made is threatened, since the interval errs on the wide side. But
no recalibration claim could realistically be reached. In H1's cell the best mean skill any set of
outcomes could produce, with every market resolving in the model's favour, is 0.022. The half-width
is ±0.028 at today's size and would still be ±0.021 at the size projected for the 9.40 instant.

| Cell, clusters scoreable on 2026-12-20 | n | Half-width as coded | Half-width, scaled | Skill if the model is exactly right |
|---|---|---|---|---|
| H1, `m1_debiased`, Polymarket, ≥30 days | 947 | ±0.0278 | ±0.0012 | 0.0003 |
| H2, `m1_debiased`, Kalshi economics | 1,009 | ±0.0269 | ±0.0014 | 0.0004 |
| H2, `m1_debiased`, Kalshi weather | 1,334 | ±0.0234 | ±0.0012 | 0.0004 |
| H2, `m1_debiased`, Polymarket weather | 699 | ±0.0323 | ±0.0017 | 0.0004 |
| H2, `m1_debiased`, Polymarket economics | 150 | ±0.0698 | ±0.0044 | 0.0005 |

The last column is the mean of `(p_market - p_model)^2`. It is not a ceiling: if prices are wrong by
more than the model assumes, in the direction it assumes, skill is larger. The same defect applies
to the null control, which cannot flag a broken harness at this width, to `net_growth` (9.41), and
to the promotion and rollback gates.

**The correction.** `rho = n s^2 / m`, with `m` as in Proposition 3(a). Both inputs are fixed without
outcomes. `n` is the number of event clusters whose stated end is at least seven days before the 9.40
instant. `s^2` is the design variance: the mean over clusters of the squared cluster average of
`2 |p_market - p_model| sqrt(p_market (1 - p_market))`, which treats the rows of a cluster as
perfectly correlated. For `net_growth`, `s^2` is the same quantity computed from the two possible
payoffs of each bet at the market's price. `rho` is one constant per cell and is no longer recomputed
as `n` grows, which the time-uniform guarantee also requires. The estimator, the clustering, the
entry order and the tiers are unchanged. The precision-weighted check of §3 is unchanged too, and is
still required. The learning loop's gates keep the old interval until the 9.40 instant; under 9.45
no model a hypothesis rests on is promoted before then.

**Check.** On H1's real price pairs with simulated outcomes (1,000 replications for each of eight
true calibration slopes from 0.5 to 1.32, at 1,430 clusters), the corrected sequence missed the true
mean at some look with n ≥ 200 in at most 1.8% of runs, against the nominal 5%.

**What the corrected test can and cannot show.** H1's stratum is projected at up to 1,646 clusters at
the 9.40 instant, from forecasts already made (9.40 projected 1,430). At that size:

| True slope of Polymarket prices, ≥30 days | Mean skill of `m1_debiased` | H1 supported | Interval wholly below zero |
|---|---|---|---|
| exactly what `m1_debiased` assumes | +0.0003 | 4% | 0% |
| 0.70 | +0.0012 | 94% | 0% |
| 0.80 | +0.0006 | 25% | 0% |
| 1.00 | −0.0003 | 0% | 8% |
| 1.083 | −0.0007 | 0% | 53% |
| 1.32 | −0.0014 | 0% | 100% |

So even if `m1_debiased` is exactly right, H1 will almost certainly not be supported. An interval
that covers zero is therefore not evidence against the model, and the paper will report the interval
as a bound, as 9.31 commits. H2 has more room on Kalshi: at the level set in 9.54, a true slope of
0.8 is detected in about 70% of runs in economics and in weather, against at most 4% if the model is
exactly right.

**Direction, stated because it is the obvious objection.** This correction adds power, so it deserves
more suspicion than 9.25 or 9.33. Three things limit the concern. The defect is a unit error visible
in the code. The new constants use no outcomes. And the one H1 point estimate this plan has published
(9.31, −0.003) is against the hypothesis. Both intervals will be reported in every table, and any
claim that holds only under the corrected one will say so.

**What was seen before this was written.** Skill estimates for the affected cells existed and some had
been seen. The nightly evaluation computes them, H1's horizon buckets since 2026-08-10 (9.13), and
the weekly report prints every cell with its interval. During maintenance done with an AI assistant,
`m1_debiased`'s skill in the 30–90-day bucket was printed on 2026-08-11 and 2026-08-17, under the
realized-horizon definition 9.31 later replaced, and was negative both times. Its pooled confirmatory
statistic on each venue was printed on 2026-12-24, during the restore drill. The author states that
they have not looked at other H1 or H2 results in the reports or the dashboard for many months;
earlier looks are not excluded. The correction was derived from the code and from prices, not from
any of these.

**How the figures in 9.52–9.55 were computed, and what is not yet in the code.** They come from the
public export of 2026-12-20, with the outcome field discarded on reading and every outcome that was
needed simulated, and from counts of clusters and rows in the database on 2026-12-26. Sports, the
null control, is left out of H1's cells. None of the changes in these four addenda is in the code on
this date. They will be written and tested before the 9.40 instant, and until then the nightly
evaluation keeps the interval as originally coded.

**Addendum 9.53 (2026-12-26).** H1's models do not make the correction H1 describes. H1's registered
test stands and is reported. Direct tests of its premise are added.

**What was found.** §2 states that prices are underconfident at long horizons, with a calibration
slope above 1, and predicts that `m1_debiased` and `m1_hier@polymarket` profit from it. The curve in
production (`m1_curves` v1, active since 2026-07-03; it can be recovered from the published prices
and forecasts) has a slope below 1 in every bucket:

| Stated horizon | alpha | beta |
|---|---|---|
| <7 days | +0.024 | 0.901 |
| 7–30 days | +0.091 | 0.908 |
| 30–90 days | +0.050 | 0.953 |
| >90 days | −0.176 | 0.882 |

It pulls prices toward one-half, a correction for overconfidence. `m1_hier@polymarket` applies the
same curve to three decimals.

**Consequence.** A positive H1 result would be evidence against the documented anomaly, and a
negative one could be evidence for it. Neither will be described as the anomaly persisting or
decaying.

**A correction about the published figure.** The slope of 1.32 beyond one month in Le (2026,
arXiv:2602.19520, §5.1) is a mean over that paper's Kalshi cells. It is not a Polymarket estimate.
Its Polymarket slopes beyond one month (Table 19) are 1.08 for politics, 1.07 for crypto and 1.34 for
sports. H1 is stated over Polymarket, where 595 of the 969 clusters below are politics and none are
sports, so 1.32 is not the benchmark there.

**The added statistics (secondary, registered late).** The calibration slope of the market's own
price: a logistic regression of the outcome on `logit(p_market)` over `m0_market` rows with stated
horizon ≥30 days, in the confirmatory window, under 9.35's censoring and at 9.40's instant, with the
Kalshi exclusion windows applied and the sports control left out. Each event cluster has total weight
1, and standard errors are clustered by event. One estimate and one 95% interval per venue, computed
once.

| Venue | Clusters on 2026-12-20 | Published benchmark | Excludes 1 if the benchmark is true | Excludes the benchmark if the true slope is 1 |
|---|---|---|---|---|
| Kalshi | 551 | 1.32 | 100% | 100% |
| Polymarket | 969 | 1.08 (politics) | 31% | 43% |

The last two columns are from 300 simulations on the actual prices with simulated outcomes. Both
samples will be larger at the 9.40 instant.

- **Kalshi** is the test of whether the published horizon effect is present after publication, on the
  venue where it was estimated. An interval above 1 says it is present. An interval that contains 1
  and excludes 1.32 rules out the published magnitude. The benchmark suits this sample: weighting
  Table 4's slopes beyond one month (politics 1.73, weather 1.37, finance 1.20, entertainment 0.96)
  by our clusters, with finance standing in for economics, gives 1.30.
- **Polymarket** is reported as a bound. This sample cannot reliably separate 1.08 from 1, and an
  interval that contains 1 will not be described as the anomaly having disappeared.

Neither statistic decides H1 or H2.

**Differences from Le (2026)**, to be stated beside the result. That paper averages over domain and
trade-size cells and measures time to the market's close; these estimates weight events equally and
use the stated horizon. Kalshi often sets a close long after the event, so 9.35's censoring keeps 551
of the 2,912 Kalshi clusters that have such forecasts and an outcome. The realized-horizon version is
reported alongside, since 9.31 showed that the definition moves the calibration gap by itself.

**What was seen before this was written.** Neither slope has been computed on forecasts made after
2026-07-06; the author confirms this. Related quantities were known: the market's mean calibration
gap and YES rate in the Polymarket stratum (9.31, 9.35); the reliability diagrams in every weekly
report, which pool all horizons; and a refit of M1's curves on 2026-07-07 to a larger sample of the
same historical dataset, which ends in 2025, with slopes of 1.019 at 30–90 days and 1.017 beyond 90.
That refit was not promoted.

**Addendum 9.54 (2026-12-26).** Which cell decides each hypothesis, and the correction for testing
several.

This plan has no rule for multiple tests. H1 is written over two models and "the ≥30-day horizon
buckets", which the code evaluates one at a time; 9.31, 9.35 and 9.40 treat them as one stratum, and
no code computes it. H2 is "supported for a model, venue and category" (9.41), which allows up to
twelve chances.

- **H1** is decided by one cell: `m1_debiased`, Polymarket, stated horizon ≥30 days, pooled, at alpha
  = 0.05. That is the first model §2 names and the stratum 9.40 counts. The two buckets and
  `m1_hier@polymarket` are descriptive.
- **H2** is decided over six cells: `m1_debiased` in economics and weather on Polymarket and on
  Kalshi, and `m1_hier@kalshi` in both categories. Each is tested at alpha = 0.05/6, which widens the
  interval by a factor of 1.19. The net-of-cost leg of 9.41 uses the same six cells and the same
  alpha. The precision-weighted check stays at 95%.
- `m1_hier@polymarket` duplicates `m1_debiased` and is descriptive. `m1_hier@kalshi` does not: its
  curves differ beyond seven days, and 57–69% of its H2 forecasts differ from `m1_debiased`'s in the
  third decimal.
- The honesty tiers of §3 still apply. `m5_nowcast` holds 24, 25 and 53 clusters in its three cells
  and is reported as INSUFFICIENT. Polymarket economics holds 150 for `m1_debiased`; it stays among
  the six, but if it is below 200 at the 9.40 instant it cannot support H2.
- H2 is supported only if at least one of the six passes, and the paper names which.

**What was seen before this was written.** The same as in 9.52. The cells were chosen from the wording
of §2 and from cluster counts.

**Addendum 9.55 (2026-12-26).** Four limits on what this plan has promised.

**Some forecasts were committed after their market had resolved.** The nightly commitment covers the
previous UTC day, so a forecast made at 02:00 is hashed about 26 hours later, and thirteen
commitments were made more than a day late (at most 95 hours). For markets that resolve within a day
or two the hash does not prove precedence. The share of rows whose resolution is no later than their
commitment, taking the venue's own resolution time where it was recorded and the lab's otherwise, so
a lower bound:

| Rows of `m1_debiased` | Share |
|---|---|
| H1, Polymarket ≥30 days | 0.05% (22 of 44,369) |
| H2, Kalshi economics | 11.8% |
| H2, Kalshi weather | 9.8% |
| H2, Polymarket economics | 2.1% |
| H2, Polymarket weather | 26.4% |

A robustness check, `committed_before_resolution`, re-runs the matrix without these rows. The paper
will not say that every forecast was provably committed before its outcome. The commitment time used
is the one recorded in the file; at least one commitment (2026-09-06) was published two days after it
(9.28).

**Most of H1's horizons are reconstructed.** The stated horizon has been frozen in each row only since
2026-09-25; earlier rows use the end date the market carries now (9.31). On 2026-12-20 that was 89% of
the scored rows in H1's stratum. Among Polymarket rows with a frozen horizon of at least 30 days,
7.6% later had their end date moved earlier by more than a day. If venues move a date because the
event has happened, such rows are placed by the outcome. A robustness check, `frozen_horizon`, re-runs
the matrix on rows with a frozen horizon only (438 of the 969 clusters on 2026-12-20). On Kalshi the
same movement affects 0.3% of rows.

**9.3(b) cannot be run.** Which Polymarket markets were eligible for holding rewards was never
collected, and Kalshi's yield applies to the whole venue. The per-venue split is reported in its
place and is not a test of the settlement-discount mechanism. 9.3(a) is unaffected.

**The replication dataset may exceed GitHub's file limit.** The export was 66.6 MB on 2026-12-20, at
24.4 bytes a row. Forecasts already made on markets stated to end by 2027-01-30 would bring it to
about 3.6 million rows, or 88 MB, most of the increase arriving in one week with the markets that end
around 1 January. Markets listed from now on add to that, so it will come close to 100 MB and may
pass it. An export over 100 MB blocked every push from this host in September (9.28). From January
the export will be published in parts under 50 MB, with one digest over the whole. The 2027-01-31
dataset will also be archived with a DOI.

**Addendum 9.56 (2026-12-26).** A correction to the table in 9.55, and how the confirmatory analysis
will be run. No hypothesis, cell or threshold changes.

**The correction.** Three dates, 2026-07-10, 07-11 and 07-14, have two commitments each, and the count
in 9.55 took their forecasts twice. Rows whose resolution is no later than their commitment:

| Rows of `m1_debiased` | As published in 9.55 | Corrected |
|---|---|---|
| H1, Polymarket ≥30 days | 0.05% (22 of 44,369) | 0.05% (22 of 43,637) |
| H2, Kalshi economics | 11.8% | 11.8% (12,391 of 104,936) |
| H2, Kalshi weather | 9.8% | 9.8% (1,446 of 14,744) |
| H2, Polymarket economics | 2.1% | 2.1% (105 of 5,059) |
| H2, Polymarket weather | 26.4% | 27.6% (447 of 1,620) |

The counts come from the public export of 2026-12-20 and cover forecasts whose stated end is at least
seven days before the end of that day. Cut at the export's own time stamp, 11:07:02 UTC, Polymarket
weather is 445 of 1,618 (27.5%) and the other rows are the same: two forecasts on markets stated to
end at 12:00 UTC on 2026-12-13 fall between the two cuts.

**Which commitment counts on those three dates.** The one that matches the database of record: the
server's, which is the earlier of the two on each date (`docs/ledger_commitment_incidents.md`). This was
checked again on 2026-12-26: on all three dates the server's record verifies against the live database
and the laptop's does not. On every date from 2026-07-06 to 2026-12-25 the number of forecasts in the
database equals the number committed.

**`committed_before_resolution`** keeps only rows whose hash was recorded strictly before the outcome,
taking the venue's resolution time where it was recorded and the lab's otherwise.

**The constants of 9.52** are computed on 2027-01-02 from a copy of the database made that day. One
constant per cell serves the main matrix and every robustness check.

**The final run** uses the first complete copy of the database made after 2027-01-31 00:00 UTC. Both
programs read that copy: `lab confirm` directly, and `scripts/independent_check.py`, which uses none of
the lab's code, through the replication export written from it.

**If the run fails, or the two programs disagree,** the code is corrected, every version of the results
is kept, and the paper reports it.

**The interval of the slope in 9.53** is a normal 95% interval. Its variance is clustered by event and
multiplied by G/(G − 1), where G is the number of event clusters.

**What was seen before this was written.** No H1, H2 or slope statistic was computed for this addendum.
The counts above use resolution times, not outcomes. The code for 9.52–9.55 is public since today on the
branch `confirmatory` and has been run on simulated outcomes only.

**Addendum 9.57 (2027-01-02).** Two corrections to 9.48. `m7_crossvenue` wrote forecasts on three of
the twelve November days that 9.48 lists as having none, and some forecast passes of that period ran
for days, not hours. No hypothesis, cell, rule or exclusion changes.

**The days.** 9.48 says that no model wrote a forecast on 2026-11-06, 11-08, 11-09, 11-11, 11-12 and
11-14..11-20. That holds for nine of the twelve. On the other three M7 wrote, and no other model did:
135 forecasts on 11-06, 130 on 11-12 and 124 on 11-16. The rows, one per market, have been in the
ledger and in the public commitments for those dates since November, and the three commitments verify
against the database. They stay in every statistic. `m1_debiased` and `m1_hier@kalshi`, which decide H1
and H2 (9.54), wrote nothing on any of the twelve days, as 9.48 says. H3, which rests on M7, has been
exploratory since 9.24.

**The length of the passes.** 9.48 says the forecast pass took 7–10 hours on some days. The ledger shows
more. The base models stamp their rows with the moment their prices were frozen; M7 runs after them and
stamps its rows with its own clock, so the distance between the two bounds how long the base step took.
Six passes took more than a day:

| Base forecasts stamped (UTC) | M7 step (UTC) | Hours |
|---|---|---|
| 11-05 13:29 | 11-06 18:51 | 29 |
| 11-07 00:29 | 11-10 10:02 | 82 |
| 11-10 14:29 | 11-12 18:28 | 52 |
| 11-13 00:29 | 11-16 21:31 | 93 |
| 11-25 00:10 | 11-26 01:15 | 25 |
| 11-26 05:11 | 11-27 07:19 | 26 |

The other passes that reached M7 between 2026-11-02 and 12-07 took 2 to 22 hours. Since 12-08 a pass
takes about a quarter of an hour. Two things follow for the forecasts of the long passes.
- They were written later than their time stamp, by up to the hours above. The recalibration models
  compute from the frozen price alone, so nothing later entered them. Where a market had resolved before
  its row was hashed, `committed_before_resolution` (9.55, 9.56) leaves the row out, because it goes by
  the time of the commitment.
- `m5_nowcast` fetches its weather and macro inputs when it reaches a market, so its forecasts in these
  passes may use inputs newer than their time stamp. No check removes them. M5 decides no hypothesis and
  is reported as INSUFFICIENT (9.54), and its figures will carry this note. `m3_evidence` drops articles
  published after the stamp (9.38).

**How it was found, and what was seen.** On 2027-01-02 the day counts of 9.48 were compared with the
public commitments and did not match. Row counts, time stamps and hashes were read; no outcome and no
skill estimate was.

**Addendum 9.58 (2027-01-02).** Kalshi's taker fee is charged on the first confirmatory day as well.
This replaces the last assumption of 9.50. No hypothesis, cell, rule or exclusion changes.

**What was wrong.** Kalshi's entry in `data/fee_schedule.yaml` began on 2026-07-07, the date printed on
the schedule fetched on 2026-07-09, while the window opens on 2026-07-06. 9.50 recorded that the
forecasts of that day are priced without a fee and left it so. They are 867 rows each of `m1_debiased`
and `m1_hier@kalshi`, all in economics, and about 750 of each have a listed end date early enough to be
scored at the analysis instant. A missing fee works in H2's favour, and the fee can be sourced.

**The source.** Kalshi's previous schedule is marked "Last updated and effective: Feb 5, 2026" and was
still posted on 2026-06-12
(https://web.archive.org/web/20260612075630/https://kalshi.com/docs/kalshi-fee-schedule.pdf). Its
general taker coefficient is 0.07, the same as in the July schedule. Whether another version was posted
between 06-12 and 07-07 was not checked in the archive. Kalshi's public record of fee changes by series
(`/series/fee_changes`) lists none in June or July for the series of these 867 markets, except
`KXGDPYEAR`, which became free on 2026-07-28.

**What changes.** Kalshi's entry now begins on 2026-02-05 at the same 0.07. `net_growth` of the two
Kalshi economics cells of H2 (9.54) is charged on 2026-07-06 as on every other day. **This raises the
cost and so works against H2.** The Brier statistics, H1 and the calibration slopes do not use the fee.
The lab's code and the separate program of 9.56 read the same file.

**What stays approximate.** The file has one rate per category, and Kalshi can free a single series. Among
the series this lab files under economics or weather, that record and the venue's current series list
show three: `KXGDPYEAR`, free since 2026-07-28, and `KXCITRINI` and `KXLAYOFFSYINFO`, free since
2026-02-26. They are charged 0.07, which overstates their cost. Every market of the three has a listed
end date after 2027-02-27, so under the censoring of 9.35 none of their forecasts is scored at the
analysis instant.

**Standing under this plan.** The rule of 9.41, touch plus the venue's fee, is unchanged. Rows of
`eval_runs` written earlier keep their values, and the confirmatory analysis recomputes every value from
the ledger. The correction rests on the venue's documents and on counts of forecasts. No outcome and no
value of `net_growth` was looked at before or while making it.
