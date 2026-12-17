"""Import a trusted local kit or restore source frames from the licensed FBK LAB archive."""
from argparse import ArgumentParser
from pathlib import Path
from hashlib import sha256
from io import BytesIO
import shutil
import tarfile
import zipfile

from engine import ROOT, filehash, sha, load_rgb, save_rgb
from select_frames import ARCHIVE
from weather import sources, refs


def check(condition, what):
    if not condition:
        raise ValueError("校验失败，未覆盖已有文件 " + str(what))


def import_kit(base):
    todo = []
    for line in (ROOT / "local-assets.sha256").read_text(encoding="utf8").splitlines():
        digest, rel = line.split("  ", 1)
        src, dst = (base / rel).resolve(), (ROOT / rel).resolve()
        check(src.is_relative_to(base.resolve()) and dst.is_relative_to(ROOT), rel)
        if dst.exists():
            check(filehash(dst) == digest, dst)
        else:
            check(src.is_file() and filehash(src) == digest, src)
            todo.append((src, dst, digest))
    for src, dst, digest in todo:
        with src.open("rb") as f, dst.open("xb") as out:
            shutil.copyfileobj(f, out)
        check(filehash(dst) == digest, dst)
    print("PASS imported", len(todo), "local files")


def recover(archive):
    check(filehash(archive) == ARCHIVE, archive)
    wanted = {}
    for folder, rows in [("原始照片", sources()), ("标定照片", refs())]:
        for r in rows:
            dest = ROOT / folder / (r["id"] + ".png")
            check(dest.resolve().parent == ROOT / folder, dest)
            wanted[r["original"]] = (r, dest)
    check(len(wanted) == 160, "manifest")
    with zipfile.ZipFile(archive) as z, z.open("LAB/Visor.tar.gz") as f, \
            tarfile.open(fileobj=f, mode="r|gz", bufsize=1 << 20) as tar:
        for entry in tar:
            if entry.name not in wanted:
                continue
            row, dest = wanted.pop(entry.name)
            check(entry.isfile(), entry.name)
            buf = tar.extractfile(entry).read()
            check(sha256(buf).hexdigest() == row["file_sha"], entry.name)
            img = load_rgb(BytesIO(buf))
            check(sha(img) == row["rgb_sha"], entry.name)
            if not dest.exists():
                with dest.open("xb") as out:
                    save_rgb(out, img)
            check(sha(load_rgb(dest)) == row["rgb_sha"], dest)
            if not wanted:
                break
    check(not wanted, "missing frames")
    print("PASS 100 sources and 60 reference images verified")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--from-platform", type=Path, help="本地完整的推荐版目录，包含受信任的原版 DLL")
    group.add_argument("--lab", type=Path, help="从 FBK 获取的 lab_complete.zip")
    opt = parser.parse_args()
    if opt.lab:
        recover(opt.lab)
    else:
        import_kit(opt.from_platform)
