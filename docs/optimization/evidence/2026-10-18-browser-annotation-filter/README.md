# 注释类型筛选 UI — Chromium 真实数据验证证据

日期：2026-10-18 · 状态：**已完成（verified_with_deviations）** · 基线提交：见 `git rev-parse --short HEAD`（本次未做任何产品代码改动，工作区未提交）

目标：用真实 B73 数据在 Chromium 中验证「注释类型筛选 UI」是否可用，并尽力测量交互响应（长任务 / INP 代理）。
范围：只读验证。本目录之外未修改任何产品代码，未执行 git commit/reset/stash/checkout，未推送。

---

## 1. 结论

| 项 | 结果 |
| --- | --- |
| 后端健康检查 | ✅ `200`，`{"status":"ok","service":"primer-web"}` |
| 进入页面 | ✅ `http://127.0.0.1:8822/#/primer-design`（标题 `D509引物设计平台`） |
| 坐标设计流程 | ✅ 参考模板 `mazie_b73_v5_gnome` → 坐标开关打开 → `chr1` → `100000` → 「提取区域」→ 序列 1001 bp 就绪（点击后 **202 ms**） |
| 注释类型筛选控件 | ✅ 存在且可用（**但不是原生 `<select>`**，见 §3） |
| 类型筛选 options 文本 | ✅ 8 项：`全部` / `exon (68,813)` / `CDS (61,506)` / `five_prime_UTR (14,313)` / `three_prime_UTR (12,482)` / `mRNA (10,967)` / `gene (5,892)` / `chromosome (1)` |
| 筛选前后 `[data-feature-id]` | ✅ **6 → 5**（详见 §5） |
| 筛选生效标志 | ✅ 出现 chip「仅显示 exon」，触发器文案变为 `exon (68,813)` |
| API resource 耗时（8 个请求） | min 6.2 ms · median 20.5 ms · p95 42.1 ms · max 42.1 ms · >200 ms **0** 个 |
| 长任务（≥50 ms） | ✅ **0 个**（`longtask` observer 全程计数） |
| INP | ⚠️ **仅取得代理值 24 ms**（Event Timing 中带 `interactionId=3662` 的 `pointerdown`，详见 §6） |

---

## 2. 复现命令

```bash
# 后端（真实数据）
cd /mnt/data02/T25ronglin/code/primer
rm -rf .tool-tmp/real-check && mkdir -p .tool-tmp/real-check/data
ln -s "$PWD/primer-data/uploads" .tool-tmp/real-check/data/uploads
env -u ALL_PROXY -u all_proxy -u HTTP_PROXY -u http_proxy -u HTTPS_PROXY -u https_proxy \
  PRIMER_DATA_DIR=$PWD/.tool-tmp/real-check/data PRIMER_OPEN_BROWSER=false OPENBLAS_NUM_THREADS=1 \
  .venv/bin/python -m primer3.web --no-browser --host 127.0.0.1 --port 8822

# 健康检查
curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8822/api/v1/health   # => 200

# 浏览器（agent-browser 封装；单 session，两阶段脚本）
.tool-tmp/ab.sh --session primerfilter open 'http://127.0.0.1:8822/#/primer-design'
.tool-tmp/ab.sh --session primerfilter wait '[aria-label="参考模板"]'
.tool-tmp/ab.sh --session primerfilter eval "$(<docs/optimization/evidence/2026-10-18-browser-annotation-filter/driver.js)"
.tool-tmp/ab.sh --session primerfilter click '[aria-label="参考模板"]'          # 可信点击（自定义 combobox）
.tool-tmp/ab.sh --session primerfilter eval "$(<docs/optimization/evidence/2026-10-18-browser-annotation-filter/stage2-filter.js)"
.tool-tmp/ab.sh --session primerfilter click '[role="combobox"][aria-label="注释类型"]'
.tool-tmp/ab.sh --session primerfilter screenshot docs/optimization/evidence/2026-10-18-browser-annotation-filter/annotation-type-filter.png
```

辅助脚本（不在本证据目录内，属于工具临时区 `.tool-tmp/`）：
`.tool-tmp/run-verify2.sh`（编排）、`.tool-tmp/report_server.py`（崩溃耐受采集器，端口 8899）。

---

## 3. 与任务书不一致的地方（重要）

任务书要求查找 `select[aria-label="注释类型"]`，**该选择器在本产品中不存在**，因此第一阶段按此选择器等待 30 s 超时。

原因（已在源码中核实，非猜测）：

- `frontend/src/components/ui/select.jsx:43-80` 的共享 `Select` 明确是原生 `<select>` 的 drop-in 替代实现，实际渲染 `<SearchableSelect>`。
- `frontend/src/components/ui/searchable-select.jsx:198-221` 渲染的是 `<button id role="combobox" aria-haspopup="listbox" aria-expanded>`，选项是 `button[role="option"]`（`searchable-select.jsx:249-264`），**没有 `<option>` 元素**。
- `frontend/src/features/primer-design/GenomeContextPanel.jsx:1345-1363` 把 `aria-label={t("design.contextFeatureType")}` 传给 `Select`。

页面实测佐证（stage2 baseline）：

```json
{"hasNativeSelect": false,
 "allSelects": [],
 "filterCandidates": [{"tag": "BUTTON", "role": "combobox", "expanded": "false"}]}
```

**正确选择器**：`[role="combobox"][aria-label="注释类型"]`，选项为 `[role="option"]`。
另外：≥6 个选项时该下拉自动带搜索框（`searchable={searchable ?? options.length > 5}`），本例 8 项，实测 `filterHasSearchField: true`。

> 影响面提醒：任何按 `select[aria-label=...]` 或 `getByRole("combobox")` 之外的方式做 E2E/自动化的脚本都会在这里落空。

---

## 4. 环境不稳（已如实记录，不掩饰）

本机 `fork()` / `pthread_create()` 间歇性返回 EAGAIN，导致 Chrome 渲染进程被杀、标签页退化为 `about:blank`。原始输出片段：

```
GLib-GIO:ERROR:../../../gio/gtask.c:2415:g_task_thread_pool_init: assertion failed: (task_pool != NULL)
[893:893:1018:170728.546527:ERROR:base/threading/platform_thread_posix.cc:162] pthread_create: 资源暂时不可用 (11)
[570:570:1018/170007.122127:ERROR:third_party/crashpad/crashpad/util/posix/spawn_subprocess.cc:136] fork: 资源暂时不可用 (11)
bash: fork: retry: 资源暂时不可用
CDP command timed out: Runtime.evaluate
CDP WebSocket connect failed: WebSocket protocol error: Handshake not finished
Error: spawn bwrap EAGAIN
```

缓解措施（仅测试基础设施，不触碰产品代码）：页面每一步通过 `fetch` POST 到本地采集器 `127.0.0.1:8899`，把日志落到 `events.ndjson`，因此渲染进程崩溃后证据仍然完整。采集器跨进程简单请求，不写应用数据。

由此带来的两个已知测量限制，见 §6。

---

## 5. 筛选前后计数（6 → 5）的准确解释

- 窗口：上下文面板 `chr1:95,001–105,000`（10,000 bp），设计序列 `chr1:99,500–100,500`（1,001 bp）。
- 筛选前：`[data-feature-id]` = **6**，面板摘要「第 1 / 1 页 · 本页 1 条注释（另含 0 条祖先记录）· 窗口共 1 条」。
- 筛选后（选 `exon`）：`[data-feature-id]` = **5**，chip 变为「仅显示 exon」，**参考序列摘要元素消失**。

后端直连复核（同一窗口）：

| 查询 | total | 类型 |
| --- | --- | --- |
| 不带 type | 6 | `chromosome` ×1，`Mutator_TIR_transposon`、`helitron`×2、`LTR_retrotransposon`、`Tc1_Mariner_TIR_transposon` |
| `type=exon` | **0** | — |
| `type=cds` | 0 | — |

即：窗口内 1 条参考注释 + 5 条重复/TE 注释。选 `exon` 后参考注释被正确过滤掉（该窗口无 exon），剩下的 5 个 `data-feature-id` 全部来自**重复序列轨道**——重复序列是独立轨道而非「类型」（设计如此），不受类型筛选影响。空结果时摘要元素不渲染，故 `page_summary_after` 为 `null`。截图 `annotation-type-filter.png` 可见：注释类型显示 `exon (68,813)`、chip「仅显示 exon」、TE/重复序列「第 1/1 页 · 本页 5 条 · 窗口共 5 条」、参考区显示「窗口内暂无注释。」

> 备注：chr1:100000 附近注释极稀疏（整 10 kb 窗口仅 1 条参考注释），因此本次筛选前后差异绝对值很小。若要更强的筛选对比，建议换一个注释密集位点重跑。

---

## 6. 交互响应测量（附可信度说明）

`PerformanceObserver({type:'event', durationThreshold:16, buffered:true})` + `PerformanceObserver({type:'longtask', buffered:true})`，在**任何交互之前**安装。

- **长任务**：`longTaskCount = 0`，`longTaskOver50ms = 0`，累计 0 ms。含坐标提取与类型筛选两段交互。
- **INP 代理**：取得 `interactionId = 3662` 的 `pointerdown`/`pointerup`，`duration = 24 ms`，`processingStart - startTime = 1 ms`、`processingEnd - processingStart = 0 ms`（处理耗时几乎为 0，24 ms 主要在呈现延迟）。
  - **限制 1**：`isTrusted: false`。事件由 CDP/CDS 派发，DOM 合成事件本不应计入 Event Timing；此处 Chrome 仍给出了 `interactionId`，故按任务书记为「**取得代理值**，非实验室级 INP」。
  - **限制 2**：只观测到 1 次有效交互，样本量 n=1，**不构成 P50/P95**，不可作为性能基线。
  - **限制 3**：observer 安装于页面加载完成之后，**首屏加载阶段的长任务未被采集**。

API resource 耗时（`performance.getEntriesByType('resource')` 过滤 `/api/`，n=8，全部 200）：

| 耗时 | 请求 |
| --- | --- |
| 8.1 ms | `/api/v1/genomes?view=summary` |
| 6.2 ms | `/api/v1/genomes/52f066…` |
| 35.5 ms | `/features?page=1&page_size=100&type=cds&seqid=chr1&start=99500&end=100500` |
| 19.2 ms | `/region?seqid=chr1&position=100000&upstream=4999&downstream=5000` |
| 24.7 ms | `/feature-types?seqid=chr1&track=reference` |
| 42.1 ms | `/features?page=1&page_size=500…` |
| 20.5 ms | `/features?page=1&page_size=500…`（类型筛选后重取） |
| 14.6 ms | `/region?seqid=chr1&position=100000…` |

目录查询 `/feature-types?seqid=chr1&track=reference` 返回 `available: true`、`total: 173974`、`annotation_revision: null`，7 个真实类型——即目录侧车对本数据集可用，UI 的类型下拉有真实数据来源。

---

## 7. 本目录文件

| 文件 | 说明 |
| --- | --- |
| `README.md` | 本文件 |
| `result.json` | 结构化结果（阶段结果、API 计时、性能、环境错误） |
| `events.ndjson` | 页面 POST 上来的原始逐步日志（未加工，第一手证据） |
| `driver.js` | 阶段一脚本：模板 → 坐标开关 → chr1:100000 → 提取区域 → 计时采集 |
| `stage2-filter.js` | 阶段二脚本：读取类型下拉 → 选择 → 前后计数 → 计时采集 |
| `annotation-type-filter.png` | 筛选生效后的整页截图 |

---

## 8. 未完成 / 未验证

- 未做多轮采样，故所有响应数字为 n=1 单次记录，**不能当作性能基线**（AGENTS.md 要求 P50/P95）。
- 首屏加载长任务未观测（observer 安装过晚）。
- 筛选对比位点注释稀疏，建议在注释密集区域重跑以得到更有区分度的前后计数。
- 页面加载阶段的其他交互（分页、每页条数、轨道开关）本次未覆盖。


## 9. 独立复现（端口 8823，trusted 筛选点击）

同一证据任务在并发会话中又执行了一次（端口 8823，`--session` 隔离），结果另存为不覆盖本目录主文件：
[README-8823.md](README-8823.md)、[result-8823.json](result-8823.json)、
[annotation-filter-exon.png](annotation-filter-exon.png)、[annotation-type-options-open.png](annotation-type-options-open.png)、
[browser-session.log](browser-session.log)。

两次运行结论一致：筛选控件存在、8 个 option、选 `exon (68,813)` 后 `[data-feature-id]` **6 → 5**、chip「仅显示 exon」。
第二次运行的补充：

- API 10 个请求：min 6.0 / median 15.9 / max 46.3 ms，>200 ms **0** 个；
- 长任务 ≥50 ms **0** 个；
- Event Timing 中筛选交互是 **trusted click**，取得代理 INP **32 ms**（n=1；`durationThreshold=16` 会漏掉 <16 ms 交互并按 8 ms 量化，
  不能当 P50/P95 或性能基线）；
- 「提取区域」在该宿主上用 trusted 点击会让 renderer 崩溃，因此这一步用合成点击，只贡献长任务、不贡献 INP；
- repeat 轨计数器「本页 5 条」在筛选前后都是 5，不能用来交叉验证 reference 轨的 6→5。

本目录主 README 仍以 8822 首跑为正本；8823 为独立复现。两次都没改产品代码。
