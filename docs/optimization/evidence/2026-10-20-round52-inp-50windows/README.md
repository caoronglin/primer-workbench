# 第 52 轮长序列交互实验：80 窗口，不等于标准 INP

> 日期：2026-10-20
> 状态：两场景实验已运行；自定义统计已复算；标准 INP 尚未采集
> 基线：`52cc21f`；运行时前端尚未重新 build/sync，因此测的是已有静态资源，不是本轮键盘/焦点修复后的构建

## 口径纠正（必读）

本轮早期沿用第 51 轮「≥50 交互且 ≥50 窗口即可宣称 INP」的假设，并一度产生 `constitutes_inp=true`。现撤回该判定。

[官方 INP 定义](https://web.dev/articles/inp)（2026-10-20 核实）是对页面交互取最长延迟，并每 50 次交互剔除一个最高值；**不存在至少 50 个 4 秒窗口的标准要求**。少于 50 次交互通常取最大值，仍可有 INP。4 秒空闲分组与窗口最大值 P98 是此前脚本的自定义实验口径，不是官方 INP 算法。

本目录保留原始 observer/rounds，原始运行日志无损归档为 [run.log.gz](raw/run.log.gz)；日志中的 `true` 是当时错误分析器的历史输出，不能作为结论。已修正 [分析器](analyze_inp.py)并重新生成 [result.json](result.json)，所有 `constitutes_inp=false`；另用 `custom_sampling_gate_met` 表示是否满足本项目原先的自定义样本门槛。

## 实际运行结果

| 场景 | 有效轮 | 观察到的交互 ID | 自定义窗口 | 窗口值 P50/P95/P98 | 观察 ID 公式估计 | longtask |
|---|---:|---:|---:|---|---:|---:|
| 正常 | 80/80 | 153 | 80 | 32 / 48 / 56 ms（P98 rank 79/80；max 64） | 48 ms | 1 |
| CPU 4×、RTT 50 ms、10 Mbps | 80/80 | 155 | 80 | 112 / 200 / 224 ms（P98 rank 79/80；max 232） | 208 ms | 65 |

每轮由 trusted CDP 输入驱动；`--block-size 1 --block-gap-s 5` 在轮间故意空闲。每场景实际 55 个类型筛选轮、20 个选择器轮（10 次分别用于窗口/页大小）、5 个缩放轮，共 80 轮。正常/限速交互阶段分别 461.6/469.9 秒。均无中途异常，清理日志显示会话与后端已停止。

局限：`durationThreshold=16` 不报告更快交互，不能把观察到的 ID 数当完整页面交互总数；自定义公式估计不是直接采集的 web-vitals 指标。本轮只有每档一次会话，不代表用户分布或跨会话 P75。截图及真实 B73 数据指纹见 [raw/env.json](raw/env.json)、[raw/dataset.json](raw/dataset.json)。

## 复算（不启动浏览器，不覆盖原始输入）

在本目录运行：

```bash
../../../../.venv/bin/python -m unittest test_analyze_inp.py
../../../../.venv/bin/python analyze_inp.py \
  --entries raw/stage3-entries.json --entries raw/stage4-entries.json \
  --entries raw/stage4a-probe-normal.json --entries raw/stage4b-probe-throttled.json \
  --env raw/env.json --out result.json
```

本轮上述命令 exit 0；统计单测 3 passed（含 80 窗口不能认证 INP、空样本、50 次剔除边界）。[原运行脚本](run_inp_50windows.sh)依赖本机绝对路径；不要在本目录重跑并覆盖历史 raw。下一次实验应建新目录、固定静态构建指纹，使用官方 `web-vitals.onINP` 或等价验证过的采集器，覆盖完整交互计数及页面隐藏/结束回报，单列自定义窗口 P98。
