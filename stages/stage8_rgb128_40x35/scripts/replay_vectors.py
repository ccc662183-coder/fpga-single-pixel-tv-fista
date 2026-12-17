"""Regenerate the original trace vectors, verify their normalized digests and optionally run XSim.
No board, WSL, or external photos are required. Uses the supplied Python model.
"""
import argparse, hashlib, re, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VECTORS = ROOT / 'build/replay_inputs'
TESTS = {
    'stream': ('stream', []),
    'project': ('project', []),
    'tv': ('tv', ['--data', 'build/replay_inputs/tv']),
    'codec': ('codec', ['--data', 'build/replay_inputs/codec']),
    'smoke': ('uart', ['--glbl', '-d', 'TOP', '-d', 'SMOKE']),
    'core': ('engine', ['--data', 'build/replay_inputs/core', '-d', 'TRACE']),
    'gated': ('gated', ['--data', 'build/replay_inputs/gated', '--glbl']),
}
COUNTS = {
    'core/quality_f.mem': (1966080, 4),
    'core/quality_x.mem': (1966080, 4),
    'core/quality_z.mem': (1966080, 4),
    'tv/tv_dual.mem': (1146880, 7),
    'tv/tv_inputs.mem': (32768, 4),
    'tv/tv_prox.mem': (32768, 4),
    'codec/codec_x.mem': (49152, 4),
    'codec/codec_y.mem': (12288, 8),
}
PACKETS = {
    group + '/lossless_' + kind + '.mem': n
    for group in ('codec', 'gated')
    for kind, n in [('input', 129), ('output', 384)]
}
PRODUCERS = {'core': 'vectors_synthetic', 'tv': 'tv_vectors',
             'codec': 'codec_stress', 'gated': 'codec_quality'}

def require(condition, error):
    if not condition:
        raise ValueError(error)

def lf(path):
    return path.read_bytes().replace(b'\r\n', b'\n')

def vector_hashes():
    rows = (ROOT/'reports/vectors.sha256').read_text(encoding='ascii').splitlines()
    checks = dict(reversed(line.split('  ',1)) for line in rows)
    require(len(rows)==len(checks)==12 and set(checks)==set(COUNTS)|set(PACKETS),'unexpected trace manifest')
    require(all(re.fullmatch('[0-9a-f]{64}',h) for h in checks.values()),'invalid archive hash')
    return checks

def regenerate():
    import shutil
    from tempfile import TemporaryDirectory
    checks = vector_hashes()
    for cmd in (['experiments/evaluate.py','--vectors','synthetic','--trace'],
                ['experiments/oracle.py'], ['tests/codec.py']):
        subprocess.run([sys.executable,'-B',*cmd],cwd=ROOT,check=True)
    with TemporaryDirectory(dir=ROOT/'build') as scratch:
        tmp = Path(scratch)/'traces'
        for item, digest in checks.items():
            group, name = item.split('/')
            p = ROOT/'build'/PRODUCERS[group]/name
            require(hashlib.sha256(lf(p)).hexdigest()==digest,'regenerated trace mismatch '+item)
            (tmp/group).mkdir(parents=True,exist_ok=True)
            shutil.copyfile(p,tmp/item)
        tmp.rename(VECTORS)

def verify_inputs(regenerated=False):
    checks=vector_hashes()
    paths = sorted(f for f in VECTORS.rglob('*') if f.is_file())
    actual = {p.relative_to(VECTORS).as_posix() for p in paths}
    require(actual == set(COUNTS) | set(PACKETS), 'unexpected vector file list')
    for p in paths:
        name = p.relative_to(VECTORS).as_posix()
        s = lf(p)
        require(hashlib.sha256(s).hexdigest()==checks[name],'cached trace mismatch '+name)
        if name in COUNTS:
            n, width = COUNTS[name]
            require(len(s) == (width+1)*n and s.count(b'\n') == n, 'word count '+name)
        else:
            words = s.splitlines()
            i = 0
            for k in range(PACKETS[name]):
                require(i < len(words) and len(words[i]) == 4, 'missing packet length '+name)
                size = int(words[i], 16)
                i += 1
                require(0 < size <= 256 and i+size <= len(words), 'packet size '+name)
                require(all(len(w) == 2 and 0 <= int(w, 16) <= 255 for w in words[i:i+size]),
                        'invalid payload '+name)
                i += size
            require(i == len(words), 'trailing packet data '+name)
        if regenerated:
            require(s == lf(ROOT/'build'/PRODUCERS[p.parent.name]/p.name), 'model output '+name)
    if regenerated:
        for item in ('packed_rgb128_meas_12288.mem', 'quality.mem'):
            require(lf(ROOT/'data'/item) == lf(ROOT/'build/vectors_synthetic'/item), 'model output '+item)
        print('PASS regenerated vectors match archived values (LF or CRLF)', flush=True)
    print('PASS 12 simulation input files, f/x/z each 1966080, 1146880 dual pairs, 129+384 packets per set',
          flush=True)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--suite', choices=['check', 'all', 'unit', *TESTS], default='check')
    parser.add_argument('--tag', default=time.strftime('replay_%Y%m%d_%H%M%S'))
    parser.add_argument('--compare-generated', action='store_true',
                        help='compare regenerated numerical and codec vectors against the archive')
    a = parser.parse_args()
    if not re.fullmatch('[a-zA-Z0-9_]+', a.tag):
        parser.error('use a simple alphanumeric tag')
    # Golden and ROM data are immutable during a replay. Use run_xsim.py to
    # test intentional changes against freshly generated software vectors.
    wanted = dict(reversed(line.split('  ', 1)) for line in
                  (ROOT/'SHA256SUMS.txt').read_text(encoding='utf-8').splitlines())
    for name,digest in wanted.items():
        if name.startswith('data/'):
            require(hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest,'input hash '+name)
    if not VECTORS.exists():
        regenerate()
    verify_inputs(a.compare_generated)
    if a.suite == 'check':
        return
    selected = list(TESTS) if a.suite == 'all' else list(TESTS)[:5] if a.suite == 'unit' else [a.suite]
    for key in selected:
        if (ROOT/'build'/('sim_'+a.tag+'_'+key)).exists():
            parser.error('choose a fresh tag, existing results preserved')
    for key in selected:
        bench, options = TESTS[key]
        cmd = [sys.executable, '-B', '-u', 'scripts/sim.py', bench, '--tag', a.tag+'_'+key, *options]
        print('RUN', ' '.join(cmd), flush=True)
        subprocess.run(cmd, check=True, cwd=ROOT)
    print('PASS replay against archived vector hashes', a.suite, a.tag)

if __name__ == '__main__':
    main()
