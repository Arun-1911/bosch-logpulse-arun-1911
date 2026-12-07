"""Profile a contiguous decompressed prefix of a (partial) Thunderbird .tar.gz. usage: tbird_prefix.py partial.tar.gz"""
import sys, zlib, collections, datetime as dt
d = zlib.decompressobj(16 + zlib.MAX_WBITS)
buf = b''; out = []
with open(sys.argv[1], 'rb') as f:
    while chunk := f.read(1 << 20):
        try: buf += d.decompress(chunk)
        except zlib.error: break
text = buf[512:].decode('utf-8', 'replace').split('\n')[:-1]   # skip tar header, drop partial last line
n = len(text); alerts = collections.Counter(); first = last = None; back = 0; prev = None; nodes = set(); comps = collections.Counter()
for l in text:
    p = l.split(' ', 9)
    if len(p) < 9 or not p[1].isdigit(): continue
    t = int(p[1]); nodes.add(p[3])
    if prev and t < prev: back += 1
    prev = t; first = first or t; last = t
    if p[0] != '-': alerts[p[0]] += 1
    comps[p[8].split('[')[0].rstrip(':')] += 1
print(f'Thunderbird prefix: lines={n:,} decompressed={len(buf)/2**20:.0f}MiB alerts={sum(alerts.values()):,} ({sum(alerts.values())/n:.2%}) backwards={back} nodes={len(nodes)}')
print('  span', dt.datetime.utcfromtimestamp(first), '->', dt.datetime.utcfromtimestamp(last))
print('  alert categories', alerts.most_common(10))
print('  top programs', comps.most_common(8))
