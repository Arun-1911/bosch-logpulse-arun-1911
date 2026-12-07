"""OpenStack: line-count reconciliation, malformed lines, duplicates, PIDs, temporal layout of labelled instances."""
import sys, os, re, collections
from datetime import datetime
D = sys.argv[1]
LINE = re.compile(r'^(\S+) (\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3}) (\d+) (\w+) (\S+)')
labels = [l.strip() for l in open(os.path.join(D, 'anomaly_labels.txt')) if re.match(r'^[0-9a-f-]{36}$', l.strip())]
seen = collections.Counter(); total = 0
for fn in ['openstack_abnormal.log', 'openstack_normal1.log', 'openstack_normal2.log']:
    raw = open(os.path.join(D, fn), 'rb').read()
    nl = raw.count(b'\n'); ends_nl = raw.endswith(b'\n'); lines = raw.decode('utf-8', 'replace').splitlines()
    total += len(lines)
    pids = collections.Counter(); bad = []
    for l in lines:
        seen[l] += 1
        m = LINE.match(l)
        if m: pids[(re.sub(r'\.log.*', '', m[1]), m[3])] += 1
        else: bad.append(l[:150])
    print(f'{fn}: newline_count={nl} lines={len(lines)} trailing_newline={ends_nl} malformed={len(bad)} pids={dict(pids)}')
    for b in bad[:3]: print('   malformed:', repr(b))
print('total log lines', total, '| exact duplicate lines across all files:', sum(c - 1 for c in seen.values() if c > 1))
# labelled instance timing inside abnormal file
first_seen, done = {}, []
for l in open(os.path.join(D, 'openstack_abnormal.log'), encoding='utf-8'):
    m = LINE.match(l)
    if not m: continue
    t = datetime.strptime(m[2], '%Y-%m-%d %H:%M:%S.%f')
    i = re.search(r'\[instance: ([0-9a-f-]{36})\]', l)
    if i:
        first_seen.setdefault(i[1], t)
        if 'Took' in l and 'to build instance' in l: done.append((t, i[1]))
for lab in labels:
    before = sum(1 for t, i in done if t < first_seen[lab] and i not in labels)
    print(f'labelled {lab[:8]} first_seen={first_seen[lab].time()} normal builds completed before it={before}')
print('builds completed in abnormal file:', len(done))
