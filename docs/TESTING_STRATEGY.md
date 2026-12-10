# Testing Strategy

**Acceptance target:** every mandatory feature is implemented, integrated and verified by an automated test or a recorded manual check. A feature is not marked complete because its code exists.

## Test layers

| Layer | Tool | Location | Scope |
|---|---|---|---|
| Unit | pytest | `backend/tests/unit` | Pure logic: domain models, level normalisation, registry, parser contract |
| Integration | pytest (`-m integration`) | `backend/tests/integration` | Filesystem, HTTP (mocked with `httpx.MockTransport`), DuckDB, FastAPI `TestClient` |
| Dataset | pytest (`-m dataset`) | `backend/tests/dataset` | Runs against the real downloaded data; skipped automatically when `data/raw` is missing |
| Frontend | Vitest + Testing Library | `frontend/src/**/*.test.tsx` | Rendering, loading, error and empty states, with API responses mocked at `fetch` |
| End-to-end | Playwright 1.65 (Chromium) | `frontend/e2e` | Real FastAPI backend and Vite dev server through the browser. By default on generated synthetic data for both datasets (`backend/tests/e2e_data.py`, every pipeline stage), which is what CI runs; `E2E_REAL=1` runs the same specs on the installed real data. Assertions are about structure and links, not exact numbers. The advisor is forced offline |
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
| No future data in forecasts (prefix invariance: cut the log at 3 points, forecasts before the cut unchanged) | `test_forecasts_are_prefix_invariant` | ✅ Caught a real leak: the `new_templates` feature used `argmax` of counts (the busiest hour, possibly in the future) instead of the first hour seen |
| Models train only on origins whose outcome was already observed | `test_models_only_train_on_outcomes_already_observed` (and an assertion in `rolling_forecast`) | ✅ |
| No forecast in collection gaps or warm-up | `test_no_forecast_in_gaps_or_before_enough_history` | ✅ |
| A planted precursor is learned and screened; drivers report raw line counts | `test_planted_precursor_is_learned_and_screened` | ✅ Caught drivers showing log1p values as line counts |
| Synthetic BGL end to end: warnings precede planted episodes, lead in (0, 1 h] | `test_bgl_warnings_precede_planted_episodes`, `test_bgl_evaluation_reports_lead_time_and_baseline` | ✅ Caught an infinite relative risk that did not survive JSON (now null = unbounded) |
| Evaluation refuses forecasts from another config; re-detection clears OpenStack forecasts | `test_stale_config_and_redetect_are_refused` | ✅ |
| Prediction code never mentions `ground_truth` | `test_analysis_code_never_reads_labels` (now includes `prediction`) | ✅ |
| Prediction API, 404 / 422; page states, drivers, baseline marking | `test_api_serves_forecasts_risk_and_evaluation`, `PredictionPage.test.tsx` | ✅ |
| Root-cause tests use only earlier data; a planted burst and new template are found, steady templates are not | `test_template_tests_need_history_and_ignore_the_future`, `test_planted_burst_and_new_template_are_found_and_steady_ones_are_not`, `test_phase_tests_localise_the_slow_phase_with_earlier_builds_only`, `test_contention_compares_with_earlier_builds` | ✅ |
| Support grading, ranking (gaps first, ties by time), rejected alternatives kept apart | `test_support_grading`, `test_rank_puts_gaps_first_breaks_ties_by_time_and_separates_rejected` | ✅ Caught p underflowing to 0 (now floored at 1e-300) and tied saturated scores |
| Slow builds localised to the boot phase; other phases checked and rejected | `test_slow_builds_are_localised_to_the_boot_phase` | ✅ |
| A collection gap is named first and its build's timing is not claimed | `test_a_gap_in_collection_is_named_before_the_slow_phase` | ✅ Caught boot recommendations for a build whose slow boot was a gap |
| Every recommendation cites its incident and a supported hypothesis; no unfilled fields | `test_every_recommendation_cites_a_supported_hypothesis`, `test_recommendations_cite_evidence_and_fill_in_facts` | ✅ |
| Playbook matches one rule family per hypothesis | `test_playbook_picks_one_family` (parametrised) | ✅ Caught "data storage interrupt" matching the I/O rule and "program interrupt" the application rule (wording fix recorded in `REVISIONS`) |
| RCA evaluation is reproducible (deterministic tie-breaks) | `test_evaluation_tie_breaks_are_deterministic_and_conservative` | ✅ Caught the ERROR-template baseline varying between 48 and 50 of 96 across reruns (ties broken by SQL row order) |
| Re-correlation clears analyses; evaluation refuses another config | `test_recorrelating_clears_analyses_and_stale_config_is_refused` | ✅ |
| RCA code never mentions `ground_truth` | `test_analysis_code_never_reads_labels` (now includes `rca`, `recommend`) | ✅ |
| Root-cause API, 404 / 422; page states, ruled-out list, baseline marking | `test_api_serves_analyses_and_recommendations`, `RootCausePage.test.tsx` | ✅ |
| Advisor refuses claims without evidence | `test_offline_refuses_what_the_results_cannot_answer` (CPU, other dataset, off-topic, unknown incident), `test_missing_evaluation_is_said_not_invented`, `test_answer_without_citations_fails_unless_it_is_a_refusal` | ✅ Phase 4b |
| Advisor answers cite only items a tool returned, and numbers come from tool results | `test_offline_answers_are_grounded_and_cite_real_items` (10 question types), `test_invented_citation_and_number_are_flagged`, grounding unit tests (rounding, %, units, ranges, ids not read as numbers) | ✅ Phase 4b |
| Claude loop request shape, tool round trips, errors and fallback | Real SDK over `httpx2.MockTransport`: strict tools, effort, server-side fallback beta, `is_error` tool results, refusal stop reason, 401 → offline fallback | ✅ Phase 4b (not run against the live API) |
| Advisor never reads labels | Label-leakage test covers the `advisor` package | ✅ Phase 4b |
| Every view renders both datasets from the API with no error, no unresolved loading state, no console error and no 5xx | `e2e/dashboard.spec.ts` (7 views × 2 datasets) | ✅ Phase 5 |
| Overview links each stage to its view; stage not yet run names its command | `e2e/dashboard.spec.ts`, `OverviewPage.test.tsx` | ✅ Phase 5 |
| Evidence graph draws, and its table view lists the edges | `an incident opens its evidence graph` (found an empty-table bug that unit tests could not, since Cytoscape does not render in jsdom; fixed) | ✅ Phase 5 |
| Advisor in the browser: grounded answer, citation chip opens the cited incident, refusal shown as declined | `e2e/advisor.spec.ts` | ✅ Phase 5 |
| No view scrolls sideways at phone width (375 px); unknown route shows not-found | `e2e/layout.spec.ts` | ✅ Phase 5 |
| Every P1 false positive is listed (count equals the score's FP, never a labelled unit); BGL rows say whether a neighbouring hour is an alert hour | `test_evaluation_p1_p2_and_baseline`, `test_bgl_evaluation_lists_each_false_positive_window` (planted untagged burst), `AnomaliesPage.test.tsx` | ✅ Phase 6 |
| Advisor on a fixed question set (real data, offline) | `research/advisor_eval/run_advisor_eval.py`: 48/48 as expected, 48/48 grounded (FINAL_EVALUATION.md) | ✅ Phase 6 |
| Demo script steps and every number it cites are on screen | `e2e/demo.spec.ts` (6 steps, real data, `E2E_REAL=1`) | ✅ Phase 6 |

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

## Prediction (Phase 3e, measured 2026-12-07)
Prediction config `5c2b338c755d`. Every threshold (80, 90, 95) was fixed before the first run and all are reported; nothing was tuned afterwards. 95 % Clopper–Pearson intervals. Lift = precision ÷ base rate (1 = chance).

**OpenStack, in-build early warning** (phase-timing alerts, 6 warnings):

| Segment | Against | Precision | Recall | Lift | Lead before build end (median, IQR) |
|---|---|---|---|---|---|
| abnormal | derived slow-build target | 5/5 = 1.00 [0.48–1.00] | 5/5 = 1.00 [0.48–1.00] | 29.2 | 16.0 s (14.2–26.6) |
| abnormal | labels (4 instances) | 4/5 = 0.80 [0.28–0.99] | 4/4 = 1.00 [0.40–1.00] | 29.2 | 21.3 s (15.6–28.8) |
| normal1 | derived target | 0/1 (0f079bdd, collection gap) | – | – | – |
| normal2 | derived target | no warnings | – | – | – |

**BGL, rolling-origin forecast of severe-activity onset in the next hour** (3,450 hourly forecasts from 2005-06-13, 201 model fits, 479 derived onsets):

| Against | Method | Warnings | Precision | Recall | Base rate | Lift | Warnings/day | Median lead |
|---|---|---|---|---|---|---|---|---|
| labels (511 alert episodes) | model, risk ≥ 80 | 628 | 72/628 = 0.11 [0.09–0.14] | 72/511 = 0.14 [0.11–0.17] | 0.112 | 1.03 | 3.07 | 29 min |
| labels | model, risk ≥ 90 (UI) | 258 | 27/258 = 0.10 [0.07–0.15] | 27/511 = 0.05 [0.04–0.08] | 0.112 | **0.94** | 1.26 | 31 min |
| labels | model, risk ≥ 95 | 106 | 11/106 = 0.10 [0.05–0.18] | 11/511 = 0.02 [0.01–0.04] | 0.112 | 0.93 | 0.52 | 31 min |
| labels | baseline: severe activity in the last hour | 1,061 | 124/1061 = 0.12 [0.10–0.14] | 124/511 = 0.24 [0.21–0.28] | 0.112 | 1.05 | 5.18 | 34 min |
| derived target | model, risk ≥ 80 | 628 | 106/628 = 0.17 [0.14–0.20] | 106/478 = 0.22 [0.19–0.26] | 0.093 | 1.81 | 3.07 | – |
| derived target | model, risk ≥ 90 | 258 | 42/258 = 0.16 [0.12–0.21] | 42/478 = 0.09 [0.06–0.12] | 0.093 | 1.75 | 1.26 | – |
| derived target | model, risk ≥ 95 | 106 | 16/106 = 0.15 [0.09–0.23] | 16/478 = 0.03 [0.02–0.05] | 0.093 | 1.62 | 0.52 | – |
| derived target | persistence baseline | 1,061 | 0/1061 (by construction: an onset needs a quiet hour before it) | 0/478 | 0.093 | 0 | 5.18 | – |

**The BGL forecaster has no skill against the labels.** Its intervals overlap chance and the persistence baseline. It does predict its own label-free target about 1.6–1.8× better than chance, so hourly template counts carry some signal about severe-activity onsets, but that does not carry over to the alert labels. We report this rather than tune on the labels. The retrospective precursor screen finds 13 templates (q ≤ 0.05), led by `PrepareForService` service-action messages (T349: 5/7 quiet hours followed by an onset, relative risk 5.4).

## Root cause (Phase 4a, measured 2026-12-07)
RCA config `15568c9e189c`, playbook `28dce080cbe3`. Support thresholds were fixed before the first run; nothing was tuned on the labels. 95 % Clopper–Pearson intervals.

| Dataset | Incidents | Explained (strong or moderate) | First-ranked kinds | Recommendations |
|---|---|---|---|---|
| OpenStack | 9 | 4 | phase delay 3, unseen path 2, collection gap 1 | 10 from 4 rules |
| BGL | 152 | 112 | unusual template 65, new template 53 | 190 from 7 rules |

**OpenStack:** all 4 labelled builds get a strongly supported boot-phase delay (19.8–44.5 s against a typical 13.1 s); claim, prepare and spawn were tested and are normal, and contention is ruled out (no two of the 2,064 builds overlap). The injected fault is not documented, so this cannot be scored. 0f079bdd (INC-0008) is explained by an 8.8 h collection gap, not a slow boot.

**BGL:** does the template a method picks carry the dominant labelled alert category of the incident window? (96 of 152 incidents have labelled lines.)

| Method | Hits |
|---|---|
| RCA, first-ranked hypothesis | 22/96 = 0.23 [0.15–0.33] |
| RCA, any of the top 3 | 34/96 = 0.35 [0.26–0.46] |
| Baseline: most frequent template in the window | 28/96 = 0.29 [0.20–0.39] |
| Baseline: most frequent ERROR/CRITICAL template | 50/96 = 0.52 [0.42–0.62] |

**The ranking is below both baselines on BGL.** It ranks by how surprising a template's count is, which favours rare templates; the labels follow severity. We report this rather than re-rank on the labels.

## BGL per-rack detector, ported from Meghna Mandawra (measured 2026-12-08, `feature/bgl-agents`)

Detector `rack_suspicious_errors` (her Agent 2, a2-0.5) with one change: the routine-template list reads
no labels. A template counts as routine when, before the split, it has at least 20 error lines on at least
10 days and no day holds more than 25 % of them; these values were fixed before the first run. The
calibration split falls at 2005-10-31 22:15 (70 % of the span). That leaves 31 routine templates, z_hard
4.0 (no budget raise needed), 3,650 stored alerts after the split, and a detect time of 5.8 s.
`label_trained_harmless` is her label-trained list (107 templates). It is computed only in `evaluation/`,
as a comparison row.

| Period | Method | Window F1 (P / R) | Alert moments/day | Moments detected | Warned early | Alerts right |
|---|---|---|---|---|---|---|
| dev_test (156 failure moments) | rack_suspicious_errors | 0.768 (0.638 / 0.963) | 4.47 | 1.000 | 0.147 | 0.679 |
| | any_error_line | 0.786 (0.648 / 1.000) | – | – | – | – |
| | random_times | – | 4.47 | 0.085 | 0.078 | 0.043 |
| | label_trained_harmless (uses labels) | 0.950 (0.921 / 0.982) | 3.14 | 0.981 | 0.090 | 0.916 |
| holdout, not fresh (23) | rack_suspicious_errors | 0.971 (0.944 / 1.000) | 2.16 | 0.957 | 0.043 | 0.966 |
| | any_error_line | 0.971 (0.944 / 1.000) | – | – | – | – |
| | random_times | – | 2.16 | 0.037 | 0.028 | 0.016 |
| | label_trained_harmless (uses labels) | 1.000 (1.000 / 1.000) | 1.53 | 0.957 | 0.000 | 1.000 |

The same alerts scored on the existing 1-hour bins after the split (170 positive hours):

| Detector | Recall | Precision | F1 |
|---|---|---|---|
| rack_suspicious_errors | 162/170 | 162/235 | 0.800 |
| baseline_error_level | 170/170 | 170/272 | 0.769 |
| burst_or_new_template | 27/170 | 27/43 | 0.254 |

What this shows:
- Without labels, the per-rack detector is about level with "any error line" per rack window (0.768 vs
  0.786). On 1-hour bins it edges past the error baseline (0.800 vs 0.769), and it is far above the older
  label-free detectors (0.254).
- Most of her published margin comes from the label-trained routine list (0.950). That list is not used
  here, because labels may not feed detectors.
- Her strict view shows alerts land on the failing rack (68 % vs 4 % for random times, same alert rate).
  Early warning is weak: 15 % of failure moments were alerted before they began.
- Tests: `tests/unit/test_rack.py` covers the routine list, a planted burst giving one serious alert on its
  rack, a gated volume spike, evidence lines, no alert without the plant, and past-only z. It also guards
  the label boundary: no analysis, advisor or API package names `ground_truth` or imports `evaluation`.

## BGL incidents, risk tiers and root cause from the ported agents (measured 2026-12-08, `feature/bgl-agents`)

Meghna Mandawra's Agents 3-5 are ported on top of the rack detector above. Only `rack_suspicious_errors` alerts
are grouped on BGL now; the older BGL window detectors stay in the anomaly list as a comparison (191
anomalies, shown on the incidents page as "comparison-detector anomalies not grouped").

- **Grouping** (her Agent 3, correlation config `d66abb7fb171`): an alert joins the running incident when it
  starts at most 60 min after the latest end on any rack, or 60 min after the previous alert on its own rack.
  Her 60-min gap was chosen on her training period against failure episodes; it is used unchanged.
- **Risk tiers** (her Agent 4, config `dd3b5b5fa2d5`): impact (racks in the first 5 min) x hints (racks
  failing in the same second, a rack with an incident in the last 6 h). A table lookup, not a probability.
- **First-failure family** (her Agent 5, RCA config `9ed7dcb1fe61`, playbook `3a3d17aae79d`): a declared
  table of BGL message meanings picks the family of the earliest cause line, ranked after data-quality checks.

| | Before the port (all of BGL) | After the port (after the 2005-10-31 split) |
|---|---|---|
| Anomalies grouped -> incidents | 191 -> 152 | 3,650 -> 187 (131 with several alerts) |
| Incidents containing a labelled alert | 96/152 = 0.63 [0.55-0.71] | 134/187 = 0.72 [0.65-0.78] |
| Alert episodes covered | 95/512 = 0.19 [0.15-0.22] | 139/143 = 0.97 [0.93-0.99] |

The periods differ (the rack detector only alerts after its calibration split), so the coverage rows are not
a like-for-like comparison of the same episodes.

**Risk tiers against the unlabelled outcome** (escalated: lasted 30 min or more, or reached new racks; known
only after the incident ended and never an input to the tier):

| Tier at decision time | Incidents | Escalated |
|---|---|---|
| Low | 76 | 24 (32 %) |
| Med | 69 | 27 (39 %) |
| High | 42 | 19 (45 %) |

18 incidents were raised to a higher tier as more racks joined. The ordering is right, but the separation is
modest; the tiers are a triage order, not a forecast.

**Root cause on the 134 scored incidents** (95 % Clopper-Pearson):

| Method | Hits |
|---|---|
| Template view: RCA first-ranked hypothesis | 23/134 = 0.17 [0.11-0.25] |
| Template view: RCA, any of the top 3 | 27/134 = 0.20 [0.14-0.28] |
| Baseline: most frequent template in the window | 61/134 = 0.46 [0.37-0.54] |
| Baseline: most frequent ERROR/CRITICAL template | 85/134 = 0.63 [0.55-0.72] |
| Family view: first-failure family = family of the first alert line | 87/134 = 0.65 [0.56-0.73] |
| Family view: = majority family of the alert lines | 100/134 = 0.75 [0.66-0.82] |
| Family view: among the alert lines' families | 112/134 = 0.84 [0.76-0.89] |
| Baseline: family of the most frequent suspicious template | 62/134 = 0.46 [0.38-0.55] |
| Baseline: most common first family among earlier incidents | 56/134 = 0.42 [0.33-0.51] |

What this shows:
- **Family level: above both baselines** (0.65 vs 0.46 and 0.42 for the first alert line's family).
- **Template level: still below the baselines** (0.17 vs 0.63). The first-ranked hypothesis is now the
  first-failure family (186 of 187 incidents), whose cited template is the earliest cause line, not the
  most frequent alert template. Reported as is; nothing was re-ranked on the labels.
- 178 of 187 incidents have a strong or moderate hypothesis; 336 recommendations from 19 playbook rules.
- Tests: `tests/unit/test_bgl_agents.py` (grouping, tiers, families, the truncated-graph fix, title and hint
  length) and the rack-path case in `tests/integration/test_rca.py`.

## Expected time to clear, incident timeline and replay (measured 2026-12-08, `feature/chethan-features`)

Inspired by Chethan's runbook recovery times and incident timeline. His recovery minutes were written by
hand, so here the estimate comes only from measured durations. For each incident, at its first alert, the
estimate is the median and middle half of how long earlier incidents of the same kind (first-ranked root-cause
hypothesis; for BGL, the first-failure family) had lasted, counting only incidents that had already ended.
With fewer than 5 of that kind it uses all earlier incidents; with fewer than 5 in total it gives none.
Recovery config `e68bc07de2a8`. Duration = first alert to the end of the last alert, i.e. until the unusual log
activity stopped, not a confirmed repair time.

Scored against each incident's own duration (no labels):

| Dataset | Method | Incidents scored | Actual inside the middle half | Median error | Mean error |
|---|---|---|---|---|---|
| BGL | LogPulse (same kind, else all earlier) | 182 of 187 | 138/182 = 0.76 [0.69-0.82] | 5 min | 16.3 min |
| BGL | baseline: all earlier incidents, kind ignored | 182 | 141/182 = 0.78 [0.71-0.83] | 5 min | 16.1 min |
| BGL | LogPulse, same-kind basis only | 141 | 105/141 = 0.74 [0.66-0.81] | 5 min | 15.2 min |
| BGL | baseline on those 141 | 141 | 108/141 = 0.77 [0.69-0.83] | 5 min | 15.0 min |
| OpenStack | LogPulse (all earlier incidents) | 4 of 9 | 3/4 | 0.18 min | – |

What this shows:
- **Knowing the kind does not help.** The family-specific estimate is no better than ignoring the kind
  (mean error 16.3 vs 16.1 min). It is shown as "how long earlier incidents lasted", not as a skilled
  prediction, and the advisor says so when asked.
- The middle half holds 76 % of actual durations rather than about half, because BGL durations come in
  5-minute steps and most incidents last exactly one window.
- OpenStack has too few incidents for a meaningful estimate (4 of 9 get one).

**Timeline and replay:** `GET /incidents/{id}/timeline` builds each incident's events from stored results
(start, member alerts, earliest sign of each top hypothesis, risk tier and its rise, expected time to clear,
end), each with `known_at`, the time it could have been shown live. The dashboard replays an incident step
by step, showing only what was known at each moment; root-cause hypotheses read the whole incident and are
marked retrospective.

**Advisor:** `get_incident` now returns the risk tier, expected time to clear and the timeline;
`get_evaluation` has a `recovery` area. The offline incident answer leads with the answer, then risk tier,
expected time to clear, why, and what to do (Chethan's answer shape); Claude mode is asked for the same order.
Two time-to-clear questions were added to the advisor evaluation set (26 per dataset): 52/52 answered as
expected and grounded, offline.

Tests: `tests/unit/test_recovery_timeline.py` (past-only basis, fallbacks, prefix invariance, timeline order,
alert cap and `known_at`, routing), the integration test
`test_time_to_clear_and_timeline_are_served_and_used_by_the_advisor`, `IncidentTimelineView.test.tsx`
(replay hides what was not yet known), and a Playwright check of the timeline. The label-boundary guard now
also covers `risk/` and `recovery/`.

## Agents (LangGraph) and the advisor graph (measured 2026-12-08, `feature/langgraph-agents`)
- Pipeline graph: `inspector -> supervisor -> template_miner -> anomaly_detector -> correlator -> forecaster -> root_cause_analyst -> evaluator`, with the supervisor between every two agents. `tests/unit/test_agents.py` (stand-in agents) checks the order, that the evaluator runs only last and only with `--evaluate`, that a failed agent stops the run before later stages and the evaluator, `--from`, the inspector stopping a dataset that was not ingested, and that only `agents/evaluator.py` imports evaluation code. `tests/integration/test_agents.py` runs the real graph on synthetic OpenStack: the stored incidents and root-cause rows equal those of the stage commands, and the API and CLI serve the run.
- Real data, `logpulse agents run <id> --evaluate`: OpenStack 14.8 s in all (9 incidents, 4 explained, time to clear for 4 of 9); BGL 4 min 27 s (187 incidents, 178 explained, 336 recommendations, time to clear for 182 of 187). Both reproduce the results of the stage commands. The synthetic Playwright data is now built through the graph.
- Advisor graph: `claude -> tools -> claude -> ... -> check -> [repair -> claude] -> END`. Mocked-API tests: an answer with an invented citation and number is sent back once with both problems named, and the request history stays append-only; a fixed answer passes with `revisions = 1`; a still-wrong answer is shown flagged after one repair; a grounded answer is not sent back. Offline advisor evaluation rerun: 52/52 as expected and grounded. Claude mode has still not run against the live API (no credentials on this machine).

## Groq advisor mode (measured 2026-12-08, `feature/groq-advisor`)
- The advisor graph now takes a provider: `ClaudeProvider` (unchanged requests; all Claude tests still pass) or `OpenAICompatProvider` (Groq, `openai/gpt-oss-120b`, plain httpx). Mocked-transport tests: Groq runs tools and answers grounded (bearer key, system message first, 8 function tools, tool results as `role: tool` with the call id, provider extras such as `reasoning` not echoed back); arguments that are not JSON go back as a tool error; a failed answer is repaired once; HTTP 429 and a missing key fall back to offline with the reason; `auto` picks Groq when only Groq is configured.
- Live run (`run_advisor_eval.py groq quick`, 18 questions, both datasets, free tier, 45 s pacing): 18/18 as expected (in-scope questions answered, out-of-scope ones declined), 17/18 answered by Groq (one fell back to offline on the rate limit), 8 rewritten once by the grounding repair. Grounding passed on 11/18: the 7 failures were the model writing dates with non-breaking hyphens (`2017‑05‑14`) and citations in `【】` brackets, so the check could not match them. Fixed afterwards by normalising those characters to ASCII in `openai_compat.normalise` (unit-tested); the live evaluation has not been rerun since the fix. Results: `research/advisor_eval/results_groq_quick.json`.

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
| 2026-12-07 (Phase 3e, local) | 145 passed, 0 failed, incl. 4 real-data tests; ruff clean | 94 % of `logpulse` | 33 passed; typecheck clean | Vite production build OK |
| 2026-12-07 (GitHub CI, Phase 3e) | Run 47883907061 on `develop` (and 47883906727 on `feature/prediction`): backend and frontend jobs green. Real-data tests skip in CI. | – | – | – |
| 2026-12-07 (Phase 4a, local) | 170 passed, 0 failed, incl. 4 real-data tests; ruff clean | 95 % of `logpulse` | 40 passed; typecheck clean | Vite production build OK |
| 2026-12-07 (GitHub CI, Phase 4a) | Run 47890303049 on `develop` (and 47890302282 on `feature/rca`): backend and frontend jobs green. Real-data tests skip in CI. | – | – | – |
| 2026-12-08 (Phase 4b, local) | 210 passed, 0 failed, incl. 4 real-data tests; ruff clean | 95 % of `logpulse` | 43 passed; typecheck clean | Vite production build OK |
| 2026-12-08 (GitHub CI, Phase 4b) | Run 47985243940 on `develop` (and 47985244305 on `feature/ai-advisor`): backend and frontend jobs green. Real-data tests skip in CI; no Anthropic credentials in CI, so the Claude path runs only over the mocked transport. | – | – | – |
| 2026-12-08 (Phase 5, local) | 210 passed, 0 failed; ruff clean | 95 % of `logpulse` | 44 passed; typecheck clean; **Playwright 32 passed** on synthetic data and 32 passed on the real data | Vite production build OK |
| 2026-12-08 (GitHub CI, Phase 5) | Run 47992127442 on `develop` after the merge (and 47992127530, 47988202337 on `feature/hardening`): backend, frontend and the new e2e job (Playwright on synthetic data, Ubuntu) green | – | – | – |
| 2026-12-08 (clean clone, Phase 5) | Fresh `git clone` of `feature/hardening` from GitHub into an empty folder, no `.env`, no data. `scripts\setup.ps1` exit 0 in 27.4 min (pip, npm, Zenodo download with MD5 check, every pipeline stage). Then `scripts\test.ps1 -E2E -Real` on that clone: 210 backend passed (real-data tests included), 44 frontend, build OK, 32 Playwright passed on the clone's real data. Reproduced exactly: template GA/FGA 0.979/0.965 (OpenStack); OpenStack early warning 4/4 labelled, lift 29.2; BGL lift 0.935 at risk ≥ 90; BGL root cause 22/96 vs baselines 28/96 and 50/96 | 95 % | 44 passed | OK |
| 2026-12-08 (Phase 6, local) | 213 passed, 0 failed; ruff clean | 96 % of `logpulse` | 44 passed; typecheck clean; Playwright 32 passed (synthetic) and 38 passed on the real data (32 + 6 demo rehearsal) | Vite production build OK |
| 2026-12-08 (GitHub CI, Phase 6) | Run 47996078181 on `develop` (and 47996078769 on `feature/final-eval`): backend, frontend and e2e jobs green. The demo rehearsal skips in CI (no real data). | – | – | – |
| 2026-12-08 (BGL agents port, detector step, local) | 235 passed, 0 failed (22 new in `test_rack.py`); ruff clean | – | – | – |
| 2026-12-08 (BGL agents port complete, local) | 248 passed, 0 failed; ruff clean. Offline advisor evaluation rerun: 48/48 as expected and grounded | 95 % of `logpulse` | 45 passed; typecheck clean; Playwright 32 passed (synthetic) and 38 passed on the real data (32 + 6 demo rehearsal, with the new BGL root-cause numbers) | Vite production build OK |
| 2026-12-08 (time to clear, timeline and replay, local, `feature/chethan-features`) | 256 passed, 2 skipped (raw data not in the worktree), 0 failed; ruff clean. Offline advisor evaluation: 52/52 as expected and grounded | – | 47 passed; typecheck clean; Playwright 33 passed and 6 skipped (synthetic) and 39 passed on the real data (33 + 6 demo rehearsal) | Vite production build OK |
| 2026-12-08 (LangGraph agents and advisor graph, local, `feature/langgraph-agents`) | 269 passed, 0 failed (real-data tests included); ruff clean. Offline advisor evaluation 52/52 | 96 % of `logpulse` | 50 passed; typecheck clean; Playwright 35 passed and 6 skipped (synthetic) and 41 passed on the real data | Vite production build OK |
| 2026-12-08 (Groq advisor mode, local, `feature/groq-advisor`) | 273 passed, 0 failed (real-data tests included); ruff clean | 96 % of `logpulse` | 51 passed; typecheck clean | Vite production build OK |
| 2026-12-08 (Groq live run and premium UI, local) | advisor tests 23 passed; ruff clean | – | 52 passed; typecheck clean; Playwright 33 passed and 6 skipped (synthetic) | – |
