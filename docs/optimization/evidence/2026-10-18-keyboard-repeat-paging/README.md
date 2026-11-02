# 2026-10-19 键盘重复/分页证据（Escape 焦点、Home/End、Shift+Tab、TE/重复序列分页）

日期 / 状态 / 基线提交：2026-10-19 / 完成（stage1–stage3 全部实测，未验证项已在「限制」写明） / `b353a19`

数据：`mazie_b73_v5_gnome`（genome_id `52f0663221e46f562eb0923c6dfa1bb43537abb7f13e0f637b5def2571de2c11`，
`PRIMER_DATA_DIR=.tool-tmp/real-check/data`，后端端口 8833）。
坐标约定（AGENTS.md）：API 窗口是 0-based half-open，UI 文案是 1-based closed。

本目录只写证据，**没有改任何产品代码、没有 git 操作、没有改 `docs/README.md` / `plan.md`**。

---

## 0. 四个问题的答案（先看这里）

| 问题 | 结论 | 依据 |
|---|---|---|
| ① Escape 后焦点是否稳定回到触发器 | **稳定（非产品 bug）**：73 次可信 Escape **73/73** 回到「注释类型」触发器，落到 BODY/其它元素 **0** 次 | `raw/stage1-keyprobes.json`（73 条原始探针）、`raw/stage1-summary.json` |
| ② searchable 下拉的 Home/End | **折叠态：两类 combobox 一致地不响应（实现如此，APG 允许）；展开态 searchable 下 Home/End 完全无效 = 组件内部不一致的可用性缺口（非 APG 违规）**；非 searchable 展开态 Home/End 实测生效 | `raw/final-stage2.json`、`raw/stage2-summary.json` |
| ③ Shift+Tab 反向是否可达 | **可达**：从最后一个可聚焦元素起 54 次可信 Shift+Tab 命中触发器，`shiftKey=true` 逐次核实；正向 64 次 Tab 同样可达 | 同上，`tab_walks` |
| ④ 重复序列最密窗口 + 翻页 | 最密窗口 **chr1:137,225,001–137,275,000（305 条，其中 299 条 `centromeric_repeat`）**；**翻到了第 2 页并可原路返回**：每页 100 时 `第 1/4 页 → 第 2/4 页`，100 个 `data-feature-id` 全部变化、0 重叠（文案 + 条目双证据） | `raw/stage3a4-chr1.json`、`raw/final-stage3.json`、截图 `screenshots/stage3-final.png` |

---

## 1. 方法与工具

### 1.1 为什么必须「一次 Bash 调用」

按 `docs/operations/development.md` 末尾「agent-browser 浏览器验证 runbook」：每次 Bash 调用是独立 PID
namespace，agent-browser daemon 不跨调用存活。本仓库实测确认：`/api/v1/health` 在启动它的**同一次**调用里
返回 200，下一次调用里同一个端口直接 `code=000`、进程数 0。因此每个 stage 是一个脚本，一次调用里
「起后端 → 起采集器 → 开浏览器 → 跑完 → 关浏览器 → 杀后端」。用 managed background job 跑整个脚本，
这样 job 本身就是那一次调用。

### 1.2 可信输入 vs 合成输入（逐条标注）

* **可信（CDP）**：所有 `<label>` 内触发器的点击（参考模板、坐标/序列 ID、图谱窗口、注释类型、每页条数）、
  所有 `button[role=option]` 的点击、所有键盘键（Escape / Home / End / PageUp / PageDown / Tab / Shift+Tab / ArrowDown）。
* **合成（DOM）**：选项行、每页条数的选项、以及**「提取区域」按钮**。前三者不在 `<label>` 内，合成点击等价；
  「提取区域」刻意用合成点击，因为 2026-10-18 的真实 B73 运行观测到该按钮的可信 CDP 点击会杀死 renderer
  （见 dense-annotation 证据 §phase 10b）。该点击不计入任何键盘/焦点结论。

页面无法自己产生可信输入，因此用 marker 中继：页面把 `{"kind":"need","op":"click|keys"}` POST 给本地采集器，
同一次 Bash 调用里的 shell 读到后执行 `ab.sh click|press`，页面再等 DOM 效果。

### 1.3 探针（在应用自己的处理器前后各采样）

`scripts/bootstrap.js` 给**每一个可信 keydown** 挂一个 document 捕获阶段监听，在 5 个时刻采样 DOM：

```
before  = 捕获阶段（应用处理器之前）
after   = microtask / requestAnimationFrame / setTimeout 0 / setTimeout 150 ms
```

每次采样记录：`document.activeElement` 的 `tagName / id / role / aria-label / type / data-testid /
class 前 4 段 / 文本 / selectionStart`、页面所有 `[role=combobox]` 的 `aria-expanded / disabled /
aria-activedescendant / data-select-value`、`[role=listbox]` 是否仍在、滚动位置。

### 1.4 一次性踩坑与修复（诚实记录）

1. **marker 循环空转**：第一次跑 `run-stage1.sh` 时 `collector.py`/`marker.py` 被复制进 `scripts/`，
   `events.ndjson` 落在 `scripts/`，而 shell 的 `grep` 指向证据根目录 → 循环永远看不到 `final-done`。
   修正：两个脚本里的 `EV` 统一指向 `scripts/events.ndjson`。
2. **可信点击被吞**：`#coordinate-seqid` 的第一次可信点击没有打开 listbox，整轮 setup 失败
   （原文错误：`timeout(60000ms) waiting for effect of trusted click setup:seqid listbox opens last=false`）。
   修正：`W.trustedClick` 先 `scrollIntoView({block:'center'})`、再做 `elementFromPoint` 命中测试、
   记录每次尝试的矩形/命中元素，最多重试 3 次。修正后同一脚本一次通过。
3. **大 payload 被静默丢弃**：`fetch(..., {keepalive:true})` 在 Chromium 有 64 KiB 上限，超限的请求
   **不报错、直接消失**——stage-2 的 ~100 kB 结果对象就是这样丢的（`partials/final-stage2.json` 停在上一轮）。
   修正：`W.post` 按 payload 大小选择 keepalive；同时每个 stage 把结果挂到 `window.__D.result` 供 shell dump。
   `raw/final-stage2.json` 即由采集器补齐（169 KB）。

---

## 2. Stage 1 — Escape 焦点复现（73 次）

### 2.1 复现步骤

对触发器 `button[role="combobox"][aria-label="注释类型"]`（8 个选项 > 5 → `searchable`）：

| 序列 | 步骤 | 次数 |
|---|---|---|
| A | 可信打开 → 可信点选项（菜单自己关闭）→ 可信 Escape | 24（1–12 次选中当前值「全部」不触发重取；13–24 次切到另一个类型，会触发重取 + 重渲染） |
| B | 可信打开 → 可信 Escape（**Escape 落下时 listbox 是打开的**） | 24 |
| C | 打开 → Escape → **立刻再打开** → Escape（竞态对照） | 8 次试验 = 16 次 Escape |
| D | 打开 → ArrowDown → Escape（竞态对照） | 8 |
| 预检 | 打开 → Escape | 1 |

合计 **73 次可信 Escape**。

### 2.2 数字

| 序列 | 探针数 | Escape 后焦点在触发器 | 在 BODY | 在 search input | 其它 | 落不回触发器的明细 |
|---|---|---|---|---|---|---|
| A | 24 | **24 (100%)** | 0 | 0 | 0 | 无 |
| B | 24 | **24 (100%)** | 0 | 0 | 0 | 无 |
| C | 16 | **16 (100%)** | 0 | 0 | 0 | 无 |
| D | 8 | **8 (100%)** | 0 | 0 | 0 | 无 |
| 预检 | 1 | 1 (100%) | 0 | 0 | 0 | 无 |
| **合计** | **73** | **73 (100.0%)** | **0** | **0** | **0** | **空集** |

Escape 前状态的分布也一致，说明测的确实是两种不同前提：

* A：Escape 前 listbox **已关闭**、`aria-expanded="false"`、焦点**已经在触发器上**（`selectOption` 自己
  `triggerRef.current?.focus()`），Escape 后 listbox 仍关闭、焦点仍在触发器 → 这条路径上 Escape 是**空操作**
  （菜单关闭时 `searchable-select.jsx:94-99` 的 document 处理器根本没注册）。
* B/C/D：Escape 前 listbox **打开**、`aria-expanded="true"`、焦点在 **search input**，Escape 后
  listbox 关闭、`aria-expanded="false"`、焦点交回触发器 → 这条路径上由
  `close(); triggerRef.current?.focus()`（`searchable-select.jsx:96-98`）完成，48+16+8 = 72 次全部成功。

时间维度也记了：在 B/C/D 里，**microtask 采样时焦点仍在 search input**，到 `setTimeout 0` 才落到触发器——
焦点交接是同步调用 + React 批处理的结果，不是竞态抖动。72 次里没有任何一次落点不同。

### 2.3 结论

**「稳定」，不是产品 bug。** 73 次实测 100% 回到触发器，包括题目要求的两种竞态对照
（打开→Escape→立刻再打开、打开→ArrowDown→Escape）。第 50 轮 120 次 Tab 测试里「1/3 次落到 BODY」的观察
**在本 harness 下没有复现**。

源码里存在一个能解释那次落点的机制，但**本轮 73 次一次都没观测到**，因此只能作为假设记录：
「注释类型」触发器是 `disabled={featureTypesLoading && !featureTypes}`
（`frontend/src/features/primer-design/GenomeContextPanel.jsx:1352`），若 Escape 恰好落在类型目录重取期间，
`triggerRef.current?.focus()` 对 disabled 按钮是空操作，焦点就会掉到 BODY。本轮 73 次探针记录的
`triggerDisabled` 全为 `false`。

**限制**：本轮只在这一个页面会话、同一模板窗口下测；没有覆盖「Escape 之后紧跟 Tab / 点其它控件」这类跨控件序列。

---

## 3. Stage 2 — Home/End/PageUp/PageDown 与 Shift+Tab

被测的 combobox（都来自 `components/ui/select.jsx` → `components/ui/searchable-select.jsx`，
`searchable = options.length > 5`）：

| 名称 | 选择器 | 选项数 | searchable |
|---|---|---|---|
| 注释类型 | `[role=combobox][aria-label="注释类型"]` | 8 | **是** |
| 图谱窗口 | `[role=combobox][aria-label="图谱窗口"]` | 3 | 否 |
| 参考模板 | `[aria-label="参考模板"]` | 3（Gmax / NtaSR1 / mazie_b73） | 否 |

### 3.1 关闭状态（菜单未打开）：Home / End / PageUp / PageDown 各 3 次

「注释类型」12 次实测：**每一次** `aria-expanded` 保持 `false`、焦点仍在触发器、listbox 未出现、
`scrollY` 不变、选中值不变。「图谱窗口」4 次实测：同样全部无效。

> 结论：**折叠态不响应 Home/End 并不是 searchable 独有的**——两类 combobox 完全一致。源码一致地解释了它：
> `handleTriggerKeyDown` 只在 `!open` 分支处理 ArrowDown/Enter/Space/ArrowUp，Home/End 只存在于
> `open && !searchable` 分支（`searchable-select.jsx:139-171`）。ARIA APG 把折叠态的 Home/End 列为可选，
> 因此这一项判为**实现如此**，不是缺陷。

### 3.2 打开状态：searchable（「注释类型」，8 选项）

打开后焦点落在 `input[type=search]`（实测 `activeIsSearchInput=true`），search input 带
`aria-activedescendant=:r1p:-option-0`。

| 键 | 焦点 | 虚拟活动项 `aria-activedescendant` |
|---|---|---|
| Home | 留在 search input | `option-0 → option-0`（无变化） |
| End | 留在 search input | `option-0 → option-0`（无变化） |
| ArrowDown | 留在 search input | `option-0 → option-1` |
| ArrowDown | 留在 search input | `option-1 → option-2` |
| Home | 留在 search input | `option-2 → option-2`（无变化） |
| End | 留在 search input | `option-2 → option-2`（无变化） |

**Home/End 生效次数 0，ArrowDown 生效 2/2。** 焦点归 search input 是**设计如此**（`searchable-select.jsx:103`
在打开时把焦点移进搜索框，注释也写明「the search field owns the list navigation keys」）；
但 `handleSearchKeyDown`（`searchable-select.jsx:173-186`）只实现了 ArrowDown/ArrowUp/Enter，**没有 Home/End**，
所以 searchable 下拉**没有任何跳到首项/末项的方式**。

判词：**可用性缺口 / 组件内部不一致**（同一个组件，非 searchable 展开态有、非 searchable 没有），
但**不是 APG 违规**——APG 对 combobox 弹出层的 Home/End 同样是可选键。不要把它写成「searchable 的 bug」。

### 3.3 打开状态：非 searchable（「图谱窗口」，3 选项）—— 对照组

打开后焦点**留在触发器**上（没有 search input）。实测：

| 键 | `aria-activedescendant` | 当前活动项 |
|---|---|---|
| ArrowDown | `option-0 → option-1` | 20 kb |
| **Home** | `option-1 → option-0` | **10 kb（生效）** |
| **End** | `option-0 → option-2` | **50 kb（生效）** |
| ArrowDown | `option-2 → option-2`（已在末项，钳位） | 50 kb |
| Home | `option-2 → option-0` | 10 kb |

**Home/End 生效 3/3 次**，`aria-activedescendant` 与活动项文案同步变化 —— 非 searchable 分支确实实现了首/末跳转。

### 3.4 Shift+Tab 反向遍历

* 反向：从最后一个可聚焦元素（`g[role=button]`「目标位点」）起，**54 次可信 Shift+Tab** 后命中
  `button[role=combobox][aria-label="注释类型"]`；每一次探针都记录了 `shiftKey === true`，
  确认是真正的 Shift+Tab 而不是 Tab。
* 正向：从第一个可聚焦元素（「引物设计（单）」）起，**64 次可信 Tab** 命中同一触发器。
* 两次走查各自数到的可聚焦元素是 123 和 124（相差 1，测量时浮层状态不同，本轮未逐一定位差异来源）。
* **结论：combobox 在反向遍历中可达，不是 tabindex 缺陷。**

### 3.5 Escape（打开状态下）顺带复核

search input → 触发器，listbox 打开 → 关闭，`aria-expanded true → false`。与 stage 1 的 B 序列一致。

---

## 4. Stage 3 — 重复序列最密窗口与分页

### 4.1 找最密窗口（stage3a，只读 API）

`scripts/scan-repeat-density.py`，三段式：`5 Mb 粗扫 → 250 kb 细化 → 50 kb 精扫`，
每条染色体单独跑一遍（`run-stage3a4.sh`），共 10 条主染色体、1150 次请求、约 25 s。
排序键是接口返回的 `total`（`page_size=1`，只要计数不要 payload）：

```
GET /api/v1/genomes/52f0…c11/features?seqid=chr1&start=137225000&end=137274999&track=repeat&page=1&page_size=1
```

| 染色体 | 50 kb 窗口内重复特征数 | 窗口中心 | UI 标签（1-based closed） |
|---|---|---|---|
| **chr1** | **305** | 137,250,000 | **chr1:137,225,001–137,275,000** |
| chr10 | 285 | 52,450,000 | chr10:52,425,001–52,475,000 |
| chr5 | 283 | 202,450,000 | chr5:202,425,001–202,475,000 |
| chr6 | 281 | 4,700,000 | chr6:4,675,001–4,725,000 |
| chr7 | 277 | 57,900,000 | chr7:57,875,001–57,925,000 |
| chr4 | 162 | 232,650,000 | chr4:232,625,001–232,675,000 |
| chr8 | 112 | 167,500,000 | chr8:167,475,001–167,525,000 |
| chr3 | 97 | 179,750,000 | chr3:179,725,001–179,775,000 |
| chr9 | 79 | 117,500,000 | chr9:117,475,001–117,525,000 |
| chr2 | 77 | 87,000,000 | chr2:86,975,001–87,025,000 |

最密窗口的类型构成：299 `centromeric_repeat` + 3 `Gypsy_LTR_retrotransposon` + 1 `repeat_region` +
1 `long_terminal_repeat` + 1 `target_site_duplication`（= 着丝粒）。同窗口 `track=reference` 只有 1 条注释。

### 4.2 UI 上的分页

设置：参考模板 mazie_b73 → 坐标 chr1:137,250,000 → 图谱窗口 50 kb → 提取区域（合成点击）→
图谱面板渲染出 305 条重复特征。

| 操作 | 面板文案 | 绘制条数 | id 变化 | id 重叠 | 双证据 |
|---|---|---|---|---|---|
| 初始（每页 500） | `TE / 重复序列：第 1 / 1 页 · 本页 305 条 · 窗口共 305 条` | 305 | — | — | — |
| 点「下一页」（500 条/页） | 不变 | 305 | 否 | 305 | **未翻页（按钮本就 disabled，1 页）** |
| 点「上一页」 | 不变 | 305 | 否 | 305 | 未翻页（同上） |
| 每页条数 → **100** | `第 1 / 4 页 · 本页 100 条 · 窗口共 305 条` | 100 | — | — | — |
| 点「下一页」 | `第 1 / 4 页` → **`第 2 / 4 页`** | 100 | **是** | **0** | ✅ **双证据成立** |
| 点「上一页」 | `第 2 / 4 页` → `第 1 / 4 页` | 100 | 是 | 0 | ✅ 双证据成立 |

**确实翻到了第 2 页**：文案从「第 1 / 4 页」变成「第 2 / 4 页」，且两页的 100 个
`data-feature-id` **集合完全不同、0 个交集**（第 1 页首项 `CRM2_7577nt…`，第 2 页首项 `CentC…`）。

一致性检查（每个状态都做了）：

| 状态 | 文案里「本页 N 条」 | 实际绘制 | 相等 | 重复 id | 空页 |
|---|---|---|---|---|---|
| 每页 500，第 1 页 | 305 | 305 | ✅ | 0 | 否 |
| 每页 100，第 1 页 | 100 | 100 | ✅ | 0 | 否 |
| 每页 100，第 2 页 | 100 | 100 | ✅ | 0 | 否 |
| 每页 100，回第 1 页 | 100 | 100 | ✅ | 0 | 否 |

**翻页后焦点**：点「下一页」后焦点**留在该按钮上**（不会被抢走）。但当一次翻页让被点的按钮变成
`disabled`（例如第 2 页点「上一页」回到第 1 页、或 1 页时点任何翻页键），焦点**掉到 BODY** ——
这是「点击 disabled 按钮」的直接后果，记为一个可访问性瑕疵（`raw/final-stage3.json` 的 `consistency[].activeElementAfter`）。

**跳页控件**：不存在。重复序列分页行只有「上一页 / 下一页」两个按钮和「每页条数」下拉
（`GenomeContextPanel.jsx:1433-1467`），没有页码输入框，所以「跳页」这一项**未验证（控件不存在）**。

**截图**：`screenshots/stage3-final.png` 直接可见 `chr1:137,225,001-1…`、每页条数 `100 条`、
`TE / 重复序列：第 1 / 4 页 · 本页 100 条 · 窗口共 305 条` 与两个翻页按钮。

---

## 5. 命令（复现）

```bash
WS=/mnt/data02/T25ronglin/code/primer
E=$WS/docs/optimization/evidence/2026-10-18-keyboard-repeat-paging

# 后端（脚本内部自己起，端口 8833/8834，跑完即杀）
# 健康检查：curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8833/api/v1/health  ->  200

bash $E/scripts/run-stage1.sh                       # Escape 复现（73 次可信 Escape）
SKIP_WALKS=true bash $E/scripts/run-stage2.sh       # Home/End/PageUp/PageDown + 可信 Shift+Tab
bash $E/scripts/run-stage2.sh                       # 同上，含 118 次 Tab 走查（慢 ~4 min）
bash $E/scripts/run-stage3a.sh                      # chr1 单染色体密度扫描
bash $E/scripts/run-stage3a4.sh                     # chr1..chr10 逐条密度扫描（最密窗口结论）
POSITION=137250000 WINDOW_SIZE="50 kb" bash $E/scripts/run-stage3b.sh   # UI 翻页

$WS/.venv/bin/python $E/scripts/analyze-stage1.py   # stage1 统计 -> raw/stage1-summary.json
$WS/.venv/bin/python $E/scripts/analyze.py          # 汇总 -> raw/stage2-summary.json + result.json
```

浏览器侧固定条件（runbook）：`--session kbd3`、`AGENT_BROWSER_DEFAULT_TIMEOUT=600000`、结束时 `close`。

---

## 6. 产物

| 文件 | 内容 |
|---|---|
| `result.json` | 四项结论 + 全部数字 + 限制 |
| `raw/stage1-keyprobes.json` | 73 条可信 Escape 探针原始记录（815 KB，含每次 5 个时刻的完整采样） |
| `raw/stage1-summary.json` | 逐序列统计 + 落不到触发器的明细（本次为空集） |
| `raw/final-stage2.json` | stage2 全部阶段（169 KB） |
| `raw/stage2-run2-final-stage2.json` | 正向/反向 Tab 走查所在的那一轮 |
| `raw/stage2-summary.json` | stage2 派生统计（Home/End 生效次数等） |
| `raw/final-stage3.json` | stage3 UI 翻页的每个状态、文案、id 集合、双证据判定 |
| `raw/stage3a-window-scan*.json` | 密度扫描（单染色体 / 多染色体 / top-3 精化），含每条请求的 URL 与耗时 |
| `raw/stage3a4-chr*.json` | chr1..chr10 逐条扫描明细 |
| `raw/stage3-final-dom.json`、`raw/stage2-focus-path.json` 等 | 结束态 DOM / focusin 序列等辅助原始数据 |
| `events-stage1.ndjson` / `events-stage2.ndjson` / `events-stage3.ndjson` | 采集器落盘的全量事件流（含被 keepalive 丢弃前的每条记录） |
| `screenshots/stage3-final.png` | 50 kb 最密窗口 + 每页 100 + `第 1 / 4 页 · 本页 100 条 · 窗口共 305 条` |
| `screenshots/stage1-end-state.png`、`stage2-end-state.png` | 各阶段结束态 |
| `scripts/` | 采集器、marker 中继、bootstrap 探针、三个 stage 驱动、四个 stage 脚本、两个分析脚本 |

---

## 7. 限制与未验证项

1. **stage1 的 Escape 只在本 harness 的这一种前置状态下测**（菜单开 / 菜单刚被选中项关掉 / 立刻重开 / ArrowDown 后）。
   第 50 轮 120-Tab 观察到的 1 次 BODY 落点**未复现**，因此「稳定」的结论限定在这个范围内；
   「disabled 触发器导致 focus() 失效」是源码级假设（`GenomeContextPanel.jsx:1352`），**本轮 0 次观测到**。
2. **stage2 的 Tab 走查跨两轮**：正向 64 次 + 反向 54 次在 `stage2-run2` 完成，键位部分在 `stage2-run4`
   用 `SKIP_WALKS=true` 复用走查结论（run4 的 `events.ndjson` 里 phase1/phase4 记为 `skipWalks`）。
3. **stage3a 只扫了 chr1..chr10**：该基因组有 685 条 seqid，scaffold 未扫，因此「最密窗口」是
   「10 条主染色体内最密」，不是全基因组最密。
4. **「跳页」控件不存在**，因此该项未验证，而不是验证失败。
5. **「提取区域」用合成点击**（可信点击有杀死 renderer 的历史记录），已在代码、截图说明与本文件中标注；
   它不参与任何焦点/键盘/分页判定。
6. 窗口最大 50 kb 由 UI 硬限制（`GENOME_CONTEXT_WINDOW_SIZES`），所以分页只能在 ≤50 kb 的窗口里验证。
7. 本轮只跑通 B73；`has_repeat=false` 的基因组（无 TE 注释）上重复轨道的分页行为未测。
