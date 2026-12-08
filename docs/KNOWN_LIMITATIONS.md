# Known Limitations

This list is kept current as the project progresses.

## Data
- **OpenStack has only 4 labelled anomalous instances.**
  - Recall and precision on them carry wide confidence intervals: 4/4 gives a 95 % Clopper–Pearson interval of [0.40, 1.00].
  - The injected fault type is undocumented.
- **OpenStack's abnormal slice comes first in time.** Prediction and detection claims use the causal replay protocol (DATASET_COMPARISON.md §9). Results from the "fit on normal1" protocol only measure transfer from one period to another.
- **OpenStack covers one compute host and about 29.5 h.** Long-horizon forecasting is not supported on this dataset; BGL is used for that.
- **There are no separate infrastructure metrics** (CPU, memory). Numeric signals are derived from log message text and labelled as derived.
- **BGL labels are line-level alert tags**, not incidents, and are very bursty. Metrics are computed on grouped episodes.
- **BGL's domain is supercomputer hardware and kernel**, not cloud applications. Its results are reported separately and never pooled with OpenStack.
- **Some datasets were not verified locally.** The HDFS_v1 and Thunderbird label totals in the comparison report come partly from the literature.

## Engineering
- **Docker is not available** on the development machine. The supported path is the native setup scripts. No container setup is claimed to work.
- **Drain3 0.9.11 is patched in one place.** Its similarity never counts a masked token against a template `<*>`, so mostly-masked messages each opened a new cluster (about 2,000 single-use BGL templates). `MaskAwareDrain` counts that case as a match; everything else is stock Drain3.

## Templates
- **Some distinct event types share a template.** Drain merges messages that differ in one word: OpenStack "Took N seconds to spawn/destroy" (43 of the 2k lines), BGL "program interrupt: …" variants and others (all remaining BGL errors are merges). Later phases that need the verb extract it explicitly.
- **The OpenStack configuration was chosen with the 2k sample in view** (instance prefix removed, depth 5), so its 0.979 GA is optimistic. BGL's configuration was not tuned on the sample.
- **The 2k samples cover only the start of each log** (BGL's first 2,000 lines; OpenStack's first lines of `normal1`). Accuracy on later periods is not measured. The two annotation sets group lines identically; they differ only in template text.
- **Template text keeps generalising.** The stored id is causal, but the displayed text is the cluster's final form, which may include later variation.

## Detection
- **Four positives.** OpenStack recall 4/4 has a 95 % interval of [0.40, 1.00] and precision 4/5 of [0.28, 0.99]. These numbers show the method is plausible, not that it generalises.
- **Watching build timing was planned with the data in view.** The dataset comparison (DATASET_COMPARISON.md §9), written after reading the logs including the abnormal slice, made slow provisioning the target outcome. Thresholds were fixed in advance and never tuned on labels, but the choice of detector family was informed, so these results are not a blind test.
- **Revision 2 changed one threshold after a first run.** The absolute floor on the phase-timing scale went from 0.01 s to 0.5 s because the first run raised 207 alerts on sub-second 'prepare' jitter. The decision used unlabelled alert counts per phase, before any labelled result was computed, and is recorded in `detection/config.py` `REVISIONS`.
- **Collection gaps look like slow phases.** Instance 0f079bdd on normal1 is flagged because its boot phase spans the 9 h gap between log slices. Gaps are not modelled.
- **On BGL, the ERROR/CRITICAL baseline is better** (F1 0.75 vs 0.25), because BGL labels largely coincide with FATAL lines. Bursts and new templates catch only 16 % of alert windows.
- **Lead time is measured to the end of the build**, the latest point at which the anomaly is certain from the logs. It is not time before a user-visible failure, which the logs don't record.
- **Severity is a ratio of score to threshold** (≥ 1.5 medium, ≥ 2 high, ≥ 3 critical), not a business impact rating.

## Correlation
- **Links are correlation, not causation.** Shared ids, templates, locations or closeness in time say two findings are related, not that one caused the other. The UI and every graph say so.
- **OpenStack has one compute host**, so "same service" adds little: in practice two slow builds are linked when their spans are within 60 s. Whether the grouped labelled builds share a cause is not known (the injected fault is undocumented).
- **The request fan-out limit (5) was set after seeing the data** (one context id in 2,066 sessions). Any value from 2 to 2,065 gives the same result.
- **BGL windows touch many midplanes.** A new-template window can involve nodes on several racks, so "shared location" links fairly easily; the largest BGL incident spans 5 anomalies over 3 hours.
- **Grouping is retrospective.** An incident shows all members found over the whole replay; a live system would have seen it grow over time. Only `detected_at` is a causal quantity.
- **Single-anomaly incidents are kept** (56 of 187 on BGL), and on OpenStack the reduction from anomalies to incidents is modest (2.4 on the abnormal slice).
- **BGL rack grouping is by time only.** Alerts within 60 min chain into one incident whatever their racks, so a machine-wide event becomes one incident of up to 64 racks. The 60-min gap is Meghna Mandawra's, chosen on her training period against failure episodes (labels); it is used unchanged here.
- **BGL risk tiers separate the outcome only modestly.** Escalation rises from Low 32 % to Med 39 % to High 45 %; the tiers are a triage order, not a forecast, and not a probability.

## Prediction
- **No skill on BGL against the labels.** At the UI threshold (risk ≥ 90), precision 0.10 against a base rate of 0.11 (lift 0.94); no threshold beats the persistence baseline. Only the label-free target is predicted better than chance (lift 1.75).
- **A supervised forecaster was not tried.** Training on past labels (rolling origin, labels only from before each origin) might do better, but it would break the rule that only `evaluation` reads `ground_truth`, so it needs an explicit decision.
- **Hourly granularity.** BGL forecasts are issued at the end of each hour for the next hour, so lead time is between 0 and 60 min by construction, and anything faster than an hour is invisible.
- **The risk index is a percentile, not a probability.** 90 means the score is higher than 90 % of earlier scores. It is not calibrated, and the same index means different absolute risk at different times.
- **Precursors are retrospective.** The screen uses the whole log and multiple-testing correction; it describes the data and is not used by the forecasts. Associations are not causes (service actions may simply coincide with maintenance that also produces errors).
- **OpenStack early warning rests on 5 slow builds** (4 labelled). It shows warnings precede the outcome by about 16–21 s; it cannot show the method generalises. The one false warning (0f079bdd on normal1) is the collection-gap artefact noted under Detection.
- **No OpenStack precursor screen.** With 5 positive builds a template-level test has no statistical power.

## Root cause and recommendations
- **Expected time to clear has no skill beyond the base rate.** It reports how long earlier incidents of the same kind lasted; on BGL that is no better than ignoring the kind (mean error 16.3 vs 16.1 min). Durations measure when the unusual log activity stopped, not when anything was repaired, and BGL's 5-minute windows make most incidents exactly 5 min long.
- **Replay is per incident.** It shows what was known at each moment inside one incident; there is no machine-wide replay clock yet.
- **Below simple baselines on BGL at the template level.** The first-ranked hypothesis's template points at the labelled alert category in 23/134 incidents; the most frequent ERROR/CRITICAL template does so in 85/134. At the family level (the ported first-failure family) it is above its baselines, 87/134 against 62/134 and 56/134. The family table is declared from BGL message meanings, not learned. Re-ranking on the labels would tune on them, so it was not done.
- **OpenStack causes cannot be verified.** The labels name 4 anomalous instances, not the injected fault. The analysis localises all of them to the boot phase (image creation and domain start), which is consistent but unconfirmed.
- **p-values are approximations, not calibrated.** Template tests use the burst detector's negative binomial / Poisson tail with a Bonferroni factor; phase delays use a normal tail of a robust z. Very large bursts saturate at the 1e-300 floor, where ties are broken by time. `weight` is a share of the ranking score, not a probability of being the cause.
- **Associations, not causes.** A hypothesis says what was unusual around the incident compared with earlier data. Templates that co-occur with the real cause rank alongside it.
- **The playbook is hand-written.** 15 rules matched on hypothesis kind and keywords in template text. The wording is general operations guidance written for LogPulse, not vendor runbooks; one keyword revision (recorded in `REVISIONS`) fixed over-matching found while reading results, and it changed no ranking.
- **Retrospective per incident.** Analyses use the whole incident window, so they are available after the incident's last member, not at first alert.

## Agents
- **The agents are deterministic pipeline stages, not language-model agents.** LangGraph routes between them, stops on a failure and records the run; the analysis itself is the same code the CLI commands run. No LLM decides anything in the pipeline.
- **Runs start from the CLI.** The API is read-only, so the Agents page shows the graph and the last run but cannot start one. Ingest is not an agent: it needs the raw files and is run first.
- **Sequential.** Each stage needs the previous one's output, so the graph has no parallel branches; it does not make the pipeline faster.

## AI advisor
- **Groq mode sends questions and tool results to Groq.** The tool results are stored analysis of the public LogHub datasets, so nothing private leaves the machine here; with private logs, use Claude under your own terms or a local OpenAI-compatible server. Groq's free tier allows 8,000 tokens a minute (and 1,000 requests a day) per model. A question costs roughly 2,000-10,000 tokens because every model turn resends the conversation, so questions asked back to back can hit the limit: the advisor waits up to 60 s when Groq says how long, otherwise answers offline and says why. Ask one question at a time.
- **`gpt-oss-120b` reads evaluations less carefully than it reads incidents.** In live checks it once summarised only the methods below baseline and once turned 0.76 into "75 %"; the prompt now asks for every method and numbers as given, and the grounding check flags converted numbers, but a wrong conclusion drawn from correct numbers is not caught.
- **Claude mode has not been run against the live API.** The development machine has no Anthropic credentials. The advisor graph is tested with the real SDK over a mocked HTTP transport (request shape, tool round trips, refusals, errors, the grounding repair turn), so request serialisation is checked, but answer quality with the real model is unmeasured. Without credentials the advisor answers offline and says so.
- **The grounding check tests grounding, not truth.** It confirms that cited ids were returned by a tool and that numbers appear in a tool result (allowing rounding, percentages and s → min/h/day conversion). A sentence can still misread a correct number, and numbers 0 and 1, times of day and ranges joined to words are not checked. Failed checks are shown, not hidden.
- **Offline mode understands a fixed set of question types** by keyword (summary, incidents, one incident, root causes, recommendations, risk, probability, anomalies, templates in quotes, accuracy) and refuses the rest. It does not paraphrase or combine questions.
- **The advisor evaluation's question set was written by the router's author** (`research/advisor_eval`), so its 52/52 is an upper bound; an independent set would be fairer. Claude mode is not evaluated.
- **One repair, then shown as is.** A Claude answer that fails the grounding check is sent back once with the exact problems; if the second answer also fails, it is shown with the failures listed. The repair adds one model call.
- **One question at a time.** There is no conversation memory; a follow-up such as "why?" needs the incident named again.
- **Claude may be slower and costs money per question** (several tool round trips on `claude-opus-5-5`); the tool list and system prompt are cached per dataset to reduce cost.

## Not implemented
- **Hadoop root-cause validation** (optional in the plan) was not started.
- **No combined evaluation endpoint:** each analysis area has its own (`/evaluation/...`).
- **No live streaming ingestion:** LogPulse analyses historical logs in batch; "real time" behaviour is shown by replaying them in time order.
- **No container setup** (see Engineering).
