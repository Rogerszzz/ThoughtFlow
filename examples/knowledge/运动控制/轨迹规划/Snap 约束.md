---
title: "Snap 约束"
tags: ["轨迹规划"]
---

## 从斜率理解

Snap 描述 Jerk 对时间的变化率。若 Jerk 从 0 线性增加到 J，历时 T，这一段的 Snap 为 J/T。

## 复习与验证

在 [[四阶 S 形轨迹]] 中逐步调整这一约束，观察 [[加速度频谱]] 如何变化。保持其他条件一致，再讨论响应。

## 单位检查

若位移单位为米、时间单位为秒，则 $[j]=\mathrm{m/s^3}$。

$$
\mathrm{Snap}=\frac{\Delta j}{\Delta t}\quad [\mathrm{m/s^4}]
$$

这里假设 Jerk 在这一段内匀速变化。
