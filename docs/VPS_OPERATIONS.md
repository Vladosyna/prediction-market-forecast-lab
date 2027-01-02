# VPS Operator Runbook (Debian 13, 167.71.201.113)

**As of 2026-07-10, this VPS is the primary host, and as of 2026-07-13 the sole
one** — it runs the full pipeline (collector + forecast/eval/report/shadow/
learn + private-results publish). The Windows laptop's parallel-verification
window (meant to last "a few days") ran three days over, and the divergence
that caused is documented in this file's Changelog and in
`docs/OPERATIONS.md`'s own retirement entry — read those before assuming this
host's `lab.db` and the laptop's ever agreed on anything after 2026-07-10.
This document is a companion to [`docs/OPERATIONS.md`](OPERATIONS.md) (the
Windows-laptop runbook, now a retired-host historical record) — **not a
replacement for it**; follow the same "fix this doc if a step doesn't work"
discipline as that document.

---

## What runs where

**Host.** Debian 13 ("trixie"), IP `167.71.201.113`, repo checked out at
`/root/polymarket-forecast-lab`. Access is via SSH as `root`, using a dedicated
deploy key (not the operator's personal key, so it can be rotated/revoked
independently of any other machine's access):

```bash
ssh -i ~/.ssh/id_ed25519_deploy root@167.71.201.113
```

**Why root.** This is a small, single-purpose VPS with nothing else on it; the
original `lab-collect.service` already ran as root, and every unit added since
follows the same precedent for consistency. Revisit if this host ever runs
anything beyond this lab.

**Scope.** This host runs the **full pipeline** via `lab-run.service` (`uv run
lab run` — collector + scheduled forecast/eval, report, and shadow, much like
`docs/OPERATIONS.md`'s laptop setup) plus the **Streamlit dashboard**
(`lab-dashboard.service`, read/write UI over the same data). The original
`lab-collect.service` (collector-only) is disabled, not deleted — `lab-run.service`
subsumes everything it did.

The one job that is **not** in `lab-run.service` is the monthly `lab learn`
loop: it has its own unit and timer, for cgroup-budget reasons spelled out in
"Why `lab learn` has its own unit" below.

**Two long-running systemd services, plus several systemd timers, run on this host:**

| Unit | Purpose | Command |
|---|---|---|
| `lab-run.service` | **Primary orchestrator** (collector + forecast/eval, report, shadow, map_propose, pmxt_verify, paper_export) | `uv run lab run` |
| `lab-collect.service` | Collector-only — **disabled since 2026-07-10**, kept for rollback | `uv run lab collect` |
| `lab-dashboard.service` | Streamlit dashboard, loopback-only | `/root/.local/bin/uv run streamlit run src/lab/dashboard.py --server.port 8501 --server.address 127.0.0.1 --server.headless true` |
| `pmxt-scan.timer` → `pmxt-scan.service` | pmxt Router scan, twice daily 05:00/17:00 UTC | `uv run --with pmxt python scripts/pmxt_router_scan.py` |
| `lab-learn.timer` → `lab-learn.service` | **Monthly learning loop**, 1st of the month 08:30 UTC (04:00 until 2026-10-14); applies only the non-hypothesis keys (PAP 9.46, from 2026-11-01), dry-run for the rest | `uv run lab learn --apply --only m2_baserates,m4_weights,m3_params` (ExecStart drop-in) |
| `pmxt-verify.timer` → `pmxt-verify.service` | **Disabled** — `lab-run.service` schedules the verify pass itself (17:00/21:00 UTC). Kept for a host that runs the pmxt cycle without the orchestrator | `uv run lab map pmxt-verify` |
| `results-pull.timer` → `results-pull.service` | **Disabled since 2026-07-10** — role reversed, see "Cutover" below | `git pull --ff-only origin main` |

Standard commands apply to the long-running services:

```bash
systemctl status lab-run.service
systemctl status lab-dashboard.service
systemctl restart lab-run.service
systemctl restart lab-dashboard.service
journalctl -u lab-run.service -f            # follow live logs
journalctl -u lab-dashboard.service -f
```

For the timers (oneshot services, triggered on schedule — nothing to "keep running"):

```bash
systemctl list-timers lab-learn.timer pmxt-scan.timer --no-pager   # next/last fire time
systemctl start lab-learn.service       # run the monthly learn diff right now
systemctl start pmxt-scan.service       # trigger a scan right now, out of schedule
journalctl -u lab-learn.service -n 60 --no-pager
journalctl -u pmxt-scan.service -n 40 --no-pager
```

---

## Cutover to primary (2026-07-10)

This host was collector-only until 2026-07-10, when it became the primary — the
laptop's forecast/eval/wealth history was noticeably ahead of this host's own
(restored-once-then-frozen) database, so a straight "just start `lab run` here"
would have silently orphaned days of accumulated calibration history. What
actually happened, in order:

1. A consistent snapshot of the **laptop's** live `data/lab.db` (92,323
   forecasts, 12,241 resolutions, 1,714 eval_runs at cutover time — vs. this
   host's own stale 61,452/12,229/1,144, frozen since its initial restore) was
   taken via SQLite's `backup()` API (safe against a concurrently writing WAL
   connection — same method `publish.py::sync_db` already uses) and transferred
   here, replacing this host's own `data/lab.db`. The pre-cutover VPS db is kept
   at `data/pre_migration_backups/lab.db.pre_vps_primary_cutover_<timestamp>`
   for rollback.
2. `lab-collect.service` was disabled; `lab-run.service` (above) created and
   started in its place.
3. **First-boot bug, fixed on the spot:** a 0-byte `data/snapshots/date=2026-07-10/
   snapshots.parquet` (a genuinely empty, corrupt file — confirmed 0 bytes, no
   content to lose) crashed the startup report step every time
   (`ComputeError: parquet: File out of specification`), crash-looping the
   service. Deleted (with explicit confirmation, since `data/snapshots/` is the
   brief's own "crown jewels" data) and the collector recreated a valid file on
   its next successful write for that date. If a 0-byte or truncated snapshot
   parquet ever appears again for *today's* date specifically, this is almost
   certainly the same pattern (a partition file touched into existence right as
   a process was interrupted) rather than a sign of a different bug.
4. **Second bug, fixed on the spot:** `config.yaml`'s `publish.results_dir:
   ../Polymarket-results` is a relative path that only resolves correctly on
   the laptop's own directory layout (`D:\Polymarket` + sibling
   `D:\Polymarket-results`). On this host it resolved to `/Polymarket-results`
   (filesystem root!) — nonexistent, so `publish_results` correctly no-op'd
   every time (`{"skipped": "results_dir_not_a_git_checkout"}`), logged
   misleadingly as a generic "publish job complete" with no error surfaced.
   Fixed with a **local-only, uncommitted** override to the correct absolute
   path (`/root/forecast-lab-results`) — never commit this line, it's
   host-specific, same reasoning as item 5 below. Confirmed fixed by directly
   invoking `run_publish_job` once by hand: a real new commit landed in
   `forecast-lab-results` with the expected reports/exports/models/snapshots
   diff.
5. **Third bug, fixed on the spot:** this checkout had **no git committer
   identity configured at all** (`git config user.name`/`user.email` both
   empty) — it had only ever been `git pull`'d before, never committed from.
   Every job that commits here (`ledger_commitment`, `paper_export`,
   `pmxt_verify`, and `publish_results` targeting `forecast-lab-results`) was
   silently failing its `git commit` step and logging a misleadingly generic
   "complete" regardless. Fixed with `git config user.name`/`user.email` (both
   repos: `prediction-market-forecast-lab` and `forecast-lab-results`), matching the
   laptop's own identity. **If a git-committing job ever again logs "complete"
   with no matching new commit showing up, check this first** — it's a
   config-scoped setting (not global), so a fresh checkout or a new sibling
   results-repo checkout on a third host would need this set again from
   scratch.
6. `results-pull.timer` disabled — see below, role reversed.
7. On the laptop: `config.yaml`'s `publish.enabled` set to `false` as a
   **local-only, uncommitted** override (never propagate this to git — it would
   wrongly disable the VPS's own publish too, since it's the same tracked file).
   Prevents both hosts' nightly `run_publish_job` from racing to push the same
   private repo during the parallel-verification window. Re-enable (delete that
   local override, or `git checkout -- config.yaml`) only after the laptop's
   `lab run` is fully retired — by then it won't matter, since nothing will be
   running there to push.

**Retiring the laptop (operator does this manually, when ready — not on a
schedule this doc or any process controls):** stop the laptop's `lab run`/
`lab watchdog`. Optionally set up a laptop-side pull-mirror (a Scheduled Task
running `git pull --ff-only` against the laptop's own `../Polymarket-results`
checkout, mirroring exactly what `results-pull.timer` used to do here) so the
laptop keeps an archival local copy without being an active participant.

---

## pmxt scan + verify: why this host, and how it stays safe

As of 2026-07-10, **this VPS is the sole host running the pmxt scan+verify cycle** — the
laptop's own `PolymarketForecastLabPmxtScan` Scheduled Task is disabled (not deleted; see
`docs/OPERATIONS.md`). Two things made running it on both hosts unsafe, not just
redundant:

1. **`data/markets_map.yaml` has no merge strategy.** Every write (`save_markets_map`) is
   a full read-modify-write of the whole YAML file, and nothing auto-commits it as a
   matter of course. Two hosts independently rewriting it would eventually collide on
   `git pull`/push with an ordinary line-based conflict that silently drops one side's
   proposed pairs.
2. **The `$5/day` LLM cap is enforced per host.** `llm.daily_cost_cap_usd` (config.yaml)
   is checked against each machine's own local `lab.db` — running the verify step on two
   independent checkouts doubles effective spend to `$10/day` with no code-level
   awareness of the other host.

**How this host stays the single source of truth going forward:** `run_pmxt_verify_job`
(v2.9) now commits — and, per `cross_venue.markets_map_push` (default `true`), pushes —
`data/markets_map.yaml` to the public repo whenever it actually adds new proposals. No
revert-on-failure is needed (unlike the ledger-commitment/paper-export jobs): the
proposal is already durable on disk before the git step runs, so a failed commit just
leaves the same pending change for the next scheduled run (or a human) to retry — it can
never lose or duplicate a proposal. **The laptop (or any other host) sees new proposals
only after its own `git pull`** — nothing pulls automatically in the other direction.

Reviewing and confirming proposed pairs: use this host's own dashboard
(https://167-71-201-113.sslip.io, Cross-Venue Matching (M7) mode) or SSH in and run
`uv run lab map confirm <condition_id> --venue kalshi`. Either way, confirming here means
the laptop needs its own `git pull` to see the confirmation before its next `lab
forecast` run picks it up.

**First real run, 2026-07-10:** the initial scan fired all 12 query terms back-to-back
with no delay and about half came back with an empty response body
(`Expecting value: line 1 column 1`), interleaved with queries that succeeded normally —
consistent with a rate limit on pmxt's own API, not a schema problem. Fixed by pacing
queries 1.5s apart (`scripts/pmxt_router_scan.py`); confirmed on retest — all 12 queries
returned cleanly (0 clusters matched for any of them at the time, which is a legitimate
"nothing found yet" result, not an error). If a genuine schema problem appears instead,
the script prints a line starting `pmxt schema mismatch` with the raw object dump needed
to diagnose it.

## Why `lab learn` has its own unit

`lab learn` is the heaviest batch job in the system (~900 MB peak, ~105 s) and
it runs once a month. Until 2026-08-05 the orchestrator scheduled it like any
other analytics job, spawning it as a child process — which looked like enough
isolation and was not:

**A child process does not leave its parent's cgroup.** `python -m lab learn`
launched from `lab-run.service` is accounted against *that unit's* memory
budget. So learn's peak stacked on top of the collector's steady ~500 MB inside
a 1400 MB cap, and the kernel killed it at 84 s. Out-of-process gave crash
isolation; only a separate unit gives memory isolation.

Giving it a unit is what made the footprint *measurable*, and measuring it
found two real defects rather than a number to configure around. Before those
were fixed the job needed **1747 MB of RAM plus 1666 MB of swap and still died**
on a 1973 MB box: it expanded the 1,967,376-row bootstrap training set into
Python dicts (~1.8 GB), and `estimate_rho_bar_m7` read 90 days of every venue's
snapshots without a column projection, dragging the order-book JSON blobs along
(>1.3 GB). Both are fixed in code; the job now peaks at 900 MB with no swap.
The lesson worth keeping: a cap is a diagnostic, not a fix — the first two
attempts here raised it, and both times raising it was wrong.

`/etc/systemd/system/lab-learn.service` is a `Type=oneshot` unit with its own
`MemoryMax` (1100M from 2026-10-14, via `lab-learn.service.d/override.conf`), triggered by
`lab-learn.timer` (`OnCalendar=*-*-01 08:30:00 UTC` via `lab-learn.timer.d/override.conf`; 04:00 before,
`Persistent=true` so a reboot over the 1st still runs it). Exactly the pattern
`pmxt-scan.timer` has used since the cutover.

**It runs dry-run.** `uv run lab learn` with no `--apply` writes nothing — it
produces the reviewable diff the brief requires (§6, "dry-run by default").
Applying is a deliberate operator act:

```bash
journalctl -u lab-learn.service -n 200 --no-pager    # read the monthly diff
cd /root/polymarket-forecast-lab && /root/.local/bin/uv run lab learn --apply
```

Note that M1/M1.x refits need `data/bootstrap/observations.parquet` present on
this host or they report `skipped: insufficient_data` — see `docs/OPERATIONS.md`,
"The M1 training set is a host dependency".

**Memory budget, stated honestly.** The three units' caps (1400 + 500 + 900 MB)
deliberately do **not** sum below the box's 1973 MB, which the 2026-07-30 wedge
otherwise established as the rule. The rule targets units that run continuously
and can all sit at their ceiling at once; `lab-learn` runs for under two minutes
a month, in a 04:00 slot no other scheduled job occupies, against real
concurrent usage of ~500 MB (orchestrator) + ~70 MB (dashboard). What its own
cap buys is the invariant that matters here: if learn ever balloons, systemd
kills **learn** and the collector never notices — which is exactly what happened
on 2026-08-05, repeatedly, while the collector logged 0 restarts throughout.

900 MB is the measured no-swap point, not a guess: the same run completes at
700 MB (154 MB swapped) and at 600 MB (242 MB swapped), and touches no swap at
900 MB. Prefer keeping it there — swapping a job that holds the whole training
set is how a 105-second job becomes a nine-minute one. Check the assumption
still holds after any change to the other two caps:

```bash
systemctl show lab-run lab-dashboard lab-learn -p MemoryMax -p MemoryCurrent
free -m
```

`lab status` prints the same comparison (its memory-budget block) and flags
oversubscription automatically.

**Why `report` did not also get a unit.** It has the same child-in-the-cgroup
property, but its ~834 MB peak is precisely what `lab-run`'s 1400 MB cap was
sized for, and it has been surviving there since 2026-07-28. Revisit if the
collector's steady-state RSS grows.

## The dashboard: nginx + Let's Encrypt + HTTP Basic Auth

The dashboard has **no in-app authentication by design** (CLAUDE.md §12 explicitly
lists "user auth" as out of scope for `src/lab`), so it is fronted by nginx doing
TLS termination and HTTP Basic Auth, with Streamlit bound to `127.0.0.1:8501` only
(never reachable directly from the internet regardless of firewall state).

**URL:** https://167-71-201-113.sslip.io (Basic Auth username `admin`, password
shared once at setup time — store it in a password manager, it is never committed
to any repo).

**Domain.** `167-71-201-113.sslip.io` — a free wildcard DNS service that resolves
`A-B-C-D.sslip.io` to `A.B.C.D` automatically, no signup, no records to manage.
**If this VPS's IP address ever changes, this domain breaks** (it resolves to the
*old* IP forever) and the TLS cert becomes invalid for the new IP. There is no
"update a DNS record" fix — mint a brand-new `<new-ip-with-dashes>.sslip.io`
hostname, rerun the nginx + certbot steps below against it, and update this
document's changelog at the bottom.

**Packages** (native `apt`, never Docker — CLAUDE.md §12): `nginx`, `certbot`,
`python3-certbot-nginx`, `apache2-utils` (for `htpasswd`).

**nginx site config** at `/etc/nginx/sites-available/dashboard`, symlinked into
`sites-enabled`, with the stock default vhost removed so it can't answer on port
80 instead. Reverse-proxies to `127.0.0.1:8501` with the websocket-upgrade headers
Streamlit's live-update connection requires, and long (86400s) read/send timeouts
so nginx doesn't silently drop an idle session.

**Certificate** via `certbot --nginx`, which edits the site file in place to add
the 443/TLS block and an http→https redirect. Auto-renews via a systemd timer
certbot installs itself (`systemctl list-timers | grep certbot`).

---

## Results publishing: this host is now the pusher, not a reader

`/root/forecast-lab-results` is a checkout of the **private** `forecast-lab-results`
repo. Before 2026-07-10 this was a passive, hourly-pulled read-only mirror
(`results-pull.timer`, now **disabled** — see "Cutover" above). Now that this host
runs `lab-run.service`, its own nightly `run_publish_job` (part of the same
forecast/eval/report bundle, `config.yaml`'s `publish:` section) pushes `lab.db`,
snapshots, reports, exports, and model artifacts here directly — this host is the
one now doing what `docs/OPERATIONS.md`'s laptop-side backup section describes.

Access uses this checkout's own dedicated key (`~/.ssh/id_ed25519_results`, set up
during initial VPS provisioning, scoped via `~/.ssh/config`'s `Host github.com`
block), separate from the `id_ed25519_deploy` key the operator's own machine uses
to SSH *into* this VPS — confirmed to have real push (not just read) access via a
dry-run test before the cutover.

```bash
journalctl -u lab-run.service --no-pager | grep -i "publish job complete"
cd /root/forecast-lab-results && git log --oneline -5   # confirm recent pushes landed
```

**If the laptop's own `lab run` is still running in parallel** (the few-day
verification window), its `publish.enabled` is set `false` locally (see "Cutover")
specifically so it does *not* also try to push here — two hosts pushing the same
repo on their own nightly cron would race on non-fast-forward errors. Don't
re-enable it on the laptop until that instance is being fully retired.

**If you ever want a *read-only* mirror again** (e.g. on a third host, or back on
the laptop after it's retired), `results-pull.timer`'s unit files are still present
(just disabled) — `systemctl enable --now results-pull.timer` brings the old
hourly-pull behavior back on whichever host that mechanism belongs on next.

---

## Public-repo push access (discovered missing, fixed 2026-07-10)

The cutover above gave this host a way to push to the **private** results repo
(`id_ed25519_results`) but nothing to push to the **public**
`prediction-market-forecast-lab` repo itself — its `origin` remote was plain HTTPS with
no credential helper configured. That's a real gap: once this host became
primary, `pmxt_verify`'s `commit_and_push_markets_map`, the weekly
`paper_export`, and the nightly ledger-commitment job all commit to *this*
repo, not the results one. A commit made here would succeed locally and then
fail to push, silently piling up unpushed commits until someone noticed a git
push job on the VPS with `pushed: false` in the logs — a genuine one-day gap
was caught only because a manually-confirmed M7 pair needed to reach GitHub
right away and didn't.

Fixed the same way as the results repo: a second dedicated deploy key,
`~/.ssh/id_ed25519_public_repo`, added on GitHub under this repo's own
**Settings → Deploy keys** with **write access**, separate from
`id_ed25519_results` (scoped to the results repo only) and from
`id_ed25519_deploy` (the operator's own access key into this VPS). Because both
deploy keys authenticate against the same `github.com` host, `~/.ssh/config`
disambiguates them with a second alias:

```
Host github.com
  IdentityFile ~/.ssh/id_ed25519_results
  IdentitiesOnly yes

Host github.com-public
  HostName github.com
  IdentityFile ~/.ssh/id_ed25519_public_repo
  IdentitiesOnly yes
```

and this checkout's `origin` remote points at the alias, not the bare host:

```bash
cd /root/polymarket-forecast-lab
git remote set-url origin git@github.com-public:Vladosyna/prediction-market-forecast-lab.git
```

Verify push access still works after any key rotation:

```bash
ssh -T git@github.com-public   # expect "You've successfully authenticated" (exit 1 is normal -- no shell access)
git push --dry-run
```

---

## Personal git identity: SSH auth + GPG commit signing (added 2026-07-10)

Separate from the two repo-scoped deploy keys above (`id_ed25519_results`,
`id_ed25519_public_repo` — push authorization only, no signing), this host also
has a **personal-account** SSH key and GPG signing key, matching the laptop's
equivalents (see `docs/OPERATIONS.md`'s corresponding section) so every commit
this host makes — including the fully automated ones (`pmxt_verify`,
`ledger_commitment`, `paper_export`, `run_publish_job`) — is signed and shows
as `Verified` on GitHub, not just push-authorized.

- **SSH key** — `~/.ssh/id_ed25519_personal_github` (no passphrase), added to
  GitHub under **Settings → SSH and GPG keys** as an *Authentication Key* on the
  personal account. Not wired into either repo's remote (both still use their
  own deploy-key aliases) — exists for future personal-identity SSH use from
  this host if ever needed.
- **GPG key** — ed25519, no passphrase (required here: every signing job runs
  unattended via systemd/cron with no human present to unlock a passphrase-
  protected key — the same reasoning as the deploy keys being passphrase-less),
  `Name-Real: Vladosyna`, same email as `git config user.email`. Configured
  **globally** (`git config --global commit.gpgsign true` / `tag.gpgsign true`),
  so it covers both the public repo and `/root/forecast-lab-results` checkouts
  with no extra wiring. Public key added to GitHub under **Settings → SSH and
  GPG keys**. Confirmed `"verified": true` via the GitHub API on real pushed
  commits in *both* repos.
- **Key IDs and rotation.** `gpg --list-secret-keys --keyid-format=long
  vlad.yurchina@gmail.com` shows the current signing key. To rotate: generate a
  new key the same way, `git config --global user.signingkey <new-fingerprint>`,
  add the new public key to GitHub, then revoke the old one there.
- **Why this host's key is different from the laptop's.** Independent keypairs,
  not shared private material — a compromise of this VPS's root doesn't expose
  the laptop's signing identity, and either host's GitHub-side key can be
  revoked without touching the other.

---

## Rotating the Basic Auth password

```bash
GEN_PASSWORD=$(openssl rand -base64 24)
htpasswd -b /etc/nginx/.htpasswd admin "$GEN_PASSWORD"   # no -c: update the entry, don't recreate the file
echo "New Basic Auth password: $GEN_PASSWORD"
systemctl reload nginx
```
No dashboard restart is needed — nginx re-reads `.htpasswd` per request.

---

## Cold-start / redeploy procedure

1. `ssh -i ~/.ssh/id_ed25519_deploy root@167.71.201.113`
2. `cd /root/polymarket-forecast-lab && git pull`
3. `uv sync --group dashboard`
4. `systemctl daemon-reload` (only if a unit file changed)
5. `systemctl restart lab-run.service lab-dashboard.service`
6. Confirm: `systemctl status lab-run.service lab-dashboard.service`, then
   `curl -I https://167-71-201-113.sslip.io` (expect `401` without credentials,
   `200` with `-u admin:<password>`).

---

## Pointer back to the Windows-side runbook

Windows Scheduled Tasks, the PAUSE file, the key-rotation table, and everything
specific to running this same pipeline on the laptop (now the secondary/
stand-by host) live in [`docs/OPERATIONS.md`](OPERATIONS.md). This document
covers what is specific to this VPS host.

---

## Changelog

| Date | Change |
|---|---|
| 2026-07-10 | Initial VPS dashboard exposure: nginx + Let's Encrypt + HTTP Basic Auth on `167-71-201-113.sslip.io`, `lab-dashboard.service` added alongside the pre-existing `lab-collect.service`. |
| 2026-07-10 | pmxt scan+verify cycle moved here (sole owner): `pmxt-scan.timer`/`pmxt-verify.timer` added; laptop's `PolymarketForecastLabPmxtScan` task disabled. |
| 2026-07-10 | `results-pull.timer` added: hourly `git pull --ff-only` of `/root/forecast-lab-results`, so this host holds an independent, recent local copy of the actual experiment results if the laptop's orchestrator ever stops. |
| 2026-07-10 | **Cutover to primary**: laptop's `lab.db` (fuller forecast/eval history) copied here, replacing this host's stale one; `lab-collect.service` disabled and replaced by `lab-run.service` (full orchestrator); `results-pull.timer` disabled (role reversed — this host now pushes to `forecast-lab-results` via its own nightly `run_publish_job`); laptop's own push disabled locally to avoid a git race during the parallel-verification window. Two real bugs found and fixed on the spot: `publish.results_dir`'s relative path resolved wrong on this host (local override to an absolute path); this checkout had no git committer identity configured at all, silently failing every commit-based job (`git config user.name`/`user.email` set on both repo checkouts). Both confirmed fixed via direct live invocation, not just "no error logged." |
| 2026-07-10 | **Public-repo push access fixed**: found this host had no way to push to the public `polymarket-forecast-lab` repo at all (plain HTTPS origin, no credential helper) — a gap that would have silently stranded every `pmxt_verify`/`ledger_commitment`/`paper_export` commit made here. Fixed with a new `id_ed25519_public_repo` deploy key (write access) plus a `github.com-public` SSH config alias, confirmed with a real push. |
| 2026-07-10 | **Personal git identity added**: new personal-account SSH key (`id_ed25519_personal_github`) and GPG signing key generated on this host (and, independently, on the laptop); `commit.gpgsign`/`tag.gpgsign` enabled globally. Confirmed real commits to both the public and private results repos show `"verified": true` via the GitHub API. |
| 2026-07-13 | **Laptop retired; the three-day-over parallel window's cost paid off in full.** Both hosts' `lab.db` had quietly diverged since the 07-10 cutover (each independently forecasting/resolving), which surfaced as two concrete problems on `git pull` here: (a) `docs/ledger_commitments.jsonl` had two non-reconciled entries for the same calendar date on three separate days (07-10/11/12) — resolved by keeping every entry from both sides (append-only discipline forbids picking a "winner" or silently rewriting either), so the file now honestly shows both hosts' independent commitments during the overlap; (b) the laptop's own local, never-commit `publish.enabled: false` override had leaked into a real commit (`26ccd36`, made from the laptop) — caught while merging this host's own pending commits back in, fixed in `6fbbab4` before this host pulled either. Also live-verified for the first time: this host's `lab-run.service` config also picked up `26ccd36`'s `m3_boundary_randomization_enabled: true` and the `eval/run.py`/`fee_schedule.yaml` changes cleanly through this same merge, then a `systemctl restart lab-run.service` (confirmed healthy: normal snapshot activity within seconds, `git rev-list` 0/0 against origin). Final `lab status` comparison ahead of retirement: this host 0 gaps in 24h on both tiers vs. the laptop's 145 (liquid) / 7 (tail) — the always-on host had already become the more reliable one, independent of the divergence bugs above. The laptop's final divergent state (a few hundred extra forecast rows unique to it) was backed up to the private results repo's own `laptop-final-snapshot-2026-07-13` branch, not merged into `main` — see `docs/OPERATIONS.md`'s retirement entry for why. One step remains outside any automated session's reach: the laptop's `PolymarketForecastLabWatchdog(Hourly)` scheduled tasks need `Unregister-ScheduledTask` from an **elevated** PowerShell to actually stop existing; until an operator runs that by hand, `data\PAUSE` on the laptop is the only thing stopping the hourly watchdog from resurrecting a now-pointless orchestrator there. |
| 2026-08-05 | **`lab learn` moved out of the orchestrator into its own `lab-learn.service` + `lab-learn.timer`** (monthly, 1st 04:00 UTC, dry-run, `MemoryMax=900M`). Cause: after the `database is locked` storm was fixed, learn still died through the orchestrator — this time genuinely OOM-killed, because a child process does not leave its parent's cgroup, so its peak was charged to `lab-run.service`'s budget on top of the collector's. Running it out-of-process was never memory isolation, only crash isolation. Same pattern `pmxt-scan.timer` has always used. Measuring it in its own cgroup then exposed two real defects, both fixed in code rather than configured around: the bootstrap training set was expanded into 1,967,376 Python dicts (~1.8 GB), and `estimate_rho_bar_m7` read 90 days of snapshots unprojected, order-book blobs included (>1.3 GB). Peak went 1747 MB (+1666 MB swap, still dying) → 900 MB, no swap, 105 s. Also in this change: the weekly report moved 06:00 → 14:00 UTC (it had been sitting inside the ≥ 5 h margin behind the nightly bundle that the spacing test requires, which had simply never checked `report_cron`); `pmxt-verify.timer` documented as disabled (the orchestrator schedules that pass itself at 17:00/21:00). Full writeup in `docs/OPERATIONS.md`. |
| 2026-08-16 | **Weekly jobs were firing a day late.** APScheduler's `from_crontab` reads day-of-week 0 as MONDAY, the opposite of standard cron, so `paper_export` and `report` had been running Mondays and `map_propose` Tuesdays while the config said Sunday and Monday — confirmed against the live stamps, not inferred. Weekdays are now names (`sun`, `mon`); hours unchanged, so the ordering rationale still holds. Also this week: `lab learn` given its own unit and timer after being OOM-killed inside the orchestrator's cgroup; the instance guard stopped classifying every `uv run lab <subcommand>` as a duplicate orchestrator (it would have killed the monthly learn run); Kalshi tiering moved onto measured order-book depth; and the collector survived 5 days 3 hours unattended with zero restarts and zero OOM events — the longest clean run on this host. |
| 2026-08-18 | **Results-repo LFS quota blown; db backup cadence cut to weekly, and a rejected ledger push unstuck.** Measured on the private `forecast-lab-results` mirror: **10.8GB of Git LFS storage across 131 objects** (1.56GB in HEAD alone) against GitHub free-tier allowances of 1GB storage and 1GB/month bandwidth. Cause is entirely `data/lab.db` -- now **1.08GB** and pushed whole every three days, so one push exceeds the whole monthly bandwidth on its own and every previous copy is stored forever (pushed sizes: 451 -> 534 -> 652 -> 835 -> 929 -> 1000 -> 1082MB). `publish.raw_data.db_interval_days` 3 -> 7 at the operator's direction; snapshots, exports, reports and `.env` unchanged. This slows the growth (~10 pushes/month -> ~4.3), it does not stop it: LFS keeps every version and has no delta compression, so the db needs a deduplicating store (restic-class) rather than a longer interval, and the already-stored 10.8GB will not be reclaimed by a history rewrite -- GitHub does not garbage-collect LFS objects. `config.yaml`'s own rationale comment, which claimed this interval made the db fit a free-tier LFS plan, was true when the db weighed hundreds of MB and is corrected in place. **Separately, found in the same pass:** that night's `ledger_commitment` push had been REJECTED (`! [rejected] master -> master (fetch first)`) because this checkout sat one commit behind the public repo after a docs push from the laptop, leaving the 2026-08-17 commitment committed-but-unpublished -- precisely the state `config.yaml` calls worthless ("an unpushed commitment on a public repo verifies nothing"). Rebased (2 local commits over 1 remote, clean) and pushed. Worth knowing this failure mode is silent: the job logs `pushed: false` and returns normally, and the next night's run retries, so it self-heals only if someone pulls. |
| 2026-08-18 | **Kalshi snapshot rounds split per tier and made concurrent; M4's two-pass eligibility bug fixed.** The venue-wide Kalshi round took ~60 min for 3,966 markets + 461 order books, so it overran its own 30-min interval (APScheduler dropped every second firing) and the liquid tier ran at the tail's cadence — against guardrail 13's 15-min liquid bound, which left 443 of 464 liquid Kalshi markets failing the freshness gate at forecast time every night. Rounds were latency-bound, not rate-bound (1.2 req/s against a ceiling of 8, every await sequential), so `snapshot_markets`/`snapshot_kalshi_markets` gained bounded concurrency and `job_kalshi_snapshot` became `job_kalshi_snap_liquid` (5 min) + `job_kalshi_snap_tail` (30 min). The token bucket still caps the rate — guardrail 8 is untouched. **Host-load note:** Kalshi now sustains ~8 req/s in bursts of ~2 min every 5 min instead of a flat 1.2 req/s; watch `lab-run`'s cgroup if its steady RSS moves. Polymarket has the same mechanism at `collect.snapshot_concurrency: 1` — unchanged behaviour — pending a decision on its own starved tail (~7-hour realized cadence, 831 tail markets with no snapshot at all). Also fixed: `run_forecast_job`'s ensemble pass re-derived eligibility 13-18 min after the base pass, silently emptying M4 on 08-11/14/16. PAP addenda 9.17-9.19 record all of it. |
| 2026-08-18 | **The collector was discarding most of its own scheduled firings.** APScheduler's default `misfire_grace_time` is 1s; a snapshot round runs back-to-back requests for minutes, so the loop is busy essentially always and firings were dropped rather than delayed. Measured over 10h45m: **146 liquid rounds against exactly ONE tail round** (~11 scheduled), with misfire warnings for every collector job. Effect at forecast time: Polymarket tail median snapshot age 410 min against a 90-min bound, 1,508 of 2,393 tail markets failing it, 844 with no snapshot at all. Every collector interval job now routes through `_add_interval_job` (grace = one full period, `coalesce`, `max_instances=1`). Note this is the SAME defect the 2026-07-14 audit fixed for `health_check` alone — if you add a scheduled job here, do not call `scheduler.add_job` directly. |
| 2026-08-18 | **Pushes to the public repo now recover from the collision they hit routinely.** Two hosts write to `polymarket-forecast-lab` by design (this VPS commits ledger commitments, pmxt proposals and paper exports; the laptop pushes docs), so a non-fast-forward rejection is the normal case. It happened twice on this date alone — a ledger commitment at 02:44 and a paper-export snapshot at 11:05 — and both jobs logged `pushed: false` and returned normally, leaving a cryptographic pre-registration committed but unpublished. New `lab/gitutil.py`'s `push_with_rebase` retries once behind `git pull --rebase --autostash` (autostash is required: `data/markets_map.yaml` is routinely modified-but-uncommitted here by design). Wired into `ledger_commitment.py`, `paper_export.py` and `m7_crossvenue.py`. **Deliberately NOT wired into `publish.py`** — the private results mirror is LFS-backed, a rebase there fires the smudge filter and pulls objects against an already-blown 1GB quota, and only this host pushes to it. If you ever hit a manual rejection here, the same recipe works by hand: stash, `git pull --rebase`, restore, push. |
| 2026-08-22 | **Public repo renamed** `polymarket-forecast-lab` -> `prediction-market-forecast-lab`. The old name understated the study and had become inaccurate: Kalshi now contributes more forecast markets per day than Polymarket (2,210 vs 1,515 on 08-19), and skill is scored against each venue's OWN price, never a single venue's. GitHub redirects the old URL, but both hosts' `origin` were repointed explicitly rather than left on the redirect. **Changelog rows above this one keep the old name on purpose** — they record what was true when written. The checkout path `/root/polymarket-forecast-lab` is UNCHANGED and must stay so: every systemd unit's `WorkingDirectory` depends on it, and renaming the directory would break the collector, the learn timer and the pmxt timers at once. |
| 2026-08-22 | **Backup audit, and the LFS rule changed to "only what plain git will not take".** The audit found the nightly path healthier than expected — every snapshot partition present in the mirror with byte-identical sizes, `.env.backup` sha256-identical to `.env`, the mirror fully pushed and `git lfs push --dry-run` showing zero objects awaiting upload — and two real gaps. **First, the M1/M1.x training set was never backed up at all**: `publish.py` had never mentioned `bootstrap`, so the mirror held a 594KB predecessor hand-committed on 07-08 while every refit since 08-02 (n_train 1,967,376) fitted on a 50MB file with no off-host copy. New `sync_bootstrap` mirrors it with the curated artifacts. **Second, the ledger's recovery point is 7 days** — a consequence of the 08-18 db_interval_days 3→7 change, quantified here for the first time: 90,767 forecast rows, 9,595 resolutions, 8,181 wealth_ledger rows existed only on this host at audit time. Snapshots have a 1-day RPO, so the *irreplaceable* append-only ledger is the worst-protected thing in the system; an incremental nightly ledger dump would fix it at a few MB a night and is NOT built. **LFS policy:** of 54 LFS objects in HEAD exactly one was over GitHub's 100MB hard limit (`data/lab.db`, 1,126MB); the other 53 totalled 519MB with a 20MB maximum. `*.parquet` therefore left LFS and existing objects were renormalized into ordinary git. This stops adding to the 10.8GB already stored — it does not reclaim it, GitHub does not garbage-collect LFS objects. The mirror's own `.gitattributes` is the authoritative statement of the rule and carries the measurement behind it. Cost, stated: snapshots now grow ordinary git history ~19MB/day, reaching GitHub's 5GB *soft* limit in roughly nine months — an email, not a rejection, and no bandwidth meter. |
| 2026-08-22 | **`/tmp` here is RAM, and the test suite can fill it.** Running the suite on this host wrote ~1GB into `/tmp`, which is a 987MB tmpfs — so it consumed RAM on a 1973MB box, drove `shared` to 874MB and free memory to 119MB, and made SQLite fail with `database or disk is full` mid-run. Cause was a defect committed the same hour: `sync_bootstrap` took its source from `PROJECT_ROOT` instead of config, so all 19 publish tests copied the real 50MB training set. Fixed by making it `storage.bootstrap_dir` like every other path — the suite went from 80s to 9.8s, which is the measurement that confirms it. **Standing rule for this host:** clear `/tmp/pytest-of-root` after running tests, or run them with `TMPDIR` on disk (`TMPDIR=/root/tmp uv run pytest`). A full tmpfs starves the collector, and `PrivateTmp=no` on `lab-run` means it shares the same one. |
| 2026-08-22 | **Nightly ledger increment closes the seven-day recovery point.** `data/lab.db` goes weekly, so the one irreplaceable artifact here had a 7-day RPO while the snapshots describing it had a 1-day one — measured five days after a push: 90,767 forecast rows, 9,595 resolutions and 588 evidence runs existed only on this host. `sync_ledger_increment` now writes one gzipped JSONL per **closed** UTC day per append-only table into the mirror's `ledger/` tree, in ordinary git (no LFS, `.jsonl.gz` is not in `.gitattributes`). **Stateless on purpose**: which days are mirrored is read from the files, never from a `meta` watermark that a restore or a db rollback would silently desynchronise. Newest-first and bounded per run, so the RPO drops immediately and history backfills behind. A pure reader — a test asserts it writes nothing to the database at all, since `forecasts` is guarded by an authorizer that denies UPDATE/DELETE. **Restore:** the files are plain JSONL, one row object per line with every column, so a table is rebuilt by reading them in date order and INSERTing — that is the whole procedure, and it does not need this codebase. `eval_runs` and `wealth_ledger` are deliberately absent: both are recomputable from what is here plus `markets`. |
| 2026-08-25 | **Four reliability changes, in the order they protect the paper.** H1's power now sits entirely in ~1,182 already-forecast clusters waiting to resolve before the freeze, so the job until 2026-12-31 is keeping collection intact rather than adding anything. **(1) Coverage-regression watchdog** (`status.coverage_regressions`): each (model, venue) series compared against its OWN trailing median, flagged below 50%, logged at ERROR from the nightly bundle and shown in `lab status`. Replayed over the real August incidents it flags the Kalshi blackout on **day one** rather than day six. **(2) httpx/httpcore quieted to WARNING** — ~507,000 lines/day had been holding journald's 300MB cap to ~16 hours of retention, which cost real diagnosis three times during the audit week. **(3) Batched write transactions**: the forecast pass held one lock 02:00-02:20 and eval 02:21-02:50, so collector jobs firing inside those windows died with `database is locked` (seven in one night). Now 250 rows per commit in `run_forecasts` and one transaction per model in `run_eval` — which also means an interrupted run keeps what it wrote, suiting an append-only ledger. **(4) `journal_size_limit=64MB`**: SQLite never shrinks the -wal file on its own, and one burst of heavy writing had left 1,195MB of WAL beside a 1,302MB database. |
| 2026-08-25 | **Batched commits checked against the backup invariant, and the ledger dump made verifiable.** Both `ledger_commitment.py` and the nightly increment rest on one assumption: **a closed UTC day never gains rows**. Batching changed the crash case from "lose the whole run" to "keep a committed prefix", so that assumption was re-checked rather than carried forward — measured across every committed day, **zero** gained rows after their commitment, and recent days show exactly 3 distinct forecast timestamps (base pass, M6, M7). A same-day retry completes the day via `_due`; the next day's run stamps its own date. The invariant holds. What was genuinely missing: the increment dump recorded nothing, so a stale file was indistinguishable from a current one. It now writes `ledger/manifest.jsonl` (row count + sha256 per day, appended never rewritten) and `verify_ledger_increment` checks both — separating `digest_mismatch` (the file is not the file that was written) from `row_count_mismatch` (a closed day moved, i.e. the invariant broke). |
| 2026-09-07 | **Kalshi stopped snapshotting sports markets outside the null-control sample** (PAP 9.26). The football season listed **13,290 new Kalshi sports markets since 08-20**, taking sports to **11,625 of 16,673 markets in the snapshotted tiers (69.7%)**. The tail round grew to ~16,050 markets and took **~86 minutes against a 30-minute interval**, so APScheduler skipped two firings in three (`max_instances=1`) and the realized grid sat exactly on guardrail 13's 90-minute bound. Result: the 02:00 forecast pass skipped **4,959 markets on stale prices**, and Kalshi's daily coverage fell from ~2,400 distinct markets to **10-33** on 08-30 and 09-02..09-07. None of the starved markets were sports — the eligibility filter drops those first — so the budget was being spent on the population §3 excludes, at the expense of the one under study. The round now skips unsampled sports (~4,400 markets, ~24 min). **Read `lab status` accordingly:** the tier line now prints `tracked=N (snapshotted=M, unsampled_sports=K)` — `tracked` is no longer the working set, and a large `unsampled_sports` is expected, not a fault. Reversible with `universe.null_control.snapshot_unsampled: true`. **Two things this does NOT fix, both measured today.** (1) The **liquid** round takes ~10 minutes against its 5-minute interval (1,071 markets x 2 requests at ~3.6 req/s, latency-bound below the 8 req/s ceiling); after this change ~730 markets, ~7 minutes — still over, still inside the 15-minute freshness bound, with little margin. (2) The **universe sync is diluted by the same flood**: known Kalshi series went from ~285 to **827** (198 of them sports), and at `max_series_per_sync: 40` a full rotation now takes **~21 hours instead of ~9**, with cycles returning `markets_seen: 0` for hours at a time. Stale `active`/`closed`/`end_date_iso` flags are what caused the six-day blackout of PAP 9.17, so this one is worth watching: `grep 'kalshi universe sync complete' data/logs/lab.jsonl \| tail`, and `forecast: skipped markets already past their end date` in the nightly bundle (156 today, and it is the number to watch grow). |
| 2026-09-07 | **Measured after the change above, same day — including one prediction it falsifies.** Kalshi rounds on the new code: **tail 4,551 markets** (12,233 unsampled sports skipped), 15:14:49→15:42:15 = **27m26s** and 15:44:53→15:59:15 = **14m22s**, both inside the 30-minute interval against ~86 minutes and two skipped firings in three before it. **Liquid 722-723 markets** (348-354 skipped; the count moves because the sample rotates as markets close), **4m39s** — so the liquid round now fits its 5-minute interval too, which the row above predicted it would NOT (`~7 minutes, still over`). That prediction was wrong in the safe direction and is corrected here rather than quietly. A second tail round-done line 32 seconds after the first, with `written: 0`, is the snapshot writer's own (ts_bucket, condition_id) dedup (guardrail 7) absorbing a coalesced firing — no data effect. Still unverified at the time of writing: the forecast pass runs at 02:00 UTC, so whether `skipped markets with stale snapshots` falls from 4,959 and Kalshi's daily coverage returns to ~2,400 distinct markets is visible only on the next nightly bundle. **The universe-sync dilution is unchanged and remains the thing to watch** (827 known series, ~21h rotation) — it is not addressed by this change. |
| 2026-09-08 | **The Kalshi universe sync was stalled, not slow — rotation cursor added** (PAP 9.27). 837 series known, 606 carrying open markets, and hours-since-sync over those 606 measured **p50 383, p90 770, max 1,199** against a configured ~26-hour rotation. Cause: `_series_sync_order` ordered on `MAX(last_synced_ts)` from market rows, but a series returning no OPEN markets upserts nothing, so its key never moved, it stayed oldest, and a stable sort handed back the same head every cycle — 231 dead series against ~32 slots pinned the queue (hence `markets_seen: 0` at 12:05, 13:05 and 14:05 on 09-07). Now a `kalshi_series_sync` table stamps every series the sync *walks* — success, empty, or fetch failure — and the rotation orders on that; the known/unseen partition deliberately still comes from the markets table (re-keying it would drag ~10,700 dormant series into `known`, the failure the function's own docstring records). `SCHEMA_VERSION` 13 → 14. **Two companion wedges of the same class:** `unresolved_kalshi_markets` had `LIMIT` with no `ORDER BY` and its watcher stamped nothing (July's Gamma lesson, never applied here); and `unresolved_closed_markets` was never narrowed to Polymarket after Phase 10 — measured 961 Manifold + 48 Kalshi rows in a 200-row cycle, two wasted Gamma requests each, and it was stamping `resolution_checked_ts` on them, so the global `oldest_check_age_h` could look healthy on Gamma's stamps while another venue's watcher was wedged. **`lab status` gains what nothing could previously see:** `last_synced_ts` had exactly one reader in the whole codebase — the sync's own ordering — so a 383-hour stall was invisible. There is now a per-venue watcher block (`backlog`, `never_checked`, `oldest_check`, `active_past_end`) and a Kalshi `sync rotation` line (p50/p90/max age, cursor rows, series empty 3+ cycles), plus `cycle_seconds` in the sync's log line — load-bearing, because `misfire_grace_time` is 3600 with `max_instances=1`, so a sync overrunning its hour runs late and silently halves the rotation just restored. **Expect on deploy:** the Polymarket `backlog` figure drops by ~1,009 (the number becoming true, not the backlog draining), and `oldest_check_age_h` drifts up for a sweep or two until the fixed Kalshi watcher takes over its own stamping. **Verify at +30h:** `uv run lab status` → Kalshi sync-rotation p50 < 26 and max < 30; no three consecutive cycles with `markets_seen: 0`; `cycle_seconds` well under 3600; `grep 'past their end date' data/logs/*.jsonl` below 156. **Not done deliberately:** `max_series_per_sync` stays 40 (a guardrail-8 decision needing the new `cycle_seconds` first), and the discovery half of the rotation is wedged on a venue-supplied key — fixing it would sweep ~10,700 dormant series and expand the universe, so it is measured and left alone. |
| 2026-09-08 | **The weekly paper export outgrew GitHub's 100 MB per-file limit and had blocked ALL publication from this host** (PAP 9.28). `docs/paper_exports/2026-09-06.jsonl` reached 115 MB; the pre-receive hook scans every blob in the pushed range, so one oversized file refused the whole push and left three commits stuck — including the **2026-09-06 ledger commitment**, which `config.yaml` itself says verifies nothing while unpushed. It failed silently because `gitutil._is_non_fast_forward` matches `[rejected] … (fetch first)`, and a hook rejection is a different class. From 2026-09-13 the snapshot is written as `YYYY-MM-DD.jsonl.gz` (streaming, atomic via a `.tmp` + rename, `mtime=0` so identical rows give identical bytes); measured 16.5× on the 08-30 file (96,133,567 → 5,823,204 B). `lab export --paper --out <path>` still writes plain JSONL unless the path ends in `.gz`. **Unblocking the stuck range — the file must leave the COMMIT, not the working tree:** `cd /root/polymarket-forecast-lab && git log --oneline -4` (confirm the three unpushed commits), then `git rebase --onto 5ae68dc^ 5ae68dc` to drop that one commit while keeping the markets-map and ledger commits with their own identities (a `reset --soft` would collapse all three and destroy the ledger commitment's commit), then `git pull --rebase --autostash && git push`. Verify BEFORE pushing that no oversized blob remains in the range: `git rev-list origin/master..HEAD \| git cat-file --batch-check='%(objectsize) %(rest)' --batch-all-objects \| sort -rn \| head` — or simply `git diff --stat origin/master..HEAD`. Rollback is the reflog (`git reflog`, `git reset --hard HEAD@{n}`); nothing is lost because every export is a cumulative superset, so the dropped 2026-09-06 file is fully contained in the next one. **Never force-push this repo** — the surgery is on unpushed commits only, and published history through `2026-08-30` must stay byte-for-byte as it is. |
| 2026-09-08 | **Rotation dedup, found by watching the first cycle after the cursor shipped.** That cycle logged `series: 40` but wrote only **33** rows to `kalshi_series_sync`: a series returned under more than one configured category appeared twice in the candidate list, so ~17% of an hourly budget was spent fetching the same series again — and the ~26-hour rotation arithmetic in PAP 9.27 assumes 40 distinct series a cycle, not 40 slots. `_series_sync_order` now deduplicates candidates (first occurrence wins) before partitioning, so the cap budgets series. Also confirmed healthy on that cycle: `cycle_seconds: 61` against a 3600-second interval, so the sync has ample headroom and cannot run late under `max_instances=1`. |
| 2026-09-08 | **Three decisions taken with 9.27's own instrumentation in hand** (PAP 9.29). **(1) The discovery half of the Kalshi rotation was wedged too**, on a key we do not own: unseen series were ordered by the venue's `last_updated_ts` alone, so an unproductive one kept its position forever and the slice re-walked the same head. The attempt cursor now orders that half as well (never-attempted first, then least-recently-attempted). **This expands the observed universe** — ~10,700 unseen series swept at 9 a cycle is ~50 days, first full pass near end of October — so it is declared, not filed as a bug fix. **(2) `max_series_per_sync` 40 → 48**, taken only because `cycle_seconds` answered the open question: 40 series in **61 seconds** against a 3,600-second interval. Gives ~21.5h rotation instead of ~26; 48 requests an hour is ~0.013 req/s against a ceiling of 8, so guardrail 8 is untouched. **(3) The paper-export manifest now carries `rows_sha256`** and `scripts/verify_paper_export.py` exists — Phase 15's acceptance criterion had named a validation script that was never written, and until today a published export was checkable only by counting its lines. Verify any export with `python scripts/verify_paper_export.py docs/paper_exports/<date>.jsonl.gz`; the pre-2026-09-08 files have no digest and the verifier prints SKIP rather than passing quietly. **Watch after this deploy:** the Kalshi tail snapshot round (4,551 markets, ~15–27 min against a 30-minute interval) is the constraint discovery pushes on — 9.26's filter blocks a sports flood, but a large economics/politics discovery could still crowd it. The coverage watchdog and the new `sync rotation` line in `lab status` are where that shows. |
| 2026-09-09 | **Write-lock contention, self-inflicted and now bounded.** `database is locked` errors ran 5–8/day for weeks; on 09-09 they hit **98** — `job_resolutions` 39, `job_kalshi_resolutions` 34, `job_manifold_sync` 19, `job_sync` 18, `job_kalshi_sync` 15. Cause was two-sided. **Mine:** the 09-08 Kalshi watcher change stamps `resolution_checked_ts` per candidate, so a second watcher began issuing up to 200 separate write transactions every 30 minutes. **Pre-existing:** `sync_universe` (Polymarket) held **one** transaction across every upsert in the whole universe, and SQLite permits exactly one writer — so everything else queued behind it and gave up at `busy_timeout` (30s). Fixed on both sides: both resolution watchers now stamp the entire batch in **one** transaction before fetching anything (which also strengthens the round-robin — every candidate rotates before any is fetched, so a mid-cycle crash cannot leave the queue head unrotated), `sync_universe` commits per event, and `sync_kalshi_universe` commits every 200 markets *inside* a series as well as between series (series are no longer small: KXCYCLINGSTAGE alone carries 1,000). Same reasoning as the 250-row batch put into `run_forecasts` on 2026-08-25; these call sites never got it. **Watch:** `grep -c 'database is locked' data/logs/lab.jsonl` — expect a return to single digits per day, and treat a rise as a sign that some job has grown a long transaction again. |
| 2026-09-09 | **Why 361 series with open markets went unwalked — it was the lock regression above, not the rotation.** Worth recording because the obvious suspect was wrong twice. First guess: those series are not returned by the category listing, so they never become candidates. Measured against the live venue — 360 of the 361 **are** in the listing (Sports 3,661 series, Entertainment 2,562, Politics 2,316, Elections 1,735, Economics 804, Climate 385, World 149; 11,500 distinct). Second guess: they sort late. Reproduced the ordering exactly against live candidates — they sit at queue positions **3 to 461, median 271**, i.e. at the very front, keyed on `last_synced_ts` from 2026-08-21. At 39 known slots a cycle the queue reaches position 461 in twelve cycles and twenty-three had run. The actual cause: `known` holds 894 series but only **432** carried a cursor, because `job_kalshi_sync` aborted on `database is locked` **15 times that day** and everything uncommitted in a dying cycle rolls back — each abort discards the rest of that rotation. **The lesson for next time: if series stop being walked, check for aborted cycles before suspecting the ordering.** `grep 'job_kalshi_sync' data/logs/lab.jsonl \| grep -c 'raised an exception'`. The per-200-market commits added the same day mean an aborted cycle now keeps its prefix instead of losing the lot. |
| 2026-09-25 | **Audit found four live failures; all four fixed the same morning.** **(1) Orchestrator OOM-killed hourly since 09-24 17:10** (twelve kills in thirteen hours, each one dropping in-flight snapshot rounds). The weekly `lab report` child had outgrown memory with the 2.1GB db (first OOM 09-20 14:04), crossed its 192h control age on 09-24, and the catch-up — which has no backoff, a failure records no success — restarted it every hour. The out-of-process design says an OOM "lands on the child while collection keeps running", but the child lives in `lab-run.service`'s cgroup and systemd's default `OOMPolicy=stop` stops the whole unit on any OOM kill inside it. Fixed: drop-in `/etc/systemd/system/lab-run.service.d/oom-policy.conf` sets **`OOMPolicy=continue`**; batch children get `oom_score_adj=1000` so the kernel always picks them over the collector; `report` is excluded from catch-up (`runner.NO_CATCH_UP` — the weekly cron still runs it, `lab report` on demand). The report's own memory growth is **not** yet fixed: expect the weekly render to fail until it is, harmlessly now. **(2) `database is locked` 112–168/day** — 84 of 94 Kalshi universe syncs and ~80% of resolution-watcher runs died at busy_timeout. My 2026-09-09 fix did not hold (checked over ten minutes and called done). Root cause: the 08-25 batching bounded analytics write locks by row count, not by time — `run_forecasts` held an open transaction across M3's LLM calls and M5's network requests between 250-row commits, and `run_eval` held one per model through every bootstrap. Now the forecast loop closes any open transaction before each model's `forecast()`, and eval commits each row as written. **(3) Off-host backup stuck since 09-24 03:01** — GitHub refused the weekly 2.14GB `lab.db` ("This repository exceeded its LFS budget") and every nightly ledger increment queued behind that commit. The refusal was only a field in an INFO line, and the `backup` heartbeat was sent regardless. Range repaired by hand (`git reset --soft origin/main`, `git rm --cached data/lab.db`, `data/lab.db` added to the mirror's `.gitignore`, pushed as `0f72142`); `db_enabled: false`; a refused push now logs ERROR; the heartbeat and interval stamps now require a push that actually succeeded; `reference/` (markets that carry forecasts, their events, model_versions — deterministic gzip JSONL, plain git) replaces the db as the weekly metadata backup. **The last full db off the host is the 2026-09-16 push** — a current full copy needs a non-LFS store (object storage), which is an account decision. **(4) Kalshi's third blackout, since 09-18** (8–41 markets/day against ~3,800; 7,914 skipped on stale prices on 09-25): the rounds had outgrown the rate budget at one request per market — ~1,800 liquid markets × 2 requests every 5 min is roughly the whole 8 req/s, starving the ~8,200-market tail. Snapshot rounds now fetch market objects ~100 per request (`/markets?tickers=`, verified field-identical against the live API); any ticker a bulk response omits is fetched singly, as before. First measurement: the liquid round went from ~10 min to **3m37s** for 1,802 markets. |
| 2026-09-25 | **Measured after the bulk-fetch deploy:** the Kalshi tail round ran **07:36:23 → 07:37:06, 43 seconds for 10,452 markets** (9,841 written), against about an hour per round that morning; liquid rounds every ~5 minutes at ~3.5 minutes each; zero bulk failures, 2 single-fetch fallbacks failing (delisted markets still flagged open), zero `database is locked` since the 06:53 deploy, zero OOM kills since 07:00. The weekly `lab report` render completed in a memory-capped scope in ~6 minutes, CLV phase at 459MB (was 700–800MB and dying); the heaviest phase is now `shadow` at 649MB — the next thing to watch. **Also deployed:** PAP 9.31's evaluation changes — `forecasts.days_to_resolution_at_ts` (SCHEMA_VERSION 15, forward-only), stated-horizon strata `_hs_` as primary, realized `_hr_` as a confirmatory-only sensitivity check, the `confirmatory` window, and the Kalshi exclusion windows applied to every Kalshi eval row. Expect tonight's eval to write more rows (one more window per stratum) and every Kalshi number to move — it becomes what the plan said it was. |
| 2026-09-25 | **The heartbeat now reports data health, not only process health.** Every large loss in this project was detected and logged and reached nobody: three Kalshi blackouts (21 of 81 confirmatory days) — the coverage watchdog fired ERROR on day one of the third — and a backup that stopped leaving the host while its heartbeat kept pinging success. Worse, `collector` and `backup` share one `HEARTBEAT_URL` and the collector pings every 5 minutes, so even an honest skipped backup ping signalled nothing. Now two **alarms** live in `meta` (`alarm:coverage`, set/cleared by each nightly forecast job's watchdog; `alarm:backup`, set on the first refused push and cleared by the next push that actually lands). While any alarm is set, the collector's 5-minute ping becomes **`POST <HEARTBEAT_URL>/fail`** with the reason as the body — healthchecks.io records it and puts it in the alert — and if the endpoint has no `/fail` route, nothing is sent at all, so the grace period alerts instead: an alarm state never reports success. **What this means for the operator: the healthchecks check going DOWN no longer only means "collector dead" — open the check's event log for the reason, or run `lab status`, which prints `!! ALARM [name] (heartbeat reporting FAIL): <reason>`.** §12 is unchanged in substance: this code still only emits an outbound ping; the external service does the notifying. Also fixed while testing it: a night with nothing new to commit used to count as "backed up" even when last night's refused commit was still unpushed; `publish` now retries unpushed commits on quiet nights and reports `pushed=True` only when nothing on the host is missing from the remote. |
| 2026-09-29 | **Audit of the 09-25 deploy, and what it found.** Held: Kalshi coverage back to 5,184 / 5,534 / 6,413 markets on 09-26/27/28 (8–41 in the blackout); zero OOM kills, zero restarts and zero `database is locked` since 09-25; every nightly backup pushed; the last 20 ledger commitments re-verify against the DB; the 09-27 paper export verifies (308,332 rows). Found and fixed today, in deployment order: **(1) PAP 9.35** — every statistic scored "whatever has resolved by tonight", which admits a still-open "by date" market only if it went YES: H1's stated ≥30-day stratum held 45 such Polymarket clusters (79% YES) and the >90-day stratum nothing else. A forecast now enters any statistic (eval, report MDE, learning-loop readers, M4 weight fit, MWU replay, new wealth-ledger rows) only once its stated end date is 7 days past; the old rule is the `uncensored` robustness check. **Expect tonight's eval to show fewer Polymarket rows and clusters, and the >90-day stratum to vanish until October.** **(2) PAP 9.36** — the Kalshi null control had fallen to 56 → 7 → 2 markets/day: `random.sample` re-dealt the sample whenever the pool changed, so the snapshot round and the forecast pass drew different samples. Membership is now the 150 smallest `sha256(seed:venue:id)` per venue; the Kalshi snapshot filter draws 25% wider. **(3) PAP 9.37** — RPS was computed on an invalid event set (Kalshi ladders, categorical events in arbitrary order, events dropped when an unforecast leg won) and ignored each row's own scope; it now scores only complete, ordered Polymarket negRisk distributions from the row's own rows. Only 22 events qualify historically, so RPS will read INSUFFICIENT; earlier values are withdrawn. It also stops ~97k warnings a night. **(4) PAP 9.38** — "once a day" is a calendar rule (a late pass had cost 583 Polymarket markets their 09-26 forecasts), and M3 evidence is bounded by the row's frozen timestamp (6 of 6,956 rows had taken an item published after it). **(5)** Markets that left the active listing are resolution-checked within a day instead of at their end date (Polymarket: 2,271 such markets; 10 of 12 sampled were already resolved, one since July); Kalshi rounds flag markets whose fetched status says trading is over. **Expect the Polymarket watcher backlog in `lab status` to jump by ~2,300 and drain over the next day — that is the working set becoming true, not a stall.** **(6)** The matched-pair job snapshots only open legs (71 of 212 Polymarket legs were 404s every 2 min; 38% of firings skipped). **(7)** Ops: 20 log rotations instead of 5 (~2.3 days of history on 09-28); fetch failures log their error type; the heartbeat retries a transport failure twice; the weekly report values the shadow book from its own ~14 markets (861 MB peak before). **Observed, not changed:** the Polymarket universe sync reads active events by volume and Gamma's offset cap stops it at ~2,100 events (page 21), so the universe is the top ~2,100 events by volume at each sync; the Kalshi sync rotation now spans 1,317 live series (p90 31 h). |
| 2026-09-30 | **First night under the 09-29 rules, checked.** Held: no restarts, OOM kills, lock errors or tracebacks; forecast → eval → backup → commitment all completed (eval 547 rows, no >90-day stratum, RPS on 6 rows, H1's `confirmatory_hs_30to90d` for `m1_debiased` = 140 clusters); the M3 dossiers carry the row's timestamp; the Kalshi null control rose from 2–3 to 64 markets/day, Polymarket's from ~40 to 59; the Polymarket watcher checked every newly eligible market within hours (2,271 → 563 still open) and recorded 3,320 outcomes, 1,851 of them early resolutions that had been invisible until their end dates; the log now grows ~13 MB/day. **Broke:** at the 02:00 freeze 2,510 markets were skipped as stale — the Kalshi liquid tier (1,650 forecast on 09-29, 77 on 09-30). The liquid round fetched a full order-book ladder for every one of 2,516 markets (5m20s against a 5-minute interval), every second firing was skipped, and the newest complete liquid snapshot was 15m03s old at 02:00:03, three seconds past guardrail 13. Fixed at 10:55: each liquid round fetches ladders for one market in three, rotating (`venues.kalshi.ladder_every_n_rounds: 3`) — rounds measured at **1m54s** with ~850 ladders each, no skipped firings. Disclosed as PAP 9.39, no exclusion window. **Also:** the Kalshi resolution watcher could not keep up with a sports day (8,265 in its backlog, 7,617 never checked, 6,998 of them sports that closed on 09-29/30, at 200 per half hour); it now prefetches ~100 markets per request (finalized ones included, verified live) and takes up to `resolution_backlog_limit: 2000` a cycle. **Also:** the matched-pair job kept skipping firings because its ~140 Polymarket legs were awaited one book at a time (rounds 30–161 s, median 92, against a 2-minute interval); it now runs at the tier rounds' concurrency. **Open:** the Polymarket resolution watcher is similarly sequential (~16 minutes for 200 candidates in the startup cycle) — within its 30-minute interval, so left alone. |
| 2026-09-30 | **Four research-design items, on request.** **(1) The confirmatory analysis instant is fixed (PAP 9.40):** `lab eval --as-of 2027-01-31T00:00:00+00:00` (`CONFIRMATORY_AS_OF`), chosen from the stated-end-date distribution alone — H1's stratum from forecasts already made would hold 905 clusters on 12-31, 1,433 on 01-31 — and the confirmatory window now actually ends at the freeze in code (it had no upper bound). 9.33's "~150 clusters is the honest size of the primary test" is corrected: that was the count scoreable that day. **(2) H2 has a net-of-cost statistic on every forecast (PAP 9.41, schema 17):** each scored row bets its side at the touch plus the venue fee, 0.2× Kelly capped at 5%, log bankroll multiple; `eval_runs.net_growth` + CS + bet share; report section "H2 net of costs". Registered before any value was computed; first values after tonight's eval. **(3) The pmxt scan was rebuilt:** twenty fixed keywords behind an `updated_since` watermark had stopped finding anything (0 candidates at 05:00; confirmed pairs 123 → 70 → 21 a month). A query-less crawl was tried and abandoned (pmxt held deeper pages 900 s and returned empty bodies); the scan now looks up each usable Polymarket market by slug — never-asked first, stamped on every attempt, 300 per timed run, `--full` for all, 60 s bound per lookup on a worker thread — and merges candidates into the file instead of overwriting. A full pass over 2,044 unpaired markets was started at 13:49 UTC. **Pairs still need a human `lab map confirm`**; nothing is auto-confirmed. **(4) Restore drill** — see the drill log in `docs/OPERATIONS.md`: every forecast back with its id, all 86 committed dates verifying, the H1-family statistics identical; the one gap (markets newer than the weekly reference dump) is closed by `reference/markets_daily/` from tonight. |
| 2026-09-30 (evening) | **The pmxt lookups, second fix — the row above overstated the first.** The 13:49 pass never got far and was stopped: about half of pmxt's answers never came, and the "60 s bound on a worker thread" abandoned each hung request with its socket still open. Cause: pmxt's generated REST layer hands urllib3 `timeout=None` (wait forever) unless a call brings its own `_request_timeout`, which the Router never does — so `socket.setdefaulttimeout()` changed nothing. Every client the scan builds now carries a 15 s timeout per request (urllib3 re-asks up to 3 times); lookups run 3 at a time, at most one new one a second; a run stops once 27 of the last 30 fail; a second scan exits on `data/pmxt_scan.lock` instead of racing the first. **Also fixed, in `verify_pmxt_candidates`:** it blanked the whole candidates file at the end — erasing whatever a scan appended while it ran, which the 17:00 scan and the 17:00 verify now do by schedule — and a `BudgetExceeded` mid-run discarded the proposals already made; it now removes only the candidates it got through and stops cleanly at the cap. **Measured:** full pass 16:38–17:20 UTC, 2,046 markets, 9 failed lookups, 145 with a new Kalshi match; the 17:00 timer run exited on the lock; the 17:00 verify took the 75 candidates written so far (74 proposed) while the 70 appended during and after it survived; a manual `lab map pmxt-verify` at 17:20 proposed 69 more — **143 proposals from one pass**, against 21 pairs confirmed in all of September. They wait in `proposed` for a human. |
| 2026-10-09 | **Week check (10-01..10-09), one fix.** Held: Kalshi liquid forecasts back from 548 (09-30) to 1,625–1,762 a night; stale skips at the 02:00 freeze 18–80 until 10-09 (896, most of them forecast at the 06:06 catch-up); `net_growth` on every eval row from 10-01; `reference/markets_daily/` in the mirror nightly; every ledger commitment pushed; the null control at 60–82 (Kalshi) and 51–65 (Polymarket) markets a day of the 150 sampled; the 10-01 `lab learn` dry-run completed (900 MB peak, its MemoryMax, plus 71 MB swap); timed pmxt runs 300 lookups each, 0 failures. **Fixed:** `lab status` no longer returned within 10 minutes, and the hourly health check had grown from ~5.5 to ~11 minutes of CPU an hour — `_kalshi_sync_rotation`'s correlated EXISTS rescanned every open Kalshi market for each of 4,471 cursor rows (2,751 on 09-30; discovery adds ~200 dormant series a day). An uncorrelated IN takes 0.46 s; `lab status` 37 s; the health check 40–80 s. The dashboard's opening page calls the same function. **Open — memory:** the orchestrator was OOM-killed twice (10-07 04:37 during publish, 10-09 04:05 after eval), both times the main process at ~1.39 GB anon RSS against lab-run's 1.4 GiB MemoryMax. systemd restarted it within ~10 s and the hourly catch-up re-ran the bundle, so nothing was lost, but the nightly backup and ledger commitment landed ~4 h late (07:34, 08:38). Forecast and eval run in-process, so their peaks stack on the collector's resident set, and the universe they cover keeps growing (Kalshi markets 120,889 → 178,658 in eight days). **Open — capacity:** Polymarket watcher oldest check 6.6 h → 63.7 h (backlog 17,925); Kalshi sync rotation p90 33.5 h → 47.1 h, markets active past their end date 903 → 1,795 (9.17's mechanism). **Waiting on a human:** 184 pmxt-proposed pairs, none confirmed since 09-30. |
| 2026-10-11 | **Two nights after the 10-09 changes, and one loss.** Held: no OOM kill or restart since forecast and eval moved into child processes; backup and ledger commitment at 04:59 and 04:42 (07:34 and 08:38 on the OOM nights); the Polymarket null control at 143–159 markets a day (61–65 before 9.42); M7 at 179–180 markets a day after the operator confirmed 187 pmxt pairs (401 in all). **Lost:** at the 02:00 pass on 10-10 and 10-11 ~1,280 Polymarket tail markets were skipped as stale, and the venue's non-sports coverage halved (1,346 → 619 / 636). The 15:58 restart on 10-09 had put the hourly tail round at :58, and a round still running at 02:00 leaves the newest complete one labelled two hours back. Fixed by anchoring the round at :05 (a `start_date` on its IntervalTrigger), deployed 04:59 on 10-11. A capped catch-up pass at 05:13 (`systemd-run`, MemoryMax 800M raised to 1100M at runtime) forecast the 1,029 markets 10-11 had missed. PAP 9.43. **Found on the way:** M6 and M7 write a second forecast whenever a second pass runs in a day — they have no due check (179 / 37 on 10-11; also 10-07 and 10-09 after the automatic catch-ups). 9.5's `dedup_daily` check already covers these rows. Separately, M6's writer pairs against the latest snapshot without a freshness check. **Lesson:** a deploy restart moves every interval job's phase. Do not restart between ~01:30 and 02:00 UTC, and check the next 02:00 pass after any restart. |
| 2026-10-12 | **First night under the 10-11 fixes, and two more found.** Held: 40 stale skips at 02:00 (1,286 the night before); Polymarket non-sports coverage back to 1,310, plus 280 null-control sports markets; no same-day duplicates on a two-pass day; M6 wrote 0 and M7 182; no OOM. **Broke:** the 02:00 forecast child died at 02:32 on `database is locked`. Between 02:30 and 02:32 the Kalshi resolution watcher had fetched omitted markets one at a time inside an uncommitted batch of resolutions, past the 30 s busy timeout. The hourly catch-up re-ran the bundle at 05:01 (complete 06:22). Fixed by fetching omitted markets before the write loop (acc9b1d). **False alarm:** the coverage watchdog flagged M6 (0 against its old median of 40, which 9.44 explains) and raised the heartbeat's `/fail`. M6 is now exempt as event-driven (f9c5528), and the alarm was cleared by hand. Restarted 11:27 UTC; the tail round stays at :05. The operator confirmed 3 more pairs (404 in all). |
| 2026-10-14 | **The 11-01 `lab learn` would have been OOM-killed; fixed before it ran.** A dry run under the unit's own 900 MB cap died at ~4 minutes (900 MB + all 256 MB of swap; 10-01 had already peaked at exactly 900 MB). Profiled phase by phase: `fit_m4_extremization` peaked at 935 MB because `_pairwise_logit_correlations_by_category` `fetchall()`ed every forecast of every pooled model (~2M rows) — the nightly MWU calls the same function once per category — and `fit_m7_extremization` at 1,068 MB because `estimate_rho_bar_m7` read 90 days of every confirmed pair's two-minute snapshots (404 pairs) to keep one value per market and day. Both now stream: co-moments folded in (condition_id, ts) order (Welford; equal to `np.corrcoef` to 1e-9 in a test), and each day reduced to its last mid as it is read (822d985). The process peak is now 720 MB, set by the unchanged bootstrap refit, and M7's step went from 126 s to 10 s. A dry run under the old 900M cap then succeeded, but it sat at the cap (112 MB of swap), so headroom was added rather than relied on: `MemoryMax=1100M` (the run then peaked at 1.0 GB with no swap), and the timer moved from 04:00 to **08:30 UTC on the 1st** (both as drop-ins), clear of the nightly bundle, which now runs to ~06:00 and shares host memory. Raising the cap came after the cause was fixed, not instead of it. |
| 2026-10-14 (later) | **First learning applied since 08-02, selectively (PAP 9.45).** `lab learn --apply --only m2_baserates,m4_weights,m3_params` (new `--only`, 3249ed5): active `m4_weights` v249, `m3_params` v1 (first fit: k 0.08, τ 3, cap 1.2), `m2_baserates` v7. The hypothesis models stay frozen: `m1_curves` v1, `m1_hier_curves` v1, `m5_macro_sd` v4, both extremizations. **Found while applying:** `save_artifact` numbered a new artifact as the count of existing files + 1. With `m2_baserates_v5.json` absent, it handed out v6 on 07-07, 08-02 and 10-14, each time overwriting the file the registry's earlier v6 rows pointed at. An audit of every `model_versions` row found these the only true overwrites. The other 17 hash mismatches are line endings: registered on the Windows laptop (CRLF), copied to the VPS as LF on 07-08, with the same content. Every active hypothesis artifact is intact. Fixed: numbering is now the highest version + 1, opened with `x` (a757039). The 08-02 v6 (row 122, the version active until today) was restored from the results mirror (commit b8c71c1) and verifies against its hash again. Today's mis-numbered save (row 273) is kept in `data/models/archive/`, and M2 was re-applied as v7. The 07-07 v6 (row 26, retired on 08-02) is lost: it was overwritten before the mirror's first copy. |
| 2026-10-15 | **LLM provider outage stretched the forecast pass to five hours.** DeepSeek (M3/M3b) was down 02:00–~04:05 (503, bodies without `choices`, resets); with a 120 s timeout per call and markets taken one after another, each failing market cost ~15 minutes, and the pass ran 02:00–06:58 (eval 08:13, ledger commitment 08:45). Data lost: M3/M3b forecasts on ~6 markets; every other model complete. A whole-day outage would have held the nightly bundle ~30 hours. Fixed (d19fd2c): after 3 consecutive failed calls the client raises `LlmUnavailable` (a `BudgetExceeded`) without calling, so the pass disables M3/M3b for the night and the rest carries on. Also from the same check: the two kernel OOM kills since 10-12 were the dashboard at its 500M cap (14:41 on 10-14) and the deliberate learn dry run (14:48), not lab-run. |
| 2026-10-17 | **The orchestrator itself was OOM-killed, and the cause was the snapshot writer.** At 04:27 the kernel killed the nightly eval child (185 MB) and then `lab run` (pid 922776, up since 10-12, **1.2 GB anon**). systemd restarted it at 04:28; the 10-16 ledger commitment landed at 18:17 after an hourly catch-up re-ran the bundle. A per-minute sampler of the orchestrator's `/proc` (`/root/memsample.sh` → `/root/memsample.log`, nice 19) found transient spikes at the end of every snapshot round, growing with the day: `SnapshotStore.append` read the WHOLE day's partition, order-book blobs included, concatenated and rewrote it on every round (~1,400 a day; the matched-pair job alone every two minutes) — +370 MB with the day at 31 MB on disk, +700 MB at ~35 MB. Fixed (4154359): one file per UTC hour (`date=D/snapshots-HH.parquet`), so an append rewrites only its own hour, with duplicates checked against the rest of the day by a streaming semi-join on the two key columns; same rows stored (tested against a first-write-wins reference). One-thread bench on an 85 MB day: 609 MB → 90 MB. Deployed with a lab-run + dashboard restart at 18:18 UTC (the dashboard must restart too: old code reads only `snapshots.parquet`). |
| 2026-10-18 | **The 18:18 restart cost the night's Kalshi liquid tier; recovered the same morning.** At the 02:00 pass 4,624 markets were skipped as stale (30–145 the three nights before) and Kalshi liquid got 68 forecasts against ~3,250. Not the layout change: the Kalshi liquid round takes 200–330 s against its 300 s interval (unchanged 10-14..10-18; 30–38 skipped firings a day), and the restart put it at :x3:35/:x8:35, so the 01:53:35 firing was skipped, the 01:58:35 round was still running at 02:00, and the newest complete bucket (01:45) was 15.2 minutes old. Fixed (8d51dd8, operator's choice of option (a) over shortening the round): the round is anchored 5 s past each 5-minute boundary, like the Polymarket tail at :05. **Second memory finding:** the sampler then showed +0.4–0.8 GB at :18 every hour (1.2 GB at startup) — the Polymarket and Kalshi universe syncs read four days of snapshots through `latest_per_market`, which reduced a whole day (~1M rows, 13 columns) at a time, twice per Polymarket sync. Fixed (fec4577): reduced one file at a time into a running one-row-per-market result, and the syncs read five columns once. Deployed with a restart at 05:27 UTC after the nightly bundle (ledger commitment 05:26); orchestrator since: 282–305 MB, max 523 MB, no :18 spike. **Recovery** (operator approved): `systemd-run --unit=lab-catchup-1018 -p MemoryMax=1100M` `lab forecast` at 05:38 skipped 21 as stale and forecast the 3,466 markets not yet forecast that day (13,921 rows, 3,186 Kalshi liquid; peak 1.0 GB, 1h25m CPU); Kalshi liquid ended the day at 3,267 markets. PAP 9.47. Memory plan agreed with the operator: watch a day under these fixes, then decide on `MemorySwapMax` 512M → 1G; a 4 GB droplet is the operator's call. |
| 2026-10-19 → 2026-12-08 | **Seven weeks without a complete nightly bundle; all causes found and fixed on 12-04..12-08.** No forecast at all on 11-06, 08, 09, 11, 12, 14–20; on other days the forecast step ran from the hourly catch-up, often killed partway and finished by a later run. Causes, each with its fix: forecast child OOM in `price_moves_24h` (6b270b9, file-by-file); eval OOM in per-model resolved rows (b2099ff, slotted read-only rows); eval OOM in the CLV validity check, which read the null control's snapshots for the whole archive (ae8bcc6, per target day, exact-equal correlation); the gzip-less mirror export blocking every push (6f3256e); forecast passes of 7–10 h from the due check reading every earlier forecast of a market from disk (99677cc, covering index `idx_forecasts_condition_model_ts`, schema 18 — built by hand on 12-08 in 28 s before the pull). Phase memory logging in both children (3b2faf9). Catch-up now retries eval alone once forecast succeeded that UTC day, and an hourly `nightly` alarm fires after 30 h without a bundle (1c67b15). `lab-run` `MemorySwapMax` raised to 1536M (operator-approved). **12-08 03:24–16:32: collector wedge.** A write that failed with `database is locked` left the shared collector connection in an open transaction; a read pinned a snapshot, and after the next outside commit every collector write failed (~20/h, `BEGIN IMMEDIATE` from outside instant, WAL 1.27 GB unable to checkpoint). Kalshi rounds flagged closures before writing parquet, so 146 liquid + 27 tail rounds lost their snapshots: ~5.9k Kalshi rows/h (matched-pair job only) against ~83k. Restart at 16:32 cleared it (WAL checkpointed to 64 MB). Fixed: every collector job commits whatever transaction it leaves open (6cf5d52, reproduced in a test); Kalshi rounds write snapshots before flags (1b4a623). **Learn**: 12-01 run OOM-killed in M7 extremization after applying its three keys; a stack-sampling profile found the M7 correlation's per-day polars frames pinning each day's buffers (+64 MB/day; 372bed9) and the M1 inputs alive through the M2 step (d8cb0ce). Dry run under the unit's limits: 1 G + 256 M swap (full) → peak 776 MB RSS, 62 MB swap. 12-08 bundle complete (forecast 03:24–03:37, eval to 08:34, peak 448 MB). Deployed with restarts at 16:32 and 17:10. PAP 9.48. |
| 2026-12-24 | **Audit on request, then its twelve items in order.** **Disk** (due to fill ~01-27): two old LFS objects pruned, the September drill database removed, and closed-day snapshot files in the mirror hard-linked to the originals after a byte comparison (1,692 files, 5.3 GB); `sync_snapshots` links from now on. 18 GB free of 50. One whole `lab.db` of 09-24 is kept in the mirror's working tree, never pushed. **Kalshi:** the read host `external-api-read.kalshi.com` replaces the trading host before its GETs are switched off; order books come 100 to a request (`/markets/orderbooks`). The 429s since 12-20 were ours: the venue charges a bulk `/markets?tickers=` request by the ticker (100 tickers = ten ordinary requests; allowance 200 tokens/s, 600 at once), and we counted it as one. `get_json(cost=)` now counts it as ten, at the same 8 req/s, and a refused chunk is no longer repeated ticker by ticker. Liquid round: 200–330 s and a third of the ladders → ~65 s, 4,268 of 4,268 markets, every ladder. **Outcomes (PAP 9.51, schema 19):** disputed-then-settled Polymarket markets are recorded; settlements at a fraction go to `markets.nonbinary_payout` and leave the queue; the Kalshi watcher also asks the archive. **Fees (PAP 9.50):** Polymarket's rate changes of 07-10 and 11-20 added. **Eval:** both bootstraps work from per-cluster sums; same draws, largest difference from the old code 1e-17 on 107,162 live rows, 150 iterations in 0.6 s instead of 52. **Report** (OOM on 12-20) had four separate costs: the CLV snapshot read, now one target day at a time; the MDE column, which re-read the ledger for every table row (28 GB from disk in one render) and is now stored by eval (`eval_runs.mde`, schema 20; rows from before the 12-25 eval show a dash); the latest-rows query, minutes a call on 97,000 rows, now 0.8 s; and the wealth bands, 500 paths × 112,444 steps for one series, now kept only at the 600 steps a subplot can show, same values there. **MWU** read the whole ledger once per category (23 min a night), now once. **Alarms:** `disk` (under 10% free), `report` (no render for 8 days), `rounds` (a third of a job's firings skipped over 6 h), checked hourly, in `lab/collect/ops_alarms.py`. **pmxt:** the whole service answers HTTP 503 on every path, since 12-13 at the latest; nothing to fix here, and it is kept out of the alarms because one that cannot clear hides the rest. **Port 5355** (LLMNR) closed in `resolved.conf.d/no-llmnr.conf`; only 22, 80 and 443 listen publicly. **Report result:** rendered at 16:01, the first since 12-13, in 10 minutes; RSS stayed under about 510 MB at every logged phase. **Restore drill** passed; it also showed that `verify-ledger` wrongly rejected 15 valid commitments, fixed (OPERATIONS.md drill log, `docs/ledger_commitment_incidents.md`). **Reboot** at 16:04 UTC, up in under half a minute on kernel 6.12.122 (6.12.100 had run since 08-02); every service and timer came back. lab-run had also been restarted at 14:49 and 14:58 for the new code. After a restart the startup cycle repeats each collection round once, so one round may log `written: 0` or `1` for a bucket that is already stored; that is not a loss. |
| 2027-01-02 | **The weekly paper export is written in parts, in a child process** (426f08e; not model work, and first code deployed after the confirmatory window closed). The export is a full dump, its file was 69 MB on 12-27, and the markets that close at the New Year were due to push it past GitHub's 100 MB per-file limit, the failure of 09-08. Each dated snapshot is now a set of parts under 50 MB with one manifest, `scripts/verify_paper_export.py` checks the set, and `lab export --paper --publish` runs as a child so that its memory is returned. Deployed after the ledger commitment of 01-01 was on GitHub and the daily shadow job had finished: pull, `systemctl restart lab-run` at 07:02:12 UTC. Checked for eleven minutes: no errors, liquid rounds complete on both venues (Kalshi 4,202 markets, Polymarket 827 written of 981), universe sync and matched pairs running. Still to check: the first run on 01-03 at 11:00 UTC and the 02:00 pass of 01-03, since a restart moves the phase of the snapshot rounds (10-18). Same day: `data/fee_schedule.yaml` v3 (PAP 9.58). |
