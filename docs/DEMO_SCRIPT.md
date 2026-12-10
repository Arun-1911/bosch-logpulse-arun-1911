# Demo script (about 12 minutes)

Every number below is what the dashboard shows on the real datasets after `scripts\setup.ps1`. The walk-through is rehearsed by an automated test, `frontend/e2e/demo.spec.ts`: it follows these steps in a browser and checks that each number and claim is on screen.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\test.ps1 -E2E -Real
```

**Before the demo:** run `scripts\dev.ps1` and open http://localhost:5173. The advisor answers offline unless Claude credentials are set (`ant auth login` or `ANTHROPIC_API_KEY`). The script works the same in both modes; offline is the safe choice for a live demo.

**The message:** LogPulse turns historical logs into anomalies, incidents, early warnings, root-cause hypotheses and recommendations. **Every claim is backed by evidence and scored against the labels, including where it does not work.**

## 1. Overview (30 s)
Open **Overview**.
- Both datasets, OpenStack (cloud) and BGL (HPC), with what every pipeline stage stored. They are analysed separately and never pooled.
- Say: "Each row links to its view. If a stage had not been run, the row would show the command to run it."

## 2. Data (45 s)
Open **Datasets**, then **Explore** (OpenStack).
- Ingestion statistics: malformed lines are kept and counted, never dropped silently.
- Volume over time, template distribution, sessions and gaps.
- **Template accuracy:** GA 0.979, FGA 0.965 against the LogHub 2k annotations (BGL: 0.969 / 0.844). Say: "The OpenStack config was adjusted with that sample in view, so its score is optimistic; the UI says so."

## 3. Anomaly detection (1 min 30 s)
Open **Anomalies**, OpenStack, and scroll to **Evaluation against the labels**.
- `lifecycle_phase_timing` fires **during** the boot phase of a VM build: recall **4/4**, precision **4/5**, median **21.3 s** before the build ends. The intervals are wide ([0.40–1.00]) because only 4 builds are labelled.
- The ERROR-level baseline finds **0/4**: the faulty builds log no errors. Timing is the signal.
- Open **False positives against the labels**: the one false alarm is `d7d68893`, a build whose boot took 19.81 s against a 15.37 s threshold. It is genuinely slow but not in the label file.
- Switch to **BGL**: the older window detectors lose to the ERROR baseline (recall 635/635). The ported per-rack detector (`rack_suspicious_errors`) catches 162/170 alert hours after the split, about level with that baseline. Say: "We show that rather than hide it."

## 4. Incidents and evidence (1 min)
Open **Incidents**, OpenStack, and select **INC-0003**.
- Two labelled slow builds grouped by **same service, same session**; "Why these were grouped" lists the shared identifiers.
- Evidence graph: incident → anomalies → VM instances → log lines. It is labelled "correlation, not causation". Click **Show as table** for a text version.
- **Timeline and replay**, below the evidence graph: press **Replay**. Events show up only from the moment they were known (alerts when they were raised, the risk tier when it was decided). Root-cause hints are marked retrospective. The expected time to clear is the measured duration of earlier incidents, and is shown only when enough of them had ended; it is not a promise.

## 5. Root cause and recommendations (1 min 30 s)
Open **Root cause**, OpenStack, **INC-0003**.
- First-ranked hypothesis: **the boot phase overran, 22.4–34.6 s against a typical 13.1 s (strong)**. It was tested only against data from before the incident.
- **Checked and ruled out:** the claim, prepare and spawn phases, and build contention.
- Recommendations name the hypothesis they act on and cite its evidence.
- Select **INC-0008**: "No service logged anything for **8.8 h** inside the slow boot phase of 0f079bdd: the delay is most likely missing data, not a slow build." Say: "The analysis ranks a collection gap first because a gap invalidates timing."
- Switch to **BGL** and scroll to the evaluation. The first-failure family matches the first alert line's family in **87/134** incidents, above both baselines (62/134 and 56/134). The exact template is still below the ERROR-template baseline (**23/134** vs **85/134**). "Below baseline at the template level, reported as is, not re-ranked on the labels."

## 6. Prediction and risk (1 min 30 s)
Open **Prediction & risk**.
- **OpenStack:** in-build early warning, precision 4/5 and recall 4/4 against the labels, lift 29.2, median lead 21.3 s.
- **BGL:** risk index over time. The index is a percentile among earlier scores, **not a probability**.
- Evaluation: at risk ≥ 90 the lift against the labels is **0.94**, so **no skill**. Against its own label-free target the lift is 1.75. Say: "Hourly template counts carry some signal about severe-activity onsets, but that does not carry over to the alert labels, and we report it."
- Precursors: `PrepareForService` service-action messages (T349) are followed by an onset in 5 of 7 quiet hours.

## 7. AI advisor (2 min)
Open **AI advisor**, OpenStack.
1. Ask **"Why did INC-0003 happen?"** The answer carries citation chips and a **✓ grounded** badge: every cited id was returned by a tool, and every number appears in a tool result. Click the **incident** chip; it opens that incident in Root cause.
2. Ask **"What is the CPU usage on the nodes?"** It is **declined**: the logs contain no resource metrics, and LogPulse does not invent them.
3. Ask **"What is the probability of failure?"** It explains that no score here is a calibrated probability.
4. Optional, BGL: **"How accurate is the root-cause analysis?"** It reports the family hit rate 87/134 and the template rate 23/134 against the baseline at 85/134.

Say: "The advisor has 8 read-only tools over the stored results. It can't see labels, and each answer is checked before it is shown. Without credentials it runs a deterministic offline mode; with credentials it runs a Claude tool loop through the same tools and the same check."

## 8. Close: agents and reproducibility (1 min)
- Open **Agents**. The pipeline runs as a LangGraph graph: a supervisor sends each dataset through five analysis agents, then to the evaluator, the only agent that reads labels. Each card shows that agent's last result. Say: "The agents run the same stage code as the CLI; LangGraph handles the routing, stops on a failure and records the run."
- A fresh clone and `scripts\setup.ps1` rebuild every result from the raw logs (checked on a clean clone on 2026-12-08, 27 minutes on the first run, before the BGL rack agents and time-to-clear were added; `frontend/e2e/demo.spec.ts` checks the current numbers on the real data).
- 273 backend tests, 51 frontend tests and 41 browser tests; CI runs them on every push (the demo rehearsal needs the real data, so CI skips it).
- The full results with intervals are in [FINAL_EVALUATION.md](FINAL_EVALUATION.md); the limits are in [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md).

## If something goes wrong
| Symptom | Fix |
|---|---|
| Overview shows "not run yet" | Run the command shown in that row, or rerun `scripts\setup.ps1` |
| "Cannot reach the LogPulse API" | Start the API: `backend\.venv\Scripts\logpulse serve` |
| Advisor says Claude failed and answered offline | Expected without credentials or network; the offline answer is still checked |
