# 2026-10-18 B73 注释特性浏览器加载/点击验证 + repeat 轨道缓存调优

> 状态：验证证据；真实 `primer-data` B73 + 隔离后端 + Chromium（HeadlessChrome 154）。
> 环境：AMD EPYC 7763 / Linux 7.0.0-38 / Python 3.14.8 / agent-browser 0.27.0。

## 浏览器链路（primer-design → B73 → chr1:100000 → 提取区域）

| 观察 | 值 |
|---|---|
| 提取序列长度 | 1,001 bp |
| 提取完成（点击→序列就绪） | 707 ms |
| 注释特性元素（`[data-feature-id]`） | **5 个**，等待 3,154 ms 后出现 |
| `features?type=cds&...`（首次） | **3,927 ms** / 403 B |
| 10 kb 上下文窗口 `region` | 19 ms / 10,571 B |
| `feature-types` | 17 ms / 670 B |
| 500 bp 提取 `region` | 691 ms / 1,568 B（浏览器并发下观测；service 层 ~6 ms） |
| `features?...track=repeat`（首次） | **3,831 ms** / 2,371 B |
| 点击首个特性 | 打开详情对话框：`TE / 重复序列 Zm02117_AC177838_1`，窗口相对坐标 `[0, 3,123)`，基因组 `chr1:86,444–98,123`，`Mutator_TIR_transposon`，链 `-`，GFF/GTF 属性可见 |

截图：[design-real-b73-feature-interaction.png](../2026-10-18-browser-10k-library/design-real-b73-feature-interaction.png)。

结论：**注释特性可加载并点击查看详情**（第 23 轮遗留的交互确认已闭合）；B73 的 feature-types 仍为
`available: false`（旧注释存储没有类型直方图），类型筛选不可用属于既有数据问题，不是本轮回归。

## repeat 轨道缓存调优（service 层，B73 chr1 10 kb 窗口）

| `PRIMER_FEATURE_CACHE_MAX_MB` | 第 1 次 | 第 2 次 | 缓存条目 | 缓存大小 | RSS |
|---:|---:|---:|---:|---:|---:|
| 512（默认） | 2,418.2 ms | 2,302.5 ms | 0 | 0 | 116.3 MB |
| 1024 | 2,141.9 ms | **53.9 ms** | 1 | 518.1 MiB | 457.3 MB |

repeat chr1 分区估算 518.1 MiB，超过默认 512 预算；需要常驻时设置 `PRIMER_FEATURE_CACHE_MAX_MB=1024`
（代价约 +341 MB RSS）。默认保持 512 以控制常驻内存。

## 限制

- 首次 `features?type=cds` / `track=repeat` 的 3.8–3.9 s 是**进程内首次解析该分区**（含冷 page cache），
  不是每次查询成本；第 28 轮已用 512 MiB 默认让 reference 分区在后续查询中 ~37 ms。
- 浏览器 `region` 691 ms 与 service 层 ~6 ms 的差异来自并发请求/页面活动，不是服务端固定成本（第 24/27 轮已记录同类现象）。
- 未做真实鼠标悬停（用 DOM 事件点击验证详情会话）；未验证类型筛选（数据不可用）。
- 单机、warm page cache 部分场景；未做多次重复的 P50/P95。
