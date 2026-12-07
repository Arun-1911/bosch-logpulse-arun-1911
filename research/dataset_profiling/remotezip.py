"""List / extract members of a remote zip via HTTP Range requests (no full download).
usage: remotezip.py URL OUTDIR [member ...]"""
import io, sys, os, zipfile, urllib.request

class HttpFile(io.RawIOBase):
    def __init__(self, url):
        self.url, self.pos = url, 0
        req = urllib.request.Request(url, headers={'Range': 'bytes=0-0', 'User-Agent': 'loghub-profiler'})
        with urllib.request.urlopen(req) as r:
            self.size = int(r.headers['Content-Range'].split('/')[-1])
        self.fetched = 0
    def seekable(self): return True
    def readable(self): return True
    def tell(self): return self.pos
    def seek(self, off, whence=0):
        self.pos = off if whence == 0 else self.pos + off if whence == 1 else self.size + off
        return self.pos
    def read(self, n=-1):
        if n is None or n < 0: n = self.size - self.pos
        if n == 0 or self.pos >= self.size: return b''
        end = min(self.size, self.pos + n) - 1
        req = urllib.request.Request(self.url, headers={'Range': f'bytes={self.pos}-{end}', 'User-Agent': 'loghub-profiler'})
        for attempt in range(8):
            try:
                with urllib.request.urlopen(req, timeout=60) as r: data = r.read()
                if len(data) == end - self.pos + 1: break
            except Exception as e:
                print('retry', attempt, e, file=sys.stderr)
        else:
            raise IOError('range read failed')
        self.pos += len(data); self.fetched += len(data)
        return data
    def readinto(self, b):
        d = self.read(len(b)); b[:len(d)] = d; return len(d)

url, out = sys.argv[1], sys.argv[2]
f = HttpFile(url)
z = zipfile.ZipFile(io.BufferedReader(f, buffer_size=1 << 19))
for i in z.infolist():
    print(f'{i.file_size:>14,d} {i.compress_size:>14,d}  {i.filename}')
os.makedirs(out, exist_ok=True)
for m in sys.argv[3:]:
    z.extract(m, out)
    print('extracted', m)
print(f'bytes fetched: {f.fetched:,d} of {f.size:,d}')
