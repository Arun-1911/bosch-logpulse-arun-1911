# LogPulse — Predictive Incident Intelligence

An AI-assisted system that turns historical application and infrastructure logs into **detected anomalies, correlated incidents, early warnings, root-cause hypotheses and evidence-linked recommendations**. It includes a natural-language advisor that answers only from stored analysis results.

Built for the BGSW AI Innovation Hackathon as an independent implementation.

> **Project status: all planned phases (1–6) complete; the optional Hadoop validation is not started.**
> **Working now:**
> - Verified dataset acquisition
> - Parsers for OpenStack and BGL: all 207,820 and 4,747,963 lines stored, with multi-line tracebacks folded and data-quality statistics recorded
> - Online template mining (Drain3, causal): OpenStack 47 templates, BGL 392, checked against the LogHub 2k annotations (GA 0.979 / 0.969)
> - Exploratory analytics: volume over time, distributions, sessions, gaps, template concentration
> - Anomaly detection replayed in time order: OpenStack VM build-phase timing flags all 4 labelled builds (4/4, 95 % CI [0.40, 1.00]; precision 4/5) a median 21 s before the build ends; on BGL the ERROR baseline is stronger, and that is reported
> - Correlation: anomalies grouped into incidents by shared VM or request id, or closeness in time plus a shared template, location or service; each incident has an evidence graph ("correlation, not causation"). All 4 labelled OpenStack builds land in 3 incidents
> - Prediction replayed in time order: OpenStack early warnings precede all 5 derived slow builds (median 16 s before the build ends; 4/4 labelled). The BGL rolling-origin forecaster beats chance on its own label-free target (lift 1.75) but **not** on the alert labels (lift 0.94); both are reported. The risk index is a percentile, not a probability
> - Root cause per incident: hypotheses tested against earlier data and ranked with graded support, ruled-out alternatives shown. OpenStack: all 4 labelled builds localised to a strongly supported boot-phase delay (the injected fault is undocumented, so unverified). BGL: the first-ranked hypothesis matches the labelled alert category in 22/96 incidents, **below** the most-frequent-ERROR-template baseline (50/96); reported as is
> - Recommendations from a declared, hashed 15-rule playbook; each one names the hypothesis it acts on and cites its evidence
> - AI advisor: questions answered only through read-only tools over stored results, with every claim cited and checked (citations must come from a tool, numbers must appear in a tool result). Claude mode (`claude-opus-5-5`) when credentials exist; otherwise a deterministic offline mode. Refuses questions the results cannot answer (e.g. CPU usage). Claude mode is tested against a mocked API only
> - Normalised event contract (schema v7) and DuckDB storage
> - API: health, datasets, ingestion, overview, volume, templates, template accuracy, anomalies, detection evaluation, incidents, evidence graphs, correlation evaluation, forecasts, risk series, prediction evaluation, root causes, recommendations, root-cause evaluation, advisor
> - Dashboard: overview, datasets (ingestion statistics), Explore (analytics, templates, accuracy) Anomalies (findings, evidence lines, evaluation with intervals), Incidents (grouping reasons, interactive evidence graph), Prediction & risk (risk timeline, warnings with drivers, precursors, evaluation against labels and baseline), Root cause (ranked hypotheses, ruled-out alternatives, recommendations, evaluation), Recommendations (grouped by playbook rule) and AI advisor (answers with citation chips and their grounding check)
> - CI configuration and tests
>
> **Phase 5 (hardening):** Playwright end-to-end tests over every view on both datasets, in CI on synthetic data and locally on the real data; the README setup verified from a clean clone.
>
> **Phase 6 (final evaluation):** [docs/FINAL_EVALUATION.md](docs/FINAL_EVALUATION.md) has every measured result, where LogPulse beats or trails simple baselines, a false-positive analysis and an advisor evaluation; [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) is a 12-minute demo rehearsed by an automated test.
>
> **Optional next:** Hadoop root-cause validation. The live checklist is in [docs/DEVELOPMENT_PLAN.md](docs/DEVELOPMENT_PLAN.md).

## Problem statement
Analyse historical logs to:
- understand and process the data
- detect abnormal behaviour and emerging issues
- correlate related events
- identify likely root causes
- predict incidents and assess risk
- recommend preventive and corrective actions

All of this is surfaced through an interactive dashboard and an AI advisor. Every claim must be backed by evidence from the data.

## Datasets
| Dataset | Role | Why |
|---|---|---|
| **OpenStack** (LogHub) | Primary | Cloud control plane (API, scheduler, compute); request and VM IDs for correlation; labelled injected anomalies |
| **BGL** (LogHub) | Secondary validation | 215 continuous days and 532 alert episodes, for sound temporal validation of predictions |

How these were chosen is documented in [docs/DATASET_COMPARISON.md](docs/DATASET_COMPARISON.md) (all 16 LogHub datasets compared).

## Planned features

| Area | Approach | Status |
|---|---|---|
| Ingestion | Official archives, resumable download, MD5 check, provenance manifest; parser for each dataset behind one contract | ✅ |
| Templates and exploration | Online Drain3 mining (causal ids), accuracy on LogHub 2k annotations; volume, distributions, sessions, gaps | ✅ |
| Anomaly detection | Lifecycle-phase timing (robust z, causal baseline), unseen sequence transitions, template bursts and new templates; ERROR baseline for comparison; thresholds fixed without labels | ✅ |
| Correlation | Incidents from shared session, request, template, location or service plus time; evidence graph labelled "correlation, not causation" | ✅ |
| Prediction | OpenStack in-lifecycle early warning and precursor mining; BGL rolling-origin forecasting; relative risk index (not a probability) | ✅ |
| Root cause and recommendations | Phase localisation and ranked hypotheses with graded support; declared playbook; every recommendation cites evidence | ✅ |
| AI advisor | Single tool-using agent over stored results (Claude API), plus an offline deterministic mode; grounding check on every answer | ✅ |
| Dashboard | React + ECharts + Cytoscape; every view backed by API data | 🟡 |

## Tech stack
- **Backend:** Python 3.13, Polars, DuckDB, scikit-learn/SciPy, Drain3, NetworkX, FastAPI, Pydantic, Typer
- **Frontend:** React 19, TypeScript, Vite, TanStack Query, React Router, ECharts, Cytoscape.js, Tailwind CSS
- **Tooling:** pytest, Vitest, ruff, GitHub Actions

The reasons for each choice are in [docs/TECH_STACK.md](docs/TECH_STACK.md); the architecture is in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Prerequisites
- Python **3.12+** (developed on 3.13)
- Node.js **20+** (developed on 24) and npm
- About 1 GB of free disk space for the datasets
- Internet access for the first dataset download (Zenodo)

## Installation and dataset setup
Windows PowerShell:
```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```
Linux, macOS or Git Bash:
```bash
scripts/setup.sh
```

The setup script:
1. Creates `backend/.venv` and installs the pinned dependencies (`backend/requirements.lock`).
2. Runs `npm ci` in `frontend/`.
3. Downloads OpenStack (5 MB) and BGL (55 MB) from Zenodo, verifies their official MD5 checksums, and extracts them to `data/raw/<id>/`, each with a `PROVENANCE.json`.
4. Creates the DuckDB schema, ingests both datasets, mines templates and computes analytics (`logpulse analyse all`, about 2 minutes, mostly BGL), then runs and evaluates the anomaly detectors and the correlation (`detect all`, `evaluate-detection all`, `correlate all`, `evaluate-correlation all`, `predict all`, `evaluate-prediction all`, `rca all`, `evaluate-rca all`, a few seconds each except BGL prediction at about 20 s).
5. Downloads the 2k template annotations from GitHub and scores template accuracy.

A first run took 27 minutes on the development machine, mostly package installs and the download (verified from a fresh clone on 2026-12-08, with every recorded result reproduced).

**If Zenodo is slow:** downloads resume automatically. You can also download the archive yourself and point the tool at it; it is still checksum-verified:
```powershell
backend\.venv\Scripts\logpulse fetch openstack --archive C:\path\to\OpenStack.tar.gz
```

## Configuration
Copy `.env.example` to `.env` to override the defaults: data directory, API host and port, download retries, and the advisor (`LOGPULSE_ADVISOR_MODE`, `LOGPULSE_ADVISOR_MODEL`). Never commit `.env`.

**Claude advisor:** sign in with `ant auth login` (the Anthropic CLI stores a profile the SDK reads), or set `ANTHROPIC_API_KEY` in the environment or `.env`. Without either, the advisor runs offline. Each Claude question costs a few API calls.

## Running
```powershell
powershell -ExecutionPolicy Bypass -File scripts\dev.ps1
```
Or start each part by hand:
```powershell
backend\.venv\Scripts\logpulse serve
```
```powershell
npm --prefix frontend run dev
```
- Dashboard: http://localhost:5173
- API docs: http://127.0.0.1:8000/docs

**CLI commands:**

| Command | What it does |
|---|---|
| `logpulse datasets` | Show raw-data status |
| `logpulse fetch [id\|all]` | Download and verify the datasets |
| `logpulse init-db` | Create the schema |
| `logpulse ingest [id\|all]` | Parse raw files into DuckDB and print data-quality statistics |
| `logpulse analyse [id\|all]` | Mine templates and compute exploratory analytics |
| `logpulse fetch-annotations [id\|all]` | Download the LogHub 2k template annotations (pinned commits, MD5-verified) |
| `logpulse evaluate-templates [id\|all]` | Score template grouping (GA, FGA) against those annotations |
| `logpulse detect [id\|all]` | Run the anomaly detectors (time-ordered replay) |
| `logpulse evaluate-detection [id\|all]` | Score detectors against the labels (P1/P2, 95 % intervals) |
| `logpulse correlate [id\|all]` | Group anomalies into incidents with evidence graphs |
| `logpulse evaluate-correlation [id\|all]` | Check incidents against the labels (95 % intervals) |
| `logpulse predict [id\|all]` | Issue forecasts in time order (BGL rolling origin; OpenStack in-build early warning) |
| `logpulse evaluate-prediction [id\|all]` | Precision, recall, lift and lead time against labels and the derived target (95 % intervals) |
| `logpulse rca [id\|all]` | Rank root-cause hypotheses per incident and derive recommendations |
| `logpulse evaluate-rca [id\|all]` | BGL hit rates against labelled alert categories with baselines; OpenStack labelled-instance listing |
| `logpulse ask <id> "question" [--mode auto\|claude\|offline]` | Ask the advisor; prints the answer, the tools used and the grounding check |
| `logpulse serve` | Run the API |

## Testing
```powershell
powershell -ExecutionPolicy Bypass -File scripts\test.ps1
```
This runs ruff, pytest with coverage, the TypeScript typecheck, Vitest and a production build.

**End-to-end tests (Playwright):** install the browser once, then run them. They start their own API (port 8011) and dashboard (port 5181).
```powershell
npx --prefix frontend playwright install chromium
```
```powershell
powershell -ExecutionPolicy Bypass -File scripts\test.ps1 -E2E
```
By default they generate a small synthetic data set for both datasets (about 15 s), so no download is needed; add `-Real` to run the same tests on the data installed by the setup script. The advisor runs offline in these tests, so they never call a paid API.

The strategy and recorded results are in [docs/TESTING_STRATEGY.md](docs/TESTING_STRATEGY.md).

## Demonstration
Follow [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) (about 12 minutes): overview, data and template accuracy, anomaly detection and its false positives, incident INC-0003 and its evidence graph, root cause (including the collection gap in INC-0008 and BGL's below-baseline result), prediction and risk (including BGL's lack of skill), and the AI advisor's cited and refused answers. Every number in it is checked on the real data by `frontend/e2e/demo.spec.ts` (`scripts\test.ps1 -E2E -Real`). The results behind it are in [docs/FINAL_EVALUATION.md](docs/FINAL_EVALUATION.md).

## Repository layout
```
backend/logpulse/   config, domain (contracts), datasets (fetch), ingest (parsers), templates (Drain3), analytics, detection, correlation, prediction, rca, recommend, advisor, evaluation, storage (DuckDB), api, cli
backend/tests/      unit/, integration/ and dataset/ (real data; skipped when absent); e2e_data.py (synthetic data for Playwright)
frontend/src/       api client, pages, components, tests
frontend/e2e/       Playwright end-to-end specs
scripts/            setup / dev / test (PowerShell and bash)
docs/               architecture, stack, datasets, API, testing, plan, limitations, evaluation
research/           reproducible dataset-profiling scripts used for the dataset decision
data/               (git-ignored) raw datasets, archives, DuckDB file
```

## Documentation
- [ARCHITECTURE](docs/ARCHITECTURE.md)
- [TECH_STACK](docs/TECH_STACK.md)
- [DATASET_DOCUMENTATION](docs/DATASET_DOCUMENTATION.md)
- [DATASET_COMPARISON](docs/DATASET_COMPARISON.md)
- [API_DOCUMENTATION](docs/API_DOCUMENTATION.md)
- [TESTING_STRATEGY](docs/TESTING_STRATEGY.md)
- [DEVELOPMENT_PLAN](docs/DEVELOPMENT_PLAN.md)
- [KNOWN_LIMITATIONS](docs/KNOWN_LIMITATIONS.md)
- [FINAL_EVALUATION](docs/FINAL_EVALUATION.md)

## Data licence and citation
The datasets come from LogHub (Zhu et al., ISSRE 2023), distributed through Zenodo record 8196385. Please cite LogHub and the original dataset papers listed in their READMEs.
