# 128×128 重建与四模式上位机

本页说明 Stage-7 与 Stage-8 v1.2 的 50 MHz 设计。140 MHz 优化版请查看 [S8V6 40×35](../stages/stage8_rgb128_40x35/)，使用其独立上位机和黄金文件。

[回到首页](../README.md) · [Stage-7 板测](../results/stage7/board) · [Stage-8 板测](../results/stage8/rgb8_20261210_170343) · [四模式固件表](../stages/four_mode_fpga_gui_v1_1/README.md)

## 先复核实板结果

在仓库根目录运行下列命令。第一条仅需 Python 3.11+ 标准库，会逐项比较归档读回与黄金值，检查通道顺序、哈希、周期、状态和仿真向量。加上 `--recompute` 后会从样图重算 1 轮和 40 轮的黄金结果。两种用法都不打开串口。

```powershell
python scripts/verify_stage78_results.py
python -m pip install -r requirements-examples.txt
python scripts/prepare_test_images.py
python scripts/verify_stage78_results.py --recompute
```

### SP7F 灰度实板

2026-12-02，AX7020，50 MHz，1 Mbps，4096 个输入测量值，40×35 轮。每组比对的是最终裁剪后的 16 位 Q5.11 读回，PNG 只用于显示。

| 输入 | 核心周期 | 核心秒数 | 实板输出 | 黄金匹配 |
| --- | ---: | ---: | --- | ---: |
| [cat](../results/stage7/board/cat_20261202_161820/board_report.json) | 958,691,021 | 19.1738 | ![cat](../results/stage7/board/cat_20261202_161820/cat_fpga128.png) | 16,384/16,384 |
| [rocket](../results/stage7/board/rocket_20261202_162017/board_report.json) | 737,452,887 | 14.7491 | ![rocket](../results/stage7/board/rocket_20261202_162017/rocket_fpga128.png) | 16,384/16,384 |
| [合成彩图的 R 平面](../results/stage7/board/rgb_r_20261202_162212/board_report.json) | 625,261,483 | 12.5052 | ![R](../results/stage7/board/rgb_r_20261202_162212/rgb_r_fpga128.png) | 16,384/16,384 |

12 月 3 日的[连续复用记录](../results/stage7/board/sequential_reuse_20261203_161804/sequential_reuse_summary.json)在一次串口连接内依次跑了这三组独立输入。各组读回哈希和周期与前一天一致。只有最后一组是合成图的红色平面，三组不能拼成一张彩色图。另有 [Stage-7F GUI 小猫实测](../results/stage7/gui/cat_20261203_145529.json)及[自选灰度图记录](../results/stage7/gui/private_20261203_145734.json)，后者没有黄金比对。

### RGB8 自主调度实板

2026-12-10 的 [Stage-8 v1.2 CLI 记录](../results/stage8/rgb8_20261210_170343/board_report.json)使用项目生成的 64×64 合成场景，经 LANCZOS 缩放至 128×128 再生成测量。每通道独立执行 40×35，完成掩码 `111`，外迭代末索引 39。

| R 周期 | G 周期 | B 周期 | 总核心周期 | 核心时间 | 主机会话 |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 625,261,483 | 588,631,851 | 582,357,817 | 1,796,251,151 | 35.92502302 s | 38.396 s |

[调度器](../stages/stage8_rgb128_autonomous_v1_2_bram/rtl/rgb128_fista_scheduler.v)只在 `RUN_CORE` 且 `core_busy` 有效时累加。总核心时间为三通道忙周期之和除以 50 MHz。主机会话另含装载、状态轮询与读回，不能用单个样本的耗时推断固定帧率。

12 月 14 日的[四模式 GUI 实板导出](../results/stage8/gui/rgb128_20261214_212256.json)使用另一张本地输入，记录 2,760,753,755 周期、55.2150751 s、49,152 个输出分量。该次 `golden_reference_used=false`，27.398 dB 为相对预处理输入的 8 位显示图 PSNR。未公开这张图及向量。记录只覆盖 RGB128 模式，无法据此判断四种固件都经 GUI 自动下载并完成上板。

## 数值与数据通路

[Stage-7A](../stages/stage7a_128_reference/stage7a_fixedpoint.py)用 `(u8 × 2048 + 127) // 255` 量化每个平面。归一化矩阵为 `H₁₆₃₈₄ / 128`，用算术右移 7 位实现。选取低二维 sequency 掩码后，按自然 Sylvester 行主序下的升序索引打包 4096 个 signed S32.F11 测量值。λ 保持 20/2048，动量使用 40 项 Q0.15 ROM，读出时裁剪到 [0, 2048]。

```text
SP7F  → 单通道测量 → tv_fista_top_stage7e → 16,384 个 Q5.11 分量
RGB8  → 三通道测量缓存 → rgb128_fista_scheduler
                        └→ 复位、载入、启动、等待、保存，按 R → G → B 重复
                           └→ 单套 tv_fista_top_stage7e
                              ├→ data_consistency_fista_q11_stage7c → FWHT
                              └→ tv_prox128_bram_q11 → 对偶投影、BRAM
                        └→ R/G/B 分区缓存 → 统一 UART 读回 → PC 合成
```

Stage-7F 原样复用 Stage-7E 的 8 个计算模块。Stage-8 v1.2 调整了其中 `tv_fista_top_stage7e.v` 的存储读取结构。不同阶段要单独建工程，同名模块不能相互替换。软件指标见[参考结果](../results/stage7/reference)，基准是缩放后的输入图像。精确匹配软件定点结果并不意味着精确恢复原场景。

## 从软件到 XSim

在根目录准备好样图后运行以下自检。Stage-7A 的预置 64×64 黄金取自仓库现有的 Stage-0.2 和 Stage-6B 目录。Stage-7B 至 7F 的 RTL 测试向量已经随各工程提供。

```powershell
python stages/stage7a_128_reference/tests/test_stage7a.py
python stages/stage7b_fwht128/scripts/offline_verify.py
python stages/stage7c_dc128/scripts/offline_verify.py
python stages/stage7d_tvprox128/scripts/offline_verify.py
python stages/stage7e_fista128/scripts/offline_verify.py
python -m pip install -r stages/stage7f_gray128_uart/requirements.txt -r stages/stage8_rgb128_autonomous_v1_2_bram/requirements.txt
python stages/stage7f_gray128_uart/scripts/package_qa.py
python stages/stage7f_gray128_uart/scripts/stage7f_rgb_reuse_test.py --self-test
python stages/stage7f_gray128_uart/scripts/stage7f_rgb128_golden_test.py --self-test
python stages/stage8_rgb128_autonomous_v1_2_bram/scripts/rgb128_autonomous_run.py --self-test
```

如需重新生成 7B/7C 的输入，在一次性副本的 `stages/stage7a_128_reference` 中运行下列命令。输出目录需要为空，最后两个脚本会重写 7B、7C 副本的 `data/`。

```powershell
python stage7a_fixedpoint.py --input data/input/cat64.png --output results/cat64_128_gray
python stage7a_fixedpoint.py --input data/input/rocket.png --output results/rocket_128_gray
python stage7a_fixedpoint.py --input data/input/synthetic_rgb64.png --rgb --output results/synthetic_rgb128
python ../stage7b_fwht128/scripts/generate_vectors.py
python ../stage7c_dc128/scripts/generate_vectors.py
```

下表对应 2026-12-15 发布副本在 Vivado 2019.2 的行为仿真。逐项查看 [Stage-7 摘录](../results/stage7/vivado/xsim.txt)和 [Stage-8 摘录](../results/stage8/vivado/xsim.txt)。单轮集成仿真保留 35 次 TV 内迭代。40 轮整机数据来自前述实板记录。

| 项目 | 仿真顶层 | 核对范围 |
| --- | --- | --- |
| 7B | `tb_stage7b_fwht128` | 5 组输入，原始值与归一化值共 163,840 项 |
| 7C | `tb_stage7c_dc128` | 3 组初始反投影和梯度步，共 98,304 项 |
| 7D | `tb_stage7d_tv128` / `tb_stage7d_tv128_full35` | 1 次 TV 更新测三组，35 次测 cat |
| 7E | `tb_stage7e_cat_one` | cat，1×35，16,384 项 |
| 7F | `tb_stage7f_uart128_one` | 串口位流、66 包输入、128 包输出、复位和乱序拒绝 |
| 8 | `tb_rgb128_scheduler_stub` | 简化计算，测地址、调度和计数 |
| 8 | `tb_stage8_rgb128_real_one_iter` | 真实 RTL，三通道各 1×35 |
| 8 | `tb_stage8_rgb128_uart_one_iter` | UART 位流、三通道各 1×35、输入缓冲、逐项输出、错误包与 CLEAR |

Vivado Tcl Console 先 `cd` 到仓库根目录。以下示范 RGB8 串口仿真。替换脚本名为 `create_scheduler_stub_test.tcl` 或 `create_realcore_one_iter.tcl` 即可分别运行其余两项。各脚本使用 `-force` 创建生成目录，请使用可重建的副本。

```tcl
source ./stages/stage8_rgb128_autonomous_v1_2_bram/create_uart_one_iter.tcl
launch_simulation
run all
close_sim
close_project
```

7B 至 7F 在各自目录使用 `create_vivado_project.tcl`。要切换 7D 或 7E 顶层，在 `launch_simulation` 前执行 `set_property top tb_stage7d_tv128_full35 [get_filesets sim_1]` 和 `update_compile_order -fileset sim_1`，按需换成 `tb_stage7e_cat_full40` 等名称。7B 至 7E 仅有模块级时钟约束。

原始 7D、7E、8 的部分日志同时含超时与 PASS，v1.2 的 UART 原始 `simulate.log` 为空。发布副本将四处 Testbench 超长单次延时换成等总时长的短延时循环，分别为 2.5、30、8、12 秒，避免 XSim 在零时刻误触发。保留比较和超时检查，修正一条沿用的旧阶段报错标签。7E 的历史 40 轮仿真不计为本轮通过项。8 的 UART 测试在最后 CLEAR 后核对装载计数和完成位，未再完整发起第二帧。

## Stage-8 存储优化与实现边界

| 版本 | 综合 LUT | 其中 LUT as Memory | BRAM Tile | 结果 |
| --- | ---: | ---: | ---: | --- |
| [v1](../results/stage8/vivado/v1_synthesis.txt) | 24,419 | 17,548 | 136 | 超出 17,400 的 LUT 存储预算 |
| [v1.1](../results/stage8/vivado/v1_1_fifo_synthesis.txt) | 23,657 | 16,972 | 136 | RX FIFO 从 4096 B 缩至 1024 B，仍报 `Place 30-484` |
| [v1.2](../results/stage8/vivado/v1_2_bram_synthesis.txt) | 14,096 | 8,780 | 136 | 合并 x_mem 读地址，结果按 R/G/B 分区，完成实现 |

v1.1 的 17,744 个 LUTRAM/SRL 至少需要 4,436 个可用切片，器件只有 4,350 个。v1.2 把原先映射为 32 块 RAMB36 的结果区改为三组 8 块，省出的 8 块用于 `x_mem`。旧版的不同 RTL 见[历史目录](../history/stage8/README.md)。

[7F](../results/stage7/vivado/stage7f_implementation.txt) 和 [8 v1.2](../results/stage8/vivado/stage8_v1_2_implementation.txt) 的布局报告分别为 12,294 / 13,804 LUT、1,612 / 2,019 FF、101 / 136 BRAM Tile，各用 4 DSP。布线后 WNS 分别为 +5.554 / +5.727 ns，WHS 均为 +0.066 ns，TNS 和 THS 均为 0。完整对照见 [CSV](../results/stage7/resource_timing.csv)。

两份报告均指出 2 个输入和 1 个输出未指定 I/O 延时。写 bitstream 时 DRC 均为 0 错误、29 个警告，含 RAMB36 异步复位控制、PS7 和 DSP 流水线提示。时序结论只覆盖现有约束。下一轮重点检查复位期间 RAM 控制信号、外部接口时序和仅剩 4 块 BRAM Tile 的资源余量。

## 重建并上板

使用 Vivado 2019.2，目标器件 `xc7z020clg400-2`。新会话从仓库根执行以下命令之一，检查顶层、板级 XDC 和默认 40×35 参数后依次综合、实现、检查时序与 DRC、生成 bitstream。用 Hardware Manager 或[四模式 GUI](../stages/four_mode_fpga_gui_v1_1/README.md) 配置对应固件。

```tcl
source ./stages/stage8_rgb128_autonomous_v1_2_bram/create_vivado_project.tcl
# 灰度另开会话
# source ./stages/stage7f_gray128_uart/create_vivado_project.tcl
```

原始 RGB8 实现保存在名为 `vivado_uart_one` 的工程内。已从 XPR 和运行日志确认综合顶层为 `stage8_rgb128_autonomous_top`，加入了 `stage8_ax7020_uart.xdc`，无外迭代参数覆盖。1 轮参数仅在仿真顶层实例化时指定。发布时用专用建工程脚本复现板级源集，避免把仿真工程直接用于上板。

串口为 1 Mbps、8N1。`COM3` 为示例，以下两条分别使用各自固件。SP7F 的 RESET / LOAD / START / STATE / READ 命令为 `48/40/42/44/46`，RGB8 的 CLEAR / LOAD / START / STATUS / READ 为 `58/50/52/54/56`，均为十六进制。通过 `5A → 5B` 查询固件能力后再传输。RGB8 每通道 65 包各 63 个测量值，尾包 1 个值，共 198 包。只发一次 START，读回 384 包，每包 128 个 16 位分量。

```powershell
python stages/stage7f_gray128_uart/scripts/stage7f_board_run.py --port COM3 --dataset cat
python stages/stage8_rgb128_autonomous_v1_2_bram/scripts/rgb128_autonomous_run.py --port COM3 --timeout 300
```

Stage-7F 的 `stage7f_rgb128_golden_test.py` 另提供 PC 分通道调度测试。此次仅复核其离线向量。实际的彩色自主调度记录属于 RGB8。Stage-8 目录中的 `stage5b_reconstruct.py` 和 `stage5a_link_test.py` 为通信依赖，使用上方 RGB8 入口运行。

本次整理未改动原工程、发布 RTL 或 XDC。Tcl 只在注释或状态提示处去掉本机路径和过期说明。软件补齐 matplotlib 依赖，复用已有黄金路径，修正 7F 静态检查中的本机目录、7A 的软件报告提示及 GUI 的固件缺失提示。归档实验保留原始指标，脱敏后另存。
