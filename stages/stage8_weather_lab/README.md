# Stage 8 · 雨雾实验室人员检测

[十组结果](reports/十组结果.csv) · [逐帧明细](reports/千帧明细.csv) · [示例照片](examples/) · [恢复完整实验](#恢复完整实验) · [S8V6 硬件工程](../stage8_rgb128_40x35/)

桌面平台用同一份 25% Hadamard 测量，比较直接反投影、TV-ISTA 和 TV-FISTA 对人员检测的影响。使用 S8V6 的 128 × 128 RGB 定点软件模型与 40 × 35 迭代。四路检测统一采用 YOLOX-S、平滑空场复核与 **0.02** 阈值。整个过程离线运行，无需串口或 FPGA。

![十档实验结果与趋势](docs/levels.png)

## 快速启动

在 Windows x64 上进入本目录，使用 Python 3.13。若只想核对表格与检测记录，第一条命令仅依赖 Python 标准库。

```powershell
python -B code/check_results.py
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -B code/launch.pyw --check
.\.venv\Scripts\python.exe -B code/test_desktop.py 我的导出/界面自检
.\一键启动.bat
```

安装后可直接双击 **一键启动.bat**。以下复现命令中的 `python` 表示同一环境的解释器，请保留断言检查。

- **十组结果**和**逐帧明细**展示 FBK LAB 的 100 张照片在十档模拟雨雾中的实验记录。双击行可查看详情，Ctrl + ↑ / ↓ 切换档位。导出数据将完整两张表写到 `我的导出`。
- **示例照片**内置 144 张 RHC 室内照片，其中 12 张附有十档输入与三种算法的重建。点击缩略图可沿同一场景比较雨雾强度。这些示例与 FBK 统计独立，未用来评估人员检出率。
- 在本地恢复 FBK 照片和图像包后，界面自动增加**图像对比**，支持同步缩放、检测框和逐帧筛选。补齐求解器、空场库和模型后还可复算本帧。筛选仅影响浏览，统计覆盖完整组。

![RHC 室内照片和模拟雨雾重建](docs/gallery.png)

上图使用 Pardamean 等人的 RHC v1，照片经缩放、雨雾模拟及定点重建。[来源、署名与 CC BY 4.0 许可](examples/README.md)

## 主要发现

固定机位的同一批 100 张照片在 10 档数字雨雾下重复测量，各档包含 50 张有人和 50 张无人照片。**下表各行统计 500 次有人工况和 500 次无人工况。** 同一来源录像、同一照片不同档位的重复观察存在相关性。只描述这个实验，不能按 1,000 张独立照片解释。

| 平滑空场复核 | 检出 / 有人 | 漏报 | 误报 / 无人 | 检出率 | 误报率 | 准确率 |
|---|---:|---:|---:|---:|---:|---:|
| 测量前输入参考 | 494/500 | 6 | 0/500 | 98.8% | 0% | 99.4% |
| 反投影 | 71/500 | 429 | 0/500 | 14.2% | 0% | 57.1% |
| TV-ISTA | 467/500 | 33 | 0/500 | 93.4% | 0% | 96.7% |
| TV-FISTA | 480/500 | 20 | 0/500 | 96.0% | 0% | 98.0% |

推荐设置下，TV-FISTA 的检出数在 7 档高于 TV-ISTA，W07、W08、W10 持平。相对 TV-ISTA 多检出 13 次，涉及 5 张不同的有人照片。50 张有人原图中，TV-FISTA 有 47 张在十档都检出，TV-ISTA 为 44 张，反投影为 4 张。三种方法的空场误报持平。

空场零误报仅表示本批照片中未发生误报，不能保证其他环境中的表现。

## 数据和方法

1. 从本机 [FBK TeV LAB](https://tev.fbk.eu/resources/hallwaylab) 的录像档案按房间人数、时间和机位取样。先划分无人、单人、多人连续区间，避开边界 1.1 秒和距旧样本小于 0.21 秒的时刻。对候选时间序列等分取中点并轮换机位。50 张无人、30 张单人、20 张多人，四个机位各 25 张，每个时刻只保留一个机位。最近帧匹配偏差最大 33.34 ms。100 张均未出现在旧平台的照片清单中，未据本批检测输赢增删。标签源于房间人数，阳性表示该帧发出报警，未要求框与真实人体位置重叠。房间内有遮挡等可能性，结论仅限房间级有无人判断。
2. 每张原图全幅缩放至 128×128 RGB。模拟平均透射率依次为 97%、94%、88%、82%、76%、70%、64%、58%、52%、46%，绘制雨丝数从 5 增加到 81。按照片编号固定随机场，用同一组雨丝轨迹逐档增加数量。对轻微高斯模糊的图像应用空间变化的透射率，雾幕亮度 240，再将半透明雨丝叠加到图像。具体参数见 [工况表](reports/工况设置.csv) 和 [生成程序](code/weather.py)。这是数字退化模拟。没有经实测标定雨量、能见度、光学散射或真实相机响应。
3. 复用原 S8V6 Q11 定点软件模型。每通道 4,096 个 Hadamard 测量，测量率 25%。同帧三种重建共用同一份只读测量数组，反投影采用补零，TV-ISTA 关闭动量，TV-FISTA 使用原动量表。两种迭代方法均为 40×35。PSNR、SSIM 以施加雨雾后的输入为参考，分数不表示去雾水平。没有重新执行 FPGA 上板或 RTL 仿真。
4. 复用 [OpenCV Zoo YOLOX-S](https://github.com/opencv/opencv_zoo/tree/main/models/object_detection_yolox) 和原 stretch_small 预处理，人员候选底线 0.01、NMS 0.50。每机位另用 15 张旧空场图，对各方法分别重建清晰参考，再按名义透射率匹配亮度。平滑复核在 5×5 平滑、全局色差校正后检查局部变化。各参考之间取最小的通道最大绝对残差，超过 12 且 3×3 中至少 5 点变化才计入。框内变化点至少 24 且占比至少 20% 才保留。四路规则一致，检测过程不读取真值。空场可能晚于被测帧，属于离线标定。平滑只用于复核，不修改重建值。
5. 阈值搜索使用原平台另 384 张照片的清晰、均匀雾幕两条件及原空场复核得分，各方法各条件误报率不超过 2% 时取平均平衡准确率最高者。初始范围 0.05 至 0.60，初查后扩到 0.01 至 0.60，步长 0.01，得 0.02。平滑复核作为默认设置是在比较本批结果后确定，属于探索性实验。严格外推还需要新录像和独立场地验证。仅供研究教学，不用于现场安全联锁。

## 数据文件

[十组结果](reports/十组结果.csv) · [逐帧得分](reports/千帧明细.csv) · [同帧配对](reports/同帧配对.csv) · [跨工况描述统计](reports/跨工况描述统计.csv) · [取样记录](reports/取样记录.csv)


`reports/config.json` 控制本实验。`reports/protocol.json` 是早期基线的预处理与资源校验记录，其中 0.24 为旧阈值。雨雾实验的统计、界面、导出与逐帧重算均取 `config.json` 的 0.02。`本机数据/W*.json` 保留每路原始候选、平滑复核结果与哈希，省略了不参与本次评估的旧复核字段。`code/select_frames.py` 记录原抽样逻辑，需要早期平台索引。恢复这批固定样本直接使用下面的清单即可。

## 恢复完整实验

[FBK TeV · LAB](https://tev.fbk.eu/resources/hallwaylab) 限研究或学术用途。仓库保留采样清单、像素摘要和计算记录。请从原作者页面取得 LAB 数据，不要把恢复出的照片、含人物界面截图、缓存和模型提交到公开仓库。

引用 H. Tao, S. Messelodi, O. Lanz. *Dynamic task decomposition for decentralized object tracking in complex scenes*. Computer Vision and Image Understanding, 134, 89–104, 2015.

### 已有本地完整推荐版

从一个尚未安装私有素材的副本运行。根据 [SHA-256 清单](local-assets.sha256) 检查并复制 173 项资源，包括受信任的原版 DLL、ONNX 权重和本地图片。遇到已存在但不匹配的文件会停止。

```powershell
python -B code/prepare_local.py --from-platform "D:\本地实验\Stage8_雨雾实验室十组对比"
python -B code/library.py
python -B code/test_desktop.py 我的导出/完整自检 --replay
```

### 从来源档案复建

1. 取得 `lab_complete.zip`。恢复工具验证整个档案及单张文件，仅从中读取清单指定的 100 张输入和 60 张空场照片。重新缩放后核对像素。
2. 使用 64 位 MinGW-w64 g++ 编译定点求解器。`engine.py` 将 TV-FISTA 输出与 `assets/quality.mem` 逐值比较。只查看照片和统计无需编译。
3. 从 [OpenCV Zoo](https://github.com/opencv/opencv_zoo/tree/main/models/object_detection_yolox) 取得 `object_detection_yolox_2022nov.onnx` 模型本体，保存为 `assets/yolox.onnx`。检测器会检查 [SHA-256](local-assets.sha256)。详见[模型许可](assets/model-license.txt)。
4. 在本目录按下列顺序执行，将第一行换成实际档案路径。全量重建较耗时，`计算缓存` 可续算，`复建数据` 应使用新目录。只有比对通过才导入本地图像，保留仓库原有的逐帧记录。

```powershell
python -B code/prepare_local.py --lab "D:\数据\lab_complete.zip"
g++ -O3 -std=c++14 -shared -static -o assets/sweep.dll code/sweep.cpp
python -B code/engine.py
python -B code/calibrate_weather.py
python -B code/run_weather.py 计算缓存 6
python -B code/evaluation.py 计算缓存 复建数据
python -B code/library.py --compare 复建数据
if ($LASTEXITCODE -ne 0) { throw "复建结果与存档不一致" }
Copy-Item -Path "复建数据/W*.zip" -Destination "本机数据"
python -B code/library.py
python -B code/test_desktop.py 我的导出/完整自检 --replay
```

`library.py` 在完整模式检查 1,000 份测量、4,000 张图与复核判定。`--replay` 抽查 W01/F001、W06/F008、W10/F065，逐帧重算并核对。公开模式只校验记录，界面自检另检查所有示例图的加载和两份导出表的字节一致性。导出目录、模型、动态库、标定图及实验图像缓存均已加入忽略规则。
