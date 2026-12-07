# LogPulse — Predictive Incident Intelligence

An AI-assisted system that turns historical application and infrastructure logs into **detected anomalies, correlated incidents, early warnings, root-cause hypotheses and evidence-linked recommendations**. It includes a natural-language advisor that answers only from stored analysis results.

Built for the BGSW AI Innovation Hackathon as an independent implementation.

> **Project status: Phase 3a (ingestion and parsing) complete.**
> **Working now:**
> - Verified dataset acquisition
> - Parsers for OpenStack and BGL: all 207,820 and 4,747,963 lines stored, with multi-line tracebacks folded and data-quality statistics recorded
> - Normalised event contract (schema v2) and DuckDB storage
> - API (`/api/health`, `/api/datasets`, `/api/datasets/{id}/ingestion`)
> - Dashboard shell (overview, and datasets with ingestion statistics)
> - CI configuration and tests
>
> **Not built yet:** template mining, analysis, the advisor and the remaining dashboard views. The live checklist is in [docs/DEVELOPMENT_PLAN.md](docs/DEVELOPMENT_PLAN.md).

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
| Anomaly detection | Lifecycle-timing statistics, sequence model, template-volume detection, rules; thresholds without label tuning | ⏳ |
| Correlation | Incidents from shared session, request, component and time; evidence graph labelled "correlation, not causation" | ⏳ |
| Prediction | OpenStack in-lifecycle early warning and precursor mining; BGL rolling-origin forecasting; relative risk index (not a probability) | ⏳ |
| Root cause and recommendations | Phase localisation and ranked hypotheses with uncertainty; every recommendation cites evidence | ⏳ |
| AI advisor | Single tool-using agent over stored results (Claude API), plus an offline deterministic mode | ⏳ |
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

The setup script does four things:
1. Creates `backend/.venv` and installs the pinned dependencies (`backend/requirements.lock`).
2. Runs `npm ci` in `frontend/`.
3. Downloads OpenStack (5 MB) and BGL (55 MB) from Zenodo, verifies their official MD5 checksums, and extracts them to `data/raw/<id>/`, each with a `PROVENANCE.json`.
4. Creates the DuckDB schema.

**If Zenodo is slow:** downloads resume automatically. You can also download the archive yourself and point the tool at it; it is still checksum-verified:
```powershell
backend\.venv\Scripts\logpulse fetch openstack --archive C:\path\to\OpenStack.tar.gz
```

## Configuration
Copy `.env.example` to `.env` to override the defaults: data directory, API host and port, download retries, and later `ANTHROPIC_API_KEY`. Never commit `.env`.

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
| `logpulse serve` | Run the API |

## Testing
```powershell
powershell -ExecutionPolicy Bypass -File scripts\test.ps1
```
This runs ruff, pytest with coverage, the TypeScript typecheck, Vitest and a production build. The strategy and recorded results are in [docs/TESTING_STRATEGY.md](docs/TESTING_STRATEGY.md).

## Demonstration
The demo script will be written in Phase 6 ([docs/FINAL_EVALUATION.md](docs/FINAL_EVALUATION.md)). What can be shown today:
- the overview health card
- dataset availability and ingestion statistics
- `/docs` for the API

## Repository layout
```
backend/logpulse/   config, domain (contracts), datasets (fetch), ingest (parser contract, OpenStack and BGL parsers), storage (DuckDB), api, cli
backend/tests/      unit/, integration/ and dataset/ (real data; skipped when absent)
frontend/src/       api client, pages, components, tests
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
