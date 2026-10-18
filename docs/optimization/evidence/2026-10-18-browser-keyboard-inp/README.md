# 2026-10-18 注释类型 combobox 键盘可访问性 + 多轮 trusted 交互 INP 代理（真实 B73）

> 日期：2026-10-18　状态：**验证证据（键盘核心交互通过；Escape 焦点归还不稳定；INP 仅代理）**
> 基线提交：任务下发时 `e9fe0e8`；最后一次运行记录到 `606cf5f`（Lead 在本轮期间提交了
> `b4dcc9e`/`1372c52`/`606cf5f`，见文末「并发与工件」）
> 无产品代码改动；本目录是本次唯一的写入目标。
> Lead 的独立复核目录见 [../2026-10-18-browser-keyboard-lead/](../2026-10-18-browser-keyboard-lead/README.md)。

## 环境与数据

| 项 | 值 |
|---|---|
| 数据 | 真实 `primer-data/uploads` B73 v5（`.tool-tmp/real-check/data/uploads` 符号链接） |
| 后端 | `python -m primer3.web`，`127.0.0.1:8824`，`GET /api/v1/genomes` → **200** |
| 浏览器 | Headless **Chrome 154.0.8037.92**，`agent-browser` CLI（CDP Input 域 = **trusted** 事件） |
| 主机 | AMD EPYC 7763 / Linux 7.0.0-38-generic / Python 3.14.8 |
| 页面 | `http://127.0.0.1:8824/#/primer-design` |

页面准备（单次 eval 内完成）：模板 `mazie_b73_v5_gnome` → 打开「按染色体坐标设计」→ `chr1` →
`#coordinate-position=1000000`（native setter + `input`）→ **合成点击**「提取区域」。
提取结果：`#design-sequence` 长度 **1001**、`[data-feature-id]` **49** 个节点。
「提取区域」用合成点击是刻意的：trusted 点击该按钮在宿主线程压力下会崩 renderer；
合成输入不进入 Event Timing，因此这一步只可能贡献 long task，不进入 INP 代理。

## 选择器事实（踩坑记录）

- 注释类型筛选是 `button[role="combobox"][aria-label="注释类型"]`；页面**没有**原生
  `select[aria-label="注释类型"]`（`result-final.json → page.native_select_present = false`）。
  组件 `Select` 只是把 `<select><option/></option>` 的调用形态渲染成自绘 listbox。
- 坐标位置输入框是 `#coordinate-position`；参考模板、坐标 seqid、图谱窗口同样是自绘 combobox。
- 选项数 > 5 时该 Select 进入 **searchable** 变体（`select.jsx: searchable ?? options.length > 5`）：
  打开后焦点移入搜索 `INPUT`，`aria-activedescendant` 挂在**搜索框**上而不是触发器上。
  本页正好 8 个类型 → searchable。

## 结果一：键盘可访问性

| 检查 | 结果 | 证据 |
|---|---|---|
| trusted Tab 可达触发器 | **通过（代价高）** | 触发器是整页**第 120 个** Tab 停靠点 |
| `ArrowDown` 打开 listbox | **通过** | `aria-expanded=true`、`role=listbox` 出现、8 个 option |
| 焦点移入搜索框并带 `aria-activedescendant` | **通过** | `focusIsSearchInput=true`，指向 `-option-0` = `全部`（`aria-selected=true`） |
| `ArrowDown` 移到第 2 项 | **通过** | `aria-activedescendant → -option-1` = `exon (68,813)` |
| `Enter` 提交**非默认**类型 | **通过** | `value=exon`、chip「仅显示 exon」、特征 49→25、焦点回到触发器 |
| 输入 `exon` 后 `Enter` | **通过** | 选项收敛到 1 条，`value=exon`、chip 生效、焦点回到触发器 |
| `Enter` 提交默认项（`全部`） | **通过** | `selectedValue=""`（`全部` 即空值，是合法提交）、焦点回到触发器 |
| `Escape` 关闭 listbox | **通过**（多次） | `aria-expanded=false`、`role=listbox` 消失 |
| `Escape` 是否把焦点还给触发器 | **不稳定** | 3 次观测：2 次回到触发器，1 次落到 `BODY` / 一个无关按钮 |
| 浏览器 page error | 无 | `browser_errors: "none"` |

### 最实质的发现：Tab 深度 = 120

从页面起点连续按 trusted `Tab`，触发器在**第 120 次**才获得焦点（两次独立运行均为 120，
理论 DOM tab index 68）。前 119 个停靠点构成：

| 类型 | 数量 |
|---|---:|
| 图谱内 SVG `<g>` 特征行（gene/exon/CDS 排 + TE 重复轨道 4 条） | **54** |
| `BUTTON` | 42 |
| `INPUT` | 18 |
| `SUMMARY`（如「特异性预筛策略」） | 3 |
| `A` / `TEXTAREA` / `BODY` | 各 1 |

即 **45% 的停靠点是上下文图谱里的特征行**；键盘用户要按 119 次 Tab 才能到达注释类型筛选。
这是本轮最值得跟进的可访问性改进候选（例如给图谱特征加"跳到主内容"锚点，或把特征行改为
`tabindex="-1"` + 方向键漫游，而不是每个特征各占一个 Tab 停靠点）。**本轮未改任何产品代码。**

### Escape 焦点归还：不稳定，需再复现

- `result.json`（120-Tab 那一轮）在 `after_reopen_arrowdown` 快照里明确记录
  `ariaExpanded:"true"`、`optionCount: 8`（**Escape 按下时 listbox 确实打开着**），
  但 Escape 之后 `focusReturnedToTrigger:false`，焦点落在 `查看说明: 区间坐标` 按钮上。
- 同一份 `result.json` 的另一条独立探针（`openDialogsBefore: []`，ContextHelp 均 `expanded=false`，
  已排除 help 弹窗抢 Escape）也得到 `focusReturnedToTrigger:false`，焦点落在 `BODY`。
- `result-final.json` 的两次 Escape（有无 popover 各一次）都**回到触发器**。

源码上 `searchable-select.jsx` 的 document 级 `keydown` 在 Escape 时确实调用
`triggerRef.current?.focus()`。行为在多次运行间不一致，**机制未定位**，按「待复现」处理——
既不能写成 pass，也不能写成确定缺陷。

## 结果二：多轮 trusted 交互的 INP 代理

方法：页面内安装 `PerformanceObserver({type:'event', durationThreshold:16, buffered:true})`
与 `longtask`，条目存 `window.__P`；Chromium 的 Event Timing **只报 trusted 事件**，
所以每轮都用 `ab.sh click`（CDP 真实鼠标）先打开触发器、再点击目标 option。
每轮开始前先 trusted `Escape` 并断言 `aria-expanded=false`，避免 toggle 反转造成误测
（此前正是因为没断言，第 2 轮失败后 open/close 状态错位，连锁污染第 3、5 轮）。

**主样本**（`result-final.json`，5 轮**全部**真正切换了类型）：

| 轮 | 目标 | 选中值 | chip | 特征节点 | 本轮最大 duration |
|---:|---|---|---|---:|---:|
| 1 | exon | `exon` | 仅显示 exon | 25 | 16 ms |
| 2 | CDS | `CDS` | 仅显示 CDS | 23 | 16 ms |
| 3 | gene | `gene` | 仅显示 gene | 4 | 16 ms |
| 4 | mRNA | `mRNA` | 仅显示 mRNA | 4 | 16 ms |
| 5 | 全部 | ``（空） | 无（取消筛选） | 49 | 24 ms |

| 指标 | 值 |
|---|---|
| 每轮最大值 **P50 / P95 / max**（n=5） | **16.0 / 22.4 / 24 ms** |
| 全部 trusted 条目（n=40） | P50 **16.0** / P95 **24.4** / max **32 ms** |
| long task | **0** |
| trusted 点击墙钟（CDP 往返，含开销） | 打开 P50 176 ms、选择 P50 185 ms |

**第二个独立样本**（`result.json`，5 轮中只有 3 轮真正切换，且其中 132 条 trusted 条目来自
120 次 Tab 走查而非筛选交互）：每轮最大 P50 32.0 / P95 32.0 / max 32 ms，trusted 条目 163 条。
两个样本都落在 16–32 ms 区间，且**每个数值都是 8 ms 整数倍**——这是 Chromium 的量化。

### 限制（必须与结论一起读）

- `durationThreshold=16`：快于 16 ms 的交互**根本不产生条目**，所以这是上尾代理，
  系统性漏掉快交互，不能反推"没有更差的交互"。
- Chromium 把 duration 量化到 8 ms；n=5 时 P95 实质落在最大值附近，统计意义很弱。
- **这不是实验室级 INP**：没有 50 次交互 / 98 分位分组、没有 4 s 分组、没有 CPU/网络限速、
  没有 Lighthouse/WebPageTest 的 Lab 流程。**不得当作正式 INP 基线。**
- 每轮只取一次"最大值"，n=5 远低于 web-vitals 的 n≥50 要求。
- trusted 点击墙钟包含 agent-browser 从 Node 发 CDP 的往返，是交互时长的**上界**，不是交互本身。

## 结果三：repeat / TE 轨道

- 类型 options 共 **8** 项：`全部`、`exon (68,813)`、`CDS (61,506)`、`five_prime_UTR (14,313)`、
  `three_prime_UTR (12,482)`、`mRNA (10,967)`、`gene (5,892)`、`chromosome (1)`。
  **不含 repeat / TE**（`repeat_listed_as_a_type_option = false`），
  与 `GenomeContextPanel.jsx:1342` 的设计注释一致：repeat 是独立轨道，不作为类型。
- repeat 摘要：把图谱窗口从 10 kb 加宽到 **50 kb**（最大的可选值）后仍是
  「TE / 重复序列：第 **1 / 1** 页 · 本页 **25** 条 · 窗口共 **25** 条」；
  同窗口 reference 侧为「第 1/1 页 · 本页 148 条」。
- **本窗口无分页可测**：repeat 记录数（25）小于 page size，`repeat-page-next` 不出现，
  **repeat 翻页轨道未验证**。记为「未测」，不是「通过」。

## 失败 / 未完成步骤（诚实清单）

1. **repeat 分页未测**：50 kb 窗口下 repeat 记录数仍小于 page size，无法触发翻页。
2. **Escape 焦点归还不稳定**：3 次观测 2 成 1 败，机制未定位。
3. **120-Tab 那一轮的分步日志已丢失**：Lead 在运行期间重写本目录（删掉 `logs*/`），
   该轮原始逐步 dump 不在仓库里；幸存的汇总字段在 `result.json`
   （`keyboard.tab_walk_full` 仍含 120 个停靠点的完整记录）。
4. **`result-final.json` 里 `keyboard.verdict=fail` 是运行配置造成的假失败**：
   该轮以 `TAB_LIMIT=1` 运行（跳过 120 次 Tab 走查以省约 4 分钟），
   于是 STEP 3c 的 `ArrowDown` 落在未聚焦的触发器上。
   **该轮有效的键盘结论在 `keyboard.extra_probes`（用 `ab.sh focus` 定位触发器）里，全部通过。**
5. 未测：Shift+Tab / Home+End、其它浏览器、axe/无障碍树审计、屏幕阅读器、真实 INP 分组。

## 工件

| 文件 | 内容 |
|---|---|
| `result-final.json` | **主样本**：5/5 轮提交成功的 INP 代理 + 键盘 extra probes + repeat 结论 |
| `result.json` | 120-Tab 走查样本（含完整 120 个停靠点）+ 第二个 INP 样本 |
| `logs-final/` | 主样本的原始逐步 eval 输出 + `wall.jsonl`（每条浏览器命令的墙钟与退出码） |
| `flow.sh` | 可复现 driver：起后端 → 建页 → Tab 走查 → 键盘序列 → 5 轮 trusted 交互 → repeat 探测 |
| `analyze.py` | 汇总脚本（`ANALYZE_LOGS` / `ANALYZE_OUT` 可指向任意目录） |
| `boot.js` | `flow.sh` 每次运行生成并注入到每个 eval 的观察器/辅助函数 |
| `shots/` | 4 张截图 |

复现（必须单次调用，因为 agent-browser daemon 不跨 Bash 调用存活）：

```bash
TAB_LIMIT=120 EXTRA_KEYBOARD=1 \
LOGSUBDIR=/tmp/kb-inp ANALYZE_LOGS=/tmp/kb-inp ANALYZE_OUT=/tmp/kb-inp/result.json \
bash docs/optimization/evidence/2026-10-18-browser-keyboard-inp/flow.sh
```

## 并发与工件说明

本目录在测量期间被 Lead 并发重写过两次（`logs/`、`logs-final/`、本 README 被删除后重建）。
因此最后一次运行把原始日志写到 `.tool-tmp/kb-inp-final/`（gitignore 的临时区），跑完再拷进本目录；
`flow.sh` 的 `LOGSUBDIR` 现在支持绝对路径正是为此。`result.json` 的 `generated_at` 为 `18:54:32`，
`result-final.json` 的环境记录为 HEAD `606cf5f`；两次运行之间仓库 HEAD 发生过变化，
但**两次都由同一份已构建的 `primer3/web_assets` 提供页面**。
