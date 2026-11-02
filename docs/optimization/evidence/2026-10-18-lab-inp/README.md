# 2026-10-18 实验室 INP 证据（web-vitals 口径，真实 B73 数据 + CDP trusted 交互）

> 日期：2026-10-19（运行）　状态：**验证证据（正常 + 限速两场景均取到 raw 条目与聚合值）**
> 基线提交：`b353a1966545977ad3889cb19b272f3a3b0bb920`
> `docs(browser): finalize keyboard/INP evidence with 5/5 filter rounds`
> **无产品代码改动**；本目录是本次唯一写入目标；未改 `docs/README.md` / `plan.md`；未做任何写式 git 操作。
> **诚实前提：下面所有数字都是实验室单页面值，不是 INP**。原因见 §6。

## 1. 一句话结论

在真实 B73 v5 数据、`chromosome=chr1`、位置 `1,000,000`、窗口 10 kb 的页面上：

| 场景 | trusted 交互数 | 4 秒窗口数 | 窗口值 P98 | 该数字的真实含义 | long task |
|---|---:|---:|---:|---|---:|
| 正常（不限速） | **106** | **9** | **48 ms** | 9 个窗口值的最近秩 P98 = 第 9/9 名，**即本次运行的最差一次交互** | **0** |
| 限速（CPU 4× / RTT 50 ms / 10 Mbps） | **48** | **5** | **248 ms** | 5 个窗口值的最近秩 P98 = 第 5/5 名，**同样是本次运行的最差一次交互** | **14**（最长 217 ms） |

限速让同一个 P98 口径的数值从 48 ms 涨到 248 ms（**5.17×**），并把 long task 从 0 抬到 14。
**两个场景的 `constitutes_inp` 都是 `false`**（窗口数 9 / 5 远小于 50），详见 §6。

## 2. 环境与指纹

| 项 | 值 |
|---|---|
| 主机 | `HPC20D509`，AMD EPYC 7763 64-Core，256 核，MemTotal 1,051,887,600 kB，Linux 7.0.0-38-generic |
| 浏览器 | Headless **Chrome/154.0.8037.92**，`agent-browser` CLI，CDP `Input` 域 = **trusted** 事件 |
| 后端 | `python -m primer3.web`，`127.0.0.1:**8830**`，`GET /api/v1/health` → **200** `{"status":"ok","service":"primer-web"}` |
| 数据 | `.tool-tmp/real-check/data` → `primer-data/uploads`，**1014** 个文件，**16,770,943,946 B**，`path:size` sha256 `51787263ac4ec3e9ed350325e9847205cff3ba8c238cb684338024b52cc0c50e` |
| Python | 3.14.8，`websockets` 17.1 |
| 页面 | `http://127.0.0.1:8830/#/primer-design` |

完整机器可读指纹：[`raw/env.json`](raw/env.json)、[`raw/dataset.json`](raw/dataset.json)。

## 3. 方法（口径逐条写清）

### 3.1 交互怎么来的（trusted）

- 页面注入 `PerformanceObserver({type:'event', durationThreshold:16, buffered:true})` + `longtask`（[`boot.js`](boot.js)）。
  Chromium 的 Event Timing **只报 trusted 输入**，`el.click()` / `dispatchEvent` 永远不出现，
  所以本文件里每一条 `interactionId > 0` 的条目**按构造就是真实用户输入**。
- 所有点击走 `cdp_client.CDP.click_point()`：`Input.dispatchMouseEvent` 的
  `mouseMoved → mousePressed → mouseReleased`，与 `ab.sh click` 同一条输入通道 → **trusted**。
- 每轮开始前 `ensure_listbox_closed()`：若 `[role=listbox]` 还开着，先发 trusted `Escape`，
  再断言 `aria-expanded=false` / listbox 消失；仍然开着就判该轮无效并记录。
  本次正常运行**触发过 1 次**强制 Escape（`forced_escapes=1`）。
- 点击前用 `window.__point()` 做 `elementFromPoint` 命中校验，**遮挡就不点**，该轮记为无效。

### 3.2 交互种类与有效性

| 轮种类 | 正常场景 | 限速场景 | 有效率 |
|---|---:|---:|---|
| `annotation-type-filter`（注释类型 combobox 开+选） | 30 | 12 | 30/30、12/12 |
| `context-window-size`（图谱窗口 combobox 开+选） | 8 | 4 | 8/8、4/4 |
| `feature-page-size`（每页条数 combobox 开+选） | 8 | 4 | 8/8、4/4 |
| `context-help-open-close`（查看说明 开+关） | 6 | 3 | **3/6**、**2/3** |
| `context-zoom`（放大/缩小图谱） | 10 | 4 | 10/10、4/4 |
| **合计** | **62 轮 / 59 有效** | **27 轮 / 26 有效** | |

一轮 = 2 次 trusted 点击（开控件 + 提交选择 / 开+关说明），缩放轮 = 1 次，
所以正常场景共 **114** 次 trusted 点击、限速场景 **50** 次。

**无效轮（剔除，如实记录）**：正常 3 轮、限速 1 轮，**全部是 `context-help-open-close`**：

- 第 3 个「查看说明」触发器在该时刻**不存在**（`window.__point` 返回 `null`，`why=element not found`）；
- 另有 1 次点击本身 `ok=true`，但 `aria-expanded` 没有变成 `true`（弹层没真正打开）。

其余四类轮次 100 % 真正提交了状态变化（`committed=true`，并记录了 `[data-feature-id]` 前后计数），
例如正常场景第 4 轮：`gene → mRNA`，chip「仅显示 gene」→「仅显示 mRNA」，特征节点 4 → 4，
本轮 20 条 Event Timing 条目 / 6 条 trusted，本轮最长 24 ms。

### 3.3 4 秒分组为什么有多个窗口

正常场景实测**相邻交互平均间隔 906 ms**。如果一口气打完 106 次交互，
按 4 秒规则它们会挤成**一个**窗口，P98 必然退化成「最差的一次交互」。
为了让 4 秒分组真的产生多个交互窗口，驱动脚本把交互切成块、块间**故意空闲 5 秒**
（`--block-size 10 --block-gap-s 5`；限速场景 `--block-size 8 --block-gap-s 5`），
模拟一次会话里的若干段独立交互段。这是**测量设计选择**，在此显式声明。
`result.json` 里同时给出 `single_burst_reference`（完全不留空隙、只有 1 个窗口时的值），
两个口径都写着，不藏。

### 3.4 聚合算法（`analyze_inp.py`，与 web-vitals 口径对齐）

1. 只保留 `interactionId > 0` 的 Event Timing 条目（trusted only）；
2. 每个 `interactionId` 合成一次交互，时延 = 该交互各条目 `duration` 的**最大值**（web-vitals 的 `_latency`）；
3. **4 秒分组**：相邻两次交互之间**空闲时间**（上一交互结束 → 下一交互开始）> 4000 ms 就开新窗口；
4. 每个窗口取组内最长交互作为窗口值；
5. `P98 = 最近秩`（`rank = ceil(0.98 × n)`，1 基）。

同时给出两个交叉校验：

- `windows_start_to_start_rule`：把「4 秒」读成首尾开始之差的另一种口径；
- `upstream_web_vitals_v5_formula`：上游 `InteractionManager._estimateP98LongestInteraction`
  的真实公式 —— 取 10 个最长交互，`index = min(9, floor(nInteractions/50))`。
  正常场景 `n=106 → index=2` → **32 ms**；限速场景 `n=48 → index=0` → **248 ms**。

## 4. 数字

### 4.1 正常场景（stage3）

- 墙钟 **95.5 s**，交互跨度 95.1 s，62 轮 / 59 有效，114 次 trusted 点击
- 原始 Event Timing 条目 **1113** 条，其中 `interactionId > 0` 的 **310** 条（其余 803 条是无 interactionId 的
  `mousemove/pointermove` 等）→ 去重后 **106** 次交互
- 交互时长：min 16 / **P50 24** / **P95 32** / max **48** / mean 21.4 ms；**非 8 ms 倍数的条目 = 0**
- 9 个窗口的窗口值：`[32, 32, 32, 48, 24, 16, 16, 24, 24]` → **P98 = 48 ms（第 9/9 名 = max）**
- `longtask` = **0**
- 上游 v5 公式 → **32 ms**

### 4.2 限速场景（stage4）

CDP 参数：`Emulation.setCPUThrottlingRate {rate: 4}` +
`Network.emulateNetworkConditions {offline:false, latency:50, download/uploadThroughput: 1310720 B/s = 10 Mbps}`。

**限速生效的证据（三条，互相独立）**

| 探针 | 限速前 | 限速后 | 倍数 |
|---|---:|---:|---:|
| CPU 忙循环（页面内 4×10⁶ 次 `Math.sqrt`） | 10.9 ms | **46.0 ms** | 4.2× |
| 网络 `fetch('/api/v1/health')` | 1.9 ms | **55.5 ms** | 29× |
| **同一段 4 轮注释类型交互的最长交互** | **32 ms** | **64 ms** | 2.0× |

第三行是「同一交互，限速前后」的直接对照：stage4a / stage4b 用**完全相同的轮次序列**
（`--filter-rounds 4`，其余为 0）在同一会话里前后各跑一次，只有 throttling 这一项变化。

- 墙钟 **44.3 s**，27 轮 / 26 有效，50 次 trusted 点击
- 原始条目 **860** 条，trusted **137** 条 → **48** 次交互
- 交互时长：min 16 / **P50 32** / **P95 168** / max **248** / mean 58.2 ms；非 8 ms 倍数 = 0
- 5 个窗口的窗口值：`[88, 248, 216, 168, 152]` → **P98 = 248 ms（第 5/5 名 = max）**
- `longtask` = **14**，最长 **217 ms**（正常场景为 0）
- 上游 v5 公式 → **248 ms**

### 4.3 正常 vs 限速

| 指标 | 正常 | 限速 | 比值 |
|---|---:|---:|---:|
| 窗口值 P98 | 48 ms | 248 ms | **5.17×** |
| 交互 P50 | 24 ms | 32 ms | 1.33× |
| 交互 P95 | 32 ms | 168 ms | **5.25×** |
| 交互 max | 48 ms | 248 ms | 5.17× |
| long task 数 | 0 | 14 | — |
| long task 最长 | — | 217 ms | — |

## 5. 复现

必须**单次 Bash 调用**跑完（每次 Bash 调用独立 PID namespace，浏览器 daemon 不跨调用存活）：

```bash
cd /mnt/data02/T25ronglin/code/primer
bash docs/optimization/evidence/2026-10-18-lab-inp/run_lab_inp.sh
```

脚本内部依次做：stage0 环境/数据指纹 → stage1 起后端（8830）+ `/api/v1/health` 200 +
打开页面 + 打通 CDP → stage2 单次 eval 完成模板/坐标/chr1/位置/合成点击提取区域 →
stage3 正常场景 → stage4a/b/c 限速探针 + 限速场景 → stage5 聚合 → 退出时
`ab.sh --session labinp close` + kill 后端。

只重跑聚合（纯文件操作，不需要浏览器）：

```bash
cd docs/optimization/evidence/2026-10-18-lab-inp
../../../../.venv/bin/python analyze_inp.py \
  --entries raw/stage3-entries.json --entries raw/stage4-entries.json \
  --entries raw/stage4a-probe-normal.json --entries raw/stage4b-probe-throttled.json \
  --env raw/env.json --out result.json
```

## 6. 限制（必须与结论一起读）

1. **这不是 INP。** 窗口数只有 9 / 5，最近秩 P98 必然落在最后一个元素上，
   也就是「本次运行的最差一次交互」。`result.json` 里 `constitutes_inp = false`，
   `p98_collapsed_onto_the_max = true`。**要报成 INP，至少需要 50 次交互且 50 个窗口**，
   本次两个条件都不满足。表中请读作「n/N 分位」。
2. **`durationThreshold=16` 系统性漏报。** 快于 16 ms 的交互**根本不产生条目**，
   所以这是一条上尾代理，不能反推「没有更差的交互」，也不能算均值/总量。
3. **Chromium 把 duration 量化到 8 ms。** 四个场景的 `non_multiple_of_8ms` 全为 0，
   16/24/32/48/64/88/152/168/216/248 全是 8 的整数倍 —— 分位数的分辨率因此最细也只有 8 ms。
4. **trusted 点击的墙钟是上界。** 每次点击都含 agent-browser/Node → CDP 的往返，
   不是交互本身；`interaction_phase_wall_s`（95.5 s / 44.3 s）只用于对照，不能当交互耗时。
5. **实验室单页面、单浏览器、单主机、单数据集指纹**，无 RUM、无多会话、无长时间采样；
   不代表线上分布。
6. **4 秒窗口是被脚本用 5 秒空闲切出来的**（见 §3.3），这是为了检验 4 秒分组这一步本身；
   无空隙的 `single_burst_reference` 也一并给出（正常 48 ms / 限速 248 ms，与 P98 相同，
   因为窗口内最大值就是全局最大值）。
7. **「提取区域」是合成点击**（trusted 点击该按钮在宿主线程压力下会崩 renderer），
   合成输入不进 Event Timing，因此它只可能贡献 long task，**不可能污染 INP 口径**；
   也意味着这一段的工作量**没有被计入**本证据。
8. **long task 只记录、未参与聚合。** 限速场景 14 个 long task（最长 217 ms）说明主线程确实被
   阻塞，但 INP 口径只看交互时延，两者不要混着引用。
9. **无效轮已剔除并留痕**：正常 3/62、限速 1/27，全部是说明弹层；这些轮次的点击**仍然产生了
   Event Timing 条目并被计入**（它们是真实输入，只是没有提交状态变化），
   `result.json → scenarios[].rounds.invalid_reasons` 有逐轮原因。
10. **上游公式与本文口径不同**：web-vitals v5 实际用的是 `floor(n/50)` 索引进「10 个最长交互」，
    在 n=106 时给 32 ms，而 4 秒窗口口径给 48 ms。两个值都列在 `result.json`，不取其一冒充。

## 7. 本轮修掉的两个真 bug（都在证据脚本里，不在产品代码）

1. **`ab.sh get cdp-url` 返回的是 browser 端点，不是 page 端点。**
   `ws://host:port/devtools/browser/<uuid>` 上只有 browser 级域：
   `Browser.getVersion` 成功，但 `Runtime.evaluate` / `Page.enable` 直接返回
   `{'code': -32601, 'message': "'Runtime.evaluate' wasn't found"}`。
   第一次尝试就是这样挂掉的（证据保留在 [`raw/attempt1-browser-endpoint/`](raw/attempt1-browser-endpoint/)）。
   修复：[`cdp_client.open_page_session()`](cdp_client.py) 先走 DevTools HTTP 发现端点
   `http://host:port/json/list` 拿 page target 自己的 websocket；拿不到再退回
   `Target.attachToTarget(flatten=True)`，把 `sessionId` 挂在每个命令上。
   本次实际走的是 http-discovery（见 `raw/stage1-cdp-check.json → page_target.how`）。
2. **`Runtime.evaluate` 拒绝顶层 `return`。** 原
   `"window.__P.events.length = 0; ...; return true;"` 抛
   `SyntaxError: Illegal return statement`；改成 IIFE。
   另外修了两个统计口径问题：`dump_rounds()` 漏了 `await`（jsonl 一直是空的），
   `expected_trusted_clicks` 公式漏算了非 help 轮的开控件那次点击（114 被报成 68）。

## 8. 工件

| 文件 | 内容 |
|---|---|
| [`result.json`](result.json) | **主结果**：四个场景的聚合、窗口明细、verdict、环境指纹 |
| [`raw/stage1-cdp-check.json`](raw/stage1-cdp-check.json) | CDP 通道证明 + browser/page 端点差异 |
| [`raw/stage2.json`](raw/stage2.json) | 后端 + 页面就绪、模板/坐标/chr1/位置/提取结果 |
| [`raw/stage3-entries.json`](raw/stage3-entries.json) | 正常场景：raw Event Timing 条目 + 逐轮记录（**主样本**） |
| [`raw/stage4-entries.json`](raw/stage4-entries.json) | 限速场景：同上 + `throttle` 生效探针 |
| [`raw/stage4a-probe-normal.json`](raw/stage4a-probe-normal.json) / [`raw/stage4b-probe-throttled.json`](raw/stage4b-probe-throttled.json) | 同一段 4 轮交互，限速前后对照 |
| [`raw/stage{3,4}-rounds.jsonl`](raw/) | 每轮即时落盘（崩溃也能留证据） |
| [`raw/env.json`](raw/env.json) / [`raw/dataset.json`](raw/dataset.json) | 机器 / 数据集指纹 |
| [`raw/backend.log`](raw/backend.log) / [`raw/run.log`](raw/run.log) | 后端与编排日志 |
| [`raw/attempt1-browser-endpoint/`](raw/attempt1-browser-endpoint/) | 失败尝试 1 的原始报错（§7.1） |
| [`raw/preflight-smoke/`](raw/preflight-smoke/) | 正式跑之前的 3 轮冒烟产物 |
| [`cdp_client.py`](cdp_client.py) / [`lab_inp.py`](lab_inp.py) / [`boot.js`](boot.js) / [`analyze_inp.py`](analyze_inp.py) | 驱动与聚合脚本（均非产品代码） |
| [`run_lab_inp.sh`](run_lab_inp.sh) | 单次调用可复现入口 |

### 截图

![注释类型 searchable listbox 打开（trusted 点击触发器，8 个选项）](shots/annotation-type-listbox.png)

![正常场景结束时的页面状态：每页条数已被改到 250 条，注释类型=全部，chr1:995,001-1,005,…](shots/normal-end.png)

`shots/throttled-end.png` 为限速场景结束时的同一页面状态。

## 9. 未验证 / 仍开放

- 真正的 INP（需要 RUM 或 ≥50 交互 + ≥50 窗口的现场数据；本次两个条件都不满足）。
- `durationThreshold < 16` 的快交互分布（本证据按构造看不到）。
- 其它浏览器、真实触屏/键盘序列、移动端视口。
- 限速参数的其它档位（本次只测了 CPU 4× + RTT 50 ms / 10 Mbps 这一档）。
- 说明弹层第 3 个触发器缺失的成因（本轮只记录现象，未定位机制）。
