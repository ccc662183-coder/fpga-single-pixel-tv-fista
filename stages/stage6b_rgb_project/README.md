# Stage-6B RGB 软件参考与旧版顺序上板

`rgb_core.py` 和 `rgb_pipeline.py` 分通道生成测量、定点黄金、反投影、合成图和画质指标。`rgb_board.py` 通过同级 Stage-5D 串口客户端，用旧 Stage-5B 灰度固件依次发起三次任务。这里的 `stage6b_gui.py` 是 **legacy GUI**，不支持方案 B 固件。新 GUI 位于 [方案 B 工程](../stage6b_rgb_hw_scheme_b)。

```powershell
python -m pip install -r requirements.txt
python rgb_pipeline.py
# 替换 COM3，并把 <golden-dir> 替换为 rgb_pipeline.py 打印的目录
python rgb_board.py --golden <golden-dir> --port COM3
```

合成样例可运行 `python scripts/create_synthetic_rgb_demo.py` 重新生成。[归档合成黄金](../../results/stage6b/synthetic_golden)不是 FPGA 输出。离线回归、上板差异与真实证据见[技术说明](../../docs/stage6b-rgb.md)。
