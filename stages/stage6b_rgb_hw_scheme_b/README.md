# Stage-6B 方案 B：单核 RGB 自主调度

Vivado 2019.2：硬件顶层 `stage6b_rgb_autonomous_top`，采用 `rgb_fista_scheduler` 驱动一套冻结 TV-FISTA 核心。主 GUI 入口为 `stage6b_schemeB_gui.py`，来自 v2.1 按钮修复后的工作版本；发布副本仅额外支持解析历史报告内的相对黄金路径。

完整的[构建、仿真、上板、UART 和 GUI 说明](../../docs/stage6b-rgb.md)与[合成彩图真实板测结果](../../results/stage6b/scheme_b_synthetic)位于仓库顶层。不要用旧 Stage-5B 固件跑此 GUI。
