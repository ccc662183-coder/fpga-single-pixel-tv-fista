# Stage-8 RGB128 性能与画质验证约定

固定 128×128 RGB，3×4096 个有符号 Q11 测量，来自与上一版相同的低序 Hadamard 掩码和同一归一化、截断、打包顺序。PC 在部署时仅发送测量并接收结果。建模、离线优化和参考校验单列。无真实光学采集。

本轮参考为 16 路、140 MHz、40 轮 FISTA、每轮 6 次 TV 的上一版。每帧 1,006,875 计算周期，包含 RGB 切换与结果写回，不含 UART 和主机步骤。基于相同输入的 Q11 数组比较。

- 历史开发图、合成图和边界样例用于验证各分量、极值、容量和算法变化。不得通过预存重建图、识别特定样本或按测试图改参数来提高得分。
- [DIV2K](https://data.vision.ee.ethz.ch/cvl/DIV2K/) 仅供本地学术研究。取官方 bicubic ×4 的 RGB 文件，经与上位机相同的 Lanczos 缩放到 128×128。001 至 0720 用于开发和训练，0721 至 0800 用于工程取舍。**0801 至 0900 在算法和硬件配置冻结后一次性检验**。归档压缩包完整性校验不构成评测。若后期确实需要修改推理规则，必须明确披露数据接触情况，不重命名留出集。
- 原历史六图 chelsea、motorcycle_left、hubble_deep_field、retina、waves、tiles 为跨版本回归。上次工作已接触这些指标，独立于本轮新留出集报告。留出集的均值不含训练或手绘图。
- 以每张图完整 RGB 的 U8 / 255 与 Q11 / 2048 为准，先计算所有元素的 MSE，再计算 PSNR。SSIM 采用 scikit-image 的 7×7 窗、量程 1、通道平均。逐图计算差值、均值、分位数、退化例数及极值，所有帧等权。对拒绝的帧单独披露，不把溢出输出默认为有效重建。
- 选型优先考虑在相同观测上的画质和实际硬件周期，有效延时使用已通过布线时序的频率换算。可在速度、画质、资源和数值稳定性之间取舍。核心计算全部留在 PL。以完整工程的 RTL 和布局布线验收为交付条件。串口固定 1 Mbps。所有实物声明必须单独依据新位流对应的原始板测记录。

DIV2K 参考文献采用官方页面列出的两篇 2017 年文献。

1. E. Agustsson and R. Timofte. NTIRE 2017 Challenge on Single Image Super-Resolution: Dataset and Study. CVPR Workshops, 2017.
2. R. Timofte et al. NTIRE 2017 Challenge on Single Image Super-Resolution: Methods and Results. CVPR Workshops, 2017.

不分发 DIV2K 原始图片、缩放图或对应的重建图片。保留测评脚本和逐项的数字与摘要。
