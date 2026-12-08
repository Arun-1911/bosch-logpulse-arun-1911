# Architecture

**Status legend:** ✅ implemented and tested. Every module below is complete.

## 1. Style: modular monolith plus single-page app
LogPulse is **one Python package** (`backend/logpulse`) with strict internal module boundaries, plus a **React single-page app** (`frontend`).

**Why this shape:**
- The data is under 1 GB.
- The analysis is batch-oriented.
- One developer must be able to run, test and demonstrate the whole system on a laptop.

**Why not microservices:** they would add network failure modes, deployment overhead and versioning between services, with no scaling benefit at this size. The module boundaries below are drawn so that a module *could* be split into its own service later if needed.

**Key rule:** analysis runs **offline as a reproducible batch** and writes its results to DuckDB. The API and the AI advisor only **read stored results**. No analysis number is ever made up at request time.

## 2. Components

```mermaid
flowchart LR
  subgraph Sources
    Z[(Zenodo LogHub archives)]
  end
  subgraph Backend["backend/logpulse (Python)"]
    DS[datasets<br/>registry + verified fetch ✅]
    IN[ingest<br/>parser contract ✅<br/>OpenStack/BGL parsers ✅]
    TM[templates<br/>online Drain ✅]
    AN[analytics<br/>exploratory stats ✅]
    DET[detection<br/>timing · sequence · bursts · new templates ✅]
    COR[correlation<br/>incidents + evidence graph ✅]
    PRED[prediction<br/>early warning · rolling forecast · precursors · risk ✅]
    RCA[rca<br/>ranked hypotheses ✅]
    REC[recommend<br/>evidence-linked actions ✅]
    EV[evaluation<br/>only module that reads labels ✅ templates, detection, correlation, prediction, rca]
    ST[(storage: DuckDB ✅)]
    API[api: FastAPI ✅ health, datasets, analytics, anomalies, incidents, forecasts, root causes, recommendations, evaluations, advisor]
    ADV[advisor<br/>tool-using agent + offline mode ✅]
  end
  UI[frontend: React SPA ✅ overview, datasets, explore, anomalies, incidents, risk, root cause, recommendations, advisor]

  Z --> DS --> IN --> ST
  ST --> TM --> DET --> COR --> PRED --> RCA --> REC --> ST
  ST --> AN --> ST
  ST --> EV
  ST --> API --> UI
  ADV --> ST
  API --> ADV
```

| Module | Responsibility | May depend on | Status |
|---|---|---|---|
| `config` | Settings from environment / `.env` | – | ✅ |
| `domain` | Normalised event schema and validated result models (`Anomaly`, `Incident`, `RiskAssessment`, `Recommendation`, `EvidenceRef`) | – | ✅ |
| `datasets` | Official dataset catalogue (URL, MD5, size); resumable, verified download; safe extraction; provenance manifest | config | ✅ |
| `ingest` | `DatasetParser` protocol, parser registry, `validate_output` contract checks | domain | ✅ |
| `storage` | DuckDB schema (versioned), atomic per-dataset replace, status queries | domain | ✅ |
| `templates` | Drain3 mining with a declared, hashed configuration per dataset; per-event template ids assigned online in `event_seq` order | domain, storage | ✅ |
| `analytics` | Volume per bin, distributions, sessions, gaps, template concentration; read queries shared with the API | domain, storage, templates | ✅ |
| `detection` | Label-free detectors replayed in time order (`config.py` declares and hashes every threshold; `robust.py` median/MAD thresholds with an expanding baseline; `lifecycle.py` VM build phases; `windows.py` per-bin template counts); writes `anomalies` and a `detection_run` artifact | domain, storage, templates | ✅ |
| `correlation` | Groups stored anomalies into incidents (`config.py` declared and hashed; `context.py` reads each anomaly's sessions, requests, templates and BGL locations from events; `engine.py` pure link rules and union-find; `graph.py` per-incident evidence graph); writes `incidents` and a `correlation_run` artifact | domain, storage, detection | ✅ |
| `prediction` | `config.py` declared and hashed; `forecast.py` hourly grid, label-free target (severe-activity onset), features, rolling-origin logistic regression trained only on observed outcomes, percentile risk index, precursor screen; `pipeline.py` BGL forecasts and OpenStack early warnings from stored phase-timing anomalies; writes `forecasts` and a `prediction_run` artifact | domain, storage, detection | ✅ |
| `rca` | `config.py` declared and hashed (reasons in `NOTES`); `engine.py` pure tests: template counts in the incident bins against earlier bins (the burst detector's negative binomial / Poisson tail, Bonferroni), OpenStack phase re-tests on the detector's causal baseline, build concurrency, ranking by −log10 p with graded support; `pipeline.py` builds hypotheses per incident (collection gaps first, phase delays, unseen paths, templates) and writes `root_causes` and an `rca_run` artifact; `read.py` shared queries | domain, storage, detection, correlation | ✅ |
| `recommend` | `playbook.py` declared, hashed rules (kind + keyword match, revisions recorded); `engine.py` fills each rule with the hypothesis's facts and cites the incident and hypothesis evidence | domain, rca | ✅ |
| `evaluation` | Metrics against ground truth and reference annotations; the **only** reader of the `ground_truth` table and annotation files | all | ✅ template accuracy, detection, incident and forecast metrics done |
| `advisor` | `tools.py` eight read-only tools bound to one dataset, each fact tagged with a citation id; `agent.py` Claude tool loop (Messages API, strict schemas, refusal fallback); `offline.py` deterministic router and composer over the same tools; `grounding.py` checks citations and numbers against the tool results; `service.py` picks the mode and falls back to offline | storage, domain, read modules of every stage | ✅ |
| `api` | HTTP interface; read-only connections | storage, domain | ✅ (health, datasets, ingestion, analytics, anomalies, incidents, prediction, root causes, recommendations, evaluations, advisor) |
| `cli` | `fetch`, `init-db`, `ingest`, `analyse`, `fetch-annotations`, `evaluate-templates`, `detect`, `evaluate-detection`, `correlate`, `evaluate-correlation`, `predict`, `evaluate-prediction`, `rca`, `evaluate-rca`, `serve`, `datasets` | everything | ✅ |

**Dependencies point one way.** The domain layer imports nothing from LogPulse. Analysis modules never import the API or the frontend.

## 3. Data model

```mermaid
erDiagram
  datasets ||--o{ events : contains
  datasets ||--o{ ground_truth : "labels (evaluation only)"
  datasets {
    varchar dataset_id PK
    timestamp ingested_at
    bigint event_count
    varchar stats_json
  }
  events {
    varchar dataset_id
    bigint event_seq "chronological order"
    bigint record_seq "first line of the multi-line record"
    varchar parse_status "ok, continuation, malformed, empty"
    varchar source_file "provenance"
    bigint line_no "provenance"
    timestamp ts
    varchar level "normalised"
    varchar raw_level
    varchar service
    varchar component
    varchar host
    bigint pid
    varchar session_id
    varchar request_id
    varchar message
    varchar raw "untouched original line"
  }
  ground_truth {
    varchar dataset_id
    varchar unit_type
    varchar unit_id
    varchar label
    varchar category
    varchar provenance
  }
```

**Invariants**, enforced by `ingest.validate_output` and by tests:
- One row per original line.
- `(source_file, line_no)` is unique and never null.
- `event_seq` is unique and in chronological order. Lines without a timestamp sort with the nearest timestamped line before them in the same file.
- `record_seq` is at most `event_seq` and points at a record head, so a traceback stays attached to its ERROR line.
- Fields a dataset doesn't provide stay null. They are never invented.
- Severity is normalised to `DEBUG/INFO/WARNING/ERROR/CRITICAL/UNKNOWN`, while `raw_level` keeps the original spelling.

**Labels live in their own table.** Detectors never read `ground_truth`. This is the main structural control against label leakage.

Version 7 added `root_causes` (one row per incident: explained flag, first-ranked kind and the validated `RootCauseAnalysis` as JSON) and `recommendations` (one row per recommendation with its incident, hypothesis, playbook rule, priority and the validated `Recommendation`); rerunning detection or correlation clears both. Version 6 added `forecasts` (one row per forecast: scope, scope id, `issued_at`, score, risk index, warning, and the validated `Forecast` as JSON; rerunning OpenStack detection clears it). Version 5 added `incidents` (one row per incident with its validated `Incident` and `EvidenceGraph` as JSON; rerunning detection clears it). Version 4 added `anomalies` (one row per finding: detector, unit, span, `detected_at`, score, threshold, severity, and the full validated `Anomaly` as JSON). Analysis-result tables (incidents, evidence edges, predictions, recommendations, evaluation runs) are added as each phase lands. Version 3 added `event_templates` (template id per event), `templates` (text, counts, first/last seen, level mix), `volume` (counts per bin and level) and `artifacts` (validated JSON results such as the overview and evaluation). Re-ingesting a dataset clears all of its derived rows. Version 2 added `record_seq` and `parse_status`; opening a v1 database migrates it (stored data is cleared and must be re-ingested).

## 4. Data flow and evaluation protocol
1. **Fetch:** `logpulse fetch` downloads the archive (resuming with HTTP Range), verifies size and the official MD5, extracts only the expected files, and writes `PROVENANCE.json` with SHA-256 for each file.
2. **Ingest** (`logpulse ingest`): a dataset parser turns raw files into the event table and ground truth, then `validate_output` checks it. `storage.replace_dataset` swaps the dataset's rows atomically, in one transaction.
3. **Analyse** (`logpulse analyse`, then later stages): templates are mined online in `event_seq` order, and each event keeps the template id it got on arrival, so the id uses no later data (tested). Analysis stages run in **global time order**. Baselines at time *t* use only data from before *t*: expanding window, templates mined online, thresholds fixed in advance or set during warm-up. See [DATASET_COMPARISON.md §9](DATASET_COMPARISON.md).
   Detection (`logpulse detect`) follows the same rule. Each OpenStack VM build phase is compared with a median/MAD threshold computed only from phases that *finished* before this one started, after a warm-up of 50 completed builds; an alert fires at the moment the phase overruns, so it can precede the build's end. Window detectors use only earlier bins. A test removes every event after time *t* and checks that the alerts before *t* do not change.
   Correlation (`logpulse correlate`) links anomalies that share a VM session or request id, or that lie within one analysis bin of each other *and* share a template, a BGL rack-midplane or, for VM builds, the logging service. Time alone never links. Request ids seen in more than 5 VM sessions are context ids, not requests, and are ignored. Incidents are the connected groups; this grouping is retrospective (an incident lists all members over the whole replay), and `detected_at` is the first member's alert.
   Prediction (`logpulse predict`) follows the same rule. On BGL, at the end of each hour with data a logistic regression scores whether a severe-activity onset (an hour with ERROR/CRITICAL lines after a quiet hour) starts within the next hour. It is refitted every 24 h using only origins whose outcome was already observed (origin + horizon ≤ now), and its risk index is the percentile of the score among earlier scores. On OpenStack, the early warning is the phase-timing alert itself, scored against the slow-build outcome known only when the build ends. A test cuts the log at several points and checks that every forecast before the cut is unchanged.
   Root-cause analysis (`logpulse rca`) is retrospective per incident but tests each hypothesis only against data from before the incident: template counts in the incident's bins against the same template's earlier bins, build phases against builds that finished earlier, concurrency against earlier builds. A silence of 10 min or more inside a slow phase is named first and that build's timing is not claimed. Recommendations come from a declared playbook and cite the hypothesis they act on. Neither reads labels.
4. **Evaluate:** the only step that joins findings to labels. It writes metrics with confidence intervals, plus the configuration hash and cut-off times.
5. **Serve:** FastAPI reads DuckDB in read-only mode. The advisor reads the same stored results through its tools (the read queries the API uses); it never reads `ground_truth`, and evaluation results reach it only as the artifacts `evaluation` stored. Each answer is checked against the tool results it was built from before it is returned.

## 5. Failure handling

| Failure | Behaviour |
|---|---|
| Zenodo slow or connection dropped | Resume with Range; retries (default 8); restart from scratch if the server ignores Range; reject on size or MD5 mismatch ✅ |
| Tampered or unofficial archive | Rejected by MD5 check ✅ |
| Path traversal in an archive | Names flattened to base names, so nothing is written outside the target folder ✅ |
| Unrecognised file format (under 50 % of lines match the header) | Refused with `UnknownLogFormat`; nothing stored ✅ |
| Parser output breaks the contract | `ContractViolation` listing every problem; nothing stored ✅ |
| Error part-way through ingest | Transaction rolled back; the previous dataset version stays intact ✅ |
| Database not created yet | `/api/health` reports `degraded/missing` with the fix; data endpoints return 503 ✅ |
| Invalid request | 422 with structured detail; unknown dataset returns 404 ✅ |
| Unhandled server error | Logged, returns JSON 500 ✅ |
| API unreachable from the UI | Error state with a retry button and a hint to start the backend ✅ |
| No LLM credentials, or the Claude API fails | The advisor answers offline and returns the reason in `fallback_reason` ✅ |

## 6. Extending LogPulse
- **New dataset:**
  1. Add a `DatasetSpec` to `datasets/registry.py`.
  2. Implement a `DatasetParser` and register it with `@register_parser("<id>")`.
  3. The contract tests apply automatically.
  4. Analysis stays scoped to that `dataset_id`.
- **New detector:** implement the detector interface (Phase 3) and emit `Anomaly` models with `EvidenceRef`s. Correlation and the UI pick it up from storage.
- **New API view:** add a router under `api/routes`, with response models from `domain`.
