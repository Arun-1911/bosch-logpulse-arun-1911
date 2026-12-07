# Testing Strategy

**Acceptance target:** every mandatory feature is implemented, integrated and verified by an automated test or a recorded manual check. A feature is not marked complete because its code exists.

## Test layers

| Layer | Tool | Location | Scope |
|---|---|---|---|
| Unit | pytest | `backend/tests/unit` | Pure logic: domain models, level normalisation, registry, parser contract |
| Integration | pytest (`-m integration`) | `backend/tests/integration` | Filesystem, HTTP (mocked with `httpx.MockTransport`), DuckDB, FastAPI `TestClient` |
| Dataset | pytest (`-m dataset`) | `backend/tests/dataset` | Runs against the real downloaded data; skipped automatically when `data/raw` is missing |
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
| Empty dataset file | `test_empty_files_produce_no_events` | ✅ |
| Malformed lines, multi-line tracebacks | `test_unparseable_lines_are_kept_and_classified`, `test_traceback_lines_fold_into_their_error_record`, `test_layout_variants_parse` | ✅ |
| Invalid timestamps, out-of-order lines | `test_invalid_timestamp_is_null_and_counted`, `test_out_of_order_lines_are_counted_and_sorted` | ✅ |
| Duplicate records | `test_duplicates_are_kept_and_counted` | ✅ |
| CRLF line endings, undecodable bytes | `test_crlf_and_invalid_bytes_are_handled` | ✅ |
| Unknown log format | `test_unknown_format_is_rejected` (both parsers), CLI `test_ingest_unknown_dataset` | ✅ |
| Missing raw files | `test_missing_files_are_reported`, `test_ingest_without_raw_data_fails_cleanly` | ✅ |
| BGL label column never reaches events | `test_labels_go_to_ground_truth_only`, `test_ingest_stores_events_and_ground_truth_separately` | ✅ |
| Schema v1 database migrated | `test_v1_database_is_migrated` | ✅ |
| Large input (4.7 M BGL lines) | `test_bgl_full`: parse + validate in about 31 s on the dev laptop; memory not yet measured | 🟡 |
| Template ids use no later events (causal) | `test_assignment_is_causal` | ✅ |
| Analytics, templates and API never mention `ground_truth` | `test_analysis_code_never_reads_labels` | ✅ |
| Re-ingest clears stale derived results | `test_reingest_clears_derived_tables` | ✅ |
| Annotation download verified (MD5) | `test_fetch_annotations_verifies_md5` | ✅ |
| Template accuracy regression on real 2k annotations | `test_template_accuracy_on_2k_annotations` | ✅ |
| No future data in detection features (leakage guard) | Detection tests | ⏳ Phase 3c |
| Advisor refuses claims without evidence | Advisor tests | ⏳ Phase 4 |

## Template accuracy (Phase 3b, measured 2026-12-07)
Grouping accuracy (GA) and F1 grouping accuracy (FGA) against the LogHub 2k annotations. Results are identical for the original and the corrected annotation sets, and for the isolated 2k run and the full-run ids on the same lines. All 2,000 annotated lines of each dataset matched a stored event on timestamp + message.

| Dataset | Config | GA | FGA | Reference / predicted / exact groups | Reference points |
|---|---|---|---|---|---|
| OpenStack | `logpulse-openstack-v1` | 0.979 | 0.965 | 43 / 42 / 41 | Same sample with published logparser Drain settings: GA 0.733, FGA 0.117; Drain3 defaults: GA 0.309 |
| BGL | `logpulse-bgl-v1` | 0.969 | 0.844 | 120 / 105 / 95 | Published Drain settings: GA 0.963, FGA 0.833; Drain3 defaults: GA 0.969, FGA 0.844 |

How each configuration was chosen is stored with the result and shown in the UI (OpenStack was adjusted with the sample in view, so its scores are optimistic).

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
| 2026-12-07 (GitHub CI, Phase 2) | Run 47798325432 on `develop`: backend job and frontend job both green (Ubuntu, Python 3.13, Node 24). The first run failed on a Linux-only packaging error, fixed in 03b097b. | – | – | – |
| 2026-12-07 (Phase 3a, local) | 78 passed, 0 failed, incl. 2 real-data tests (OpenStack 1.4 s, BGL 31 s); ruff clean | 94 % of `logpulse` | 7 passed; typecheck clean | Vite production build OK |
| 2026-12-07 (GitHub CI, Phase 3a) | Run 47801487636 on `develop` (and 47801487212 on `feature/ingestion`): backend and frontend jobs green. CI has no raw data, so the 2 real-data tests are skipped there. | – | – | – |
| 2026-12-07 (Phase 3b, local) | 101 passed, 0 failed, incl. 4 real-data tests; ruff clean | 95 % of `logpulse` | 14 passed; typecheck clean | Vite production build OK |
| 2026-12-07 (GitHub CI, Phase 3b) | Run 47807071579 on `develop` (and 47807071552 on `feature/analytics`): backend and frontend jobs green. Real-data tests skip in CI (no raw data or annotations). | – | – | – |
