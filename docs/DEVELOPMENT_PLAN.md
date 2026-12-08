# Development Plan

## Branching
- `main`: releasable milestones only.
- `develop`: integration branch.
- `feature/<topic>`: one branch per milestone, merged into `develop` after tests pass.
- Commit messages use the `feat: / fix: / refactor: / docs: / test: / chore:` prefixes.

## Milestones

| # | Milestone | Branch | Exit criteria | Status |
|---|---|---|---|---|
| 1 | Research, dataset comparison, proposal | – | Approved stack and datasets | ✅ 2026-12-07 |
| 2 | Foundation: repo, contracts, verified fetch, storage, API skeleton, UI shell, CI, docs | `feature/foundation` | All checks green; app starts | ✅ 2026-12-07 |
| 3a | Ingestion and parsing for OpenStack and BGL (multi-line records, malformed lines, stats) | `feature/ingestion` | Contract passes on full data; counts reconcile with DATASET_DOCUMENTATION | ✅ 2026-12-07 |
| 3b | Template mining (online Drain) and exploratory analytics | `feature/analytics` | Template accuracy checked against LogHub 2k annotations | ✅ 2026-12-07 |
| 3c | Anomaly detection: lifecycle timing, sequence, volume, rules; causal replay protocol | `feature/anomaly-detection` | P1/P2 metrics with confidence intervals; ERROR-only baseline compared | ✅ 2026-12-07 |
| 3d | Correlation: incidents and evidence graph | `feature/correlation` | Every incident cites evidence; correlation basis shown | ✅ 2026-12-07 |
| 3e | Prediction: OpenStack early warning and precursors; BGL rolling-origin forecasting; risk index | `feature/prediction` | Lead-time and false-alarm metrics; no future-data leakage (tested) | ✅ 2026-12-07 |
| 4a | Root cause and recommendations | `feature/rca` | Ranked hypotheses with uncertainty; every recommendation cites evidence | ✅ 2026-12-07 |
| 4b | AI advisor (tool-using agent plus offline mode) | `feature/ai-advisor` | Answers cite stored evidence; refuses unsupported claims | ✅ 2026-12-08 (Claude mode tested against a mocked API only; no key on the dev machine) |
| 4c | Dashboard views for every capability | `feature/dashboard` | All views on real API data, with loading, error and empty states | ✅ 2026-12-08 (views were built phase by phase; closed on `feature/hardening`: Overview pipeline summary added, every view checked by Playwright on both real datasets) |
| 5 | Integration, end-to-end tests, clean-clone reproducibility | `feature/hardening` | Playwright end-to-end green; README steps verified from scratch | ✅ 2026-12-08 (32 Playwright tests green on synthetic data in CI and on the real data; README setup run from a fresh GitHub clone reproduced every recorded headline number) |
| 6 | Final evaluation and demo script | `feature/final-eval` | FINAL_EVALUATION.md complete with measured results | ✅ 2026-12-08 (all metrics rerun from stored results; false-positive analysis and advisor evaluation added; demo script rehearsed by an automated test on the real data) |
| opt | Hadoop root-cause validation (only once everything above is done) | `feature/hadoop` | Fault-class accuracy reported | optional |

## Feature checklist (mandatory requirements)

| Requirement | Status |
|---|---|
| A. Data ingestion | ✅ Verified fetch; both datasets ingested in full; statistics in API and UI |
| B. Parsing and normalisation | ✅ OpenStack and BGL parsers; multi-line records; malformed lines kept and counted; online template mining with measured accuracy |
| C. Exploratory analytics | ✅ Volume over time, distributions, sessions, gaps, template concentration; Explore view |
| D. Anomaly detection | ✅ Lifecycle phase timing (early warning), build-time outcome, unseen sequence transitions, template bursts, new templates, ERROR baseline; causal replay; P1/P2 evaluation with Clopper–Pearson intervals; Anomalies view |
| E. Event correlation | ✅ Incidents from shared VM session or request id, or closeness in time plus a shared template, BGL rack-midplane or service; hub request ids excluded; per-incident evidence graph (Cytoscape) labelled correlation, not causation; incident precision and label coverage with intervals; Incidents view |
| F. Predictive incident intelligence | ✅ OpenStack in-build early warning (phase timing) scored against labels and a derived slow-build target; BGL rolling-origin logistic regression on hourly template counts, retrained daily on outcomes already observed; risk index = percentile among earlier scores (not a probability); persistence baseline; retrospective precursor screen (Fisher exact, Benjamini–Hochberg); precision, recall, lift, warnings/day and lead time with intervals; prefix-invariance leakage test; Prediction & risk view. On BGL the model shows **no skill against the labels** (lift 0.94), reported as is |
| G. Root-cause investigation | ✅ Per incident, candidate explanations tested against data from before it: template counts in the incident bins (negative binomial or Poisson tail, Bonferroni over templates), OpenStack build phases against the detector's causal baseline, build concurrency, unseen lifecycle paths, collection gaps (ranked first; they invalidate timing). Ranked by −log10 p with graded support (strong/moderate/weak) and ruled-out alternatives shown; uncertainty is a share of the ranking score, not a probability. BGL: checked against the labelled alert category with two baselines; the analysis is **below the ERROR-template baseline** (22/96 vs 50/96), reported as is. OpenStack: all 4 labelled builds get a strongly supported boot-phase delay, which cannot be checked against the undocumented fault. Root cause view |
| H. Recommendations | ✅ Declared, hashed playbook (15 rules) matched on hypothesis kind and template keywords; every recommendation names the incident and hypothesis it acts on and cites their evidence; priority from support and incident severity; Recommendations view |
| I. AI advisor | ✅ Eight read-only tools over stored results, bound to one dataset; Claude mode (Messages API tool loop, `claude-opus-5-5`, strict tool schemas, server-side refusal fallback) and a deterministic offline mode that composes answers from the same tools; every answer passes a grounding check (citations must be ids a tool returned, numbers must appear in a tool result) whose result is shown; refuses resource-metric, cross-dataset and out-of-scope questions; falls back to offline without credentials or on API errors; AI advisor view with citation chips linking to the views. **Claude mode has not been run against the live API** (no credentials here) |
| J. Interactive dashboard | ✅ Overview (per-dataset summary of every pipeline stage, with the command for a stage not yet run), datasets, Explore, Anomalies, Incidents, Prediction & risk, Root cause, Recommendations and AI advisor views on real API data; responsive down to phone width; every view and the main journeys covered by Playwright end-to-end tests on synthetic and real data |
