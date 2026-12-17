# 室内照片与三种重建对照

[浏览 144 张照片](rhc/) · [浏览 120 组对照图](pairs/) · [照片索引](index.csv) · [测量和像素哈希](pairs.csv)

素材来自 Bens Pardamean, Hery Harjono Muljo, Faizal Abid, Herman Herman, Albert Susanto, Tjeng Wawan Cenggoro. [RHC (Room Human Counting), v1](https://doi.org/10.17632/vt5c8h6kmh.1), Mendeley Data, 2020。照片依照 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 提供。此处的缩放、数字雨雾、重建和组合显示均由本项目完成，原作者未参与本项目评估。

[照片索引](index.csv) 逐张记录来源路径、标注点数和 RGB 像素摘要。复用本地平台已缩放至 128 × 128 RGB 的室内样本，按整图标注点数分为有人 96 张、无人 48 张。视野可包含房间外人员。该组用于查看不同重建图像，不参与 FBK LAB 的十组检测统计。

从两类照片各按索引顺序等分为六段，取各段中点，共 12 张。每张模拟 W01 至 W10 十档。每张横图从左到右为 **加雨雾后的输入、直接反投影、TV-ISTA、TV-FISTA**。同一行使用同一份 25% 测量，两种迭代方法均为 40 × 35。

| 标注 | 缩放原图 | W06 · 平均透射率 70% |
|---|---|---|
| 有人 | ![R009](rhc/R009.png) | ![R009 四路对照](pairs/R009_W06.png) |
| 无人 | ![R019](rhc/R019.png) | ![R019 四路对照](pairs/R019_W06.png) |

在[平台根目录](../)编译定点求解器后，运行 `python -B code/examples_rhc.py --verify` 可重新计算所有对照并逐像素、逐测量哈希核验。此步骤无需 FBK 档案和 YOLOX 权重。
