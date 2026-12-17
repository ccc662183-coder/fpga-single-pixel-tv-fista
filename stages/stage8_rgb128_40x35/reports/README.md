# 验证记录索引

这里保留本次 **S8V6 40×35** 的实际构建报告摘录、功能仿真日志摘录与数值对照。`parent/` 中的旧版记录用于比较。复核数字可以先运行 `python scripts/verify.py --strict`，独立重跑命令见 [复现说明](../docs/复现与测试.md)。

`.log` 与 `.rpt` 为原始实验的摘录，省略机器名、个人目录、工具编译输出和重复路径。关键计数、告警、结果、原始 CSV 和 JSON 保留。原文件摘要见 [original_reports.sha256](original_reports.sha256)，本仓库的摘要见 [SHA256SUMS.txt](../SHA256SUMS.txt)。校验脚本读取摘录复核数值，不会重新执行历史实验。可复算的 12 份中间向量另有[校验表](vectors.sha256)。

## 先看这些文件

| 想核实的内容 | 直接证据 | 如何读 |
|---|---|---|
| 每帧究竟运行了多少次 | [核心 XSim](verification/xsim_quality.log) 和 [120 行周期表](verification/iterations.csv) | 搜索 `OUTER`、`WORK`、`PROFILE` 和 `PASS`。第 40 轮最后有原变量求值和数据校正，最后一条 OUTER 的时间戳小于总周期 |
| 三个颜色通道是否由 FPGA 自主完成 | [时钟原语与系统集成](verification/xsim_gated.log) | 查 `CLOCK completed`、`CLOCK output`、`starts=1`，比对三个通道的计数和 384 行输出。仿真从收发器字节边界注入 |
| 串口收发、CRC 和回读内容 | [位级完整会话](verification/uart_final.log) 和 [XSim 控制命令](verification/xsim_smoke.log) | 整帧串口仿真用 1 Mbps 8N1 真实收发 RTL 加理想时钟模型。原语级控制测试覆盖复位、错误包、非法模式等情形 |
| 是否能在 XC7Z020 放下并满足时序 | [资源](implementation/utilization.rpt)、[时序](implementation/timing.rpt)、[布线](implementation/route_status.rpt)、[DRC](implementation/drc.rpt) | 看 Routed 状态和 Design Timing Summary。资源以布线后为准，建立、保持和脉宽都要核对 |
| 各算子使用多少硬件 | [层次利用率](implementation/hierarchy.rpt) | `link/core` 为重建核。`dc/hadamard` 为流式 FWHT。`tv` 和 `update_unit` 分别使用 144 和 16 个 DSP。父子层级不要重复求和 |
| 报告是否对应原工程位流 | [构建清单](implementation/manifest.json)、[位流校验值](implementation/original_bit.sha256)、[复建对照](rebuild/comparison.json) | SHA-256 覆盖本次构建输入和实际位流。重新生成的文件头可能因生成时间变化 |
| 逐项匹配与重建画质 | [25 帧](rtl/quality.csv)、[100 帧](div100/quality.csv)、[两版 RTL 对照](parent/recheck100/paired_rtl.csv) | `matched` 与各自的定点参考比较。PSNR 和 SSIM 与原始图像比较。[画质说明](../docs/画质与验证范围.md) 分开列出自然图和人工图 |
| 仅查看结果 | [汇总 JSON](performance.json) 和 [项目首页](../README.md) | `test_psnr_db` 和 `test_ssim` 指六张历史回归图。100 张外部验证图的数据位于 `div100`。`board_tested` 固定为 false |

## 仿真证据

| 测试 | 测试台 | 日志 |
|---|---|---|
| FWHT 蝶形、连续帧、停顿、清除和溢出 | [tb_stream](../sim/tb_stream.sv) | [XSim](verification/xsim_stream.log) |
| 整数平方根、双轴投影、边界、36 级流水 | [tb_project](../sim/tb_project.sv) | [XSim](verification/xsim_project.log) |
| 35 轮 TV，每组更新完整 128×128，λ 分别取 8 和 5 | [tb_tv](../sim/tb_tv.sv) | [XSim](verification/xsim_tv.log) |
| 无损打包、解包和错误拒绝 | [tb_codec](../sim/tb_codec.sv) | [XSim](verification/xsim_codec.log) |
| 整帧 f、x、z 和最终输出 | [tb_engine](../sim/tb_engine.sv) | [C++ 与 NumPy](verification/gold35.log) · [XSim](verification/xsim_quality.log) |
| MMCM、BUFGCE、协议、核心、压缩回读 | [tb_gated](../sim/tb_gated.sv) | [XSim](verification/xsim_gated.log) |
| 1 Mbps 物理收发 RTL | [tb_uart](../sim/tb_uart.sv) | [XSim 控制](verification/xsim_smoke.log) · [Verilator 完整会话](verification/uart_final.log) |
| 25 帧回归、100 帧独立评测 | [Verilator 驱动](../sim/engine_vl.cpp) | [25 帧](verification/rtl.log) · [100 帧](verification/div100_rtl.log) · [独立 NumPy 核验](verification/div100_numpy.log) |
| 从已布线 DCP 导出完整功能网表，校验四引脚控制事务 | [tb_routed](../sim/tb_routed.sv) | [网表 XSim](postroute_functional/xsim.log) · [相同测试台的 RTL 对照](postroute_functional/rtl_control/result.log) · [复验范围](../docs/实现与时序.md) |
| PC 端保存、解码及异常处理 | [主机测试](../tests/test_host.py) · [回放测试](../tests/test_acceptance_inputs.py) | [离线回放](verification/host_offline.log) |

[XSim 顶层](verification/xsim_gated.log) 记录了 523 个响应包，[Verilator 位级整帧](verification/uart_final.log) 记录了 544 个响应包。两套测试台的初始化、诊断和错误注入序列不同。有效图像回读都是 3 × 128 = 384 行。只有位级测试的 `sim_session_ns` 包含完整串行传输。原语级测试通过字节接口减少等待，不能根据它的总仿真时间推断串口吞吐率。

同一帧在不同仿真器或测试台重复运行不重复计入 125 帧。XSim 的 ELAPSED、Verilator 中的 `s_simulator` 是仿真程序耗时。串口日志中的 `sim_session_ns` 是模型内会话时间。重建核心时间采用硬件运行拍数与已满足的频率换算，三者含义不同。

## 工程可复现性

- [RTL 差异表](rtl_changes.csv) 以旧版构建快照和本版构建快照对照。24 份 RTL、1 份 XDC 和 9 份数据表共 34 个文件，只有 3 个 RTL 文件变化。另见 [改动说明](../docs/修改记录.md)。
- [批处理控制台](implementation/console.log) 对应 `q35a`，输入哈希和位流与项目首页一致。[复开 DCP 记录](implementation/audit/console.log) 检查时钟、同步器、引脚、时序及交叉路径。相关的 [检查项](implementation/audit/checks.rpt) 和 [方法学报告](implementation/methodology.rpt) 保留原始提示。
- [独立复建](rebuild/console.log) 对应 `q35b`，只带入所需源文件和脚本。公开仓库只保存位流摘要。[工程模式记录](ide_implementation/console.log) 对应 XPR 副本的 `synth_1` 和 `impl_1`。另有 [XPR 转移与仿真启动记录](verification/ide/run.log)，该短测试只跑至第一轮结束，用于检查相对路径和仿真入口。
- [旧版建模](algorithm/parent.csv) 和 [本版建模](algorithm/direct.csv) 是软件参数对照，分开记录。100 帧对照另有 [原版 RTL 复验](parent/recheck100/rtl.log)、[显示色阶差异](parent/recheck100/display_delta.json) 及 [统计表](algorithm/comparison.json)。
- `reports/rtl/` 只保留四个自有图案的成对 PNG 和未缩放的 RTL 原始字。外部图片不随包提供。脚本按相对路径读取材料。

后续的两份 GUI 串口记录已通过本地定点复算，见[匿名汇总及限制](uart/README.md)。早期报告中的 `board_tested=false` 仍按原始仿真口径保留。如要增加真实板级结果，按 [上板说明](../docs/上板验证.md) 操作，新的原始字和验收记录将保存在 `board_runs/` 的独立目录内。
