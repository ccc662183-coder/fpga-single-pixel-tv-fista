"""Install a locally built, audited S8V6 image. Never talks to a board.
The date and time fields of a rebuilt image may differ. Verify device,
design, length and configuration bytes against both original builds.
"""
import argparse
import json
import re
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from compare_build import compare, parse_bit

ROOT = Path(__file__).resolve().parents[1]


def validate(bit):
    spec = json.loads((ROOT/'reports/rebuild/comparison.json').read_text(encoding='utf8'))
    parsed = parse_bit(bit)
    for key in ('delivered', 'rebuilt'):
        original = spec[key]
        if any(parsed['header'][k] != original['header'][k] for k in ('a', 'b')):
            raise ValueError('Different FPGA part or design')
        if any(parsed[k] != original[k] for k in ('payload_bytes', 'payload_sha256')):
            raise ValueError('Configuration bytes differ from archived S8V6')
    return parsed


def install(tag):
    if not __debug__:
        raise RuntimeError('Do not use python -O')
    if not re.fullmatch('[a-zA-Z0-9_]+', tag):
        raise ValueError('Expected a build tag, not a path')
    folder = ROOT/'build'/tag
    target = ROOT/'bitstreams'
    if target.exists():
        raise FileExistsError('Existing bitstreams/ preserved. Use a fresh checkout for another build.')
    meta = json.loads((folder/'manifest.json').read_text(encoding='utf8'))
    if meta['tag'] != tag:
        raise ValueError('Manifest tag mismatch')
    from verify import package
    package(True)
    result = compare(folder)
    if not result['payload_equal']:
        raise ValueError('Different FPGA payload. No installation.')
    with TemporaryDirectory(dir=ROOT/'build') as tmp:
        staging = Path(tmp)/'bitstreams'
        staging.mkdir()
        bit = staging/'stage8_rgb128.bit'
        shutil.copyfile(folder/(tag+'.bit'), bit)
        image = validate(bit)
        if image != result['rebuilt']:
            raise ValueError('Build changed during verification')
        bit.with_suffix('.bit.sha256').write_text(
            image['sha256']+'  '+bit.name+'\n', encoding='ascii')
        staging.rename(target)
    print('PASS verified local S8V6 bitstream', image['sha256'])
    print('Saved to', target/bit.name, '| no JTAG or serial I/O')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('tag', help='Tag from scripts/rebuild.py --audit')
    install(parser.parse_args().tag)
