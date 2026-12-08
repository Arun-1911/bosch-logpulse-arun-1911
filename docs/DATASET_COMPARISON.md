# LogPulse — LogHub Dataset Comparison and Selection Report

**Status:** **Decision approved 2026-12-07.** Primary dataset: OpenStack. Secondary validation dataset: BGL. Hadoop is an optional third dataset for root-cause validation, used only after the mandatory features are complete.
**Date:** 2026-12-07
**Sources:** the official LogHub repository (`github.com/logpai/loghub`, master tree), the Zenodo record [8196385](https://zenodo.org/records/8196385) (published 2023-07-31), and the Loghub-2.0 README (`github.com/logpai/loghub-2.0`).
**Reproducibility:** every number labelled *measured* below was produced by the scripts in `research/dataset_profiling/`.

## 0. Evidence levels used in this report

| Tag | Meaning |
|---|---|
| **M-full** | Measured by me on the complete official dataset |
| **M-2k** | Measured by me on the official 2,000-line LogHub sample |
| **M-part** | Measured by me on a partial download (the part used is stated) |
| **Doc** | Taken from official LogHub or Zenodo documentation, not verified by me |
| **Lit** | Taken from the original research papers, not verified by me |

**What was inspected, and how:**

| Dataset | Inspection |
|---|---|
| OpenStack, BGL, Hadoop | Full download, full scan |
| Thunderbird | Profiled from the first 40 MB of the compressed archive (≈4.3 M lines, ≈2 % of the dataset). This is a contiguous start, so it is **not** a representative sample. |
| HDFS_v1 | Archive listing read with HTTP range requests. The label-file extraction was **stopped**: Zenodo delivered about 1 MB/min and the connection kept dropping. Only a partial label prefix was read. |
| All 16 dataset folders | 2k sample profiled |
| HDFS_v2, HDFS_v3, Spark, Windows, Android_v2 | Documentation only (each is 0.4–1.9 GB compressed) |

## 1. Inventory of LogHub datasets and variants

The repository has 16 dataset folders. Each contains `<X>_2k.log`, `_structured.csv`, `_templates.csv` and a `README.md`; BGL and HDFS also have a full `*_templates.csv`. Zenodo has 19 full archives, because HDFS and Android each have more than one version.

| # | Dataset | Domain | LogHub "Labeled" | Lines (Doc) | Raw size (Doc) | Zenodo archive |
|---|---|---|---|---|---|---|
| 1 | **OpenStack** | Cloud infrastructure (Nova) | ✔ | 207,820 | 58.6 MiB | 5.1 MiB |
| 2 | **HDFS_v1** | Distributed storage | ✔ | 11,175,629 | 1.47 GiB | 178 MiB |
| 3 | HDFS_v2 | Distributed storage | ✘ | 71,118,073 | 16.06 GiB | 786 MiB |
| 4 | HDFS_v3 (TraceBench) | HDFS instrumented *traces* | ✔ | 14,778,079 | 2.96 GiB | 541 MiB |
| 5 | **Hadoop** | MapReduce/YARN jobs | ✔ (see issue #56) | 394,308 | 48.6 MiB | 3.3 MiB |
| 6 | Spark | Big-data engine | ✘ | 33,236,604 | 2.75 GiB | 175 MiB |
| 7 | Zookeeper | Coordination service | ✘ | 74,380 | 9.95 MiB | 0.4 MiB |
| 8 | **BGL** | Supercomputer (HPC) | ✔ | 4,747,963 | 708.8 MiB | 54.8 MiB |
| 9 | HPC | HPC cluster | ✘ | 433,489 | 32.0 MiB | 2.8 MiB |
| 10 | **Thunderbird** | Supercomputer (HPC) | ✔ | 211,212,192 | 29.6 GiB | 1.9 GiB |
| 11 | Windows | OS (CBS servicing) | ✘ | 114,608,388 | 26.1 GiB | 1.6 GiB |
| 12 | Linux | OS syslog | ✘ | 25,567 | 2.25 MiB | 0.2 MiB |
| 13 | Mac | OS | ✘ | 117,283 | 16.1 MiB | 1.4 MiB |
| 14 | Android_v1 | Mobile framework | ✘ | 1,555,005 | 183 MiB | 23.7 MiB |
| 15 | Android_v2 | Mobile framework (issue logs) | ✘ | 30,348,042 | 3.38 GiB | 424 MiB |
| 16 | HealthApp | Mobile app | ✘ | 253,395 | 22.4 MiB | 2.2 MiB |
| 17 | Apache | Web-server error log | ✘ | 56,481 | 4.9 MiB | 0.3 MiB |
| 18 | OpenSSH | SSH server | ✘ | 655,146 | 70.0 MiB | 4.4 MiB |
| 19 | Proxifier | Desktop proxy client | ✘ | 21,329 | 2.4 MiB | 0.2 MiB |

**Loghub-2.0** (`logpai/loghub-2.0`, Zenodo 8275861) is **not** a separate anomaly dataset. It re-annotates 14 of the systems above with **log templates for evaluating log parsers**. For example, it annotates 207,632 OpenStack lines with 48 templates.

## 2. Template annotations are not anomaly labels

These two kinds of annotation are easy to confuse:

| Artefact | What it is | Use in LogPulse |
|---|---|---|
| `*_2k.log_structured.csv`, `*_templates.csv`, `BGL_templates.csv`, `HDFS_templates.csv`, Loghub-2.0 | The ground-truth **message template** (EventId) for each line, made for benchmarking log *parsers* | Validating my template miner only. They say **nothing** about whether a line is normal or abnormal. |
| OpenStack `anomaly_labels.txt` | 4 **VM instance IDs** with injected anomalies | Anomaly ground truth, at instance level |
| HDFS_v1 `preprocessed/anomaly_label.csv` | Normal/Anomaly per **block ID** (one block = one trace), assigned with "handcrafted rules" (Doc) | Anomaly ground truth, at session level |
| Hadoop `abnormal_label.txt` | Each **application ID** marked Normal / Machine down / Network disconnection / Disk full | Anomaly ground truth **with the injected fault type** |
| BGL / Thunderbird first column | `-` means non-alert; otherwise an **alert category** tag (for example `KERNDTLB`), applied per **line** | Alert ground truth. A line-level alert is not the same as an incident, so alerts must be grouped into episodes. |
| Severity fields (INFO/WARN/ERROR/FATAL) | What the logging code chose to print | **Not a label.** See BGL §4.4: 506,797 non-alert lines are FATAL. |

## 3. Profile of every 2k sample (M-2k)

"Backwards" counts how many times a line's timestamp is earlier than the previous line's. HDFS/Hadoop/Spark/Zookeeper samples were checked for the session keys their systems are known to use, and I verified those keys by regex. Hex-ID matches in Mac, Windows and Thunderbird are regex artefacts and are ignored.

| Dataset | Time span in sample | Backwards | Level field and values | Components / hosts | Session keys found | Templates in 2k | Inline labels |
|---|---|---|---|---|---|---|---|
| OpenStack | 14m 48s | 0 | INFO 1969, WARNING 31 | 10 components | 22 instance UUIDs, 938 `req-` IDs | 43 | – |
| HDFS | 1d 13h (sampled) | 0 | INFO 1920, WARN 80 | 6 | 2,200 `blk_` IDs | 14 | – (labels in a separate file) |
| Hadoop | 9m 07s | 0 | INFO 1040, WARN 808, ERROR 150, FATAL 2 | 31 | application, 14 attempts, 11 containers | 114 | – |
| BGL | 213 days (sampled, not contiguous) | 0 | INFO 1597, FATAL 347, ERROR 41, WARNING 8, SEVERE 7 | 5 components, 1,778 nodes | – (node location hierarchy) | 120 | 143 alert lines (7.2 %), 10 categories |
| Thunderbird | 14m 31s | 0 | none (syslog) | 73 programs, 491 hosts | – | 149 | **0 alerts. The sample misses every anomaly.** |
| Spark | 31 s | 0 | INFO only | 18 | 30 attempts, 305 TIDs | 36 | – |
| Zookeeper | 26.7 days (sampled) | 2 | WARN 1318, INFO 669, ERROR 13 | 70 components, 22 nodes | ZK session IDs | 50 | – |
| HPC | 994 days | **1,113** | "State" field (not a severity) | 11 components, 298 nodes | – | 46 | – |
| Windows | 21h 34m | 0 | Info only | 2 | – | 50 | – |
| Linux | 43 days | 3 | none (no year in timestamp) | 30 | – | 118 | – |
| Mac | 7 days | 1 | none (no year) | 66 | – | 341 | – |
| Android | 2m 30s | 0 | V/D/I/W/E | 19 | – | 166 | – |
| HealthApp | 2h 47m | 8 | none | 20 | – | 75 | – |
| Apache | 1d 14h | 33 | notice / error | none | – | 6 | – |
| OpenSSH | 4h 09m | 0 | none | 1 host | – (PIDs only) | 27 | – |
| Proxifier | 96 days | 1 | none | 32 programs | – | 8 | – |

**Lesson from the samples:** 2k samples are useful for checking format, but **not for judging anomaly content.**
- The Thunderbird sample contains zero alerts.
- The BGL sample is spread across 213 days, so it is not a contiguous time window.
- The HDFS and OpenStack samples contain no labels at all.

The shortlisted datasets therefore got targeted inspection of the full data (§4).

## 4. Targeted inspection of the five shortlisted datasets

### 4.1 OpenStack (M-full)

**Structure.** There are three log files plus a label file. Each line has this format:
`<source-logfile> <date> <time.ms> <pid> <LEVEL> <component> [req-… user tenant …] message`
- The sources are `nova-api`, `nova-compute` and `nova-scheduler`.

**Volume and severity.**

| File | Lines | Span | Levels |
|---|---|---|---|
| abnormal | 18,434 | 2017-05-14 19:39 → 21:56 | INFO 18,159, WARNING 275 |
| normal1 | 52,312 | 2017-05-16 00:00 → 06:25 | INFO 51,431, WARNING 855, ERROR 24, CRITICAL 1 |
| normal2 | 137,074 | 2017-05-16 15:15 → 05-17 12:02 | INFO 134,916, WARNING 1,988, ERROR 162, CRITICAL 1 |

**Data quality.** All 207,820 lines match the header pattern. Within each file there are 0 backwards timestamps and 0 exact duplicate lines across files.

**One deployment.** The same process IDs appear in all three files: nova-compute pid 2931, nova-api 25746 and 25743, nova-scheduler 25998. So this is **one continuous deployment** recorded in three time slices, not three separate testbeds.

**Labels.** The label file lists 4 VM instance UUIDs, all in the abnormal file. Every log line about these 4 VMs is **INFO**; the anomaly shows up in timing:

| Phase | Normal median / p95 / max (abnormal file, n=193) | The 4 labelled VMs |
|---|---|---|
| Spawn | 19.76 s / 21.01 s / 26.69 s | 41.81, 29.46, 50.72, 31.27 s |
| Build | 20.61 s / 21.78 s / 27.61 s | 42.81, 30.32, 51.59, 32.12 s |
| Destroy, deallocate network | in line with normal | in line with normal |

LogHub does not document the injected fault type.

**Unlabelled real faults** in the "normal" files:
- `InvalidDiskInfo` tracebacks from the image-cache periodic task (8 in normal1, 7 in normal2).
- Power-state sync mismatches.
- 2 HTTP 503 responses.
- `Unknown base file` warnings (838 / 1,951 / 270 across the three files).

**Sessions and correlation keys.** 2,070 VM lifecycles keyed by instance UUID; `req-` IDs that link nova-api calls to nova-compute; tenant and user IDs; HTTP latency per request.

**Derived numeric fields** (extracted from message text, not separate metrics): HTTP status, length and response time; durations of each lifecycle phase; memory, disk and vCPU claim figures.

**Limitations:**
- Only 4 positive labels.
- One compute host.
- Total time covered is about 29.5 hours.
- The ground truth for the unlabelled ERRORs is unknown.

### 4.2 HDFS_v1 (Doc, plus M-part)

**Archive contents** (read by range request):
- `HDFS.log` (1.58 GB)
- `preprocessed/anomaly_label.csv` (18.6 MB)
- `Event_traces.csv` (125 MB)
- `Event_occurrence_matrix.csv`
- `HDFS.npz`
- `HDFS.log_templates.csv`

**Labels:** Normal/Anomaly per block ID, produced by "handcrafted rules" (Doc). No anomaly type is given.
- A partial read of the first 129,351 label rows (≈22 % of the file) contained 5,989 "Anomaly" rows (4.6 %).
- The full count is 16,838 anomalous blocks out of 575,061 (Lit: Xu et al., SOSP 2009; not verified here).

**Format:** timestamps are `yymmdd HHMMSS`, so second resolution only. Levels are INFO and WARN only (M-2k).
- Sessions: block ID only.
- No request IDs.
- Components are DataNode/NameNode classes.

**Strengths:**
- The largest and most widely used benchmark for detecting anomalies per session, which makes our numbers comparable with the literature.

**Limitations:**
- A block trace is a short, self-contained session, with no system-level incident or failure timeline.
- The labels are rule-derived, not real incidents.
- Two levels only.
- 11 M lines, and the download was impractical today.

### 4.3 Hadoop (M-full)

**Volume:**
- 55 applications in 7 cluster runs.
- 978 container log files.
- 394,310 lines as read by Python, versus 394,308 in the Doc. The 2-line difference is unexplained; probably line-ending handling.
- About 213 k lines are stack-trace or multi-line continuations of the header pattern I used.
- Span: 2015-10-17 15:37 → 10-19 18:08.

**Levels:** INFO 168,920, WARN 11,438, ERROR 521, FATAL 17.

**Labels — all 55 applications are labelled, with the fault type:**

| Label | Applications |
|---|---|
| Normal | 11 |
| Machine down | 28 |
| Disk full | 9 |
| Network disconnection | 7 |

- WordCount and PageRank are the two workloads.
- Applications with at least one ERROR/FATAL line: 10 of 28 machine-down, 6 of 9 disk-full, 3 of 7 network, and **2 of 11 normal**. Severity alone separates them poorly.

**Hierarchy:** application → container → task attempt, with hosts and IPC endpoints. This structure is good for correlation and root-cause analysis.

**Strengths:**
- **The only small, labelled application-infrastructure dataset that includes the injected root-cause class.** That lets us measure whether root-cause analysis names the right cause, not just whether something was abnormal.

**Limitations:**
- Only 55 labelled units.
- Labels are per job (no anomaly onset time).
- The 4 failure types are mostly injected at job start, so lead time is limited.
- LogHub issue #56 ("Incorrect Labels in Hadoop Log Data", now closed) reports wrong labels for several PageRank applications. I have not yet checked whether the Zenodo label file includes those corrections. Hadoop labels must be cross-checked before use.

### 4.4 BGL (M-full)

**Volume:**
- 4,747,963 lines, 0 malformed.
- Epoch-second timestamps plus microsecond time, **0 backwards steps**.
- Span: 2005-06-03 → 2006-01-04 (215 days).
- 69,252 node locations.

**Alerts:**
- **348,460 alert lines (7.34 %)** in 41 categories. This matches the figure in the original paper (Lit: Oliner & Stearley, DSN 2007).
- Largest categories: KERNDTLB 152,734; KERNSTOR 63,491; APPSEV 49,651; KERNMNTF 31,531; KERNTERM 23,338.

**Severity does not equal label:**
- Alert lines are FATAL (348,398) or FAILURE (62).
- Non-alert lines include **506,797 FATAL**, 112,355 ERROR and 19,213 SEVERE.

**Alerts are bursty:**
- 189 days have at least one alert.
- The worst day has 152,183 alerts.
- The top 3 days hold 64 % of all alerts.
- Grouping alerts that are less than 1 hour apart gives **532 alert episodes** (820 with a 5-minute gap).

**Precursors:**
- Only 98 of 532 episodes (18 %) have any WARNING/ERROR/SEVERE/FAILURE/FATAL non-alert line in the hour before.
- This is a crude upper bound on how often simple "noisy severity" warnings could give early warning. Precursor mining should therefore look at template frequencies, not severity.

**Strengths:**
- The **only labelled dataset with a long, gap-free timeline and hundreds of independent failure episodes.** That makes it possible to forecast failures with proper rolling-origin evaluation and measured lead times.
- It is the standard benchmark for failure prediction.

**Limitations:**
- Supercomputer hardware and kernel logs, not application or cloud services.
- No request or session IDs. Correlation must use location hierarchy plus time.
- Line-level labels inflate metrics unless they are grouped into episodes.
- 743 MB raw (manageable with DuckDB/Polars).

### 4.5 Thunderbird (Doc, Lit, M-part)

**From the documentation:**
- 211 M lines over 244 days.
- 29.6 GiB raw, 1.9 GiB compressed.
- Alert count is 3,248,239 (Lit: Oliner & Stearley 2007; not verified).

**Measured prefix** (first 4,300,107 lines, 2005-11-09 → 11-17):
- 181,766 alerts (4.2 %), of which **99.99 % are the single category VAPI**.
- 0 backwards steps.
- 4,533 nodes.
- Format is syslog with no severity field; programs include kernel, gmetad, ib_sm and sshd.

**Assessment:**
- Same labelling scheme as BGL, but about 44 times larger.
- No severity field.
- Category mix is extremely skewed, at least in the prefix.
- Download and processing cost is high for a hackathon with little added value over BGL.

### 4.6 The remaining datasets (documentation and 2k samples)

**No anomaly labels** (LogHub-declared):
- HDFS_v2
- Spark ("both normal and abnormal runs", provided as-is)
- Zookeeper
- HPC (the original LANL failure data link is dead)
- Windows
- Linux, Mac
- Android_v1, Android_v2 ("difficult to pinpoint the abnormal log points")
- HealthApp
- Apache, OpenSSH
- Proxifier

**Labelled but not logs:** HDFS_v3/TraceBench has labels from 17 injected faults, but it is **instrumented trace records**, not application logs. It is 2.96 GiB. Inspected from documentation only.

**Use in LogPulse:** these datasets can only demonstrate unsupervised analysis (ingest, templates, volume anomalies). They cannot produce precision, recall or prediction metrics. Zookeeper (WARN/ERROR levels, 26.7 days, multiple nodes) is the only one I'd consider, as an unlabelled demo of the "bring your own logs" ingestion path.

## 5. Weighted ranking against the LogPulse requirements

**Criteria and weights (sum 100).** The weights follow the problem statement's emphasis on prediction, correlation and root cause, and on application/infrastructure monitoring.

| Code | Criterion | Weight |
|---|---|---|
| C1 | Relevance to application and infrastructure monitoring | 15 |
| C2 | Meaning and quality of anomaly or incident labels | 15 |
| C3 | Number of labelled anomalous units | 10 |
| C4 | Timestamp resolution, ordering, continuity | 10 |
| C5 | Severity levels and event-pattern richness | 5 |
| C6 | Services, components, sessions and request IDs for correlation and root cause | 15 |
| C7 | Suitability for prediction (timeline length, episode count, lead time possible) | 15 |
| C8 | Size, processing cost, feasibility in the hackathon | 10 |
| C9 | Comparability with the other three teams (shared OpenStack requirement) | 5 |

**Scores** (1 = poor, 5 = excellent). Weighted score = Σ(weight × score) / 5.

| Rank | Dataset | C1 | C2 | C3 | C4 | C5 | C6 | C7 | C8 | C9 | **Score** | Evidence |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | **OpenStack** | 5 | 3 | 1 | 5 | 3 | 5 | 3 | 5 | 5 | **78** | M-full |
| 2 | **BGL** | 3 | 4 | 5 | 5 | 3 | 3 | 5 | 3 | 2 | **76** | M-full |
| 3 | **Hadoop** | 4 | 4 | 2 | 4 | 5 | 4 | 3 | 5 | 2 | **74** | M-full |
| 4 | Thunderbird | 3 | 4 | 5 | 4 | 1 | 3 | 4 | 1 | 1 | 64 | M-part, Lit |
| 5 | HDFS_v1 | 4 | 4 | 5 | 3 | 2 | 3 | 2 | 2 | 2 | 63 | Doc, M-part |
| 6 | HDFS_v3 TraceBench | 4 | 4 | 4 | 3 | 1 | 4 | 2 | 1 | 1 | 60 | Doc |
| 7 | Zookeeper | 4 | 1 | 1 | 4 | 4 | 3 | 2 | 5 | 1 | 55 | M-2k |
| 8 | HPC | 3 | 1 | 1 | 2 | 3 | 3 | 2 | 5 | 1 | 47 | M-2k |
| 9 | Spark | 4 | 1 | 1 | 4 | 2 | 3 | 2 | 1 | 1 | 45 | M-2k |
| 10 | HDFS_v2 / Apache | – | – | – | – | – | – | – | – | – | 40 | Doc / M-2k |
| 11 | Android_v2, Android_v1, Linux, HealthApp, OpenSSH, Mac, Proxifier, Windows | – | – | – | – | – | – | – | – | – | 29–38 | M-2k / Doc |

**Sensitivity check.**
- The top three are within 4 points, so the ranking among them depends on the weights.
- If prediction (C7) were weighted 25 and comparability (C9) 0, BGL would rank first.
- If root-cause ground truth were a criterion of its own, Hadoop would lead.
- OpenStack ranks first because it is the only dataset strong on **domain, correlation structure, cost and comparability at the same time**. Its weakness is label count (C3).

## 6. OpenStack vs Hadoop vs HDFS_v1 vs BGL vs Thunderbird

| | OpenStack | Hadoop | HDFS_v1 | BGL | Thunderbird |
|---|---|---|---|---|---|
| Domain | Cloud control plane: API, scheduler, compute | Distributed application (MapReduce/YARN) | Distributed storage | Supercomputer hardware/kernel | Supercomputer syslog |
| Label unit | VM instance (4 positives) | Job (44 abnormal, 11 normal) **with fault type** | Block (≈16.8 k positives, Lit) | Log line (348 k) → 532 one-hour episodes | Log line (3.2 M, Lit) |
| Label origin | Injected failure | Injected failure | Handcrafted rules | Expert alert tags | Expert alert tags |
| Anomaly visible through | Timing (INFO lines only) | Errors, retries, missing progress | Event sequence/count per block | Alert templates | Alert templates |
| Timeline | 29.5 h in 3 slices of one deployment | 2 days, 7 runs | 38.7 h | **215 days, continuous** | 244 days |
| Correlation keys | **instance UUID, req-ID, tenant, multi-service** | application → container → attempt, host | block ID | node location hierarchy | host, program |
| Root-cause ground truth | No | **Yes (fault class)** | No | Category only | Category only |
| Prediction support | Within-lifecycle early warning (lead time of seconds); precursor mining on unlabelled faults | Weak (job-level labels) | Weak (short sessions) | **Strong: rolling-origin forecasting, lead-time curves** | Strong in principle, costly |
| Cost | 58 MB | 49 MB | 1.5 GB | 0.7 GB | 29.6 GB |

## 7. Recommendation

### Primary dataset: **OpenStack**
1. **Best fit for the problem statement.** It is genuine application plus infrastructure telemetry from a cloud control plane: API, scheduler and compute services, with request IDs that cross service boundaries. That is the setting Bosch describes, and it allows real event correlation and multi-service root-cause analysis. BGL and Thunderbird can't offer this.
2. **Hard in an interesting way.** The labelled anomalies are performance degradations hidden in INFO logs. An ERROR-only monitor scores 0 % recall, so LogPulse can show measurable intelligence beyond a log viewer.
3. **Each finding can be explained.** It is possible to localise which lifecycle phase absorbed the extra time (for example, creating image → VM started), and to tie unlabelled faults such as `InvalidDiskInfo` to their precursors.
4. **Common baseline with the other three developers**, and cheap to process. Every demo run is fast and repeatable.

**What OpenStack cannot do, stated openly:**
- Statistical claims rest on 4 positives: 4/4 recall has a 95 % Clopper–Pearson interval of [0.40, 1.00].
- Its timeline is too short for long-horizon forecasting.

### Secondary validation dataset: **BGL**
- It covers exactly the requirement OpenStack is weakest on: **predictive incident intelligence with sound temporal validation**.
- That means 532 independent alert episodes over 215 continuous days, so rolling-origin evaluation, lead-time distributions and precision-at-lead-time are possible.
- The figures can be checked against the published literature.
- It is already downloaded and verified (the alert count matches the paper).

**Alternative: Hadoop.** It wins if you would rather validate root-cause analysis than prediction. Its fault-class labels let us score whether root-cause analysis names "machine down / disk full / network". It is tiny (3.3 MB compressed), so I propose it as an optional third dataset, to be added only once the mandatory features are finished.

**Not recommended for this project:**
- **HDFS_v1:** a strong benchmark for per-session detection, but it adds little for correlation, prediction or root cause, and it costs the most to obtain.
- **Thunderbird:** gives no advantage over BGL and is about 44 times larger.

### Can one application support several datasets honestly? **Yes, under strict rules**
1. **Shared ingestion; separate parsing.** One normalised event schema (`dataset_id, source, ts, level?, component, host?, session_keys{}, template_id, params, raw, file, line_no`), filled by a parser written for each dataset. Fields a dataset doesn't have stay empty and are never invented. For example, BGL has no request IDs and Thunderbird has no severity.
2. **Every analysis is scoped to one dataset.** Baselines, models, thresholds, incidents and metrics are computed and stored per `dataset_id`. Nothing is pooled across datasets, and nothing is correlated across them: BGL (2005, an LLNL supercomputer) and OpenStack (2017, CloudLab) share no system, time or causal link.
3. **Generic algorithms, dataset-specific session definitions.** For example, an OpenStack session is a VM lifecycle, Hadoop uses application/container, and BGL uses node or midplane plus a time window.
4. **The UI shows one dataset at a time.** A dataset selector sets the context, every chart and advisor answer names its dataset, and each evaluation table is reported separately with its own label definition.

## 8. Reconciling the OpenStack line count (207,820 vs 207,825)

The official figure is right. My earlier summary was wrong.

| File | Lines (M-full, newline count = parsed lines; each file ends with a newline) |
|---|---|
| openstack_abnormal.log | 18,434 |
| openstack_normal1.log | 52,312 |
| openstack_normal2.log | 137,074 |
| **Log total** | **207,820** ✔ matches the LogHub README |
| anomaly_labels.txt | 5 (1 header sentence, 1 blank line, 3 newline-terminated IDs; the 4th ID has no trailing newline) |
| `wc -l` over the whole folder | 207,825 |

- The 207,825 figure came from running `wc -l` over the extracted folder, which also counted the 5-line label file.
- Separately, my first profile reported "8 malformed lines". That came from an overly strict regex. With a header-only pattern, all 207,820 lines parse.
- Loghub-2.0's 207,632 annotated lines are a different artefact: a template-annotation subset, 188 lines smaller. I have not investigated which lines it drops.

## 9. Revised OpenStack evaluation design (temporal validation and leakage)

### 9.1 Facts
- All three files come from **one deployment** (identical PIDs across files).
- In time order: **abnormal (05-14 19:39–21:56) → normal1 (05-16 00:00–06:25) → normal2 (05-16 15:15–05-17 12:02)**, with gaps of about 26 h and 9 h.
- The labelled VMs first appear at 21:07, 21:08, 21:42 and 21:46. By then, **128–180 normal VM builds have already completed** in the same abnormal file.

### 9.2 Why the naive design is flawed
The design in my original proposal was "fit the baseline on normal1, test on abnormal". That trains on data from **two days after** the test period. There is no label leakage, since only normal data is used for fitting. But it is **temporal look-ahead**:
- The detector benefits from knowing the system's future normal behaviour.
- It cannot support any claim of prediction or early warning.
- Any drift between the periods is hidden.

### 9.3 Protocol P1 — strictly causal, the primary protocol for all detection and prediction claims
- Replay all events in **global time order** (abnormal → normal1 → normal2) as if streaming.
- At time *t*, baselines (phase-duration distributions, template frequencies, sequence model) are fitted **only on lifecycles completed before *t*** (an expanding window).
- There is a warm-up of the first N completed lifecycles (N fixed in advance, for example 50). Because the first labelled VM follows 128 completed builds, **all 4 positives can be evaluated.**
- Templates are mined **online** in time order (Drain is an online algorithm), so the template vocabulary never sees the future.
- **Thresholds are fixed in advance or set from the warm-up only.** One option is a robust z-score > 3.5 (Iglewicz & Hoaglin); another is an upper quantile of warm-up scores. They are never tuned on the 4 labelled VMs.
- **Early warning at lifecycle checkpoint *k*** uses only events up to *k*. The final "Took N seconds to build" line is excluded from early-warning features; it may only be used to define the slow-provisioning outcome.
- **Metrics:**
  - Instance-level precision/recall/F1 on the abnormal slice, with Clopper–Pearson confidence intervals.
  - False-alarm rate per 1,000 lifecycles on normal1 and normal2. These come *after* the test slice and are scored by the same causal replay.
  - Detection lead time: seconds before the lifecycle completes.
  - Recall at each checkpoint.

### 9.4 Protocol P2 — cross-segment generalisation, secondary, clearly labelled
- Fit on normal1, evaluate on abnormal plus normal2, with no tuning on abnormal.
- Reported **separately**, with the caveat that it uses data from after the test period. It answers "does a baseline from one quiet period transfer to another?", not "can we predict?".

### 9.5 Leakage controls written into the code
- Labels are loaded only by the `evaluation` module.
- No hyperparameter search on labelled instances.
- Every evaluation run records its baseline cut-off time and configuration hash.
- A unit test asserts that no feature at time *t* reads events with a timestamp after *t*.
- Unlabelled ERRORs in the normal files are reported as **"unlabelled findings"**, never counted as false positives or true positives.
- The same rolling-origin approach is used for BGL: forecast windows strictly after training windows, alerts grouped into episodes before scoring, and no random train/test shuffling.

## 10. Limitations of this report
- HDFS_v1 label counts are from the literature, plus a 22 % partial read; not fully verified.
- Thunderbird was profiled from a 2 % contiguous prefix only; its category mix may not hold for the rest of the dataset.
- HDFS_v2, HDFS_v3, Spark, Windows and Android_v2 were assessed from documentation and 2k samples only.
- The weighted scores are judgement-based. The weights and the sensitivity check are stated so you can re-weight them.
- Hadoop's 2-line count difference against the Doc figure is not reconciled. LogHub issue #56 (incorrect PageRank labels) has been read but not yet reconciled against the label file.
- Raw downloads are in a temporary scratchpad and are **not** in the repository. The application will fetch them with a script.
