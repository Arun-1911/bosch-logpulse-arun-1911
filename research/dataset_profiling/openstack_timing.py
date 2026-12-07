import re, sys, os, collections, statistics as st
D = sys.argv[1]
labels = {l.strip() for l in open(os.path.join(D, 'anomaly_labels.txt')) if re.match(r'^[0-9a-f-]{36}$', l.strip())}
TOOK = re.compile(r'\[instance: ([0-9a-f-]{36})\] Took ([\d.]+) seconds to (\w+(?: \w+)*?)(?: on the hypervisor| for instance)?\.')
HTTP = re.compile(r'status: (\d+) len: \d+ time: ([\d.]+)')
for fn in ['openstack_normal1.log', 'openstack_normal2.log', 'openstack_abnormal.log']:
    took = collections.defaultdict(lambda: {'lab': [], 'other': []})
    http_t, status = [], collections.Counter()
    errs = collections.Counter()
    seq = collections.defaultdict(int)
    for raw in open(os.path.join(D, fn), encoding='utf-8', errors='replace'):
        m = TOOK.search(raw)
        if m:
            took[m[3]]['lab' if m[1] in labels else 'other'].append(float(m[2]))
        h = HTTP.search(raw)
        if h:
            http_t.append(float(h[2])); status[h[1]] += 1
        if ' ERROR ' in raw or ' CRITICAL ' in raw or ' WARNING ' in raw:
            lvl = raw.split()[4]
            msg = re.sub(r'[0-9a-f-]{36}|[0-9a-f]{32,40}|\d+(\.\d+)*', '#', raw.split('] ', 1)[-1])[:110].strip()
            errs[(lvl, msg)] += 1
    print(f'=== {fn}')
    for k, v in took.items():
        o = v['other']; l = v['lab']
        print(f'  took[{k}] other n={len(o)} med={st.median(o) if o else None:} p95={sorted(o)[int(.95*len(o))-1] if o else None} max={max(o) if o else None} | labelled={l}')
    print(f'  http n={len(http_t)} med={st.median(http_t):.3f} p99={sorted(http_t)[int(.99*len(http_t))]:.3f} max={max(http_t):.3f} status={dict(status)}')
    print('  warn/err templates:')
    for (lv, m), c in errs.most_common(15): print(f'    {c:5d} {lv:8s} {m}')
