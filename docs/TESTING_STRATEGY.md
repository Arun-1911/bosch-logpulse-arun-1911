# Testing Strategy

**Acceptance target:** every mandatory feature is implemented, integrated and verified by an automated test or a recorded manual check. A feature is not marked complete because its code exists.

## Test layers

| Layer | Tool | Location | Scope |
|---|---|---|---|
| Unit | pytest | `backend/tests/unit` | Pure logic: domain models, level normalisation, registry, parser contract |
| Integration | pytest (`-m integration`) | `backend/tests/integration` | Filesystem, HTTP (mocked with `httpx.MockTransport`), DuckDB, FastAPI `TestClient` |
| Dataset | pytest (`-m dataset`) | `backend/tests/dataset` (Phase 3) | Runs against the real downloaded data; skipped automatically when `data/raw` is missing |
| Frontend | Vitest + Testing Library | `frontend/src/**/*.test.tsx` | Rendering, loading, error and empty states, with API responses mocked at `fetch` |
| End-to-end | Playwright | `frontend/e2e` (Phase 5) | Real backend and real data through the browser |
| Static | ruff, `tsc --noEmit` | – | Lint and type checks |
| Model evaluation | `logpulse evaluate` (Phase 3) | – | Precision, recall and F1 with confidence intervals; false-alarm rate; lead time; causal protocol P1 and secondary P2 |

## Required negative and robustness cases (checklist)

| Case | Covered by | Status |
|---|---|---|
| Interrupted download, resume | `test_download_resumes_after_dropped_connection` | ✅ |
| Server ignores Range | `test_download_restarts_when_server_ignores_range` | ✅ |
| Corrupt or unofficial archive | `test_download_rejects_md5_mismatch`, `test_fetch_dataset_rejects_unofficial_archive` | ✅ |
| Archive missing expected files | `test_extract_reports_missing_files` | ✅ |
| Path traversal in archive | `test_extract_flattens_traversal_names` | ✅ |
| Parser schema or invariant violations | `tests/unit/test_contract.py` (8 cases) | ✅ |
| Missing timestamps allowed but tracked | `test_null_timestamps_are_allowed` | ✅ |
| Failure mid-ingest rolls back | `test_replace_dataset_rolls_back_on_failure` | ✅ |
| Labels not reachable from the event table | `test_labels_are_stored_apart_from_events` | ✅ |
| Database missing | `test_health_reports_missing_database` | ✅ |
| Unknown dataset / invalid request | `test_unknown_dataset_is_404` | ✅ |
| API unreachable / API error in the UI | `App.test.tsx` | ✅ |
| Empty dataset file | Parser tests | ⏳ Phase 3 |
| Malformed lines, multi-line tracebacks | Parser tests | ⏳ Phase 3 |
| Duplicate records | Parser tests | ⏳ Phase 3 |
| Unknown log format | Parser tests | ⏳ Phase 3 |
| Large input (4.7 M BGL lines): time and memory budget | Dataset test | ⏳ Phase 3 |
| No future data in features (leakage guard) | Detection tests | ⏳ Phase 3 |
| Advisor refuses claims without evidence | Advisor tests | ⏳ Phase 4 |

## Running the tests
```powershell
powershell -ExecutionPolicy Bypass -File scripts\test.ps1
```
Or run each part on its own:
- Backend: `backend\.venv\Scripts\python -m pytest --cov=logpulse` (from `backend/`)
- Frontend: `npm test` (from `frontend/`)

## Recorded results

| Date | Backend | Coverage | Frontend | Build |
|---|---|---|---|---|
| 2026-12-07 (Phase 2) | 48 passed, 0 failed (ruff clean) | 85 % of `logpulse` (CLI not yet covered) | 6 passed; typecheck clean | Vite production build OK |
| 2026-12-07 (GitHub CI) | Run 47798325432 on `develop`: backend job and frontend job both green (Ubuntu, Python 3.13, Node 24). The first run failed on a Linux-only packaging error, fixed in 03b097b. | – | – | – |
