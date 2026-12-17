"""GUI bootstrap for a Windows desktop with Python and local model assets installed."""

from pathlib import Path
import os, sys, time, traceback, ctypes, subprocess
from datetime import datetime

os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
for key in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[key] = "1"


def fail(err):
    msg = str(err)
    log = None
    try:
        dst = ROOT / "我的实验" / "诊断"
        dst.mkdir(parents=True, exist_ok=True)
        log = dst / ("运行异常_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f") + ".txt")
        log.write_text("Python " + sys.version + "\n" + traceback.format_exc(), encoding="utf8")
    except Exception:
        log = None
    txt = "无法完成操作。\n\n" + msg[:570]
    if isinstance(err, ImportError):
        txt += "\n请使用安装有依赖的 64 位 Python 3.13。安装方法见 README.md。"
    if log:
        txt += "\n\n详细记录在\n" + str(log)
    if getattr(sys, "stderr", None) is not None:
        print(txt, file=sys.stderr)
    if os.name == "nt":
        ctypes.windll.user32.MessageBoxW(0, txt, "Stage 8 · 人员检测平台", 0x10)


def main():
    os.chdir(ROOT)
    if sys.version_info < (3, 11):
        raise RuntimeError("需要 Python 3.11 以上，推荐使用本机 Python 3.13。")
    from cases import CFG, LOCK_SHA, REPORTS
    from engine import ASSETS, filehash

    for f, sha0 in CFG["assets"].items():
        if f == "sweep.dll":
            # A local build may have a different DLL timestamp. Check its numerical output instead.
            if (ASSETS / f).is_file():
                from engine import sanity
                sanity()
            continue
        if not (ASSETS / f).is_file() or filehash(ASSETS / f) != sha0:
            raise RuntimeError("资源文件损坏或版本不匹配，请恢复 " + f)
    from app import launch

    if "--check" in sys.argv:
        from library import Library
        lib = Library()
        from check_results import audit
        if not __debug__:
            raise RuntimeError("请关闭 Python -O 优化选项")
        lib.verify(False)
        audit()
        if sys.stdout:
            print("PASS desktop entry point", len(lib.data), "full" if lib.can_replay else "public")
        lib.close()
        return 0
    return launch()


if __name__ == "__main__":
    try:
        code = main()
    except Exception as ex:
        if "--check" in sys.argv:
            raise
        fail(ex)
        code = 1
    raise SystemExit(code)
