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
- **The AI advisor's LLM mode needs `ANTHROPIC_API_KEY`.** Without it, the advisor uses its offline deterministic mode (Phase 4).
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

## Not implemented yet
See the feature checklist in [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md). Dashboard views for features not yet built say so explicitly and show no data.
