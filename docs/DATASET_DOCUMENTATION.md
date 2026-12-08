# Dataset Documentation

The full comparison of all LogHub datasets, with evidence, the weighted ranking and the approved decision, is in [DATASET_COMPARISON.md](DATASET_COMPARISON.md). This page documents the **datasets LogPulse actually uses**.

| Dataset | Role | Source | Archive MD5 (official, Zenodo) |
|---|---|---|---|
| OpenStack | **Primary** | Zenodo record 8196385, `OpenStack.tar.gz` (5,394,691 B) | `66bd42c07837a094d9b0ea2d036b5713` |
| BGL | **Secondary validation** (prediction) | Zenodo record 8196385, `BGL.zip` (57,489,019 B) | `4452953c470f2d95fcb32d5f6e733f7a` |

**Provenance:**
- `logpulse fetch` writes `data/raw/<id>/PROVENANCE.json`, recording the source URL, archive MD5, fetch time and SHA-256 of every extracted file.
- Raw data is never committed. `data/` is git-ignored.

## OpenStack (measured on the full dataset)

**Files:**

| File | Lines | Time span |
|---|---|---|
| `openstack_abnormal.log` | 18,434 | 2017-05-14 19:39 → 21:56 |
| `openstack_normal1.log` | 52,312 | 2017-05-16 00:00 → 06:25 |
| `openstack_normal2.log` | 137,074 | 2017-05-16 15:15 → 05-17 12:02 |
| `anomaly_labels.txt` | 4 labelled instances | – |

The logs total **207,820 lines**, matching the LogHub README.

**Line format:**
`<source logfile> <YYYY-MM-DD> <HH:MM:SS.mmm> <pid> <LEVEL> <component> [<req-id> <user> <tenant> - - -] <message>`
- Services: `nova-api`, `nova-compute`, `nova-scheduler`.
- Levels: INFO, WARNING, ERROR, CRITICAL.
- 10–12 components.

**One deployment.** Identical process IDs across all three files (for example nova-compute 2931) show one deployment over three time slices. The abnormal slice is the **earliest**.

**Session and correlation keys:** `[instance: <uuid>]` for VM lifecycles, `req-<uuid>` for requests across services, tenant and user IDs.

**Labels:**
- 4 VM instance UUIDs with injected anomalies, all in the abnormal slice.
- The injected fault type is **not documented**.
- All lines about these VMs are INFO. The anomaly is visible as spawn and build time of roughly 29–52 s, against a normal 95th percentile of about 21 s.

**Derived numeric fields** (from message text; marked as derived wherever they're shown):
- HTTP `status`, `len`, `time` (seconds)
- "Took N seconds to spawn/build/destroy/deallocate"
- Memory, disk and vCPU claim figures

There are **no** separate CPU, memory or metrics streams.

**Unlabelled real faults:** `InvalidDiskInfo` tracebacks, power-state sync mismatches, HTTP 503, and frequent `Unknown base file` warnings. These are reported as unlabelled findings, never scored as true or false positives.

**Limitations:**
- 4 positives, so all metrics carry wide confidence intervals.
- One compute host.
- About 29.5 h of data in total.

## BGL (measured on the full dataset)

**Volume:**
- `BGL.log`: 4,747,963 lines.
- 2005-06-03 15:42:50 → 2006-01-04 08:00:05 as written in the log (the microsecond time field, local time of the site; no timezone is assumed), 215 days, 0 timestamp regressions.
- 69,252 node locations.

**Line format:**
`<label> <epoch> <YYYY.MM.DD> <node> <YYYY-MM-DD-HH.MM.SS.micro> <node> RAS <component> <level> <message>`

**Labels:**
- The first column is `-` for non-alert lines, otherwise an alert category (41 categories).
- 348,460 alert lines (7.34 %), matching the published figure.
- These are **line-level alert tags, not incidents.** Alerts are grouped into episodes for evaluation: 532 episodes with a 1-hour gap.

**Severity is not a label:** 506,797 non-alert lines carry the FATAL level.

**Limitations:**
- Supercomputer hardware and kernel domain.
- No request or session IDs, so correlation uses location hierarchy and time.
- Bursty: the top 3 days hold 64 % of all alerts.

## Template annotations (used only to check template mining)
`logpulse fetch-annotations` downloads the LogHub 2k structured samples into `data/annotations/<id>/`, pinned to a commit and MD5-verified, with a `PROVENANCE.json`:
- `loghub`: original annotations, logpai/loghub @ `dd61d09`.
- `corrected`: re-annotated set from logpai/logparser @ `d9d4180` (`loghub_2k_corrected`, Khan et al., ICSE 2022).

These assign each of 2,000 sampled lines to an event template. They are **not anomaly labels**.

## Templates and exploration (Phase 3b)

| Measure | OpenStack | BGL |
|---|---|---|
| Events mined (record heads, `parse_status = ok`) | 207,636 | 4,747,953 |
| Templates | 47 | 392 |
| Templates covering 90 % of events | 28 | 33 |
| Templates seen once | 0 | 24 |
| Mining time (dev laptop) | about 5 s | about 85–90 s |
| Hourly or per-minute bins with events | 1,772 of 3,864 (60 s) | 3,618 of 5,153 (1 h) |
| Largest gap | 26.1 h (abnormal → normal1) | 49.0 h (2005-07-31 → 08-02) |
| ERROR + CRITICAL share (logger severity) | < 0.01 % (12 lines) | 20.8 % (FATAL maps to CRITICAL) |

OpenStack sessions: 2,069 VM instances (median 25 events, median lifetime about 44 s); 90,406 request IDs (median 1 line).

## Detection inputs (Phase 3c)
- **OpenStack VM builds** are reconstructed per `session_id` from milestone lines: "Attempting claim", "Claim successful", "Creating image", "VM Started", "Instance spawned successfully" and "Took N seconds to build instance". Phases: claim, prepare, boot, spawn. 2,065 builds complete; 50 are warm-up, 2,015 are scored (146 abnormal, 556 normal1, 1,313 normal2).
- **Build time** ("Took N seconds") is a value *derived* from message text and is only used by the outcome detector, which fires at build end.
- **Windows:** OpenStack 60 s bins (1,712 scored after 60 warm-up), BGL 1 h bins (3,450 scored after 168 warm-up). Only bins with events count.
- **BGL scoring units:** a window is positive if any line in it carries an alert tag. Alert lines less than 1 h apart form one episode.

## Correlation keys (Phase 3d)
- **OpenStack:** `session_id` (VM instance) and `request_id`. 4,133 request ids co-occur with a VM session; 4,132 of them with exactly one VM, and one (`req-3ea4052c-…`) with 2,066, a shared context id that is excluded. Each VM's request ids also appear on one nova-api line (4,129 lines), which links compute and API logs.
- **BGL:** `host` (node location, e.g. `R02-M1-N0-C:J12-U11`) is present on 4,631,304 lines and compared at rack-midplane level (`R02-M1`).

## Prediction targets (Phase 3e)
- **BGL, label-free target:** an hour with at least one ERROR/CRITICAL line (logger severity, not the alert label) after at least one quiet hour is a *severe-activity onset*. 479 onsets fall in the scored period (from 2005-06-13 15:00, after 168 h of history), a base rate of 9.3 % of forecast hours. Label events for evaluation are starts of alert episodes: 511 in the same period.
- **OpenStack, label-free target:** a build whose derived build time ("Took N seconds") exceeds its causal threshold. 5 such builds, all in the abnormal slice; 4 of them are the labelled instances.
- Hours with no log lines (BGL collection gaps) get no forecast.

## Verified at ingestion (Phase 3a, schema v2)
Every line becomes one row in `events`. `record_seq` points at the first line of a multi-line record, and `parse_status` is `ok`, `continuation`, `malformed` or `empty`. `logpulse ingest` prints the statistics, which are also served at `/api/datasets/{id}/ingestion`.

| Measure | OpenStack | BGL |
|---|---|---|
| Lines stored | 207,820 | 4,747,963 |
| Malformed | 0 | 10 (header variant not recognised; timestamp still recovered from the time field) |
| Continuation lines | 184 (8 tracebacks, 23 lines each) | 0 (no multi-line records) |
| Duplicates (kept, counted) | 0 | 4 |
| Out-of-order | 0 | 0 |
| Labelled units (`ground_truth`) | 4 instances | 348,460 alert lines, 41 categories |
| Parse time (dev laptop) | about 1.4 s | about 21–31 s |

**OpenStack details:**
- 2,069 distinct instance UUIDs. One of them (`0f079bdd…`) appears in both normal slices.
- 90,406 distinct request IDs.
- Traceback lines repeat the header of the ERROR line they belong to but carry no `[req-…]` context. That is how they are folded into one record.
- `host` stays null: the logs come from one compute host and don't name it.

**BGL details:**
- Layout variants handled: the second node field may be missing, the type may be `RAS` or `NULL`, and the message may be empty.
- `host` is null when the node is `NULL`, `-` or `UNKNOWN_LOCATION`.
- **Leakage control:** the first column (the alert label) is removed from `raw` before storage and kept only in `ground_truth` (unit `BGL.log:<line>`).
