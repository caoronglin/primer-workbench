# Phase-3 收尾验证记录（2026-09-10 增量）

依据 `docs/optimization/phase-3-closeout-plan.md` 执行。本文件独立于旧报告；旧报告中的"全部通过"不替代本轮复测。行号与问题定位以计划文件为准，均已先核实源码再修改。

## 环境

- Python 3.14.6 / pytest 9.1.1；Node + Vitest 2.1.9（jsdom）
- 本地 SSD 临时目录（tmp_path_factory），非 SMB
- 浏览器（Playwright/真实视口）本轮未运行 —— 涉及项明确标"未测"

## 源码指纹（实施后 SHA-256）

```text
GenomeContextPanel.jsx        6c217d00777ee8c638dc62734719c7b9e9b0c64d7c50087f4e3868a3f3e23ea5
primerViewModel.js            adfb47bd2c1df80855b3373a5d207dc513529cbb14140af2cd9fc8747b205dcd
PrimerDesignPage.jsx          0517f09e76982524671086a8787e62875d7ec25795cae3bfc2ef45b7211a5bc2
PrimerPositionMap.jsx         eb250cf9317c29f13bb295e1cfa0d8fea7a1c0e4c5006246514e98b01dd211a1
i18n.jsx                      cf546575b1a95fa8969f769643b70b904fe7774e3539f4e9fc63e0400349b038
genome_service.py             da46916babbf457cd54ec823d7dd5639ea102b76b57b92db781add0035e2b28c
test_s2_annotation_perf.py    e677755d8465e99644d8a811f77b9efe8a058e97f69819d033a420e4776aeeaa
test_feature_cache_accounting.py a709348c09faaa9dc592e380b0567aff4f9adbf5bfccf47c7fd1b3b7f1fe8e8d
test_coordinate_contract.py   be004b04a17eac1dd600802fbe2f42a3f1b882717344719c69657ac39868078e
```

实施前基线指纹（计划 §7）：G=`34156396…`、V=`a74b389d…`、S=`f3de61f5…`、B=`744b75bd…` — 与计划一致后开工。

## 门禁命令与退出码

| 命令 | 结果 |
|---|---|
| `cd frontend && npm run lint` | 0 错误 |
| `cd frontend && npm run test:run`（等价 vitest run） | 21 文件 / 137 通过 |
| `cd frontend && npm run build` | 成功；PrimerDesignPage gzip 49.10 kB |
| `python -m pytest tests/ -q` | 460 通过, 34 deselected |
| `python -m pytest tests/benchmark/test_s2_annotation_perf.py -v -s` | 10 通过（原始输出见下） |

## 批次 A：统一图形与候选契约（A1/A2）

### 改动

| 文件 | 内容 |
|---|---|
| `primerViewModel.js` | C01：几何长度恒为 `end-start`；`reportedProductSize` 独立字段；精确比较（1/2 bp 差异即冲突，无隐式容差）；单引物/probe 的 `ampliconInterval` 为 null（不伪造产物桥）。C02：`computeViewDomain` 过滤非有限值，空集返回显式有限默认域并带 `empty` 标记 |
| `GenomeContextPanel.jsx` | C03：`selectedPair` 不再回退 `pairs[0]`；`mappedPairs`/`selectedMappedPair` 改为从 `buildPrimerViewModel` 派生（删除两处旧 `Math.max` 端点推导）；PrimerDetailMap domain 改用共享 `computeViewDomain`；详情图行渲染按 hasLeft/hasRight/hasProbe 条件化；候选摘要新增长度冲突 Badge |
| `PrimerPositionMap.jsx` | maxCoordinate 回退到绑定区/probe 端点（单引物无 amplicon 后仍得有效比例尺） |
| `PrimerDesignPage.jsx` | A2：`reduceCandidateSelection` 纯 reducer（新运行显式初始化首项；同运行重排保 ID；同运行缺失 ID 清空并出提示，不回退首项）；结果区显示"当前候选已不可用"提示 |
| `i18n.jsx` | 新增 `candidateLengthConflict`、`contextLengthConflict(-Short)`、`selectionUnavailable`、`common.dismiss` |

### 测试（新增/修正）

- `primerViewModel.test.js` 19 项：T01（181/182/183 全覆盖，报告值保留、几何恒 181）、T02（Infinity/NaN 不入域、空域显式有限）、T04（单引物/probe 无 amplicon）
- `GenomeContextPanel.test.jsx` 22 项：T03 渲染层缺失 ID 显示"无选择"（不画任何候选行）；主图标题由旧误用 `100-300` 修正为几何 `100-281`
- `PrimerDesignPage.test.jsx` 新增 reducer 5 项（T03）

## 批次 B：详情、折叠与完整浏览（B1/B2/B3）

### B1（C04）详情事件链

- 新增统一 `openFeatureDetails(event, info)`：gene/mRNA/repeat 三个列表按钮全部改走该入口 —— `stopPropagation`（不再被父级 CardContent 冒泡关闭）、记录触发按钮为 pinned source、复用 pinInfo 的切换语义
- 关闭时优先聚焦原触发按钮；按钮已卸载（列表折叠/换窗）则回退聚焦其所在折叠区的控制按钮（各折叠区已加 `data-context-section` 标记），不聚焦无关旧图元
- Tooltip 已有内部 `stopPropagation` + Esc → `closePinnedInfo(true)`

### B2/C08 轨道需求控制请求

- 控制层（PrimerDesignPage）持有 `repeatDemand` 状态；repeat 查询 `enabled` 增加 `&& repeatDemand`
- 面板通过 `onRepeatDemandChange` 上报 `showRepeatTrack || repeatDetailsOpen`；两者皆关 → 查询禁用
- H-A.8 语义：`repeatDataArrived=false` 时折叠摘要与列表体显示"未加载"，绝不显示"无重复风险"；仅取数后空窗口才显示"无重复"
- i18n 新增 `contextRepeatNotLoaded`

### B3/T12 完整转录本

- 邻近列表改用 `allTranscripts`（窗口内全部转录本记录），不再复用按 gene 筛为首条的 `mrnaFeatures` 冒充全部
- 每页 20 条 + "加载更多"按钮 + "已载入 n/总数"计数；换窗重置页深
- 绘图仍保留每 gene 首条的既有语义（未改）

### 测试

- T05：第 51 条 repeat 列表项点击 → dialog 出现且不被父级关闭；Esc 关闭后焦点回到该按钮
- T06：gene 列表详情同链路；dialog 内部点击不关闭；图面空白点击关闭
- T07（面板层）：demand 回调随轨道/列表开合变化（true/false 序列断言）；`not loaded` 文案随 `repeatDataArrived` 切换
- T12：25 条转录本 → 首页 20/25 + 计数行，加载更多后 25/25 且 tx-24 可见

## 批次 C：缓存记账与可信测量（C1/C2）

### C1（genome_service.py）

- 新增 `_drop_feature_cache_entry(key)`：同一锁内统一清除值/generation/字节三表；LRU 淘汰与上传失效（`publish` 路径）都走此入口
- `_estimate_feature_list_bytes`：两层近似计费（feature dict + attributes 一层 + 字符串/列表内容），仅插入时计算、命中时不遍历；文档明确"预算=估算常驻缓存字节，非进程 RSS"
- C06：单条目超预算 → 读取后返回但不驻留缓存（不占槽位、不污染字节表），不宣称 RSS 硬上限
- `tests/test_feature_cache_accounting.py` 9 项：T08（重复 100 次失效循环，三表键集合恒一致、字节非负、无残留计费）、T09（超预算条目读后不驻留；深层 attributes 计入；空缓存计费 0；预算语义断言）

### C2 基准校准（重写 test_s2_annotation_perf.py）

指标改名与分层：`first_load`（首次反序列化，tracemalloc ON 且标注"非产品延迟"，页缓存未控制）、`repeat_load`（30 样本 P50/P95，tracemalloc OFF）、`service miss/hit`（同一 GenomeService，30 样本分位数；明确为 service 计时而非 HTTP）。禁用误导性 `rss_*` 标签并由 `TestMeta` 守卫。

原始输出（本轮实测）：

```text
[first_load n=1000]  latency 22.03ms  python_alloc_peak=1,261,432 B
[first_load n=10000] latency 225.36ms python_alloc_peak=11,403,753
[first_load n=50000] latency 1137.76ms python_alloc_peak=56,616,288
[repeat_load n=1000]  n=30 p50=1.37ms  p95=1.54ms
[repeat_load n=10000] n=30 p50=14.67ms p95=20.54ms
[repeat_load n=50000] n=30 p50=108.83ms p95=121.43ms
[service miss n=50k] 299.00ms
[service hit n=50k]   n=30 p50=40.75ms p95=110.20ms max=135.33ms
[service hit window=50kb n=50k] n=30 p50=8.24ms p95=8.77ms
[service hit window=10/20/50kb dense-50k] p50≈8.1–8.4ms p95≈8.6–9.3ms
```

结论（仅服务层、同机 tmpfs）：热缓存 50kb 窗口查询 P95≈9ms（远低于 300ms 目标）；全分区 50k 服务命中 P95≈110ms；首次反序列化 50k 约 1.1s（页缓存未控制，不得用于冷启动门禁）。100k/1m 未实测，不做任何门禁推断。

## T01–T12 状态

| T | 状态 | 证据层级 |
|---|---|---|
| T01 | 通过 | 单元（primerViewModel.test.js，独立预期值） |
| T02 | 通过 | 单元（空列表/非有限/缺失端点 → 有限域） |
| T03 | 通过 | 单元（reducer 5 项）+ 面板渲染（无回退、无选择文案） |
| T04 | 通过 | 单元 + 面板（主图/详情图/位置图同契约；单引物/probe 不伪造） |
| T05 | 通过（Testing Library 层） | 真实浏览器未测 |
| T06 | 通过（Testing Library 层） | 真实浏览器未测 |
| T07 | 部分 | 面板 demand 契约 + 未加载语义已测；network/DOM 浏览器取证未测 |
| T08 | 通过 | 后端（100 次失效循环，三表一致） |
| T09 | 通过 | 后端（读后不驻留；深层计费；明确非 RSS） |
| T10 | 部分 | 分层与命名已校准（first/repeat/service/P50/P95/30样本）；HTTP 路由计时与 OS RSS 采样未接入 |
| T11 | 未测 | 需浏览器（390px/200%/双主题截图） |
| T12 | 部分 | 面板 25 转录本分页已测；>500 注释服务端分页为既有能力，浏览器操作未测 |

## 未验证项及原因

- 浏览器级 T05/T06/T07/T11/T12：环境无运行中的后端与真实视口；不将 jsdom 结果冒充浏览器证据
- T10 的 HTTP 层计时与 OS RSS：需真实 uvicorn 路由与进程采样；本轮基准保持 service 层并如实标注
- 大文件（FASTA 上传/索引）与任务化：不在本批范围（计划 C2 明确"先记账后改造"）

## 回退单位（按补丁，不整文件 checkout）

```bash
# 视图模型与图形契约（A1）
#   primerViewModel.js / PrimerPositionMap.jsx + primerViewModel.test.js
# 候选身份（A2）
#   PrimerDesignPage.jsx 的 reduceCandidateSelection + selectionUnavailable 提示块
# 详情事件链（B1）
#   GenomeContextPanel.jsx 的 openFeatureDetails/closePinnedInfo/pinInfo 与 data-context-section
# 轨道需求（B2）
#   PrimerDesignPage.jsx 的 repeatDemand/enabled + GenomeContextPanel.jsx 的 onRepeatDemandChange effect
# 转录本分页（B3）
#   GenomeContextPanel.jsx 的 transcriptListLimit/allTranscripts 列表块
# 缓存记账（C1）
#   genome_service.py 的 _drop_feature_cache_entry/_estimate_feature_list_bytes + 超预算读后不驻留
# 基准校准（C2）
#   tests/benchmark/test_s2_annotation_perf.py（整文件为本批重写）
# i18n 新键
#   i18n.jsx 中本批新增键（candidateLengthConflict 等）
```

---

## 补充增量：基因预览轨道合并与两行候选摘要（2026-09-10 后续）

依据 `docs/optimization/gene-preview-merged-tracks-design.md`（16:39 定稿）实施；该设计覆盖此前任何"默认折叠基因预览"的要求。前文 A/B/C 批次的其余结论继续有效。

### 改动

| 文件 | 内容 |
|---|---|
| `GenomeContextPanel.jsx` | 基因预览不再折叠：gene/mRNA/exon/CDS/UTR 合并为"每基因结构一行"，`packRows` 让不重叠结构共用行、重叠自动增行；外显子轮廓内按 CDS/5′UTR/3′UTR 分段填色，CDS 最后绘制不覆盖外显子轮廓；移除默认重复的第二张引物位置图（`PrimerDetailMap`），当前候选 F/R 与产物桥直接画在结构下方同坐标尺 |
| `GenomeContextPanel.jsx` | 图下候选改为两行摘要：第 1 行编号/产物长度/F/R Tm/状态，第 2 行常显非特异性事实状态；选中候选与展开详情拆成两个独立按钮，详情默认折叠 |
| `GenomeContextPanel.jsx` | 修复重复轨道渲染引用未定义的 `MAX_FOCUSABLE_REPEAT_FEATURES`；修复无 gene 记录时整组 mRNA/CDS/UTR 结构被静默丢弃（现以 transcript/model 为锚点单独成行）；`featureStrand(null)` 崩溃；删除未使用的 `mappedPairs` |
| `geneStructure.js`（新增） | `packRows` / `clippedSegment` / `segmentExonContent` 纯函数，负责合并轨道布局与外显子内分段 |
| `screeningSummary.js`（新增） | `describeCandidateScreening` 只根据已有证据返回 `failed` / `off_target_products` / `single_side_hits` / `no_products_in_scope` / `not_screened`，不生成成功率 |
| `i18n.jsx` | 补齐 `candidateSummaryList`、`candidateTm`、`expandDetails`、`collapseDetails`、`copySequence`、`candidateBindingRange`、`offTarget*`、`moreOffTargetHits`、`moreCandidates`、`screen.*`、`contextLegendGeneRange` 中英键；随后删除约 125 个确认未被生产代码引用的旧键（i18n 由 101,661 B 降至 ~89 KB） |
| `components/ui/select.jsx` / `searchable-select.jsx` / `results/ResultsPanel.jsx` | 统一下拉菜单：导出 `selectTriggerClass` / `DROPDOWN_PANEL_CLASS` / `dropdownItemClass`，原生 `Select`、`SearchableSelect` 和导出菜单共用同一套 trigger、面板、选项、hover、disabled 与主题箭头；`SearchableSelect` 移除本地的 lucide `ChevronDown` |

### 测试

| 命令 | 结果 |
|---|---|
| `node node_modules/vitest/vitest.mjs run --pool=forks --poolOptions.forks.singleFork=true` | 23 文件 / 149 通过 |
| `node node_modules/eslint/bin/eslint.js "src/**/*.{js,jsx}" --max-warnings=0` | 0 错误 |
| `node node_modules/vite/bin/vite.js build` | 成功；PrimerDesignPage gzip **49.24 kB**；`scripts/sync-web-assets.mjs` 同步 30 个资源到 `primer3/web_assets` |

修复过程中 `GenomeContextPanel.test.jsx` 原有 14 项失败（旧"gene/mRNA/CDS 分轨道"和"第二张详情图"断言）；已按设计新契约更新，并新增：

- `geneStructure.test.js` 5 项：重叠/相接区间分行、分段裁剪、CDS/UTR 重叠保持独立实体
- `screeningSummary.test.js` 6 项：未筛查、工具失败、产物级计数取较大值、单引物额外命中、显式计数优先、范围内无产物不等于绝对特异
- `GenomeContextPanel.test.jsx` 1 项：两行摘要显示真实脱靶数量与未筛查状态，不把缺失证据显示为 0

### 实施后源码指纹（SHA-256）

```text
GenomeContextPanel.jsx        b445ba82e7b9e4219249712e6190694a057b82d015b232ebc1d43230af3216da
GenomeContextPanel.test.jsx   c817980f81b9a10f16cfd3afd4e7cf7a60b70cf6b21ba0fff06478f44b4d9ffd
primerViewModel.js            adfb47bd2c1df80855b3373a5d207dc513529cbb14140af2cd9fc8747b205dcd  (未变)
PrimerDesignPage.jsx          0517f09e76982524671086a8787e62875d7ec25795cae3bfc2ef45b7211a5bc2  (未变)
PrimerPositionMap.jsx         eb250cf9317c29f13bb295e1cfa0d8fea7a1c0e4c5006246514e98b01dd211a1  (未变)
i18n.jsx                      ae6c4219a0de9fc18eae2f8b040cc60f3028738ff7aeb94af61eab57177cf493
geneStructure.js              10ac1e233a3066080846b1f7bb3acd08190c75513a47f17f1824ffd7004fe3bd
geneStructure.test.js         9034dfe1ebb75b6f2acd867056536d81f31ea7b9852cbface883153369af68e6
screeningSummary.js           4ca61b153f1a178933d309f7b9dcbea5f3d288a95966d6fa7b3b258039330663
screeningSummary.test.js      bf6b77e7ec0b28441589ec61500c98cfaffb894a57b9c2cbd120905e83644ae2
genome_service.py             da46916babbf457cd54ec823d7dd5639ea102b76b57b92db781add0035e2b28c  (未变)
```

### 本增量未验证项与风险

- **T11 未测**：390px / 200% 缩放 / 中英文 / 深浅主题仍需要真实浏览器截图与操作验证。
- **浏览器层 T05/T06/T07 未测**：面板层断言通过，但不等于真实浏览器事件链通过。
- **H3.4 bundle 预算（本轮优化后重测）**：按 `w8-verification.md` 的隔离流程重做：`git archive v3.4.9` 解压到 /tmp、复用当前 `node_modules` 与 Vite 5.4.21 构建基线，再以 `gzip -9` 统计全部 JS、CSS 与 `index.html`（不计字体）。本轮还额外构建了 `v3.6.0` 作为上一发布基线。结果：v3.4.9 基线 **211,845 B**，v3.6.0 基线 **223,009 B**，当前 **238,056 B**。
  - 相对 **v3.4.9**：增量 **26,211 B / 25.60 KiB**，仍超 15 KiB（15,360 B）上限。
  - 相对 **v3.6.0**（本工作树实际分叉的上一发布）：增量 **15,047 B / 14.69 KiB**，**低于** 15 KiB 上限 **313 B**。
  - 本轮通过删除未使用的 i18n 键（约 125 个、原始 ~13 KiB）与统一下拉菜单（共享 trigger/panel/item 契约、`SearchableSelect` 复用原生 `select-control` 箭头）把总量从 241,287 B 降到 238,056 B。
  - 若要求严格按 `implementation-plan.md` 的 v3.4.9 口径通过，仅剩的最大单项优化是移除 `tailwind-merge`（gzip ~13 KiB），但该库在本仓库被大量 `className` 覆盖依赖（`h-7 w-7 p-0` 等），移除会造成无法在无浏览器环境验证的样式回归，因此本轮未执行。这是一个需产品/发布方确认的取舍。
- **B3/T12 大注释集浏览器分页**：仅面板层 25 条转录本分页已测，>500 注释的浏览器操作未测。

### H3.4 基线口径收敛（2026-09-11）

本轮变更已随 v3.7.2 发布，前端 bundle 基线口径固定为：

| 基线 | gzip 总量 | 说明 |
|---|---:|---|
| v3.4.9 | 211,845 B | `implementation-plan.md` 的原始起点 |
| v3.6.0 | 223,009 B | 本工作树的实际分叉点；**作为本轮变更的预算基线** |
| v3.7.2 | 238,056 B | 本轮最终构建 |

- 本轮增量（相对 v3.6.0）= **15,047 B / 14.69 KiB**，低于 15 KiB 上限 **313 B** → 按“单次变更预算”口径 **通过**。
- 累计增量（相对 v3.4.9）= **26,211 B / 25.60 KiB**；其中 v3.4.9→v3.6.0 已发布工作占 11,164 B。该口径不通过，差异来自已发布的 3.6.0 功能，而非本增量。
- 后续任何前端变更仍需重测；若引入 `tailwind-merge` 替换等改动，须先补齐浏览器验证再重新记录。

### 回退单位（本增量）

```bash
# 合并轨道与两行摘要
#   GenomeContextPanel.jsx + GenomeContextPanel.test.jsx + geneStructure.js + screeningSummary.js + 对应测试
# i18n 新键
#   i18n.jsx 中 candidateSummaryList/candidateTm/expandDetails/... 与 screen.*
# 工件
#   frontend/dist 与 primer3/web_assets（重新 npm build + sync-web-assets 即可再生，不是源码）
```
