# AX7020 四模式上位机 v1.1

用同一套 Tkinter 界面控制四种独立固件，支持导入图像或定点测量，生成 PC 直接反投影预览，调用 Vivado JTAG 编程，通过 UART 启动 FPGA 重建并导出结果。软件黄金比对请使用[板测复核脚本](../../scripts/verify_stage78_results.py)或对应阶段的 CLI。

## 首次运行

在本目录用带 Tk 的 Python 3.11+ 运行以下命令。离线测试和图片预览无需开发板。

```powershell
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python four_mode_gui.py
```

选择“128×128 彩色”，打开 `tests/fixture_rgb128.png`。界面会生成 12,288 个测量值和直接反投影。下图为发布副本的真实离线截图，未启动串口重建。

![四模式 GUI 离线预览](../../results/stage8/gui/four_mode_preview.png)

## 模式与固件

| 模式 | 工程创建脚本 | 协议 | 测量值 → 输出分量 | 本地 bitstreams/ 文件名 |
| --- | --- | --- | ---: | --- |
| 64×64 灰度 | [5B](../stage5b_uart_fista/create_vivado_project.tcl) | 旧灰度，无唯一 CAPS | 1,024 → 4,096 | `stage5b_gray64.bit` |
| 64×64 RGB | [6B 方案 B](../stage6b_rgb_hw_scheme_b/create_vivado_project.tcl) | RGBB v1 | 3,072 → 12,288 | `stage6b_rgb64.bit` |
| 128×128 灰度 | [7F](../stage7f_gray128_uart/create_vivado_project.tcl) | SP7F v1 | 4,096 → 16,384 | `stage7f_gray128.bit` |
| 128×128 RGB | [8 v1.2](../stage8_rgb128_autonomous_v1_2_bram/create_vivado_project.tcl) | RGB8 v1 | 12,288 → 49,152 | `stage8_rgb128_autonomous_top.bit` |

- 公开仓库提供源代码和[原实测固件哈希清单](BITSTREAMS_SHA256SUMS.txt)，不含 `.bit`。四份原文件已与对应工程的 `impl_1` 输出逐份核对，重新构建的文件可能含不同时间等元数据。按[复现指南](../../docs/stage7-8.md)生成需要的固件，在“浏览”里直接选择文件，或将本地副本按上表放入 `bitstreams/`。
- 切换模式只更改上位机设置。默认勾选重建前自动下载，需要 Vivado 2019.2 Hardware Manager、JTAG 和可用的 AX7020。使用手动下载时请关闭自动选项。Stage-5B 没有唯一身份查询，必须先在 GUI 内下载或人工确认板上固件。每种灰度模式只运行单个通道。两种彩色模式均由 PL 调度单核执行 R → G → B。
- 串口使用 J10，1 Mbps、8N1，选择设备管理器中对应的串口。JTAG 编程与 UART 回读是两个独立步骤。旧 [Stage-6B 双模式 GUI](../stage6b_rgb_hw_scheme_b) 的灰度模式仍通过 RGBB 重复三个通道，操作方式与本界面不同。

## 数据与结果

1. 本机图像按所选模式转换并缩放。也可导入 `.mem/.hex`（32 位补码，最多 8 位十六进制）或 `.txt/.csv/.npy/.npz`（整数）。每通道 64 模式 1024 个值，128 模式 4096 个值。RGB 接受 M 行 3 列、R/G/B 分段拼接或独立三通道文件夹。可直接选取 [RGB8 的测量目录](../stage8_rgb128_autonomous_v1_2_bram/data/rgb128_reference)。
2. 测量须为固定掩码的自然 Sylvester 索引升序、signed S32.F11。输入格式检查不能证明光学标定一致。PC 反投影只用于预览。
3. 选择对应固件，点击“开始 FPGA 实际重建”。完成后可另存照片，`results/` 会生成 PNG、Q11、CSV、报告与哈希。个人设置和结果目录已忽略，分享前请核对图像许可和本机路径。
4. 四种模式的协议均有离线测试。当前保留一份[RGB128 GUI 实板记录](../../results/stage8/gui/rgb128_20261214_212256.json)，使用自选图，无黄金对拍。可逐项复核的合成图板测见 [RGB8 CLI](../../results/stage8/rgb8_20261210_170343)。
