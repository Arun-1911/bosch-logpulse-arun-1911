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
- 2005-06-03 → 2006-01-04, 215 days, 0 timestamp regressions.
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

## What is still to be verified at ingestion (Phase 3)
- Multi-line records (tracebacks) in OpenStack: how they fold into the event before them.
- Exact BGL field edge cases. During profiling, a few level tokens such as `Kill` and `single` showed up in the level position.
- Duplicate and out-of-order counts, reported by ingest statistics.
