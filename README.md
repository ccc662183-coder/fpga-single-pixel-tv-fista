# 基于 FPGA 的压缩单像素成像与 TV-FISTA 迭代重建加速系统

高性能计算单元课程项目。单像素成像用序列化的空间编码测量替代逐像素探测；在欠采样时，利用图像梯度的稀疏性约束恢复。项目把 **64×64 灰度和 RGB、每通道 25% Hadamard 测量、每通道 40×35 轮 TV-FISTA** 的重建放在 AX7020 的 PL 上运行，并用板端逐像素读回验证其定点行为。当前项目中的测量来自数字图像的模拟编码，**没有自建真实光学采集链路**。

**English:** An FPGA accelerator for 64×64 grayscale and RGB compressive image reconstruction on the ALINX AX7020. Scheme B autonomously schedules R, G and B on one fixed-point TV-FISTA core. Archived physical-board results match the software golden vectors bit for bit; the test measurements were generated digitally.

## 系统架构与算法

```text
图像 → PC 生成测量（或导入兼容测量）→ UART LOAD/START
    → FPGA PL：测量缓冲 → FISTA 外循环 → TV Prox 内循环
    → UART READ → Python CLI / GUI → 图像、周期数、黄金比对
```

- 将 64×64 图像按行展开为 4096 点，`W = H₄₀₉₆ / 64`（Sylvester 自然序）；`M` 按冻结的 low-sequency 掩码选 1024 点，`A = MW`，输入为 `y = Ax`。RTL 复用 4096 点 FWHT 计算正变换与伴随变换，之后算术右移 6 位。
- 重建目标为 `minₓ ½ ‖Ax − y‖₂² + λ TV(x)`。FISTA 每轮先计算数据一致性梯度 `Aᵀ(Az − y)`，再做各向同性 TV 近端更新和 Nesterov 动量更新；外迭代 40 次，每次 TV 对偶更新 35 次。
- 图像与对偶变量为 signed Q5.11，测量与 FWHT 工作值为 signed S32.F11。已验证硬件 `λ = 20/2048`。固定掩码、动量 ROM、输入及对应黄金向量随各阶段保留，不能混用不同阶段的数值契约。
- **平台：** ALINX AX7020 / `xc7z020clg400-2`，PL 核心 50 MHz，UART 1 Mbps、8N1；不依赖 PS/DDR。**工具：** Vivado 2019.2、XSim，Python；GUI 使用 PySide6，串口使用 pyserial。

## 开发阶段

| 阶段 | 工作与归档状态 |
| --- | --- |
| [0](stages/stage0_2_fixedpoint_package) | 浮点参考、定点数值契约和黄金向量；完成。 |
| [1](stages/stage1_tv_prox64) | 64×64 BRAM TV Prox；XSim 4096 点比对通过。 |
| [2A](stages/stage2_fwht_q11) / [2B](stages/stage2b_data_consistency) | 4096 点 FWHT 及数据一致性；各自独立仿真通过。 |
| [3](stages/stage3_fista_q11) | 完整 40 轮 TV-FISTA 基线；XSim 比对通过。 |
| [4A](stages/stage4a_tv_div5_optimized) | 常数除 5 改为 radix-16，单方向由 24 周期降为 6 周期，不改变向零截断；40 轮仿真通过。 |
| [4B](stages/stage4b_projection_parallel) | TV 对偶投影中两个分量商改为同时计算，使用 radix-8；40 轮仿真通过。 |
| [4C](stages/stage4c_memory_overlap) | U/F 写回与下一像素 BRAM 读预取重叠，合并部分 FSM 等待；40 轮仿真通过，冻结为系统计算核心。 |
| [5A](stages/stage5a_uart_link) | 分帧、CRC16 和实板 UART 回环；不执行图像重建。 |
| [5B](stages/stage5b_uart_fista) | Stage-4C 核心接入 UART，提供 CLI 和端到端板级工程；完成。 |
| 5C | 四图真实 AX7020 验证；[板测证据](results/board)随 Stage-5B 系统归档，没有独立 5C RTL。 |
| [5D](stages/stage5d_single_pixel_gui) | Python GUI；有 [GUI 历史上板导出](results/gui)，与 CLI 归档输出哈希一致。 |
| [6A](stages/stage6a_quality_opt_package) | PC 定点参数搜索，开发中；[归档结果](results/quality)不代表 FPGA 已变更或上板通过。 |
| [6B：RGB 顺序重建](stages/stage6b_rgb_project) | PC 分别提交三次旧 UART 任务；合成彩图与人物照片均已完成真实上板和定点黄金对拍。 |
| [6B：方案 B](stages/stage6b_rgb_hw_scheme_b) | FPGA 自主调度三个通道、RGBB UART、灰度/RGB 双模式 GUI；RTL 仿真、实现及真实 AX7020 上板均有验证记录。 |

核心 RTL 以 `tv_fista_top_q11` 为顶层，调度 `data_consistency_fista_q11` 和 `tv_prox64_bram_q11`；前者调用 `fwht_q11_stage2` / `fwht_inplace`，后者调用 `tv_dual_project_q11` 并使用单双端口 BRAM。Stage-5B 的 `stage5b_uart_fista_top` 外包 UART RX/TX、FIFO、分包、CRC 与事务控制。各阶段独立构建，不要把同名 RTL 加入同一个工程。另见 [复现指南](docs/reproduce.md) 和 [早期原型](history/README.md)。

## 性能与验证证据

同一 `cat64` 向量、40 外迭代、35 内迭代；核心时间 = 周期数 ÷ 50 MHz，不包含串口、GUI 或上位机等待。

| 核心版本 | 周期 | 核心时间（秒） |
| --- | ---: | ---: |
| Stage-3 | 560,631,327 | 11.2126 |
| Stage-4A | 457,412,127 | 9.1482 |
| Stage-4B | 260,622,701 | 5.2125 |
| Stage-4C | 242,929,421 | 4.8586 |

Stage-4C 相对 Stage-3 的同工作量核心吞吐约 **2.31×**，核心时间降低 **56.67%**。这不是 CPU 加速比。数据与来源见 [周期 CSV](results/core_cycles.csv)、[资源及时序 CSV](results/resource_timing.csv) 和 [证据索引](docs/evidence.md)。

![40 轮核心时延对比](results/core_time.png)

| 真实板测图像 | 匹配像素 | 实测核心周期 | 50 MHz 换算（秒） |
| --- | ---: | ---: | ---: |
| cat64 | 4096/4096 | 242,929,421 | 4.8586 |
| moon | 4096/4096 | 172,124,141 | 3.4425 |
| rocket | 4096/4096 | 215,551,083 | 4.3110 |
| text | 4096/4096 | 224,908,613 | 4.4982 |

**合计 16,384/16,384** 个读回像素，与软件定点黄金值精确相符。数据依赖的工作量使各图周期不同；bit-exact 验证不等于无损恢复原图。可用 `python scripts/verify_board_results.py` 离线重新对拍，或按复现指南重新跑板。

### Stage-6B：RGB 自主调度

PC 拆分 R/G/B，按同一掩码分别生成 1,024 个 Hadamard 测量；上板重建每通道执行 40×35 轮。PC 将三个读回灰度平面合成为彩色图，并逐通道与软件定点黄金比对。

```text
原方案：PC 分别发起 R、G、B 三次 LOAD → START → READ
方案 B：PC 载入 3×1024 个测量值 → 一次 RGB START
        PL：输入 BRAM → 调度 R → G → B（复用一套 TV-FISTA 核心）
            → 结果 BRAM → 统一回读三通道 → PC 合成 RGB
```

方案 B 不使用三核心并行，也不宣称三倍计算加速。[合成彩图实板记录](results/stage6b/scheme_b_synthetic/board_report.json)显示 R/G/B 分别为 **191,673,749 / 169,716,957 / 159,273,641** 周期，累计 **520,664,347** 周期，约 **10.413 秒 @ 50 MHz**（不含 UART 和 PC 等待）。完成掩码为 `111`，三个通道共 **12,288/12,288** 个读回像素精确匹配。实现资源为 **5,182 LUT / 1,802 FF / 38 BRAM Tile / 4 DSP**（布局后报告）；布线后 **WNS +7.268 ns / WHS +0.081 ns / TNS = THS = 0**。详见[方案 B 技术与验证说明](docs/stage6b-rgb.md)。

## GUI 与复现

推荐使用 Stage-6B 双模式 GUI。选择灰度或 RGB，打开本机图片或导入兼容的 Q11 测量数据，先生成 PC 黄金，再选择串口运行 FPGA。须烧录 **方案 B RGBB v1**，不能使用旧 Stage-5B 固件。灰度模式把同一向量复制三次，底层仍执行三次重建。

```powershell
Set-Location stages/stage6b_rgb_hw_scheme_b
python -m pip install -r requirements_schemeB_gui.txt
python stage6b_schemeB_gui.py
```

![双模式 GUI 本地截图，回放合成彩图真实 AX7020 历史记录](results/stage6b/gui_dual_mode.png)

以下保留 Stage-5D 灰度 GUI 的复现入口（使用 Stage-5B 固件）：

支持四图预设、用户图像模拟测量及外部定点测量导入；展示输入、直接反投影、板端重建与可用的黄金参考，导出协议状态、耗时、PSNR 和像素结果。自定义输入没有独立黄金结果时不声明 bit-exact。

![Stage-5D 实际界面截图，离线预览未连接开发板](results/gui/interface.png)

```powershell
python -m pip install -r requirements-examples.txt
python scripts/prepare_test_images.py
python scripts/verify_board_results.py
Set-Location stages/stage5d_single_pixel_gui
python -m pip install -r requirements.txt
python scripts/self_test_stage5d.py
python stage5d_gui.py
```

从 Vivado 重建 RTL、切换 Testbench、生成 bitstream、运行板端 CLI，以及 Stage-0/6A 软件实验，请见 [完整复现指南](docs/reproduce.md)。冻结源码和向量不做行尾转换；Tcl 与 Python 的目录依赖不变。原始图像由依赖包在本地恢复，详见 [数据来源及许可](docs/data-and-licenses.md)。

## 限制与路线

- 已支持 64×64 灰度及 RGB、固定掩码和每通道 25% 采样；RGB 顺序重建和 FPGA 自主调度已上板。尚未完成 RGB 三核心并行方案 C、128×128 FPGA 重建、真实光学采集（DMD、光电标定、差分测量），也没有第三方真实光学数据通过独立验证的结论。
- Stage-6A 的归档仅说明四张基准图上的软件趋势；后续用留出图像及真实测量验证泛化，再评估 RTL 的参数可配置化。改变 λ 会影响对偶更新中的常数关系，不能只替换一个数就沿用现有 PASS 结论。
- 不提供 CPU 对照加速比；不把软件 PSNR/SSIM、模拟测量或离线 GUI 自检当作上板性能或光学验证。
