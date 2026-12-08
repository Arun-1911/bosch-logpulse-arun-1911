# Final Evaluation

> **Status: evaluated 2026-12-08.** Every number here was measured on the full OpenStack and BGL datasets, rerun from the stored results on that date (`logpulse evaluate-* all`), and reproduced from a fresh clone. Intervals are 95 % Clopper–Pearson. Nothing was tuned on the labels. Where LogPulse loses to a simple baseline, the result is kept and said.
>
> **Update, BGL agents port (2026-12-08, `feature/bgl-agents`):** BGL detection, incidents, risk tiers and root cause now use Meghna Mandawra's per-rack agents, ported label-free. The BGL rows below give the new results and keep the earlier ones for comparison. The new numbers were measured on the local real data; they have not yet been reproduced from a fresh clone. Details: [TESTING_STRATEGY.md](TESTING_STRATEGY.md).

## Summary

| Capability | OpenStack (cloud, 207,636 events, 4 labelled VM builds) | BGL (HPC, 4,747,953 events, 512 alert episodes) |
|---|---|---|
| Template mining (GA / FGA vs LogHub 2k) | 0.979 / 0.965 (config chosen with the sample in view: optimistic) | 0.969 / 0.844 |
| Anomaly detection, best label-free detector | Phase timing: recall 4/4 [0.40–1.00], precision 4/5 [0.28–0.99] | Per-rack detector (ported), after the 2005-10-31 split: window F1 0.768; 68 % of alerts on the failing rack (4 % at random times). Earlier: burst or new template, recall 101/635 windows, precision 0.60 |
| vs ERROR-level baseline | Baseline 0/4: **LogPulse better** | Per rack window: "any error line" F1 0.786, **about level** (1-hour bins: 0.800 vs 0.769). Earlier detectors: baseline better, F1 0.75 vs 0.25 |
| Correlation into incidents | 12 anomalies → 5 incidents; 4/4 labelled builds covered, in 3 incidents | 3,650 rack alerts → 187 incidents; 134/187 match a label [0.65–0.78], 139/143 episodes covered; Low/Med/High tiers escalate 32 % / 39 % / 45 %. Earlier: 191 → 152, 96/152 |
| Early warning / forecasting | Warns during the boot phase: 4/4 labelled, median 21.3 s before the build ends, lift 29.2 | Next-hour forecast: **no skill against the labels** (lift 0.94 at risk ≥ 90); lift 1.75 against its own label-free target |
| Root cause | All 4 labelled builds: boot phase overran (strong); not checkable, because the fault is undocumented | Failure family: 87/134 [0.56–0.73], **above** both baselines (62/134, 56/134). Exact template: 23/134, still **below** the ERROR-template baseline (85/134). Earlier: 22/96 vs 50/96 |
| Recommendations | 10 from 4 playbook rules, each citing its hypothesis | 336 from 19 rules |
| Expected time to clear (new) | 4 of 9 incidents have enough history; not meaningful | Shown for 182 of 187; **no better than ignoring the kind** (mean error 16.3 vs 16.1 min) |
| AI advisor (offline mode, 26 fixed questions per dataset) | 26/26 as expected, 26/26 grounded | 26/26 as expected, 26/26 grounded |

**Where LogPulse works:** OpenStack, whose faults show up as timing. It finds all 4 labelled builds while they are still running, groups them with evidence, names the slow phase, and tells a collection gap apart from a slow build.

**Where it does not:** on BGL, logger severity already carries most of the label signal. The ported per-rack detector only draws level with the "any error line" baseline, the forecaster has no skill against the labels, and the exact-template root cause trails the severity baseline. The one BGL analysis that beats its baselines is the ported failure-family view of root cause.

## A. Functional completeness
All ten mandatory capabilities (A–J) are implemented, integrated in the API and the dashboard, and covered by tests; see the [feature checklist](DEVELOPMENT_PLAN.md#feature-checklist-mandatory-requirements). The one gap is the advisor's Claude mode, which has **not been run against the live API**. There were no credentials on the development machine. It is tested with the real SDK over a mocked transport (request shape, tool round trips, errors, fallback). Without credentials the advisor answers in its deterministic offline mode and says so.

## B. Analytical validation

### Protocol
- **Causal replay (P1, primary):** each detector, forecast and hypothesis at time *t* uses only data from before *t* ([DATASET_COMPARISON.md §9](DATASET_COMPARISON.md)). OpenStack's labelled slice is chronologically first, so P1 uses a warm-up on it. P2 (fit on normal1, apply to the rest) is reported as a transfer check.
- **Labels never feed the analysis.** Only `logpulse/evaluation` reads `ground_truth`; a test checks that no other package mentions it.
- **Thresholds fixed in advance.** One change after a first run (phase-timing floor 0.01 s → 0.5 s) was decided on unlabelled alert counts and is recorded in `detection/config.py` `REVISIONS`.
- **Scores are not probabilities.** Risk is a percentile among earlier scores; RCA uncertainty is a share of the ranking score.

### Detection (P1)
| Dataset | Detector | Recall | Precision | F1 | Notes |
|---|---|---|---|---|---|
| OpenStack | `lifecycle_phase_timing` | 4/4 = 1.00 [0.40–1.00] | 4/5 = 0.80 [0.28–0.99] | 0.889 | Median 21.3 s before build end; P2 gives the same |
| OpenStack | `baseline_error_level` | 0/4 | – | – | The labelled builds log no ERROR lines |
| OpenStack normal slices | phase timing | – | – | – | 1 alert in 556 builds (normal1), 0 in 1,313 (normal2) |
| BGL | `template_burst` | 40/635 = 0.06 | 40/67 = 0.60 [0.47–0.72] | 0.114 | 37/512 episodes |
| BGL | `new_template` | 78/635 = 0.12 | 78/124 = 0.63 [0.54–0.71] | 0.206 | 73/512 episodes |
| BGL | `baseline_error_level` | 635/635 = 1.00 | 635/1061 = 0.60 | 0.749 | 512/512 episodes |

### False-positive analysis
The detection evaluation lists every P1 false positive with what it flagged. It is shown in the Anomalies view under "False positives against the labels".

- **OpenStack, 4 false positives in the labelled slice:**
  - `d7d68893`, flagged by both phase timing and outcome timing. Its boot took 19.81 s against a 15.37 s threshold, and the build took 27.61 s against a 24.18 s threshold. It is a genuinely slow build that is not in the label file, and against the label-free slow-build target the early warning scores 5/5.
  - `13303fd6` and `14fd1ce7`, flagged by `lifecycle_sequence` for one unseen template transition each (`T7→T18`, `T7→T7`). They are low severity, and the build timing was normal.
  - On normal1, the one phase-timing alert (`0f079bdd`) falls inside an 8.8 h collection gap. The root-cause analysis names the gap.
- **BGL, 73 false-positive windows** (27 bursts, 46 new templates):
  - **29 of the 73 lie in the hour right before or after a labelled alert hour.** They are near misses in time rather than unrelated alarms.
  - The templates they cite are mostly operational hardware and service events that the alert labels don't tag. Examples: "this link card is not fully functional", "NodeCard VPD is corrupt", "NFS Mount failed … retrying", ciod load errors.
  - 44 of the 108 cited templates are ERROR or CRITICAL.
  - They are plausibly worth an operator's attention, but by the labels' definition they are false positives, and they are counted that way.

### Correlation
OpenStack:
- 12 anomalies became 5 incidents. 3/5 of those incidents contain a labelled build [0.15–0.95], and all 4 labelled builds are covered.
- One incident joins labelled `a445709b` with the unlabelled slow build `d7d68893`, which started 40 s apart.

BGL:
- With the ported agents, only per-rack alerts are grouped, by time across racks (her Agent 3 rule). After the 2005-10-31 split, 3,650 alerts became 187 incidents. 134/187 = 0.72 [0.65–0.78] contain an alert, and they cover 139 of the 143 alert episodes in that period.
- Each incident gets a Low/Med/High tier from her Agent 4 table (racks in the first 5 minutes, and hints). Against the unlabelled outcome (lasted 30 min or more, or spread to new racks), 24/76 Low, 27/69 Med and 19/42 High incidents escalated. The order is right, but the separation is modest.
- Earlier (window detectors, whole dataset): 191 anomalies became 152 incidents; 96/152 = 0.63 [0.55–0.71] contained an alert; they covered 95 of the 512 episodes.

### Prediction
| Dataset | Against | Method | Precision | Recall | Lift | Lead |
|---|---|---|---|---|---|---|
| OpenStack | labels | in-build early warning | 4/5 = 0.80 [0.28–0.99] | 4/4 | 29.2 | 21.3 s median before build end |
| OpenStack | derived slow-build target | same | 5/5 [0.48–1.00] | 5/5 | 29.2 | 16.0 s |
| BGL | labels | model, risk ≥ 90 (dashboard threshold) | 27/258 = 0.10 [0.07–0.15] | 27/511 = 0.05 | **0.94** | 31 min |
| BGL | labels | baseline: severe activity in the last hour | 124/1061 = 0.12 | 124/511 = 0.24 | 1.05 | 34 min |
| BGL | derived target | model, risk ≥ 90 | 42/258 = 0.16 [0.12–0.21] | 42/478 | 1.75 | – |

The BGL model is a rolling-origin logistic regression on hourly template counts: 3,450 hourly forecasts, retrained daily (201 fits), trained only on outcomes observed before each origin, and guarded by a prefix-invariance test. **It has no skill against the alert labels.** It does predict its own label-free onsets better than chance. The retrospective precursor screen found 13 templates with q ≤ 0.05, led by `PrepareForService` service actions (T349: 5 of 7 quiet hours followed by an onset, relative risk 5.4).

### Root cause
- **OpenStack:** each labelled build's incident gets "the boot phase overran" as its strongly supported first hypothesis:
  - 1643649d: 25.2 s
  - 544fd51c and ae651dff: 22.4–34.6 s
  - a445709b: 19.8–44.5 s

  All are measured against a causal median of 13.1 s. The claim, prepare and spawn phases and build contention were tested and ruled out. The injected fault is undocumented, so these hypotheses **cannot be scored**.
- **BGL, with the ported agents:** the first-ranked hypothesis is now the first-failure family (her Agent 5 table of BGL message meanings), for 186 of 187 incidents. 134 incidents have labelled alert lines and are scored two ways:

| Method | Hits |
|---|---|
| Family: first-failure family = family of the first alert line | 87/134 = 0.65 [0.56–0.73] |
| Family: = majority family of the alert lines | 100/134 = 0.75 [0.66–0.82] |
| Baseline: family of the most frequent suspicious template | 62/134 = 0.46 [0.38–0.55] |
| Baseline: most common first family among earlier incidents | 56/134 = 0.42 [0.33–0.51] |
| Template: RCA first-ranked hypothesis | 23/134 = 0.17 [0.11–0.25] |
| Template: RCA, any of the top 3 | 27/134 = 0.20 [0.14–0.28] |
| Baseline: most frequent template in the window | 61/134 = 0.46 [0.37–0.54] |
| Baseline: most frequent ERROR/CRITICAL template | 85/134 = 0.63 [0.55–0.72] |

At the family level the analysis beats both baselines. At the exact-template level it is still below them: the cited template is the earliest cause line, not the most frequent alert. Nothing was re-ranked on the labels. Before the port, the same template check on the 96 scored incidents gave 22/96 against 50/96 for the ERROR-template baseline.

### Expected time to clear
For each incident, at its first alert: how long earlier incidents of the same kind had lasted (median and middle half), using only incidents that had already ended. It replaces Chethan's hand-written runbook minutes with measured durations. Scored against each incident's own duration, without labels:

| BGL | Inside the middle half | Mean error |
|---|---|---|
| LogPulse (same kind, else all earlier) | 138/182 = 0.76 [0.69–0.82] | 16.3 min |
| Baseline: all earlier incidents, kind ignored | 141/182 = 0.78 [0.71–0.83] | 16.1 min |

Knowing the kind does not help, so the estimate is presented as "how long earlier incidents lasted", not as a prediction. Durations measure when the alerts stopped, not a repair.

### AI advisor
`research/advisor_eval/run_advisor_eval.py` asks a fixed set of 26 questions per dataset. 24 were declared in the script before the first run; two time-to-clear questions were added with that feature:
- 16 in scope, including three incident ids taken from the stored results;
- 5 paraphrases;
- 5 out of scope: CPU, memory, the other dataset, an unrelated topic, an unknown incident.

It runs in offline mode on the real data; the results are in `research/advisor_eval/results_offline.json`.

| Dataset | Category | As expected | Grounding check passed | Citations per answer (median) | Median latency |
|---|---|---|---|---|---|
| OpenStack | in scope | 16/16 | 16/16 | 5 | 0.017 s |
| OpenStack | paraphrase | 5/5 | 5/5 | 6 | 0.008 s |
| OpenStack | out of scope (refuse) | 5/5 | 5/5 | – | < 0.001 s |
| BGL | in scope | 16/16 | 16/16 | 8 | 0.017 s |
| BGL | paraphrase | 5/5 | 5/5 | 10 | 0.063 s |
| BGL | out of scope (refuse) | 5/5 | 5/5 | – | < 0.001 s |

How to read this:
- **The set was written by the author of the offline router**, so 52/52 is an upper bound. An independent question set would be a fairer test.
- The first run showed a gap. "How much memory did the servers use?" was refused, but with the generic reply rather than "the logs contain no resource metrics". The rule was widened and a unit test added; the table shows the rerun.
- Rerun after the BGL agents port (new BGL incidents): still 48/48 as expected and grounded. Rerun with the two added questions and the new incident answer shape (answer, risk tier, expected time to clear, why, what to do): 52/52.
- The grounding check tests provenance (cited ids came from a tool; numbers appear in a tool result), **not that the prose reads them correctly**.
- **Claude mode was not evaluated** (no credentials). With credentials, the same script runs it: `run_advisor_eval.py claude`.

## C. Technical architecture
See [ARCHITECTURE.md](ARCHITECTURE.md). Measured on the development laptop (full data):

| Stage | OpenStack | BGL |
|---|---|---|
| Ingest | 1.3 s | 21.2 s |
| Template mining and analytics | 4.9 s | 91.0 s |
| Detection | 3.8 s | 2.1 s |
| Correlation | 0.7 s | 2.4 s |
| Prediction | 0.3 s | 17.2 s |
| Root cause | 0.6 s | 9.5 s |

API latency on the real data: median 127–179 ms per endpoint, at most 320 ms. That covers overview, volume, templates, anomalies, incidents, risk, root causes, recommendations and evaluation, 5 calls each. The floor is opening a read-only DuckDB connection (356 MB file) per request.

## D. Software quality
- **Tests:**
  - 213 backend tests (pytest; 96 % coverage of `logpulse`; ruff clean)
  - 44 frontend tests (Vitest)
  - 32 Playwright tests in a real browser, plus 6 demo-rehearsal tests on the real data
  - CI runs backend, frontend and the end-to-end job on every push; results are recorded in [TESTING_STRATEGY.md](TESTING_STRATEGY.md#recorded-results).
- **Defects found and fixed late:**
  - Switching the evidence graph to its table view showed an empty table (React reused the Cytoscape container). It was found by Playwright, since unit tests can't render Cytoscape.
  - The advisor gave a less specific refusal for some resource-metric questions (see above).
- **Known open limitations:** see [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md).

## E. User experience and demonstration
Every capability has a view:
- Overview, Datasets, Explore, Anomalies, Incidents (interactive evidence graph), Prediction & risk, Root cause, Recommendations and AI advisor;
- each with loading, error and empty states;
- usable at phone width (375 px), checked by Playwright.

The **demo script** is [DEMO_SCRIPT.md](DEMO_SCRIPT.md), about 12 minutes. It is rehearsed by `frontend/e2e/demo.spec.ts`, which follows every step on the real data and checks each number the presenter points at.

## F. Reproducibility
On 2026-12-08, `feature/hardening` was cloned fresh from GitHub into an empty folder, with no `.env` and no data. Then:
- `scripts\setup.ps1` completed in 27.4 minutes: pip, npm, the Zenodo download with MD5 check, and every pipeline stage.
- `scripts\test.ps1 -E2E -Real` passed on that clone.
- Every headline number above came out identical, including template GA/FGA, the OpenStack early warning, the BGL lift and the BGL root-cause hits.
