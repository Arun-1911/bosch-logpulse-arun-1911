# LogPulse — Predictive Incident Intelligence

An AI-assisted system that turns historical application and infrastructure logs into **detected anomalies, correlated incidents, early warnings, root-cause hypotheses and evidence-linked recommendations**. It includes a natural-language advisor that answers only from stored analysis results.

Built for the BGSW AI Innovation Hackathon as an independent implementation.

**Status:** complete (phases 1–6, released on `main`). Every number below is measured on the full datasets, reproduced from a fresh clone, and documented with intervals in [docs/FINAL_EVALUATION.md](docs/FINAL_EVALUATION.md).

**Start here:** [Demo script](docs/DEMO_SCRIPT.md) (12 min) · [Final evaluation](docs/FINAL_EVALUATION.md) · [Architecture](docs/ARCHITECTURE.md) · [Known limitations](docs/KNOWN_LIMITATIONS.md) · [Installation](#installation-and-dataset-setup)

## Results at a glance

| Capability | OpenStack (cloud, 4 labelled faulty VM builds) | BGL (supercomputer, 512 alert episodes) |
|---|---|---|
| Template mining (GA vs LogHub 2k) | 0.979 | 0.969 |
| Anomaly detection | Build-phase timing finds **4/4** labelled builds (95 % CI [0.40, 1.00]), precision 4/5, a median **21 s before the build ends**; the ERROR-line baseline finds 0/4 | Per-rack detector (ported from Meghna Mandawra, label-free): window F1 0.77 vs 0.79 for "any error line", about level; 68 % of alerts on the failing rack vs 4 % at random times. Her label-trained variant (0.95) is a comparison row only |
| Incidents | 12 anomalies → 5 incidents with evidence graphs; all 4 labelled builds covered | 3,650 rack alerts → 187 incidents; 72 % contain an alert, 139/143 alert episodes covered; each with a Low/Med/High tier (a table lookup, not a probability) |
| Early warning / forecast | Warns during the build: lift 29.2 over chance | Next-hour forecast has **no skill against the labels** (lift 0.94), reported, not tuned |
| Root cause | Each labelled build: boot phase overran (strong); alternatives ruled out; a collection gap told apart from a slow build | Failure family of the first cause line: 87/134, **above** both baselines (62/134, 56/134). Exact template: 23/134, still **below** the ERROR-template baseline (85/134), reported |
| Expected time to clear | Too few incidents for an estimate (4 of 9) | How long earlier incidents of the same kind lasted: shown per incident, but **no better than ignoring the kind** (mean error 16.3 vs 16.1 min), reported |
| AI advisor | Answers cite stored evidence and pass a grounding check; refuses what the data cannot answer (e.g. CPU) | Same; 52/52 on a fixed question set (offline mode) |

**Engineering:** labels are read only by the evaluation module (enforced by a test); every forecast and baseline uses only earlier data; every threshold is declared and hashed; 273 backend, 51 frontend and 41 browser tests, run by CI on every push.

## What it does
- **Data:** verified download of the official LogHub archives (MD5), parsers for OpenStack and BGL that keep every line (207,820 and 4,747,963) and count malformed ones, multi-line tracebacks folded.
- **Templates and exploration:** online Drain3 mining with causal ids; volume, distributions, sessions, gaps, template concentration.
- **Anomaly detection:** VM build-phase timing, unseen lifecycle sequences, template bursts, new templates, replayed in time order; an ERROR-level baseline for comparison; every false positive listed.
- **Correlation:** incidents from shared VM or request ids, or closeness in time plus a shared template, location or service; each with an evidence graph labelled "correlation, not causation".
- **BGL per-rack agents** (ported from Meghna Mandawra's BGL agents 2-5): a per-rack suspicious-error detector with a label-free routine-template list, incidents chained by time across racks, Low/Med/High risk tiers with their reasons, and a first-failure family from a declared table of BGL message meanings, each with its own playbook actions.
- **Prediction:** in-build early warning (OpenStack); rolling-origin hourly forecast and precursor screen (BGL); a risk index that is a percentile, not a probability.
- **Root cause and recommendations:** hypotheses tested against earlier data, ranked with graded support, ruled-out alternatives shown; a declared 15-rule playbook whose every recommendation cites its evidence.
- **Agents (LangGraph):** `logpulse agents run <dataset> --evaluate` runs the pipeline as a LangGraph graph. An inspector checks the dataset was ingested, then a supervisor routes it through five analysis agents (template miner, anomaly detector, correlator, forecaster, root-cause analyst) and finally to the evaluator, the only agent that reads labels. A failed agent ends the run. The agents wrap the existing stages unchanged (a test checks that a graph run stores the same incidents and root-cause results as the stage commands); no language model runs in the pipeline. The Agents page shows the graph and the last run.
- **AI advisor:** eight read-only tools over the stored results; a LangGraph advisor graph on Claude (`claude-opus-5-5`) or on Groq's free tier (`openai/gpt-oss-120b`) when credentials exist, a deterministic offline mode otherwise. Every answer is checked (citations must come from a tool, numbers from a tool result); a model answer that fails the check is sent back once with the exact problems, and the answer card says when that happened. Claude and Groq modes are tested against mocked APIs.
- **Incident timeline and replay** (after Chethan's timeline): every incident's events in order with the time each could have been known live; the dashboard replays it step by step. **Expected time to clear** comes from measured durations of earlier incidents, not hand-written runbook values.
- **Dashboard:** Overview, Datasets, Explore, Anomalies, Incidents, Prediction & risk, Root cause, Recommendations, AI advisor and Agents, all on live API data, usable at phone width.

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

## Feature status

| Area | Approach | Status |
|---|---|---|
| Ingestion | Official archives, resumable download, MD5 check, provenance manifest; parser for each dataset behind one contract | ✅ |
| Templates and exploration | Online Drain3 mining (causal ids), accuracy on LogHub 2k annotations; volume, distributions, sessions, gaps | ✅ |
| Anomaly detection | Lifecycle-phase timing (robust z, causal baseline), unseen sequence transitions, template bursts and new templates; ERROR baseline for comparison; thresholds fixed without labels | ✅ |
| Correlation | Incidents from shared session, request, template, location or service plus time; evidence graph labelled "correlation, not causation" | ✅ |
| Prediction | OpenStack in-lifecycle early warning and precursor mining; BGL rolling-origin forecasting; relative risk index (not a probability) | ✅ |
| Root cause and recommendations | Phase localisation and ranked hypotheses with graded support; declared playbook; every recommendation cites evidence | ✅ |
| Agents | LangGraph graph over the pipeline stages: inspector, supervisor, five analysis agents, evaluator last (the only label reader) | ✅ |
| AI advisor | Claude tool-using agent as a LangGraph graph (model, tools, grounding check, one repair) over stored results, plus an offline deterministic mode; grounding check on every answer | ✅ |
| Dashboard | React + ECharts + Cytoscape; every view backed by API data, with loading, error and empty states; checked by Playwright | ✅ |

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

**Groq advisor (free tier):** set `GROQ_API_KEY` in `.env` (a key from console.groq.com). The advisor then uses `openai/gpt-oss-120b` on Groq through the same tools, rules, grounding check and repair as Claude; `auto` mode prefers Claude when both are configured. Questions and the tool results they read are sent to Groq. Any OpenAI-compatible server works the same way, for example a local Ollama: `LOGPULSE_GROQ_BASE_URL=http://localhost:11434/v1`, `LOGPULSE_GROQ_MODEL=<a tool-capable model>`, `GROQ_API_KEY=ollama`.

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
| `logpulse agents run <id\|all> [--evaluate] [--from <agent>]` | Run the pipeline stages as LangGraph agents (after ingest); `logpulse agents graph` prints the graph as Mermaid |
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
backend/logpulse/   config, domain (contracts), datasets (fetch), ingest (parsers), templates (Drain3), analytics, detection, correlation, prediction, rca, recommend, recovery, risk, agents (LangGraph), advisor, evaluation, storage (DuckDB), api, cli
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

## Credits
The BGL per-rack detector, incident grouping, risk tiers, message families and their playbook actions are ported from Meghna Mandawra's BGL agents ([Meghs21/BoschHack](https://github.com/Meghs21/BoschHack)), adapted to this pipeline: the detector's routine-template list reads no labels, and her label-trained list is scored only in `evaluation/` as a comparison. The ported modules name her in their docstrings and config notes. The incident timeline and replay, the expected time to clear, and the advisor's answer shape follow Chethan's Day 2 features ([Chethan616/Bosch](https://github.com/Chethan616/Bosch)), rebuilt on real data: his recovery times were hand-written, so ours are measured.

## Data licence and citation
The datasets come from LogHub (Zhu et al., ISSRE 2023), distributed through Zenodo record 8196385. Please cite LogHub and the original dataset papers listed in their READMEs.
