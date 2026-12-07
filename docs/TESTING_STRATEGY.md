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
| No future data in detection (prefix invariance) | `test_phase_timing_is_causal`, `test_window_detectors_are_causal`, `test_expanding_baseline_sees_only_strictly_earlier_values` | ✅ |
| Detection code never mentions `ground_truth` | `test_analysis_code_never_reads_labels` (now includes `detection`) | ✅ |
| Warm-up units never scored | `test_warmup_lifecycles_are_never_scored` | ✅ |
| Evaluation refuses results from another detection config | `test_evaluation_refuses_a_stale_run` | ✅ |
| Unlabelled segments reported as alert rates, not precision | `test_score_units_keeps_unlabelled_segments_unscored`, `test_evaluation_p1_p2_and_baseline` | ✅ |
| Anomaly API filters, 404 / 422, detail evidence | `test_api_serves_anomalies_and_metrics`, `AnomaliesPage.test.tsx` | ✅ |
| Every incident cites evidence and explains its links | `test_every_incident_cites_evidence_and_explains_itself` | ✅ |
| Time alone never links anomalies; link rules | `tests/unit/test_correlation_engine.py` (8 cases, incl. sweep vs brute force) | ✅ |
| Hub request ids excluded | `test_shared_context_request_is_excluded_as_a_hub` | ✅ |
| Re-detection clears stale incidents | `test_redetecting_clears_stale_incidents` | ✅ |
| Correlation code never mentions `ground_truth` | `test_analysis_code_never_reads_labels` (now includes `correlation`) | ✅ |
| Incident API filters, 404 / 422, graph integrity | `test_api_serves_incidents_and_graphs`, `IncidentsPage.test.tsx` | ✅ |
| Advisor refuses claims without evidence | Advisor tests | ⏳ Phase 4 |

## Template accuracy (Phase 3b, measured 2026-12-07)
Grouping accuracy (GA) and F1 grouping accuracy (FGA) against the LogHub 2k annotations. Results are identical for the original and the corrected annotation sets, and for the isolated 2k run and the full-run ids on the same lines. All 2,000 annotated lines of each dataset matched a stored event on timestamp + message.

| Dataset | Config | GA | FGA | Reference / predicted / exact groups | Reference points |
|---|---|---|---|---|---|
| OpenStack | `logpulse-openstack-v1` | 0.979 | 0.965 | 43 / 42 / 41 | Same sample with published logparser Drain settings: GA 0.733, FGA 0.117; Drain3 defaults: GA 0.309 |
| BGL | `logpulse-bgl-v1` | 0.969 | 0.844 | 120 / 105 / 95 | Published Drain settings: GA 0.963, FGA 0.833; Drain3 defaults: GA 0.969, FGA 0.844 |

How each configuration was chosen is stored with the result and shown in the UI (OpenStack was adjusted with the sample in view, so its scores are optimistic).

## Anomaly detection (Phase 3c, measured 2026-12-07)
Detection config `6b392036acbf` (revision 2, see `detection/config.py` `REVISIONS`); thresholds fixed in advance (robust z 3.5, burst p < 1e-6) and never tuned on labels. Intervals are 95 % Clopper–Pearson. Unlabelled segments get an alert rate only.

**OpenStack, P1 (causal replay), abnormal slice: 146 scored VM builds, 4 labelled**

| Detector | Recall | Precision | F1 | Median lead before build end |
|---|---|---|---|---|
| `lifecycle_phase_timing` (early warning) | 4/4 = 1.00 [0.40–1.00] | 4/5 = 0.80 [0.28–0.99] | 0.889 | 21.3 s (all 4 fire during the boot phase, before "VM Started") |
| `lifecycle_outcome_timing` (at build end) | 4/4 = 1.00 [0.40–1.00] | 4/5 = 0.80 [0.28–0.99] | 0.889 | 0 s |
| `lifecycle_sequence` | 0/4 | 0/2 | – | – |
| `baseline_error_level` (ERROR/CRITICAL) | 0/4 | – | – | – (the labelled builds log no ERROR lines) |
| any lifecycle detector | 4/4 | 4/7 = 0.57 [0.18–0.90] | 0.727 | 21.3 s |

Normal slices (no labels): phase timing raised 1 alert in 556 builds on normal1 and 0 in 1,313 on normal2. The normal1 alert (instance 0f079bdd) is a build whose boot phase spans the 9 h collection gap between the slices. P2 (baselines fitted on normal1) gives the same 4/4 recall and 4/5 precision for phase timing, and 0/1,313 alerts on normal2.

**BGL, P1: 3,450 scored hourly windows (after 168 warm-up), 635 contain alert lines, 512 episodes**

| Detector | Window recall | Window precision | F1 | Episode recall |
|---|---|---|---|---|
| `template_burst` | 40/635 = 0.06 [0.05–0.08] | 40/67 = 0.60 [0.47–0.72] | 0.114 | 37/512 |
| `new_template` | 78/635 = 0.12 [0.10–0.15] | 78/124 = 0.63 [0.54–0.71] | 0.206 | 73/512 |
| burst or new template | 101/635 = 0.16 [0.13–0.19] | 101/167 = 0.60 [0.53–0.68] | 0.252 | 94/512 |
| `baseline_error_level` | 635/635 = 1.00 [0.99–1.00] | 635/1061 = 0.60 [0.57–0.63] | 0.749 | 512/512 |

**The ERROR baseline beats the label-free detectors on BGL.** Every BGL alert window contains an ERROR/CRITICAL line (recall 635/635), so logger severity already carries most of the label signal. The detectors add value only as unsupervised signals, not as a better classifier here.

## Correlation (Phase 3d, measured 2026-12-07)
Correlation config `4bf4875c9682` on detection config `6b392036acbf`. Baseline (ERROR/CRITICAL) findings are not grouped.

| Dataset / segment | Anomalies | Incidents | Incidents matching a label | Labelled positives covered |
|---|---|---|---|---|
| OpenStack abnormal | 12 | 5 | 3/5 = 0.60 [0.15–0.95] | 4/4 instances = 1.00 [0.40–1.00], in 3 incidents |
| OpenStack normal1 (no labels) | 5 | 4 | – | – |
| OpenStack normal2 (no labels) | 0 | 0 | – | – |
| BGL | 191 | 152 | 96/152 = 0.63 [0.55–0.71] | 95/512 episodes = 0.19 [0.15–0.22] |

On OpenStack, labelled builds 544fd51c and ae651dff share an incident (overlapping spans on the same compute service). Labelled a445709b is grouped with d7d68893, the unlabelled slow build (40 s apart), so that incident mixes a labelled and an unverified build. Labelled 1643649d started 82 s after the previous build ended and stays alone. One request id appears in 2,066 VM sessions and was excluded; every other request id links exactly one VM to its nova-api line, which the evidence graph shows. On BGL, incident precision (0.63) is close to window-level precision (0.60) and incidents cover one more episode than the anomalies alone (95 vs 94).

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
| 2026-12-07 (Phase 3c, local) | 115 passed, 0 failed, incl. 4 real-data tests; ruff clean | 94 % of `logpulse` | 20 passed; typecheck clean | Vite production build OK |
| 2026-12-07 (GitHub CI, Phase 3b) | Run 47807071579 on `develop` (and 47807071552 on `feature/analytics`): backend and frontend jobs green. Real-data tests skip in CI (no raw data or annotations). | – | – | – |
| 2026-12-07 (GitHub CI, Phase 3c) | Run 47811777739 on `develop` (and 47811764800 on `feature/anomaly-detection`): backend and frontend jobs green. Real-data tests skip in CI. | – | – | – |
| 2026-12-07 (Phase 3d, local) | 130 passed, 0 failed, incl. 4 real-data tests; ruff clean | 93 % of `logpulse` | 26 passed; typecheck clean | Vite production build OK |
| 2026-12-07 (GitHub CI, Phase 3d) | Run 47814579954 on `develop` (and 47814567789 on `feature/correlation`): backend and frontend jobs green. Real-data tests skip in CI. | – | – | – |
