# 复现指南

128×128 RGB 优化版 S8V6 使用独立工程。请按 [S8V6 复现与测试](../stages/stage8_rgb128_40x35/docs/复现与测试.md) 操作，首次克隆后可在仓库根运行 `python stages/stage8_rgb128_40x35/scripts/verify.py --strict`。下文保留原有阶段的使用方法。

每个阶段在 `stages/` 下保有原来的内部目录关系。`<checkout>` 表示克隆后的仓库根。原阶段说明中的旧绝对路径已去标识，以本文命令为准；COM 口号按设备管理器实际显示填写。各阶段独立构建。Stage-7/8 发布时对仿真延时和路径的调整见下文。

## 软件与黄金向量

在仓库根目录用 Python 3.11+（本次离线检查用 3.13），建议使用独立虚拟环境：

```powershell
python -m venv .venv
& .\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-examples.txt
python scripts/prepare_test_images.py
python scripts/verify_board_results.py
```

准备示例图后，分别在 `stages/stage0_2_fixedpoint_package` 运行 `python stage0_reference_64.py` 和 `python stage0_2_fixedpoint.py`。后者运行历史向量兼容检查并生成四图定点输出，可能耗时较长。两个参考脚本都会写入阶段输出目录；若需保留仓库内冻结向量，请在一次性工作副本运行，或先备份输出目录。RTL 自带各自的 `.mem` / `.hex`，跑 Vivado 并不依赖图像准备脚本。

## Vivado 2019.2 / XSim

打开 Vivado Tcl Console，以 Stage-4C 为例：

```tcl
cd {<checkout>/stages/stage4c_memory_overlap}
source ./create_vivado_project.tcl
launch_simulation
run all
close_sim
set_property top tb_fista_top_q11_full [get_filesets sim_1]
update_compile_order -fileset sim_1
launch_simulation
run all
```

- 每个硬件阶段的 `create_vivado_project.tcl` 以脚本位置为根，自动加入本阶段的 HDL、XDC 与所需向量，并在该阶段的 `vivado_project/` 下创建工程。脚本含 `-force`，重新执行前请关闭旧工程并确认目标只是可重建的发布副本。
- Stage-3/4A 默认使用 `tb_fista_top_q11_one_iter`。Stage-4B 默认独立对偶投影单测。Stage-4C 默认 TV Prox A/B；Stage-3 到 4C 的完整版仿真均选 `tb_fista_top_q11_full`，并确保执行 `run all`。完整仿真可能较长。
- Stage-5B 项目顶层 `stage5b_uart_fista_top` 默认 40 轮；`tb_stage5b_uart_fista_one_iter` 只用于一轮端到端仿真。若 `$readmemh` 报错，确认 Tcl 通过 `add_files` 加入了正确的 stage-local 向量，且 XSim 工作目录出现对应文件；不要换成其他阶段的同名文件。

## 上板及 GUI

在 Vivado 为 `stages/stage5b_uart_fista` 执行同样的建工程操作；综合 → 实现 → 查看 50 MHz 时序和 DRC → Generate Bitstream → Hardware Manager 将新生成的 `.bit` 下载到 AX7020。不要使用 Stage-5A 的回环固件代替。选择正确串口，关闭其他占用该端口的程序。

```powershell
Set-Location stages/stage5b_uart_fista
python -m pip install pyserial Pillow
python scripts/verify_package.py
# COM3 只是示例，替换为实际端口
python scripts/stage5b_reconstruct.py --port COM3 --dataset cat64
```

在 `stages/stage5d_single_pixel_gui` 安装其 `requirements.txt`，运行 `python scripts/self_test_stage5d.py`（离线），再运行 `python stage5d_gui.py`。首次选择预设后先载入测量，接着测试板级连接，再点击 40 轮 FPGA 重建。预设的 1024 个测量值和 4096 个黄金输出是冻结文件。GUI 自动导出到自己的 `results/`，默认不入 Git。外部测量应为固定掩码/归一化/顺序下的 1024 个 signed S32.F11 值；光学来源需要额外标定与来源核验。

## Stage-6A（仅软件）

准备图像后，进入 `stages/stage6a_quality_opt_package`：

```powershell
python -m pip install -r requirements.txt
python run_stage6a_quality_sweep.py --phase lambda --out local_reports
python run_additional_probes.py
```

第一条实验只扫 λ，`--phase all` 另含迭代数与掩码敏感性。补充探针写入该阶段的本地 `reports/`；归档数据位于仓库顶层 `results/quality/`，不会被这些命令覆盖。保留该阶段工作目录下的冻结 Python 参考和黄金向量，结果不是 RTL 数值变更的验收依据。

## Stage-6B（RGB 与双模式 GUI）

参见[方案 B 技术与验证说明](stage6b-rgb.md)：含 Vivado 工程与三个仿真顶层、RGBB 协议、离线测试、真实上板以及 GUI 输入格式。旧 RGB 入口沿用 Stage-5B 固件，不与 RGBB v1 混用。

## Stage-7/8 与四模式 GUI

[128×128 指南](stage7-8.md)包含软件回归、XSim 顶层、Vivado 建工程、资源与板测证据。[四模式 GUI](../stages/four_mode_fpga_gui_v1_1/README.md)提供固件表与启动方法。保留的 [Stage-7F 灰度 GUI](../stages/Stage7F_128x128_GUI) 需要先从仓库根运行 `python scripts/prepare_test_images.py`，然后进入 GUI 目录安装 `requirements.txt`，运行 `python scripts/self_test_stage7f_gui.py` 与 `python stage7f_gui.py`，搭配 SP7F v1。

## 后续同步

在发布副本中执行 `git status --short` 和 `git pull --ff-only origin main`。按阶段复制筛选后的文件并复测，明确指定 `git add -- <文件或目录>`，用 `git diff --cached --stat` 和 `git diff --cached` 检查清单、路径与敏感信息。确认后用 `git commit -m "Describe the new stage"`、`git push origin main` 提交。若远端分叉，先核对新提交和冲突。
