from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import numpy as np


STAGE = Path(__file__).resolve().parents[1]
REPO = STAGE.parents[1]
sys.path.insert(0, str(STAGE))
from schemeb_dual_input import MODE_GRAY, MODE_RGB, prepare_image, prepare_measurements, read_measurement_source
from rgb_hw_run import load_golden


def main():
    fixture = REPO / 'results/stage6b/synthetic_golden'
    image = STAGE.parent / 'stage6b_rgb_project/examples/synthetic_rgb64.png'
    _, archived_words, archived_golden = load_golden(fixture)
    with TemporaryDirectory(prefix='stage6b_dual_') as scratch:
        temp = Path(scratch)
        rgb, _ = prepare_image(image, MODE_RGB, temp / 'rgb')
        _, rgb_words, rgb_golden = load_golden(rgb)
        assert (rgb_words, rgb_golden) == (archived_words, archived_golden)

        gray_mem = temp / 'gray.mem'
        gray_mem.write_text(''.join(f'{value:08x}\n' for value in archived_words[0]), encoding='ascii')
        gray, metrics = prepare_measurements(gray_mem, MODE_GRAY, temp / 'gray')
        _, gray_words, gray_golden = load_golden(gray)
        assert gray_words == [archived_words[0]] * 3
        assert gray_golden == [archived_golden[0]] * 3
        assert metrics['rgb_psnr_db'] is None and metrics['rgb_ssim'] is None

        signed = np.array(archived_words, dtype=np.uint32).view(np.int32)
        rgb_csv = temp / 'rgb.csv'
        np.savetxt(rgb_csv, signed.T, fmt='%d', delimiter=',', header='r,g,b', comments='')
        assert [list(channel) for channel in read_measurement_source(rgb_csv, MODE_RGB)] == signed.tolist()
        external, _ = prepare_measurements(fixture / 'data', MODE_RGB, temp / 'external')
        _, ext_words, ext_golden = load_golden(external)
        assert (ext_words, ext_golden) == (archived_words, archived_golden)
    print('PASS: RGB image/CSV/MEM, 3072 input words, 12288 golden pixels, and grayscale triplication (offline)')


if __name__ == '__main__':
    main()
