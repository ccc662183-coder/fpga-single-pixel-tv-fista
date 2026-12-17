# Stage-8 S8V6 · 128×128 RGB 并行重建

**AX7020 · XC7Z020-CLG400-2 · 25% 测量 · 40 × 35 次迭代 · 16 路空间并行 · 140 MHz · UART 1 Mbps**

[RTL 源码](rtl/) · [Vivado 工程](vivado/Stage8_RGB128_40x35.xpr) · [构建与仿真](docs/复现与测试.md) · [配套上位机](host/stage8_gui.py) · [上板步骤](docs/上板验证.md) · [验证记录](reports/README.md)

S8V6 reconstructs three 128×128 RGB planes on the AX7020 using one 16-lane datapath. At 140 MHz, 4,570,395 core cycles correspond to 32.646 ms per frame, excluding UART and host processing. This source distribution includes the Vivado project, fixed-point references, testbenches and selected verification evidence.

## 一帧如何完成

PC 对每通道生成或导入 4,096 个有符号定点 Hadamard 测量。主机发出一次 START 后，PL 依次重建 R、G、B。三个通道复用同一套 16 路计算阵列，重建过程使用片上存储。每个通道执行 40 轮 FISTA，每轮进行 35 次 TV 对偶更新。每帧共计 68,812,800 次二维投影和 249 次 16,384 点 FWHT。

| 入口 | 作用 |
|---|---|
| [rgb128_top](rtl/rgb128_top.sv) 与 [rgb128_link](rtl/rgb128_link.sv) | 50 MHz 输入、MMCM 和时钟门控、UART 协议与状态 |
| [s8_engine](rtl/s8_engine.sv) | RGB 调度、初始反投影、迭代控制、计数和最后校正 |
| [s8_dc](rtl/s8_dc.sv)、[s8_fwht](rtl/s8_fwht.sv)、[s8_stream](rtl/s8_stream.sv) | 流式 Hadamard 变换和数据一致性 |
| [s8_tv](rtl/s8_tv.sv)、[s8_tv_lane](rtl/s8_tv_lane.sv)、[s8_project](rtl/s8_project.sv) | 邻域访问、行缓冲、双轴投影流水线 |
| [s8_iteration](rtl/s8_iteration.sv) 与 [配置表](experiments/selection.json) | 动量更新、定点参数和末次旁路 |
| [NumPy](experiments/oracle.py)、[C++](experiments/sweep.cpp) 与 [测试台](sim/) | 定点对拍、逐轮校验与异常测试 |

[计算量和周期推导](docs/计算与计数口径.md) · [与 S8V5 的差异及源码发布调整](docs/修改记录.md) · [画质与验证范围](docs/画质与验证范围.md)

## 如何复现

在仓库根目录启动 PowerShell，使用 Python 3.13。第一条校验命令仅使用标准库，不会下载固件或访问串口。

```powershell
Set-Location stages/stage8_rgb128_40x35
python scripts/verify.py --strict
python -m pip install -r requirements.txt
python tests/test_host.py --tk
python scripts/board_check.py --preflight
```

直接打开 [XPR](vivado/Stage8_RGB128_40x35.xpr) 可查看工程，默认仿真使用 [内置测量](data/packed_rgb128_meas_12288.mem) 和 [Q11 黄金输出](data/quality.mem)。如需另建工程、验证投影流水线或生成位流，可分别运行下列 Vivado 2019.2 命令。复跑时请改用新的构建标签。

```powershell
python scripts/project.py --tag local_ide --check
python scripts/sim.py project --tag projection
python scripts/rebuild.py --tag reproduce35 --audit
python scripts/compare_build.py build/reproduce35 --require-identical
python scripts/prepare_bit.py reproduce35
```

仓库不分发 `.bit` 或 `.dcp`。最后一条命令核对本地构建与原始配置数据，成功后在 `bitstreams/` 生成经过校验的位流副本。核验不一致时停止，不会覆盖已有文件或自动下载到 FPGA。双击 [启动重建.bat](启动重建.bat) 可打开 S8V6 专用 GUI。串口为 1,000,000 bit/s、8N1，详见[接线与验收](docs/上板验证.md)。

## 性能与证据

| 测试 | 结果 | 证据 |
|---|---|---|
| 整帧 RTL | 每通道 1,523,465 拍，RGB 共 **4,570,395 拍** | [逐轮记录](reports/verification/iterations.csv) · [门控顶层](reports/verification/xsim_gated.log) |
| 核心时间 | **32.646 ms**，由周期数除以 140 MHz，不含传输与主机 | [计数口径](docs/计算与计数口径.md) |
| RTL 数值回归 | 25 帧加 100 帧，共 **6,144,000 / 6,144,000** 个 Q11 分量匹配 | [25 帧](reports/rtl/verification.csv) · [100 帧](reports/div100/verification.csv) |
| 布线后检查 | 39,584 LUT、59,563 FF、120.5 BRAM Tile、160 DSP，WNS +0.373 ns、WHS +0.024 ns | [时序、资源与告警](docs/实现与时序.md) |
| 后续 UART 记录 | 两次各 49,152 个分量经离线复算全部匹配，报告均为 4,570,395 拍 | [匿名汇总与来源限制](reports/uart/README.md) |

| 合成输入 | 同一输入的 RTL 输出 |
|:---:|:---:|
| ![合成样例](reports/rtl/synthetic_input.png) | ![仿真结果](reports/rtl/synthetic_rtl.png) |

原报告的 `board_tested=false` 指生成报告时的 RTL 评测。后续两次记录由 GUI 导出，未记录同次 JTAG 下载和位流哈希，不能据此确认板上配置文件与归档位流逐字节相同。两组测试均使用数字测量。真实光学采集和板级功耗尚未验证。

工程使用配套的正则系数、限幅和末次校正。早期 [Stage-8 v1.2](../stage8_rgb128_autonomous_v1_2_bram/) 的数值流程及主机不同，分别使用各自的黄金向量。
