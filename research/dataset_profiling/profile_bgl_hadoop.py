"""Targeted inspection of BGL (full, streamed from zip) and Hadoop (full)."""
import sys, os, re, io, zipfile, collections, datetime as dt

S = sys.argv[1]

# ---------------- BGL ----------------
z = zipfile.ZipFile(os.path.join(S, 'full/BGL/BGL.zip'))
n = alerts = back = bad = 0
cat = collections.Counter(); sev_alert = collections.Counter(); sev_norm = collections.Counter()
alert_ts = []; prev = None; nodes = set(); first = last = None
warn_ts = []  # non-alert lines with elevated severity
for raw in io.TextIOWrapper(z.open('BGL.log'), encoding='utf-8', errors='replace'):
    n += 1
    p = raw.split(' ', 9)
    if len(p) < 9 or not p[1].isdigit():
        bad += 1; continue
    t = int(p[1]); lab = p[0]; sev = p[8]
    nodes.add(p[3])
    if prev is not None and t < prev: back += 1
    prev = t; first = t if first is None else first; last = t
    if lab != '-':
        alerts += 1; cat[lab] += 1; sev_alert[sev] += 1; alert_ts.append(t)
    else:
        sev_norm[sev] += 1
        if sev in ('WARNING', 'ERROR', 'SEVERE', 'FAILURE', 'FATAL'): warn_ts.append(t)
print(f'BGL lines={n:,} malformed={bad} alerts={alerts:,} ({alerts/n:.2%}) backwards_steps={back:,} nodes={len(nodes):,}')
print('  span', dt.datetime.utcfromtimestamp(first), '->', dt.datetime.utcfromtimestamp(last))
print('  alert categories', len(cat), cat.most_common(12))
print('  severity | alert', dict(sev_alert.most_common()), '\n  severity | non-alert', dict(sev_norm.most_common()))
alert_ts.sort()
for gap in (300, 3600):
    inc = []; start = alert_ts[0]; lastt = alert_ts[0]
    for t in alert_ts[1:]:
        if t - lastt > gap: inc.append(start); start = t
        lastt = t
    inc.append(start)
    print(f'  alert episodes (gap>{gap}s): {len(inc):,}')
    if gap == 3600:
        import bisect
        warn_ts.sort(); pre = 0
        for s in inc:
            i = bisect.bisect_left(warn_ts, s - 3600); j = bisect.bisect_left(warn_ts, s)
            pre += j > i
        print(f'  episodes with >=1 elevated non-alert line in prior 1h: {pre}/{len(inc)}')
days = collections.Counter(dt.datetime.utcfromtimestamp(t).date() for t in alert_ts)
print(f'  days with alerts {len(days)}, max alerts/day {max(days.values()):,}, top-3 days share {sum(v for _,v in days.most_common(3))/alerts:.1%}')

# ---------------- Hadoop ----------------
root = os.path.join(S, 'full/Hadoop/x')
lab_txt = open(os.path.join(root, 'abnormal_label.txt')).read()
labels = {}; cur = None
for line in lab_txt.splitlines():
    if line.endswith(':'): cur = line[:-1].strip()
    m = re.search(r'application_\d+_\d+', line)
    if m and cur: labels[m[0]] = cur
apps = sorted(d for d in os.listdir(root) if d.startswith('application_'))
LINE = re.compile(r'^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3}) (\w+) \[([^\]]*)\] (\S+): ')
tot = bad = 0; lv = collections.Counter(); per = {}
for a in apps:
    files = os.listdir(os.path.join(root, a)); ln = 0; err = 0; ts = []
    for f in files:
        for raw in open(os.path.join(root, a, f), encoding='utf-8', errors='replace'):
            ln += 1; m = LINE.match(raw)
            if not m: bad += 1; continue
            lv[m[2]] += 1; err += m[2] in ('ERROR', 'FATAL')
            ts.append(m[1])
    tot += ln
    per[a] = (labels.get(a, 'UNLABELLED'), len(files), ln, err, min(ts), max(ts))
print(f'\nHadoop apps={len(apps)} labelled={sum(a in labels for a in apps)} lines={tot:,} non-header(continuation) lines={bad:,}')
print('  levels', dict(lv))
print('  label counts', collections.Counter(v[0] for v in per.values()))
print('  apps with >=1 ERROR/FATAL by label', collections.Counter(v[0] for v in per.values() if v[3]))
print('  span', min(v[4] for v in per.values()), '->', max(v[5] for v in per.values()))
print('  runs (cluster restarts):', collections.Counter(a.rsplit('_', 1)[0] for a in apps))
