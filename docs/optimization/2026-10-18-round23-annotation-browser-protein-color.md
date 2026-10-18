# 2026-10-18（第 23 轮）B73 注释上下文浏览器验证 + protein 轨道独立色调

> 日期：2026-10-18（第 23 轮，功能/验证）
> 状态：**已实施并通过前端门禁**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示（延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线
> 科学边界：不改注释解析/坐标语义/科学参数；仅上下文图展示样式与浏览器验证

## 1. B73 注释上下文真实浏览器验证

真实 `primer-data`（B73/烟草/大豆，只读挂载）+ 隔离后端 + Chromium，单次长脚本完成：
选择 B73 模板（summary 列表）→ 开启坐标设计 → 选 chr1 → 位置 100000 → 点击「提取区域」：

| 项 | 观察 |
|---|---|
| 提取区域结果 | `#design-sequence` 长度 **1,001 bp**；浏览器观测到的首次提取请求 619 ms——后续排查（第 24 轮）证实该数字是在页面并发活动下的观测，B73 服务端**新进程首个 region 请求仅 40.7/43.7 ms**，预热 3.9–5.5 ms |
| 同一 region 预热后 | **3.9–5.5 ms**（第 24 轮 curl 复测；10 kb 窗口 5.2–5.7 ms） |
| 10 kb 上下文窗口 | `/region?...upstream=4999&downstream=5000` **22 ms / 10,571 B** |
| feature types | `/feature-types?seqid=chr1&track=reference` **19 ms / 670 B** |
| 上下文图 | 渲染出「基因组上下文 / 10,000 bp / GC 42.1% / chr1:95,001–105,000 / 靶标 100,000」及基因范围、UTR、外显子、CDS 图例；截图 `design-real-b73-annotation-context.png` |
| 特性加载 | 观察窗口末尾仍显示「正在加载基因注释…」，未完成特性/悬停交互确认（诚实记为未完全验证） |

结论：**「提取区域→上下文图」真实浏览器链路可用**；浏览器 619 ms 已由第 24 轮更正为并发页面活动下的观测，服务端首次 region 调用 40–44 ms、预热 3.9–5.5 ms，不是索引冷加载问题。证据：[10k 浏览器证据](../optimization/evidence/2026-10-18-browser-10k-library/README.md)（新增小节与截图）。

## 2. protein 注释轨道独立色调（G5 收尾）

第 21 轮加入了 protein kind 与标签，但自定义注释轨道统一用 accent 色。本轮：含 `protein` kind 的自定义轨道改用
**warning 色调**（`fill-warning/60 stroke-warning/80`），与其它自定义注释类别区分；新增 1 项上下文图测试
（protein 轨道 rect class 含 warning、轨道 group 存在）。`GenomeContextPanel.test.jsx` **29 passed**。

## 3. 门禁（实际执行）

| 命令 | 结果 | 退出码 |
|---|---|---|
| 前端全量 `npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true` | **87 files / 625 tests passed**（首次全量出现 2 项 worker-init 失败，重跑全绿） | 0 |
| 前端 `npm run lint` / `npm run build` / 资源同步 / 预算 | lint/build/资源同步/预算（gzip +10,637 B，上限 15,360 B）通过 | 0 |
| `diff -rq frontend/dist primer3/web_assets` | 无差异（已重新构建同步） | 0 |
| `RAYON_NUM_THREADS=1 .venv/bin/python -m ruff check primer3 tests` | All checks passed! | 0 |
| 后端全量（本轮产品后端未改） | 沿用第 20 轮 **1901 passed / 1 skipped / 34 deselected, exit 0** | 0 |

## 4. 回滚单元

- 前端：`GenomeContextPanel.jsx` 的 `trackClass` 选择与 `GenomeContextPanel.test.jsx` 新增 1 项，重新 build/sync；回滚后 protein 轨道回到 accent 色。
- 文档：本文件、设计稿/索引状态更新、`plan.md` §45、`docs/README.md` 可独立回滚。

## 5. 未验证 / 仍开放

- 特性加载完成后的悬停/点击/筛选交互未在浏览器确认（观察时仍在加载）；未测注释大文件窗口。
- region 首次调用 619 ms 为冷服务一次成本（预热 6–10 ms），未做服务预热优化。
- 真实远程 RTT 上传吞吐、正式 INP、慢盘/冷盘、远程 gzip 墙钟、真实 10k 行库统计仍开放。
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放。

## 6. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §45；设计稿与索引状态更新；浏览器证据 README 增加第 23 轮小节。
