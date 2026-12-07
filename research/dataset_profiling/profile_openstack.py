import re, sys, collections, os
from datetime import datetime

D = sys.argv[1]
LINE = re.compile(r'^(?P<file>\S+) (?P<date>\d{4}-\d{2}-\d{2}) (?P<time>\d{2}:\d{2}:\d{2}\.\d{3}) (?P<pid>\d+) (?P<level>[A-Z]+) (?P<comp>\S+) (?:\[(?P<ctx>[^\]]*)\] )?(?P<msg>.*)$')
INST = re.compile(r'\[instance: ([0-9a-f-]{36})\]')
labels = [l.strip() for l in open(os.path.join(D, 'anomaly_labels.txt')) if re.match(r'^[0-9a-f-]{36}$', l.strip())]

def mask(m):
    m = re.sub(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}', '<UUID>', m)
    m = re.sub(r'\b[0-9a-f]{32,40}\b', '<HEX>', m)
    m = re.sub(r'\d+(\.\d+)*', '<N>', m)
    return m[:140]

for fn in ['openstack_normal1.log', 'openstack_normal2.log', 'openstack_abnormal.log']:
    lv, comp, src, tmpl = collections.Counter(), collections.Counter(), collections.Counter(), collections.Counter()
    bad, ts, insts, ooo = 0, [], collections.Counter(), 0
    label_lines = collections.Counter(); label_lv = collections.Counter(); label_tmpl = collections.Counter()
    last = None
    for raw in open(os.path.join(D, fn), encoding='utf-8', errors='replace'):
        m = LINE.match(raw.rstrip('\n'))
        if not m:
            bad += 1; continue
        t = datetime.strptime(m['date'] + ' ' + m['time'], '%Y-%m-%d %H:%M:%S.%f')
        if last and t < last: ooo += 1
        last = t; ts.append(t)
        lv[m['level']] += 1; comp[m['comp']] += 1
        src[re.sub(r'\.log.*', '', m['file'])] += 1
        tm = mask(m['msg']); tmpl[tm] += 1
        for i in INST.findall(raw):
            insts[i] += 1
            if i in labels:
                label_lines[i] += 1; label_lv[m['level']] += 1; label_tmpl[tm] += 1
    print(f'=== {fn}: parsed={len(ts)} malformed={bad} out_of_order={ooo}')
    print(f'  span: {min(ts)} -> {max(ts)}  ({max(ts)-min(ts)})')
    print('  levels:', dict(lv))
    print('  sources:', dict(src))
    print('  components:', comp.most_common(12))
    print(f'  distinct instances={len(insts)} distinct rough templates={len(tmpl)}')
    if label_lines:
        print('  labelled instance lines:', dict(label_lines), 'levels:', dict(label_lv))
        print('  labelled-instance templates:')
        for k, v in label_tmpl.most_common(25): print('   ', v, k)
    nonInfo = [(k, v) for k, v in tmpl.most_common() ]
    print('  top templates:')
    for k, v in tmpl.most_common(8): print('   ', v, k)
