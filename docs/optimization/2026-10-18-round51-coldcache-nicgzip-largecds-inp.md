# 第 51 轮：真实冷缓存 / 真实网卡 gzip / >500k CDS 大库 / 实验室 INP 口径

> 日期：2026-10-18（证据实测；文档定稿 2026-10-19）
> 状态：本轮**无产品代码变更**，全部是证据与文档更正
> 基线提交：`b353a19`
> 环境：AMD EPYC 7763 / 256 核 / HPC20D509 / Linux 7.0.0-38-generic / ext4 on `/dev/sdb` / Python 3.14.8 / Node 24.12.0
> 门禁：后端全量 **1950 passed / 1 skipped / 34 deselected, exit 0（348.79 s）**；Ruff 通过、版本同步通过、`git diff --check` 通过

本轮把第 49/50 轮遗留的 7 项开放项逐项处理，并对其中一项做了**反证**（见 §1）。

## 0. 本轮结论一览

| 开放项 | 状态 | 结果 |
|---|---|---|
| 正式 INP（n≥50 / 4s 分组 / 98 分位 / 限速，§6） | **部分关闭** | trusted 交互 106 次（正常）/ 48 次（限速），4 秒分组 + P98 + CDP 限速全部做完；但窗口数只有 9/5，**P98 必然落在最大值上，不构成 INP**（`constitutes_inp=false`） |
| 慢盘 / 冷盘（§2） | **冷盘关闭、慢盘仍未验证** | cgroup v2 `memory.reclaim` 真实驱逐成功（`mincore` 驻留 0.0）；慢盘无 root/FUSE/loop，**无法构造** |
| 真实跨网 RTT / gzip 墙钟（§3） | **关闭（同主机口径）** | 真实网卡 `10.133.20.92` + 真实 socket；gzip 实测交叉点 **RTT 181.09 ms / 8.28 Mbit/s**（region 2 MB） |
| >500,000 CDS 真实库（§4） | **关闭（合成库口径）** | 640,169 行 CDS 库，默认阈值**实测走 two-pass**，三配置 FASTA SHA 逐字节一致 |
| Escape 焦点归还 / Shift+Tab / Home+End / repeat 分页（§5） | **关闭** | Escape **73/73** 回到触发器（非 bug）；Shift+Tab 可达；Home/End 折叠态两类 combobox 一致无效（实现如此）、**展开态 searchable 无首/末项跳转**（缺口）；repeat 分页在 chr1 着丝粒窗口 **305 条 / 4 页**真实翻页成功 |
| **反证（新增）** | — | 第 49 轮的「冷缓存」数字**其实是热缓存**：本机 `posix_fadvise(DONTNEED)` 不驱逐任何页 |

---

## 1. 反证：第 49 轮的"冷缓存"从来没有冷过

第 49 轮把 `posix_fadvise(POSIX_FADV_DONTNEED)` 之后的状态叫"冷缓存"，并给出冷全量 2,126.5 ms、冷 page50 123.4 ms。
本轮用 `mincore(2)` 逐页查了驻留状态：

- 12 MB 的 `Zm-B73-REFERENCE-NAM-5.0_Zm00001eb.1.gff3.gz`：`after_touch` 驻留 **1.0** → `after_fadvise_dontneed` 仍是 **1.0**；
- 对照组（用 `O_DIRECT` 写出、从未被读过的文件）驻留 **0.0**，读一页后 **0.0156** —— 证明 `mincore` 探针本身可信，
  所以「fadvise 后仍 1.0」不是探针失灵，是**内核真的没有驱逐**。

结论：第 49 轮的"冷"数字应按热缓存读。已就地更正
[第 49 轮记录](2026-10-18-round49-memory-rtt-gzip-10k.md) 与 [10k 库证据](evidence/2026-10-18-real-10k-storage/README.md)。

**设备真读基线**（`O_DIRECT` 绕过页缓存，2 GiB 顺序读同一个真实 FASTA）：**210.2 MB/s**；
同样数据 buffered **11,603.2 MB/s** —— 同一块盘，缓存命中与真读差 **55×**。

## 2. 真实冷缓存（无 root）

能力判定（本机全部实测，原文在 `evidence/2026-10-18-slow-disk-cold-cache/raw/A*.txt`）：
`sudo` 被 `no new privileges` 挡住；`/dev/fuse` 不存在；没有 `/dev/loop*` 节点；
cgroup v2 顶层只读且 `io` 控制器不下放，但 **`memory` 控制器委派进 systemd user unit**，
`memory.max` 可写、`memory.reclaim` 存在且可写 —— 这就是无 root 的冷缓存入口。

关键机制与它踩到的坑：**页缓存按"第一次读它的 cgroup"计费**，`memory.reclaim` 只能回收本 cgroup 名下的页。
对已被别的 cgroup 缓存过的文件连续写 400 次 `memory.reclaim`，`chunks_issued=0`、全部 `EAGAIN`，
`mincore` 仍是 1.0 —— 所以必须先把库**复制成一份全新目录**（新 inode），再在同一个 unit 里预热、回收、计时。
（另外，「把进程内存撑过 `memory.max`」会被直接 `oom-kill`，实测 `status=9/KILL`。）

真实冷 vs 热（10k 合成元数据库，冷 n=10、热 n=5；每轮计时前都要求 `mincore` 驻留 ≈ 0）：

| 调用 | 冷 P50 | 冷 P95 | 冷 min/max | 热 P50 | 热 P95 |
|---|---:|---:|---:|---:|---:|
| `list_genomes_page(limit=50)` | **168.24 ms** | **2,663.10 ms** | 3.78 / 2,663.10 ms | 0.51 ms | 141.39 ms |
| `list_genomes_summary_page(limit=50)` | 0.56 ms | 0.69 ms | 0.51 / 0.69 ms | 0.53 ms | 0.55 ms |
| `list_genomes()`（全量 10k） | **127.53 ms** | **1,384.82 ms** | 108.34 / 1,384.82 ms | 116.04 ms | 123.99 ms |

诚实的读法：单轮方差极大（`memory.reclaim` 每次只释放一部分页，实测 8.2–100.7 MB），必须 P95 与 max 一起看；
`summary` 路径冷热都在 0.5–0.7 ms，因为**它根本不读每条元数据**；
这些是「**页缓存冷 + 进程内索引热**」，进程冷启动（索引重建）本轮未纳入。

慢盘：**仍未验证**。本机没有构造慢盘设备的能力，只能给出量级外推依据（210.2 vs 11,603.2 MB/s）。

证据：[慢盘/冷缓存证据](evidence/2026-10-18-slow-disk-cold-cache/README.md)

## 3. 真实网卡路径的 gzip 与 RTT 交叉点

第 49 轮的"远程"是 `httpx.ASGITransport(client=("10.0.0.5", ...))` 的进程内伪造。
本轮后端绑定 `0.0.0.0:8832`，同一进程同时在 `127.0.0.1:8832` 与 `10.133.20.92:8832`（真实网卡）可达，
中间件按**观察到的对端 IP** 决定压缩，于是构成真实对照组；客户端 `trust_env=False`（本机设了 `HTTP_PROXY=127.0.0.1:10808`，不关掉就测到代理）。

**真实 socket 实测 RTT**：loopback 1.0387 ms / 网卡地址 1.0938 ms（P50, n=30）。同主机不同网卡 IP **≠** 跨主机。

loopback 客户端即使带 `Accept-Encoding: gzip` 也**不压缩**、`Vary` 只有 `Origin`；
网卡地址客户端**压缩**、`Vary` 为 `Accept-Encoding, Origin` —— 中间件豁免判定在真实网卡路径上成立。

**2 MB region 响应**：服务端 `x-response-time` 在 gzip 开关两侧都是 ~22.5 ms，
客户端多花的 1,473 ms 全部是压缩时间（单独测 `zlib level=9` = 1,465.84 ms，与之吻合）。
也就是说 **LAN 上远程用户拿 2 MB region 响应多等约 1.47 s，什么也没换到**。

实测交叉点（chunk 模型，真实 socket，64 KiB/段）：

| 端点 | 交叉点单程注入 | 交叉点实测代理 RTT | 交叉点等效带宽 |
|---|---:|---:|---:|
| `region`（2,000,278 B → gzip 512,882 B） | 63.29 ms | **181.09 ms** | **8.28 Mbit/s** |
| `features?limit=500`（172,175 B → gzip 7,566 B） | 42.22 ms | 138.22 ms | 12.42 Mbit/s |

第 49 轮用解析式估的 ~8.7 Mbit/s 现在有了实测墙钟支撑（chunk 模型 5 档 + 2 档细化，region 20/60/80/100/120 ms）。
纯 latency 模型（只延迟首字节）两档都失败，代理直接断连，**未验证**。

延迟注入是**应用层 `asyncio.sleep`**，不等价 tc/netem；客户端与服务端同主机，**没有任何跨主机/广域网数据**。

证据：[真实网卡 gzip 证据](evidence/2026-10-18-remote-nic-gzip/README.md)

## 4. >500,000 行 CDS 的注释库分支（第 49 轮的缺口）

B73 只有 403,367 行 CDS，**永远走不到默认阈值触发的分支**。本轮造了一个 **640,169 行 CDS** 的库
（结构真实、数据合成：6 个 seqid / 6 分区 / 35,379 基因 / 正链 1,015,135 + 负链 504,554 /
CDS phase 0/1/2 = 259,669/190,599/189,901 / 21,246 个基因有多转录本 / 含 UTR）：

- **路径证明**：在 bench 进程里包装 `_scan_annotation` 计数（产品代码未改），默认配置**实测 2 次扫描 = 确实走 two-pass**；
  `=0` 两次；`=100000000` 一次。7 个基因全部符合。
- **对拍**：5 个探针基因 × 3 配置，每组合一个独立进程，返回 FASTA 的 SHA-256 **逐字节一致**（裸 sequence 与整个 payload 也一致）。
- **资源**（每配置 3 样本、每样本独立进程）：
  `SYNPROBE03` 单遍 7.729 s / 364.5 MiB vs two-pass 13.256 s / 243.3 MiB —— **峰值 RSS −33.3%**，墙钟 1.72×；
  扣掉提取前基线（≈111 MiB）后，提取自身 253 MiB → 132 MiB。默认配置与强制 two-pass 无法区分。
- **边界 6 用例全对**：行数**恰好等于**阈值 → 单遍（闭区间）；行数 −1 → two-pass；
  manifest 无 `type_counts` 但有 histogram → two-pass；两者都无 → 保守单遍；`=0` → two-pass；原库对照 → two-pass。

诚实边界：**数据是合成的**，不能当作真实注释库的性能/内存证据；每配置 3 样本，P95 没有当结论用；
只覆盖 2 基因 × 3 配置，未测并发/慢盘/极端基因。

证据：[>500k CDS 大库证据](evidence/2026-10-18-gene-cds-large-library/README.md)

## 5. 键盘与重复序列分页（全部可信 CDP 输入）

数据：真实 B73、后端 8833、浏览器 session `kbd3`，每一类键盘输入都是 trusted（非合成）。

### 4.1 Escape 焦点归还 —— **不是产品 bug**

第 50 轮 120-Tab 观察到"3 次里 1 次落到 BODY"，本轮 **73 次可信 Escape 全部回到「注释类型」触发器，
落到 BODY 0 次、落到 search input 0 次、其它 0 次**，异常落点明细是**空集**：

| 分组 | 前置状态 | 次数 | 回到触发器 |
|---|---|---:|---:|
| A | 打开 → 选中一项 → Escape（落下时菜单已关，焦点本就在触发器，Escape 是空操作） | 24 | 24 |
| B | 打开 → Escape（**菜单开着时按**） | 24 | 24 |
| C | 打开 → Escape → 立刻再打开 → Escape（8 次试验 × 2 次按下） | 16 | 16 |
| D | 打开 → ArrowDown → Escape | 8 | 8 |
| 预检 | — | 1 | 1 |

B/C/D 共 **48 次**由 `close(); triggerRef.current?.focus()`（`searchable-select.jsx:94-99`）完成交接，**48/48 成功**。
时间维度上，microtask 采样时焦点还在 search input，`setTimeout 0` 才落到触发器 —— 这是同步调用 + React 批处理，**不是竞态**；
第 50 轮那次 BODY 落点在本 harness 下**未复现**。

诚实边界：源码里有一个能解释那一次的机制（触发器 `disabled={featureTypesLoading && !featureTypes}`，
Escape 若恰在类型目录重取期间，`focus()` 对 disabled 按钮是空操作），但本轮 0 次观测到，只能记为**假设**；
探针记录的 `triggerDisabled` 全为 `false`。

### 4.2 Home/End / PageUp/PageDown —— 分三种情况，判词不同

| 场景 | 控件 | 实测 | 判词 |
|---|---|---|---|
| **折叠态**（菜单未开） | 注释类型（searchable）12 次 + 图谱窗口（非 searchable）4 次 | `aria-expanded` 不变、焦点不动、listbox 不出现、页面不滚动 | **实现如此，非缺陷**：两类 combobox 行为一致，说明不是 searchable 独有；`handleTriggerKeyDown`（`searchable-select.jsx:139-171`）只在 `!open` 处理 ArrowDown/Enter/Space/ArrowUp；ARIA APG 把折叠态 Home/End 列为**可选键** |
| **展开态 searchable** | 注释类型（8 选项），焦点在 `input[type=search]`（设计如此） | Home ×2、End ×2 **全无效**，`aria-activedescendant` 不变（option-0→option-0、option-2→option-2）；**同一次会话里 ArrowDown ×2 生效**（option-0→1→2） | **可用性缺口**：search input 确实拥有方向键，只是没实现 Home/End（`handleSearchKeyDown:173-186` 只有 ArrowDown/ArrowUp/Enter），于是 searchable 下拉**没有任何跳到首项/末项的方式**。同一组件非 searchable 有、searchable 没有，属**组件内部不一致**；但不是 APG 违规（弹出层 Home/End 也是可选键） |
| **展开态非 searchable** | 图谱窗口（3 选项）、参考模板（3 选项） | **Home 生效 3/3、End 生效 3/3**，`aria-activedescendant` 与活动项同步变化（option-1→option-0 即 10 kb；option-0→option-2 即 50 kb） | **已实现**，这是"searchable 才没有"的直接对照证据 |

**要不要改产品**：`searchable-select.jsx` 的 search input 增加 Home/End → 首项/末项，是低风险、
有明确对照（非 searchable 已经这么做）的一致性修复。但本轮是测量轮，**未改产品代码**；
若实施，必须同时加组件测试（searchable 与非 searchable 两条路径）。

### 4.3 Shift+Tab 反向可达 —— 可达

从最后一个可聚焦元素起 **54 次可信 Shift+Tab 命中注释类型触发器**，每一步都核对 `shiftKey === true`
（排除误记成普通 Tab）；正向 64 次 Tab 同样命中。

### 4.4 重复序列分页 —— 找到最密窗口并真实翻到第 2 页

第 49/50 轮用的 chr1:1,000,000 窗口只有 25 条重复特征（小于页长），**结构上就翻不到第 2 页**。
本轮做了三段式扫描（5 Mb 粗扫 → 250 kb 细化 → 50 kb 精扫，chr1–chr10 逐条独立跑，每条 115 次请求，
排序键取接口 `total`）：最密 50 kb 窗口是 **chr1:137,225,001–137,275,000（1-based closed），305 条重复特征**
（299 条 `centromeric_repeat` + 3 条 Gypsy_LTR + `repeat_region` + `LTR` + `TSD` —— **就是着丝粒**），
同窗口 reference track 只有 1 条。十条染色体排名：chr1 305 > chr10 285 > chr5 283 > chr6 281 > chr7 277 > chr4 162 > chr8 112 > chr3 97 > chr9 79 > chr2 77。

UI 上（坐标 chr1:137,250,000、图谱窗口 50 kb）：

- 默认每页 500 → 只有 1 页（`第 1 / 1 页 · 本页 305 条 · 窗口共 305 条`），翻页按钮 **disabled**，点击无变化；
- **每页条数改 100 → 4 页**，点「下一页」文案 `第 1 / 4 页` → `第 2 / 4 页`，
  且两页各 100 个 `data-feature-id` **集合完全不同、0 个交集**（第 1 页首项 `CRM2_7577nt`…，第 2 页首项 `CentC…`）—— **文案 + 条目双证据**；
- 点「上一页」可原路返回，同样双证据；每个状态「本页 N 条」都等于实际绘制条数，**无空页、无重复 id**。

两个附带发现：

1. **UI 没有跳页控件**（重复序列分页行只有上一页/下一页 + 每页条数），所以「跳页」是**未验证（控件不存在）**，不是验证失败；
2. 翻页后焦点通常留在被点的按钮上，但**当翻页使该按钮变 disabled 时焦点掉到 BODY**（例如在第 2 页点「上一页」回到第 1 页）——
   记为一个真实的可访问性瑕疵，尚未修。

### 4.5 两个环境坑（别的验证者大概率会踩）

1. `fetch(keepalive: true)` 在 Chromium 有 **64 KiB 硬上限，超限静默丢弃且不报错** —— stage2 的 ~100 kB 结果曾整块消失，
   表现为"上一轮的 partials 停在原地"，极难排查。按 payload 大小决定是否 keepalive，并把结果挂到 `window.__D.result` 供 `ab eval` dump。
2. 把 `collector.py` / `marker.py` 放进子目录时，采集器与 marker 都写 `scripts/events.ndjson`；
   shell 循环里 `grep` 的路径必须一致，否则 marker 循环会永远空转不退出。

证据：[键盘与重复序列分页证据](evidence/2026-10-18-keyboard-repeat-paging/README.md)



## 6. 实验室 INP 口径（做完但**不构成 INP**）

场景（真实 B73、chr1:1,000,000、窗口 10 kb、提取结果 `#design-sequence`=1001 / `[data-feature-id]`=49）：

| 场景 | 轮次（有效/总） | trusted 条目 | 去重交互 | 4 秒窗口 | 窗口值 P98 | long task |
|---|---|---:|---:|---:|---:|---:|
| 正常 | 59/62 | 310（自 1,113） | **106** | **9** | **48 ms**（rank 9/9 = max） | 0 |
| 限速 CPU 4× / RTT 50 ms / 10 Mbps | 26/27 | 137（自 860） | **48** | **5** | **248 ms**（rank 5/5 = max） | 14（最长 217 ms） |

- 聚合按 web-vitals 口径：只算 `interactionId>0` 的 trusted 条目 → 每个 interactionId 取最大 → 相邻交互空闲 >4 s 切窗口
  → 每组取组内最长 → P98（最近秩）。另用上游 web-vitals v5 `InteractionManager` 公式交叉校验（正常 32 ms / 限速 248 ms）。
- **两个场景都是 `constitutes_inp=false`**：窗口数 9/5 远小于 50，最近秩 P98 必然落在最大值上，
  所以 48 ms / 248 ms 读作「**本次运行最差的一次交互**」，不是尾部分位数。要报 INP 至少需 50 交互 + 50 窗口。
- **CDP 限速可用**，三条生效证据：CPU 忙循环 10.9 → **46.0 ms**、`fetch /api/v1/health` 1.9 → **55.5 ms**、
  同一段 4 轮注释类型交互的最长交互 **32 → 64 ms**。
- 口径限制：`durationThreshold=16` 漏报 <16 ms 交互（只能读上尾）、Chromium 量化到 8 ms（四个场景 `non_multiple_of_8ms=0`）、
  trusted 点击墙钟含 CDP 往返是**上界**；「提取区域」刻意用合成点击（trusted 会崩 renderer），这段工作量**未计入**；
  4 秒窗口是刻意用 5 s 空闲切出来的（实测相邻交互平均间隔 906 ms，连续 burst 会挤成 1 个窗口），并同时给出无空隙参考值。
- 被剔除的无效轮：正常 3/62、限速 1/27，**全部是「查看说明」弹层**；其余四类轮次 100% 真正提交了状态变化。

过程中修掉两个真 bug（都在证据脚本里，非产品代码）：
`ab.sh get cdp-url` 返回的是 **browser** 端点（只有 browser 级域，`Runtime.evaluate` 报 `-32601`），
以及 `Runtime.evaluate` 拒绝顶层 `return`（`Illegal return statement`）。

证据：[实验室 INP 证据](evidence/2026-10-18-lab-inp/README.md)

## 7. 门禁

| 项 | 命令 | 结果 |
|---|---|---|
| 后端全量 | `OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 .venv/bin/python -m pytest tests/ -q -rs`（去代理环境） | **1950 passed / 1 skipped / 34 deselected, exit 0（348.79 s）** |
| Ruff | `RAYON_NUM_THREADS=1 .venv/bin/python -m ruff check primer3 tests` | exit 0 |
| 版本同步 | `.venv/bin/python scripts/check-version-sync.py` | `Version sources are in sync.` |
| 资源对账 | `diff -rq frontend/dist primer3/web_assets` | 无差异（本轮未改前端，未重建） |
| 空白检查 | `git diff --check` | exit 0 |

前端本轮无代码变更，沿用第 45 轮 **627 tests / 87 files**（lint/build/同步/预算通过）。

## 8. 本轮没有做的事

- 没有改任何产品代码、测试或科学判据（Tm 模型、3′ 规则、评分常量、坐标语义、上传上限、内容寻址、设计默认值一律未动）；
- 没有做真实慢盘（无权限）、没有做跨主机/广域网测量、没有把中间件改成按载荷设阈值（那是产品决策，需单独设计与验证）；
- 没有取得可宣称的 INP（窗口数不足，结论按 n/N 分位记录）；
- 没有 push。

## 9. 证据目录

- [慢盘/冷缓存](evidence/2026-10-18-slow-disk-cold-cache/README.md)
- [真实网卡 gzip / RTT](evidence/2026-10-18-remote-nic-gzip/README.md)
- [>500k CDS 大库（§4）](evidence/2026-10-18-gene-cds-large-library/README.md)
- [实验室 INP](evidence/2026-10-18-lab-inp/README.md)
- [键盘与重复序列分页](evidence/2026-10-18-keyboard-repeat-paging/README.md)
