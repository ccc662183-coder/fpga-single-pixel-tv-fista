# 基于 FPGA 的压缩单像素成像与 TV-FISTA 迭代重建加速系统

高性能计算单元课程项目。单像素成像用序列化的空间编码测量替代逐像素探测，在欠采样时，利用图像梯度的稀疏性约束恢复。项目把 **64×64 与 128×128 灰度和 RGB、每通道 25% Hadamard 测量、每通道 40×35 轮 TV-FISTA** 的重建放在 AX7020 的 PL 上运行，分别用仿真和板端逐项读回检查定点结果。当前项目中的测量来自数字图像的模拟编码，**没有自建真实光学采集链路**。

**English:** An FPGA accelerator for 64×64 and 128×128 grayscale and RGB compressive image reconstruction on the ALINX AX7020. The RGB designs autonomously schedule R, G and B on one fixed-point TV-FISTA core. The archived benchmark runs match the fixed-point reference bit for bit. The latest 128×128 RGB design uses 16 spatial lanes at 140 MHz. Its 4,570,395 core cycles correspond to 32.646 ms per RGB frame, excluding UART. Measurements are generated digitally.

**当前优化版**　[Stage-8 S8V6 源码与复现](stages/stage8_rgb128_40x35/) · [RTL](stages/stage8_rgb128_40x35/rtl/) · [Vivado 工程](stages/stage8_rgb128_40x35/vivado/Stage8_RGB128_40x35.xpr) · [配套 GUI](stages/stage8_rgb128_40x35/host/stage8_gui.py)。在 128×128 RGB 和 40×35 迭代下，16 路空间并行实现每帧 **4,570,395 拍，32.646 ms @ 140 MHz**。这是核心时间，串口仍为 1 Mbps。

**雨雾实验平台**　[运行与复现](stages/stage8_weather_lab/) · [示例照片与三种重建对照](stages/stage8_weather_lab/examples/) · [十组结果](stages/stage8_weather_lab/reports/十组结果.csv)。使用 S8V6 定点软件模型，对同一批 100 张 FBK 实验室照片模拟十档雨雾。另附 144 张 RHC 室内示例，独立于检测统计。

**早期板级基线**　[Stage-8 v1.2](stages/stage8_rgb128_autonomous_v1_2_bram) 在 AX7020 上完成 128×128 彩色自主重建。合成样例的 49,152 个颜色分量全部匹配定点黄金值。[四模式 GUI](stages/four_mode_fpga_gui_v1_1/README.md) · [复现实验](docs/stage7-8.md) · [实板记录](results/stage8/rgb8_20261210_170343/board_report.json)

## 系统架构与算法

```text
图像 → PC 生成测量（或导入兼容测量）→ UART LOAD/START
    → FPGA PL：测量缓冲 → FISTA 外循环 → TV Prox 内循环
    → UART READ → Python CLI / GUI → 图像、周期数、黄金比对
```

- 将 64×64 图像按行展开为 4096 点，`W = H₄₀₉₆ / 64`（Sylvester 自然序）；`M` 按冻结的 low-sequency 掩码选 1024 点，`A = MW`，输入为 `y = Ax`。RTL 复用 4096 点 FWHT 计算正变换与伴随变换，之后算术右移 6 位。
- 128×128 版本使用 16,384 点 FWHT，每通道选择 4,096 个系数，归一化改为算术右移 7 位。硬件与软件均按自然索引升序装载测量。
- 重建目标为 `minₓ ½ ‖Ax − y‖₂² + λ TV(x)`。FISTA 每轮先计算数据一致性梯度 `Aᵀ(Az − y)`，再做各向同性 TV 近端更新和 Nesterov 动量更新；外迭代 40 次，每次 TV 对偶更新 35 次。
- 图像与对偶变量为 signed Q5.11，测量与 FWHT 工作值为 signed S32.F11。早期硬件 `λ = 20/2048`。S8V6 前 10 轮使用 `8/2048`，后 30 轮使用 `5/2048`，并增加末次数据一致性校正。固定掩码、动量 ROM、输入及对应黄金向量随各阶段保留，不能混用不同阶段的数值契约。
- **平台：** ALINX AX7020 / `xc7z020clg400-2`，早期 PL 核心 50 MHz，S8V6 通过 MMCM 由 50 MHz 产生 140 MHz。UART 1 Mbps、8N1，不依赖 PS/DDR。**工具：** Vivado 2019.2、XSim，Python；GUI 使用 Tkinter 或 PySide6，串口使用 pyserial。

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
| [7A](stages/stage7a_128_reference) | 128×128 软件定点参考、低序掩码和灰度/RGB 黄金向量生成。 |
| [7B](stages/stage7b_fwht128) / [7C](stages/stage7c_dc128) | 16,384 点 FWHT、初始反投影与数据一致性，独立 XSim 通过。 |
| [7D](stages/stage7d_tvprox128) / [7E](stages/stage7e_fista128) | TV Prox 单步、35 步与 TV-FISTA 单轮集成仿真通过。完整 40 轮见 7F 板测。 |
| [7F](stages/stage7f_gray128_uart) / [灰度 GUI](stages/Stage7F_128x128_GUI) | SP7F 灰度板级工程，三组 128×128 输入逐项匹配，连续复用通过。 |
| [8 v1.2](stages/stage8_rgb128_autonomous_v1_2_bram) | RGB8 单核自主调度、存储优化、串口仿真、实现及 128×128 彩色实板对拍通过。 |
| [8 S8V6](stages/stage8_rgb128_40x35/) | 16 路并行、流式 FWHT、TV 投影流水线、时钟门控。完成 125 帧 RTL 回归及布局布线，另有两份 S8V6 串口记录的离线复核。 |
| [四模式 GUI v1.1](stages/four_mode_fpga_gui_v1_1) | 四套固件统一入口，支持 JTAG 编程与 UART 读回。四种协议有离线测试，RGB128 有实板导出。 |

64×64 核心 RTL 以 `tv_fista_top_q11` 为顶层，调度 `data_consistency_fista_q11` 和 `tv_prox64_bram_q11`；前者调用 `fwht_q11_stage2` / `fwht_inplace`，后者调用 `tv_dual_project_q11` 并使用单双端口 BRAM。Stage-5B 的 `stage5b_uart_fista_top` 外包 UART RX/TX、FIFO、分包、CRC 与事务控制。各阶段独立构建，不要把同名 RTL 加入同一个工程。另见 [复现指南](docs/reproduce.md) 和 [早期原型](history/README.md)。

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

### Stage-7F 与 Stage-8 v1.2 的 128×128 实板结果

| 固件与输入 | 输出分量匹配数 | 核心周期 | 50 MHz 换算（秒） |
| --- | ---: | ---: | ---: |
| SP7F · cat | 16,384/16,384 | 958,691,021 | 19.1738 |
| SP7F · rocket | 16,384/16,384 | 737,452,887 | 14.7491 |
| SP7F · 合成图 R | 16,384/16,384 | 625,261,483 | 12.5052 |
| RGB8 · 合成彩图 | 49,152/49,152 | 1,796,251,151 | 35.9250 |

| 128×128 合成输入 | AX7020 实板回读 |
| :---: | :---: |
| ![输入](stages/stage8_rgb128_autonomous_v1_2_bram/data/rgb128_reference/input_128_rgb.png) | ![三通道 FPGA 输出](results/stage8/rgb8_20261210_170343/fpga_rgb128.png) |

RGB8 接收 198 个输入包、一次 START，由 PL 用一套 TV-FISTA 核心顺序重建 R、G、B，最后读回 384 包。此样例实测主机会话为 38.396 秒。v1.2 通过调整 `x_mem` 读地址和拆分 RGB 输出缓存解决了早期版本的布局问题。布局后使用 13,804 LUT、2,019 FF、136/140 BRAM Tile 和 4 DSP。50 MHz 布线后 WNS +5.727 ns、WHS +0.066 ns。I/O 延时约束和 RAM 控制告警见[实现与验证说明](docs/stage7-8.md)。

在仓库根目录运行 `python scripts/verify_stage78_results.py`，无需开发板即可复核存档。输入由数字图像生成，合成彩图从 64×64 样例缩放，不能据此推断真实场景分辨率或一般画质。

### Stage-8 S8V6 的 128×128 RGB 加速实现

RGB 三通道顺序复用 16 路并行阵列。每帧在 PL 上完成 249 次 16,384 点 FWHT 和 68,812,800 次二维投影。[逐轮记录](stages/stage8_rgb128_40x35/reports/verification/iterations.csv) 对应 120 轮外迭代。[布线后结果](stages/stage8_rgb128_40x35/docs/实现与时序.md) 为 39,584 LUT、59,563 FF、120.5 BRAM Tile、160 DSP，WNS +0.373 ns、WHS +0.024 ns。

- [RTL 仿真](stages/stage8_rgb128_40x35/reports/) 的 25 帧回归及 100 帧留出集共 6,144,000 个 Q11 分量，全部与本版定点结果匹配。
- [两次 GUI 导出的串口记录](stages/stage8_rgb128_40x35/reports/uart/) 都报告 4,570,395 拍，合计 98,304 个分量经离线复算全部匹配。每次会话分别为 0.986772 s 和 0.770443 s。记录未包含同次 JTAG 下载及位流散列，无法确认当时加载的具体文件。
- S8V6 和 v1.2 保留相同的采样率和迭代次数。正则系数、限幅和末次校正有所不同，请分别使用对应的参考算法和上位机。[架构与计算口径](stages/stage8_rgb128_40x35/docs/计算与计数口径.md) · [画质与验证范围](stages/stage8_rgb128_40x35/docs/画质与验证范围.md)

## GUI 与复现

**S8V6** 使用[专用上位机](stages/stage8_rgb128_40x35/host/stage8_gui.py) 和 [40×35 构建说明](stages/stage8_rgb128_40x35/docs/复现与测试.md)。源码版需在本地生成并校验位流。早期四种固件使用[四模式上位机](stages/four_mode_fpga_gui_v1_1/README.md)。支持两种分辨率、原生灰度与 RGB、导入测量、直接反投影预览和板端结果保存。四个模式对应四套独立固件。仓库提供 Vivado 源工程和原固件哈希，上板前需构建并选择对应的 `.bit`。

```powershell
Set-Location stages/four_mode_fpga_gui_v1_1
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python four_mode_gui.py
```

![四模式上位机，合成图离线预览，未连接 FPGA](results/stage8/gui/four_mode_preview.png)

### 历史 GUI 入口

以下命令均从仓库根目录开始。需要在 64×64 图形界面中生成软件黄金时可用 Stage-6B 双模式 GUI。选择灰度或 RGB，打开本机图片或导入兼容的 Q11 测量数据，先生成 PC 黄金，再选择串口运行 FPGA。须烧录 **方案 B RGBB v1**，不能使用旧 Stage-5B 固件。灰度模式把同一向量复制三次，底层仍执行三次重建。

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

从 Vivado 重建 RTL、切换 Testbench、生成 bitstream、运行板端 CLI，以及 Stage-0/6A 软件实验，请见 [完整复现指南](docs/reproduce.md)。128×128 版的脚本、Testbench 调整和验证范围见 [Stage-7/8 指南](docs/stage7-8.md)。原始图像由依赖包在本地恢复，详见 [数据来源及许可](docs/data-and-licenses.md)。

## 限制与路线

- 已支持 64×64 与 128×128 灰度及 RGB、固定掩码和每通道 25% 采样。后续可对 S8V6 补做具备 JTAG 下载凭据的连续多帧验收，复核复位时序与保持余量。尚未完成 RGB 三核心并行方案 C、真实光学采集（DMD、光电标定、差分测量），也没有第三方真实光学数据通过独立验证的结论。
- Stage-6A 的归档仅说明四张基准图上的软件趋势；后续用留出图像及真实测量验证泛化，再评估 RTL 的参数可配置化。改变 λ 会影响对偶更新中的常数关系，不能只替换一个数就沿用现有 PASS 结论。
- 不提供 CPU 对照加速比；不把软件 PSNR/SSIM、模拟测量或离线 GUI 自检当作上板性能或光学验证。
