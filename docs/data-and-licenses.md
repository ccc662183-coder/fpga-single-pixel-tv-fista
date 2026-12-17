# 数据来源与再分发范围

下表身份不是靠文件名猜测：从 scikit-image 0.26.0 取图，按脚本中的灰度/LANCZOS 顺序变换，与工程内保存的输入图逐像素核对。项目中的固定掩码 Hadamard 系数是**模拟测量**；真实的是 FPGA 板端重建和 UART 读回结果。

| 样本 | 对照来源 | 再分发处理 |
| --- | --- | --- |
| cat64 | `skimage.data.chelsea`；摄影 Stefan van der Walt，上游标注 CC0 | 本地重建原图；保留项目的板端输出图。 |
| moon | `skimage.data.moon`；上游样例说明未单独标注明确许可来源 | 不随仓库分发素材 PNG/PGM；示例由本地安装的 scikit-image 获取。保留数值回归/验证必要向量，含可渲染的板端输出；不要默认适用于公开再发布。 |
| rocket | `skimage.data.rocket`，SpaceX Photos，Flickr 图像编号 `16511594820`（DSCOVR 发射）；上游标注 public domain | 本地重建原图；保留项目的板端输出图。 |
| text | `skimage.data.text`，维基媒体 `File:Corner.png`；上游标注 public domain | 本地重建原图；保留项目的板端输出图。 |

来源：scikit-image 的 [`data` API 文档](https://scikit-image.org/docs/0.26.x/api/skimage.data.html)。该项目没有授予第三方素材的独立许可。单独的公开光学数据交付包、论文/手册、往年课程材料、原报告/课件及个人输入图片均未纳入；课程代码也未擅自添加开源许可证。公开发布时仍需复核课程规定及向量、衍生图像和代码的再分发权。

冻结的 `.mem`、`.hex`、少量 `.bin` 是可复现实验所需的数值夹具，不代表对原始照片或其他第三方素材另行授权。

Stage-6B 新公开的彩色图像均来自 [项目内程序生成的合成样例](../stages/stage6b_rgb_project/scripts/create_synthetic_rgb_demo.py)。人物照片、用户自选图片、可还原这些图像的黄金/读回向量和绝对路径不随库分发，仅保留脱敏板测统计。历史灰度 `moon` 夹具的再分发状态仍待核实；本次没有改写已发布历史。

Stage-7/8 沿用相同来源。已逐像素核对四模式测试中的两个灰度输入，均来自 `chelsea` 的 64×64 灰度图，128 模式由软件缩放。RGB 测试图为上述程序合成场景的 128×128 缩放版。保留 cat、rocket、合成场景的回归向量和选定 FPGA 输出。Stage-7A 和 Stage-7F GUI 的四张灰度预设由 `scripts/prepare_test_images.py` 本地恢复，新阶段只收录 moon 的标量指标。两次自选图 GUI 记录仅保留脱敏统计，图像、向量、个人文件名、图像哈希和本地路径未加入。

## Stage-8 S8V6 源码版

[内置测试图](../stages/stage8_rgb128_40x35/data/rgb128_reference/input_128_rgb.png) 与早期 v1.2 的仓库合成输入逐字节一致。保留 synthetic、waves、tiles、shapes 四种项目图案的 RTL 结果。第三方回归原图、DIV2K 压缩包及相应重建图均未分发，外部数据使用范围和来源见 [实验说明](../stages/stage8_rgb128_40x35/docs/画质与验证范围.md)。两组自选图串口记录只保留脱敏标量统计。
