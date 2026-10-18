# 注释类型筛选 UI — Chromium 真实数据验证证据（本次运行，端口 8823）

日期：2026-10-18 · 状态：**已完成（verified）** · 基线提交：`0d7c117`（本次未改任何产品代码，未 commit/reset/stash/checkout，未推送）

> **文件命名说明（重要）**
> 本目录中已有 `README.md` / `result.json` / `annotation-type-filter.png` / `driver.js` /
> `events.ndjson` / `stage2-filter.js`，那是**另一个并发会话**针对同一验证在**端口 8822** 上的产物。
> 本次运行（端口 8823）**没有覆盖**其中任何文件，另存为 `README-8823.md` / `result-8823.json` /
> `annotation-filter-exon.png` / `annotation-type-options-open.png` / `browser-session.log`。
> 两次运行结论一致，可互为复现。

目标：用真实 B73 数据在 Chromium 中验证「注释类型筛选 UI」是否可用，并尽力测量交互响应（长任务 / INP 代理）。

---

## 1. 结论

| 项 | 结果 |
| --- | --- |
| 后端健康检查 | ✅ `200`（第 1 次尝试即通过），`{"status":"ok","service":"primer-web"}` |
| 进入页面 | ✅ `http://127.0.0.1:8823/#/primer-design`，标题 `D509引物设计平台` |
| 坐标设计流程 | ✅ `mazie_b73_v5_gnome` → 开关「按染色体坐标设计」→ `chr1` → `100000` → 「提取区域」→ `#design-sequence` 长度 **1001**，出现 6 个 `[data-feature-id]` |
| 注释类型筛选控件 | ✅ 存在且可用 —— **但不是原生 `<select>`**（见 §3） |
| options 文本 | ✅ 8 项：`全部` / `exon (68,813)` / `CDS (61,506)` / `five_prime_UTR (14,313)` / `three_prime_UTR (12,482)` / `mRNA (10,967)` / `gene (5,892)` / `chromosome (1)` |
| 筛选前后特性数 | ✅ **6 → 5**（`delta = -1`，统计 `[data-feature-id]`） |
| 筛选生效标志 | ✅ chip「**仅显示 exon**」，触发器文案变 `exon (68,813)`，`data-select-value="exon"` |
| 截图确认 | ✅ 筛选后截图中触发器显示 `exon (68,813)` 且 chip「仅显示 exon」 |
| API resource 耗时（10 个请求） | min 6.0 ms · median 15.9 ms · **max 46.3 ms** · >200 ms：**0** 个 |
| 长任务（≥50 ms） | ✅ **0 个**（`longtask` observer 全程计数） |
| INP 代理 | ✅ 取得 **32 ms**（trusted `interactionId=3614` 的 `pointerup`/`click`） |

---

## 2. 复现命令

```bash
# 后端（真实 B73 数据）
cd /mnt/data02/T25ronglin/code/primer
rm -rf .tool-tmp/real-check && mkdir -p .tool-tmp/real-check/data
ln -s "$PWD/primer-data/uploads" .tool-tmp/real-check/data/uploads
env -u ALL_PROXY -u all_proxy -u HTTP_PROXY -u http_proxy -u HTTPS_PROXY -u https_proxy \
  PRIMER_DATA_DIR=$PWD/.tool-tmp/real-check/data PRIMER_OPEN_BROWSER=false OPENBLAS_NUM_THREADS=1 \
  .venv/bin/python -m primer3.web --no-browser --host 127.0.0.1 --port 8823

# 健康检查（第 1 次即 200）
curl -s -o /dev/null -w '%{http_code}' --noproxy '*' http://127.0.0.1:8823/api/v1/health
```

驱动脚本：`.tool-tmp/flow7.sh`（scratch 目录，非产品代码）。
完整浏览器会话日志：[`browser-session.log`](browser-session.log)。

---

## 3. 关键修正：筛选控件不是原生 `<select>`

任务书给的 `select[aria-label="注释类型"]` **永远匹配不到**。原因是
`frontend/src/components/ui/select.jsx` 把每个下拉都交给
`frontend/src/components/ui/searchable-select.jsx` 渲染（源码注释原话："The shared Select keeps the
native `<select><option/></select>` call-site shape ... but renders the app's own listbox"）。

实测（页面上已加载数据后）：

```json
{ "found": true, "nativeSelectPresent": false }
```

真实 DOM 契约：

| 角色 | 选择器 |
| --- | --- |
| 触发器 | `[role="combobox"][aria-label="注释类型"]`，当前值在 `data-select-value` |
| 列表容器 | `[role="listbox"]` |
| 选项行 | `[role="option"]`（`<button>`，文本形如 `exon (68,813)`） |
| 已筛选标志 | `[data-testid="feature-type-filter-chip"]` |

由此推论：任务书里「native setter + dispatch change」这条路对这个控件**无效** —— 它没有
`<select>` 可改值。实际可用路径是「点击触发器 → 点击 `[role=option]` 行」或「键盘 ArrowDown + Enter」。

> 注：`FeatureTypeFilter.integration.test.jsx` 用 `getByRole("combobox", { name: "注释类型" })`
> 定位，正是因为它本来就不是 `<select>`。

---

## 4. 交互机制：哪些是 trusted，哪些是 synthetic

Event Timing **只为 trusted 输入产生条目**，`el.click()` / `dispatchEvent()` 合成事件一律不上报。
本次两类都用到，如实标注：

| 步骤 | 机制 | 是否计入 INP |
| --- | --- | --- |
| 「提取区域」 | **SYNTHETIC** `el.click()` | ❌ 否 |
| 注释类型触发器（打开列表） | **TRUSTED** `ab.sh click`（CDP `Input.dispatchMouseEvent`） | ✅ 是 |
| 选中 `exon (68,813)` | **TRUSTED** `ab.sh click` | ✅ 是 |
| `#coordinate-position` 填 `100000` | native setter + `input`/`change`（合成） | ❌ 否 |

「提取区域」之所以用合成点击：**在本机上对该按钮发 trusted 点击会让 Chrome renderer 崩溃**
（见 §7）。它因此只贡献长任务，不贡献 INP。
**被测的筛选交互本身是 trusted click，INP 代理取自它所在的交互组。**

---

## 5. 筛选前后特性数

```
筛选前：document.querySelectorAll('[data-feature-id]').length === 6   （data-select-value=""，文案「全部」）
        ↓ TRUSTED click [role="option"] （exon (68,813)）
筛选后：document.querySelectorAll('[data-feature-id]').length === 5   （data-select-value="exon"）
        chip 文案：「仅显示 exon」
```

筛选确实收窄了窗口内渲染的图元（6 → 5，DOM 层面可数）。

**两点必须一起读，否则会误读截图：**

1. 截图里可见的「TE / 重复序列: 第 1/1 页 · 本页 5 条 · 窗口共 5 条」在**筛选前后都是 5**。
   这个计数器属于 **repeat（TE）轨**，而注释类型筛选作用在 **reference 轨**上，两者不是同一个集合。
   所以它**不能**用来交叉验证 6 → 5；验证 6 → 5 的是 DOM 统计本身。
   截图的作用是确认筛选状态已落到 UI（`exon (68,813)` + chip「仅显示 exon」）。
2. 下拉里的数字（`exon (68,813)`）来自**全选区**目录（chr1 全部 exon 共 68813 条），不是当前 10 kb 窗口的计数。
   这是 `GenomeContextPanel.jsx` 源码注释里明确的设计（"the counts come from the catalog, which reports
   the whole selection rather than the current window"）。因此**不要**把下拉数字当成窗口结果。

---

## 6. 性能测量

### 6.1 INP 代理（trusted）

Event Timing（`durationThreshold: 16`, `buffered: true`）共记录 29 条，按 `interactionId` 分组：

| interactionId | 起点 (ms) | 该交互最大 duration | 事件明细 | 是什么 |
| --- | --- | --- | --- | --- |
| 3614 | 4324.5 | **32 ms** | pointerdown 24 / pointerup 32 / click 32 | 点击「注释类型」触发器，打开列表 |
| 3621 | 4962.8 | **24 ms** | pointerdown 24 / pointerup 16 / click 16 | **点击 `exon (68,813)`（被测的筛选动作）** |

- **INP 代理 = 32 ms**（全部 trusted 交互里的最大值）。
- 交互 3621 的 `click` 的 `processingEnd = 4973.5 ms`，而筛选后重取数据的请求
  `GET /features?page=1&page_size=500&type=exon&seqid=chr1&start=95001&end=105000&track=reference&include_ancestors=true`
  的 `startTime = 4973.5 ms`、`duration = 13.0 ms` —— 两者精确衔接，说明筛选是「先改状态、立刻重取」，
  且本次没有把网络等待算进交互耗时。

> **口径限制（必须一并引用）**：`durationThreshold = 16` 意味着**短于 16 ms 的交互根本不上报**，
> 且上报的 duration 被量化到 8 ms 台阶。所以「max = 32 ms」的正确读法是
> **「没有任何 trusted 交互被上报为超过 32 ms」**，而不是一个精确的 P95。
> 本次是 **N=1 的单次冒烟测量，不是基准测试**，不要当百分位引用。

### 6.2 长任务（≥50 ms）

`longtask` observer（`buffered: true`）全程计数：**0 个**，本次运行没有任何 ≥50 ms 的长任务。

### 6.3 API resource 耗时（10 个请求）

| duration (ms) | startTime (ms) | transferSize | 请求 |
| --- | --- | --- | --- |
| 8.9 | 184.7 | 78729 | `/genomes?view=summary` |
| 8.3 | 967.0 | 8698 | `/genomes/{id}` |
| 38.9 | 1634.9 | 403 | `/features?…&type=cds&seqid=chr1&start=99500&end=100500` |
| 23.9 | 1635.3 | 10571 | `/region?seqid=chr1&position=100000&upstream=4999&downstream=5000` |
| 21.6 | 1635.7 | 785 | `/feature-types?seqid=chr1&track=reference` |
| 46.3 | 1635.9 | 772 | `/features?page=1&page_size=500&…&track=reference&include_ancestors=true` |
| 15.8 | 1737.1 | 2371 | `/features?page=1&page_size=500&…&track=repeat` |
| 6.0 | ~1909 | 1568 | `/region?…&upstream=500&downstream=500` |
| 8.3 | 4774.5 | 785 | `/feature-types?seqid=chr1&track=reference`（复选时重取目录） |
| 13.0 | 4973.5 | 403 | `/features?…&type=exon&…`（**筛选后重取**） |

min 6.0 ms · median 15.9 ms · max 46.3 ms · 超过 200 ms 的请求 **0** 个。
后端不是本次交互的瓶颈。

### 6.4 导航

`DOMContentLoaded = 50.4 ms`，`loadEventEnd = 51.4 ms`。

---

## 7. 本机不稳定性（影响复现）

本机 `fork()` / `pthread_create()` 间歇性返回 `EAGAIN`（`资源暂时不可用`），
Chrome renderer 随之崩溃。捕获到的原始错误：

```
[ERROR:base/threading/platform_thread_posix.cc:162] pthread_create: 资源暂时不可用 (11)
[ERROR:content/common/zygote/zygote_communication_linux.cc:159] NOTREACHED hit. Did not receive ping from zygote child
GLib-GIO:ERROR:../../../gio/gtask.c:2415:g_task_thread_pool_init: assertion failed: (task_pool != NULL)
```

已排除的环境因素：`/dev/shm` 502 G 空闲、`MemAvailable` 约 939 GB、load 0.28–1.9、nproc 256、
`ulimit -u` 380 万、`/dev/shm` 无泄漏、`ulimit -n` 524288 —— 因此**不是**内存、磁盘或本会话的
rlimit 耗尽，而是宿主层面的线程/进程创建争用。

用过的缓解手段（复现时请沿用）：

1. **单次 Bash 调用内跑完整流程**。每个 Bash 调用处于独立 PID namespace，agent-browser 守护进程
   不跨调用存活，跨调用会连到陈旧 socket 并落到 `about:blank`。
2. **少量长 eval**，而不是大量短 eval —— 每次 `agent-browser` 调用都是一次 fork，在上面这种
   争用下会连锁失败。`AGENT_BROWSER_DEFAULT_TIMEOUT=600000`。
3. 结束时显式 `close --all`，避免残留 Chrome 线程。
4. 重步骤（「提取区域」）用合成点击，绕开 trusted 输入触发的崩溃路径。
5. **不要给 `--args` 传多个 flag**：agent-browser 的 `--args` 只接受**一个** token，
   多个 flag 拼成一个字符串会被 Chrome 当成额外的 target URL，headless 直接退出：
   `ERROR:chrome/app/chrome_main.cc:204] Multiple targets are not supported in headless mode.`（exit 13）。
   需要多个 Chrome flag 时，用可执行包装脚本注入（`.tool-tmp/chrome-lite.sh`）。

另有两个曾导致流程卡住的真实缺陷（已在本次驱动脚本中修掉，供参考）：
heredoc 终止符被误写成 `tee -a "$LOG'`（引号不配对）会吞掉后续全部脚本；
模板下拉未关闭时，后续的 trusted 点击会被浮层吞掉（表现为开关点击「✓ Done」但 `aria-checked` 不变）。

---

## 8. 证据文件

| 文件 | 内容 |
| --- | --- |
| `result-8823.json` | 本次运行的完整结构化结果 |
| `annotation-filter-exon.png` | 筛选生效后的页面：`注释类型 exon (68,813)` + chip「仅显示 exon」+「本页 5 条」 |
| `annotation-type-options-open.png` | 下拉展开、8 个 option 可见时的页面 |
| `browser-session.log` | 完整浏览器会话日志（含每一步的原始 JSON 输出） |
| `README.md` / `result.json` / `annotation-type-filter.png` / `driver.js` / `events.ndjson` / `stage2-filter.js` | **并发会话**在端口 8822 上的产物，本次未改动 |

## 9. 未验证 / 未主张的部分

- 未做多轮重复，**没有 P50/P95**；所有耗时均为单次观测。
- 未在有头浏览器、真实桌面 GPU、非本机负载条件下测量。
- 未验证大于 10 kb 窗口（例如默认值以外的窗口长度）下的筛选表现。
- 未验证「全部」→ 各类型 → 「全部」的往返是否完全恢复原始 6 条（本次只做了单向 6 → 5）。
- 未改动任何产品代码，因此本记录不构成对筛选实现正确性的全面评价，只覆盖上述可观测行为。
