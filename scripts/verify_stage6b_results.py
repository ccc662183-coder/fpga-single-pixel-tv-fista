from hashlib import sha256
import json
from pathlib import Path
import struct


ROOT = Path(__file__).resolve().parents[1] / 'results/stage6b'


def main():
    board = ROOT / 'scheme_b_synthetic'
    report = json.loads((board / 'board_report.json').read_text(encoding='utf-8'))
    status = report['rgb_status']
    if not (report['all_pass'] and status['done'] and not status['failed']
            and status['completed_mask'] == 7 and status['current_outer_index'] == 39
            and status['loaded'] == 3072):
        raise ValueError('Archived report is not a completed RGBB v1 run')
    cycle_sum = 0
    matches = 0
    for channel in report['per_channel']:
        label = channel['channel']
        prefix = label.lower()
        payload = (board / f'{prefix}_actual_q11_le.bin').read_bytes()
        actual = struct.unpack('<4096H', payload)
        mem_path = board / f'{prefix}_actual_q11_s16.mem'
        golden_path = ROOT / 'synthetic_golden/data' / f'{prefix}_expected_final_q11_s16.mem'
        for path in (mem_path, golden_path):
            expected = tuple(int(word, 16) for word in path.read_text(encoding='ascii').split())
            if actual != expected:
                raise ValueError(f'{label}: binary differs from {path.name}')
        if (sha256(payload).hexdigest() != channel['output_sha256']
                or channel['cycles'] != status['channel_cycles'][label]):
            raise ValueError(f'{label}: report hash or cycle count mismatch')
        matches += len(actual)
        cycle_sum += channel['cycles']
        print(f'PASS: {label}: 4096/4096 exact')
    if (matches != 12288 or matches != report['matched_pixels']
            or cycle_sum != report['total_cycles'] or cycle_sum != status['total_cycles']):
        raise ValueError('Total pixel or cycle count mismatch')
    print(f'PASS: archived AX7020 result: {matches} pixels exact; {cycle_sum} cycles; {cycle_sum/50_000_000:.8f} s at 50 MHz')


if __name__ == '__main__':
    main()
