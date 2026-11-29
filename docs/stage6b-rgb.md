# Stage-6B：RGB 自主调度、上板与双模式 GUI

## 数据和硬件

64×64 RGB 拆成三个图像平面。每通道执行相同的 Sylvester FWHT、算术右移 6 位、冻结低序掩码抽取，共 1024 个 signed S32.F11 测量值；40 次 FISTA 外迭代、35 次 TV 内迭代、λ = 20/2048。PC 将 FPGA 的三组 Q5.11 输出合成 RGB，并用独立 PC 定点黄金向量验证。PSNR / SSIM 按具体输入计算，与位精确匹配是不同指标。

- [旧 RGB 软件工程](../stages/stage6b_rgb_project)：PC 通过旧 Stage-5B UART 逐通道发起三次灰度重建。
- [方案 B 工程](../stages/stage6b_rgb_hw_scheme_b)：`stage6b_rgb_autonomous_top` 接收 RGBB 帧；`rgb_fista_scheduler` 使用 3072×32 输入缓存和 12288×16 输出缓存，按 R/G/B 排列。单次 RGB START 之后，PL 依次将一个通道输入送入同一套 TV-FISTA 核心、等待完成、复制结果、复位核心，再切换通道。三通道结束后可统一回读；没有三核并行，核心时间不含串口传输和主机等待。

## RGBB v1 协议

AX7020 PL UART：1 Mbps、8N1；帧沿用 `A5 5A | 01 | TYPE | SEQ16 | LEN16 | PAYLOAD | CRC16`，多字节字段小端，沿用 CRC-16/CCITT-FALSE。客户端先查旧 STATUS（0x10/0x11）再验证 RGBB 能力；旧 Stage-5B 固件不会通过能力检查。

| 请求 / 响应 | 内容 |
| --- | --- |
| `5A / 5B` CAPS | 返回 RGBB v1、3 通道、每通道 1024 测量和 4096 像素。 |
| `58 / 59` CLEAR | 软清状态，为新任务准备。 |
| `50 / 51` LOAD | 通道、包序、至多 63 个小端 32 位词；每通道 17 包，合计 51 包；应答回报累计数。 |
| `52 / 53` START | 三组数据全部载入后只发一次。 |
| `54 / 55` STATE | 22 字节，包含状态/错误、通道、已加载数、完成位图、当前外迭代索引、总周期和各通道周期。 |
| `56 / 57` READ | 通道、包序；一包回 128 个小端 16 位像素，共 96 包。 |

## Vivado 与上板

在 Vivado 2019.2 Tcl Console，切到 `stages/stage6b_rgb_hw_scheme_b`，运行 `source create_vivado_project.tcl`。器件为 `xc7z020clg400-2`，XDC 为经过验证的 `constraints/stage5b_ax7020_50m_uart.xdc`，核心约束 20 ns（50 MHz）。各仿真选择对应 top、`launch_simulation`、`run all`：

| 仿真顶层 | 目的 |
| --- | --- |
| `tb_rgb_scheduler_stub` | 先单独 `source create_scheduler_testbench.tcl`，验证调度控制；不测试真实 TV-FISTA 运算。 |
| `tb_rgb_scheduler_real_one_iter` | 主工程默认仿真顶层，真实 Stage-4C 计算核心，逐通道 1 外迭代 × 35 内迭代。 |
| `tb_stage6b_rgb_uart_one_iter` | 主工程改用此顶层；1×35/通道，检验 51 包加载、3072 个输入词、96 包回读与 12288 个输出像素，包含错误请求拒绝与软清/重载。 |

关闭旧仿真后再切换顶层。发布 Tcl 显式将 β ROM 和 mask 加入仿真文件集，不改变 RTL/XDC 或板端 40×35 默认参数。生成板测固件应选 `stage6b_rgb_autonomous_top`，完成综合、实现、时序/DRC 检查、Generate Bitstream，再通过 Hardware Manager 下载。不要用一轮仿真参数生成板测固件。

归档 [Vivado 资源报告](../results/stage6b/vivado/stage6b_rgb_autonomous_top_utilization_placed.rpt)是 **Fully Placed**，5,182 LUT / 1,802 FF / 38 BRAM Tile / 4 DSP；[布线后时序](../results/stage6b/vivado/stage6b_rgb_autonomous_top_timing_summary_routed.rpt)为 WNS +7.268 ns、WHS +0.081 ns、TNS/THS 0。[构建指纹](../results/stage6b/vivado/build_provenance.json)记录本地实现产物和 Hardware Manager 引用关系；RGBB 能力响应本身不是 bitstream 哈希证明。二进制固件不入库。

## GUI 使用和测试

在方案 B 目录运行：

```powershell
python -m pip install -r requirements_schemeB_gui.txt
python stage6b_schemeB_gui.py
```

选择 **RGB** 或 **灰度**，打开本地 PNG/JPG 等图像，或导入外部测量。点击「生成测量值与软件黄金参考（PC）」，准备成功后选择正确 COM 口，再点「开始 AX7020 实际重建与黄金比对」。GUI 自动写入该阶段自己的 `results/`，并可回放历史成功记录；可直接选择 [归档合成彩图板测目录](../results/stage6b/scheme_b_synthetic)，不需要开发板。

- **RGB 测量**：一个 1024 行 × 3 列 `r,g,b` 的 CSV（signed int32 十进制，可带表头），或包含 `r_measurements_q11_s32.mem`、`g_measurements_q11_s32.mem`、`b_measurements_q11_s32.mem` 的目录。每个 MEM 为 1024 个八位十六进制补码。
- **灰度测量**：1024 行一列 CSV 或一份同格式 MEM；GUI 会复制同一份测量给 R/G/B。RGBB v1 仍执行三次计算，不是原生单通道。没有原图的外部测量不计算 PSNR/SSIM；向量匹配不证明仪器测量有效。
- **顺序与尺度**：外部向量必须是冻结低序掩码的有效位按升序排列、Sylvester 原始行主序、H/64、S32.F11；实际光学顺序和标定须独立核验。

命令行真实上板（把 COM3 换成实际串口）：

```powershell
python scripts/rgb_hw_run.py --golden ../../results/stage6b/synthetic_golden --port COM3
```

离线运行 `python scripts/preflight.py`、`python scripts/rgb_hw_run.py --self-test` 和 `python scripts/test_dual_input.py`（静态检查、主机模拟、双模式输入回归）。在仓库根安装 `requirements-examples.txt` 后运行 `python scripts/prepare_test_images.py`，再进入旧 RGB 软件工程运行 `python tests/test_stage6b.py` 和 `python tests/test_board_adapter_mock.py`。灰度回归直接复用既有 Stage-0 向量。

## 真实板测记录与边界

| 固件与输入 | 匹配像素 | 周期（50 MHz） | 画质（仅对应输入） |
| --- | ---: | ---: | --- |
| [旧 RGB：合成彩图](../results/stage6b/summaries/legacy_synthetic.json) | 12288/12288 | 520,664,347 | PSNR 36.7492 dB；SSIM 0.97894 |
| [旧 RGB：人物彩照](../results/stage6b/summaries/legacy_portrait.json) | 12288/12288 | 652,741,435 | PSNR 26.4205 dB；SSIM 0.92126 |
| [方案 B：同一合成彩图](../results/stage6b/scheme_b_synthetic/board_report.json) | 12288/12288 | 520,664,347 | 三通道位精确，与该样例独立黄金一致 |
| [方案 B GUI：本地图 RGB](../results/stage6b/summaries/scheme_b_gui_rgb.json) | 12288/12288 | 731,068,047 | 私人输入，仅归档脱敏统计 |
| [方案 B GUI：本地图灰度复制](../results/stage6b/summaries/scheme_b_gui_gray.json) | 12288/12288 | 732,673,677 | 4096 个不同空间像素，RGBB 底层三份对拍 |

合成彩图方案 B 的实板记录为 2026-11-29：R/G/B 各 4096 点精确匹配、完成掩码 `111`，总核心时间 10.41328694 s，单次 RGB START。相同合成图的核心周期与旧顺序程序相同：方案 B 改进的是调度归属与任务管理，不是三倍核心提速。GUI 截图为回放这个历史真实结果，未另行烧录或重跑实物。从仓库根运行 `python scripts/verify_stage6b_results.py` 可离线核对三通道原始读回、哈希、黄金像素和周期。

本次 [Vivado 2019.2 XSim 重跑](../results/stage6b/vivado/release_xsim_pass.txt)的三个顶层均通过，主机离线测试及 GUI 历史回放也通过。UART 仿真是每通道 1 外迭代；40×35 的结果来自归档实板证据。既有 50 MHz 实现报告不是本次重新综合/布线的结果。Stage-6A 的 λ、掩码及迭代搜索仍是纯软件研究。RGB 三核、128×128 和真实光学链路待完成。
