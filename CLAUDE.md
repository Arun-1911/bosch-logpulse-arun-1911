# CLAUDE.md — working notes for AI assistants on LogPulse

## What this is
LogPulse: predictive incident intelligence from historical logs. It is an independent hackathon entry that will be compared against three other implementations. Engineering quality and defensible claims matter more than how much code there is.

## Non-negotiables
- **No fabricated outputs.** Every number in the UI or advisor comes from stored analysis results, with evidence references.
- **Labels never feed detectors.** Only `logpulse/evaluation` may read the `ground_truth` table.
- **Causal evaluation.** OpenStack's abnormal slice is chronologically *first*. Baselines at time *t* use only data from before *t* (DATASET_COMPARISON.md §9). Never tune thresholds on the 4 labelled instances.
- **Scores are not probabilities.** Risk is a relative index unless it has been calibrated and that is documented.
- **One dataset at a time.** Never pool or cross-correlate OpenStack and BGL.
- **Missing fields stay null.** No invented CPU or memory metrics. Values extracted from message text are labelled "derived".
- **Approval gates.** The user approves major steps; don't silently change the architecture or stack.
- Don't claim something works without running it. Record test results in docs/TESTING_STRATEGY.md.

## Layout
- `backend/logpulse/`
  - `domain/`: contracts (`EVENT_SCHEMA`, Pydantic result models)
  - `datasets/`: catalogue and verified fetch
  - `ingest/`: `DatasetParser` protocol, `@register_parser`, `validate_output`
  - `templates/`: Drain3 miner (`MinerConfig` per dataset, `MaskAwareDrain`), causal per-event template ids
  - `analytics/`: overview, volume, read queries shared with the API
  - `detection/`: label-free detectors (`config.py` holds every threshold, hashed; record any change in `REVISIONS`), lifecycle and window detectors, BGL per-rack detector (`rack.py`, ported from Meghna Mandawra's Agent 2; its routine-template list reads no labels), read queries
  - `correlation/`: `timeline.py` builds each incident's timeline (with `known_at` for replay) from stored results; incidents from linked anomalies (`engine.py` pure rules, incl. `rack_chain` for BGL rack alerts; `config.py` hashed, reasons in `NOTES`) and per-incident evidence graphs
  - `risk/`: Low/Med/High tiers for BGL rack incidents (`tiers.py` pure, ported from her Agent 4; `config.py` hashed). A table lookup, not a probability; computed by `correlate`
  - `prediction/`: label-free forecasting (`forecast.py` pure: hourly grid, onset target, rolling-origin model, risk percentile, precursor screen; `config.py` hashed). Forecasts train only on outcomes observed before the origin; a prefix-invariance test guards this
  - `rca/`: per-incident hypotheses tested against earlier data (`engine.py` pure tests and ranking; `config.py` hashed, reasons in `NOTES`); `categories.py` is the declared BGL message-family table (her Agent 5) behind the first-failure hypothesis
  - `recovery/`: expected time to clear per incident from earlier incidents of the same kind (`estimate.py` pure, past-only; `config.py` hashed). Computed by `rca`, scored by `evaluate-rca` (`evaluation/recovery.py`, against measured durations, no labels)
  - `recommend/`: declared playbook (`playbook.py`, hashed; record wording changes in `REVISIONS`) and evidence-citing recommendations
  - `agents/`: the pipeline as a LangGraph graph (`graph.py`: inspector, supervisor, analysis agents in `specs.py`, evaluator in `evaluator.py`, the only agents file that may import `logpulse.evaluation`). Agents wrap the stages unchanged; no LLM here
  - `advisor/`: read-only tools bound to one dataset (`tools.py`), model advisor as a LangGraph graph with one grounding repair (`agent.py`: shared graph, `ClaudeProvider`; `openai_compat.py`: Groq or any OpenAI-compatible API over httpx), deterministic offline mode (`offline.py`), grounding check on every answer (`grounding.py`). Never reads `ground_truth`
  - `evaluation/`: the only code that reads `ground_truth` or annotation files (template accuracy, detection P1/P2, incident precision and coverage, forecast precision/recall/lift/lead)
  - `storage/db.py`: DuckDB schema, versioned; derived tables are cleared on re-ingest
  - `api/`: FastAPI with read-only DB access
  - `cli.py`: Typer commands
- `frontend/src/`: React SPA. API types in `api/types.ts` mirror the backend models; keep them in sync.

## Commands (Windows)
- Backend tests: `cd backend; .venv\Scripts\python -m pytest`
- Lint: `.venv\Scripts\ruff check logpulse tests`
- Frontend: `cd frontend; npm test; npm run typecheck; npm run build`
- End-to-end: `cd frontend; npm run e2e` (synthetic data; `$env:E2E_REAL="1"` for the real data). Specs in `frontend/e2e/` (`demo.spec.ts` rehearses docs/DEMO_SCRIPT.md, real data only); data generator `backend/tests/e2e_data.py`
- Advisor evaluation: `backend\.venv\Scripts\python research\advisor_eval\run_advisor_eval.py offline`
- Everything: `powershell -ExecutionPolicy Bypass -File scripts\test.ps1`
- Pipeline: `logpulse ingest all`, `logpulse analyse all`, `logpulse fetch-annotations all`, `logpulse evaluate-templates all`, `logpulse detect all`, `logpulse evaluate-detection all`, `logpulse correlate all`, `logpulse evaluate-correlation all`, `logpulse predict all`, `logpulse evaluate-prediction all`, `logpulse rca all`, `logpulse evaluate-rca all`; or all stages as agents: `logpulse agents run all --evaluate`; ask: `logpulse ask openstack "Why did INC-0003 happen?" --mode offline`
- Run: `backend\.venv\Scripts\logpulse serve`, then `npm --prefix frontend run dev`

## Conventions
- Python: ruff (line length 110), type hints, frozen Pydantic models with `extra="forbid"`.
- Every new analysis result type goes into `domain/models.py` with `EvidenceRef`s.
- New schema tables: bump `SCHEMA_VERSION` in `storage/db.py`; add derived tables to `DERIVED_TABLES`.
- Changing a miner config changes its hash: rerun `analyse` and `evaluate-templates`, update the recorded scores, and say how the change was chosen in `SELECTION_NOTES`.
- DuckDB 2: use `db.first()` / `db.frame()`, not `fetchone()` / `.pl()` on a cursor (partial results block the connection).
- Git: `main` ← `develop` ← `feature/*`. Commit prefixes `feat:`, `fix:`, `docs:`, `test:`, `refactor:`, `chore:`.
- `data/` is git-ignored. Never commit datasets, `.env` or keys.
