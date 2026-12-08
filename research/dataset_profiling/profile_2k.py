"""Profile every LogHub 2k structured sample: time parse, ordering, levels, components, session keys, labels."""
import csv, re, sys, os, json, collections
from datetime import datetime

ROOT = sys.argv[1]
SESSION_KEYS = {
    'blk_id': r'blk_-?\d+',
    'instance_uuid': r'\[instance: [0-9a-f-]{36}\]',
    'request_id': r'req-[0-9a-f-]{36}',
    'yarn_app': r'application_\d+_\d+',
    'mr_attempt': r'attempt_\d+_\d+_[mr]_\d+_\d+',
    'container': r'container_\d+_\d+_\d+_\d+',
    'spark_task_tid': r'TID \d+',
    'zk_session': r'0x[0-9a-f]{10,}',
    'ssh_pid': None,
}

def ts(ds, r):
    try:
        if ds == 'Android': return datetime.strptime('2017-' + r['Date'] + ' ' + r['Time'], '%Y-%m-%d %H:%M:%S.%f')
        if ds == 'Apache': return datetime.strptime(r['Time'], '%a %b %d %H:%M:%S %Y')
        if ds in ('BGL', 'Thunderbird'): return datetime.fromtimestamp(int(r['Timestamp']))
        if ds == 'HDFS': return datetime.strptime(r['Date'] + r['Time'].zfill(6), '%y%m%d%H%M%S')
        if ds == 'HPC': return datetime.fromtimestamp(int(r['Time']))
        if ds in ('Hadoop', 'Zookeeper'): return datetime.strptime(r['Date'] + ' ' + r['Time'], '%Y-%m-%d %H:%M:%S,%f')
        if ds == 'HealthApp': return datetime.strptime(r['Time'], '%Y%m%d-%H:%M:%S:%f')
        if ds in ('Linux',): return datetime.strptime('2005 ' + r['Month'] + ' ' + r['Date'] + ' ' + r['Time'], '%Y %b %d %H:%M:%S')
        if ds == 'Mac': return datetime.strptime('2017 ' + r['Month'] + ' ' + r['Date'] + ' ' + r['Time'], '%Y %b %d %H:%M:%S')
        if ds == 'OpenSSH': return datetime.strptime('2017 ' + r['Date'] + ' ' + r['Day'] + ' ' + r['Time'], '%Y %b %d %H:%M:%S')
        if ds == 'OpenStack': return datetime.strptime(r['Date'] + ' ' + r['Time'], '%Y-%m-%d %H:%M:%S.%f')
        if ds == 'Proxifier': return datetime.strptime('2016.' + r['Time'], '%Y.%m.%d %H:%M:%S')
        if ds == 'Spark': return datetime.strptime(r['Date'] + ' ' + r['Time'], '%y/%m/%d %H:%M:%S')
        if ds == 'Windows': return datetime.strptime(r['Date'] + ' ' + r['Time'], '%Y-%m-%d %H:%M:%S')
    except Exception:
        return None

out = {}
for ds in sorted(os.listdir(ROOT)):
    p = os.path.join(ROOT, ds, f'{ds}_2k.log_structured.csv')
    if not os.path.exists(p): continue
    rows = list(csv.DictReader(open(p, encoding='utf-8', errors='replace')))
    times = [ts(ds, r) for r in rows]
    good = [t for t in times if t]
    back = sum(1 for a, b in zip(good, good[1:]) if b < a)
    lvl_col = next((c for c in ('Level', 'State', 'Type') if c in rows[0]), None)
    levels = collections.Counter(r[lvl_col] for r in rows) if lvl_col else collections.Counter()
    comp_col = next((c for c in ('Component', 'Program') if c in rows[0]), None)
    comps = collections.Counter(r[comp_col] for r in rows) if comp_col else collections.Counter()
    raw = open(os.path.join(ROOT, ds, f'{ds}_2k.log'), encoding='utf-8', errors='replace').read()
    keys = {k: len(set(re.findall(v, raw))) for k, v in SESSION_KEYS.items() if v and re.search(v, raw)}
    labels = collections.Counter(r['Label'] for r in rows) if 'Label' in rows[0] else None
    host_col = next((c for c in ('Node', 'User', 'Location') if c in rows[0]), None)
    out[ds] = dict(rows=len(rows), ts_parsed=len(good), backwards_steps=back,
                   span=str(max(good) - min(good)) if good else None, first=str(min(good)) if good else None,
                   level_col=lvl_col, levels=dict(levels.most_common(8)), n_components=len(comps),
                   top_components=[c for c, _ in comps.most_common(4)],
                   hosts=len(set(r[host_col] for r in rows)) if host_col else None,
                   session_keys=keys, n_templates=len(set(r['EventId'] for r in rows)),
                   inline_labels=dict(labels.most_common(10)) if labels else None)
for k, v in out.items():
    print(k, json.dumps(v))
