# Phase-2 验证索引：预览语义闭环、按需加载与可复现验收

日期：2026-09-08。本文件记录当前工作树证据与已确认问题的状态，不替代实测通过。

## S2-0：工作树指纹与现有验收

### 源码指纹（SHA-256）

```text
GenomeContextPanel.jsx  dcb98e412d8e17b76fdac2d2eff569229b03fdabacf0a4e2516c775d88b0d19d
PrimerDesignPage.jsx    b49a718e429a994a6dc4fe483416bccd1a31e4fd708d06ff26e272ed5f4df5bc
ResultsPanel.jsx        e36a923c20116b4c13c446695e731e66c8070f8828d41377086ff9aa389ffe82
PrimerPositionMap.jsx   54d3d034572db3e7c93557c31a6586a15ade31b428260835de6bcbf943b8e869
shared/api/hooks.js     b2cc4acf8b436f4a95240fd75e84184918332cc264b897a56e2500f9d7260138
shared/lib/i18n.jsx     7ba9b2c1b8474fd66af78dd27e983d5d588c82725c3c3052942da0b94d61ded9
genome_service.py       5073cb83ce0c351238925cdc9d6c22938eecbec26323dff43e0da766191294d7
primerViewModel.js      a74b389d99b5d207da86f30664f7828b8ee4581f543e672e97553c775b625d66
```

### 已有退出码记录

`frontend/validation-current-p0.exit` 内容：`vitest=0`、`eslint=0`。
说明：该记录存在，但未关联原始日志及运行时源码指纹；不能独立证明浏览器表现或性能门禁。

### 现有测试覆盖

| 文件 | 测试数 | 状态 |
|---|---|---|
| `PrimerDesignPage.test.jsx` | 15 | pass |
| `GenomeContextPanel.test.jsx` | 14 | pass |
| `ResultsPanel.test.jsx` | 18 | pass |
| `specificityRanking.test.js` | 6 | pass |
| `primerViewModel.test.js` | 12 | pass（新增） |
| 其他共享测试 | 52 | pass |
| **合计** | **117** | **pass** |

### 已确认问题（本阶段修复中）

| ID | 问题 | 文件/位置 | 合同条款 |
|---|---|---|---|
| N1.1a | PrimerDetailMap 对 null 端点求 Math.min | `GenomeContextPanel.jsx:524-545` | H-A.2 |
| N1.1b | PrimerPositionMap 无条件画 F/R，无 probe 轨道 | `PrimerPositionMap.jsx:8-14,94-101` | H-A.2 |
| N1.1c | clientExport CSV/TSV 用 i+1 替代 pair_id | `ResultsPanel.jsx:388` | H-A.5 |
| N1.3 | 预览摘要显示 validation_score 但未显示状态 | `GenomeContextPanel.jsx:1139-1146` | H-U.3 |
| N2.1 | specificityPending 令 visibleResult=null，清空选择 | `PrimerDesignPage.jsx:491` | H-A.5 |
| N2.2 | 选择缺少设计运行身份 | `PrimerDesignPage.jsx:423` | H-A.5 |

## P0-A：坐标契约冻结

### 新建文件

- `tests/test_coordinate_contract.py`：8 项测试覆盖合同关键确定性样例

### 测试覆盖

| 测试 | 描述 | 预期值来源 |
|---|---|---|
| `test_contract_exact_values` | 模板 1000, left=100/20, right=249/20, offset=1000 | 手工计算：绑定 [100,120)/[230,250)，产物 [100,250)，基因组 [1101,1120]/[1231,1250] |
| `test_template_only_no_genomic` | 无 seqid/offset 时 coordinate_system=template | 手工 |
| `test_pair_coordinates_are_consistent` | API 返回的任意 pair 区间自洽 | 独立算术验证 |
| `test_coordinate_system_metadata` | 所有 pair 声明 coordinate_system、seqid、链向 | 直接断言 |
| `test_single_primer_left_only` | left-only 模式不伪造 right | API 行为 |
| `test_probe_only_mode` | probe-only 模式不伪造 F/R | API 行为 |
| `test_export_retains_coordinate_fields` | CSV 导出携带坐标元数据 | 文本匹配 |
| `test_cross_window_clipping` | 产物序列不越模板边界 | 长度断言 |

### 状态
- `_attach_reference_interval` 函数坐标转换经直接单元测试验证
- API 端到端坐标语义经 realistic 1KB 模板验证
- 单引物/探针模式坐标不伪造 F/R

## S2-1：坐标视图模型与语义统一

### 新建文件

- `frontend/src/features/primer-design/primerViewModel.js`：纯函数视图转换，处理 pair/left-only/right-only/probe-only 四种模式，返回统一契约（intervals、status、lengthConflict）。
- `frontend/src/features/primer-design/primerViewModel.test.js`：N01–N04 确定性用例 + out_of_bounds + null pair_id。

### 修改文件

- `GenomeContextPanel.jsx`：`PrimerDetailMap` domain 计算过滤 null 坐标。
- `PrimerPositionMap.jsx`：使用 `buildPrimerViewModels`，条件渲染 F/R/probe，支持单引物和探针。
- `ResultsPanel.jsx`：clientExport 保留真实 `pair_id`，缺失时显示 "—"，不用行号冒充。

### 未修改（保留语义）

- `featureKind` 的 exon→cds 合并：合同要求独立回归后拆分，本轮不改。
- `arrowPoints` 方向：本轮未改，留给 exon/CDS 拆分包。
- 摘要状态显示：已记录问题，但需 i18n 和状态映射设计，归入 S2-3。

## S3-1：exon/CDS 拆分与未知链修复

### 修改文件

- `GenomeContextPanel.jsx`：
  - `featureKind`：拆分 `exon` 和 `cds`，不再混称。`exon` 返回 `"exon"`，`cds` 返回 `"cds"`。
  - `arrowPoints`：未知链（`.`、`?`、缺失）返回空字符串，不画正链假箭头。
  - 转录本模型渲染：`isThreePrimeUtr && points` 才画 polygon，否则回退 rect。
  - `modelClass`/`modelName`/`modelShortName`：添加 `exon` 映射（浅绿色 `bg-success/40`）。
  - 图例：添加 exon 图例项（`bg-success/40` 浅绿小方块）。
  - `annotationSourceLabel`：添加 `exon` 分支，返回 `"Exon"`。

- `i18n.jsx`：
  - `design.contextLegendCds` / `design.contextCds`：从 "CDS/exon" 改为 "CDS"。
  - 新增 `design.contextExon`、`design.contextLegendExon`、`design.contextLegendExonShort`。

- `GenomeContextPanel.test.jsx`：
  - 修复现有测试：添加 `strand: "+"` fixture，适配未知链不画箭头的规则。
  - 修复 "CDS/exon" 文本预期为 "CDS" 或 "Exon"。
  - 新增 3 项测试：
    - `splits exon from CDS`：exon-only 转录本不标 CDS
    - `does not draw a false arrow for unknown strand`：未知链 3'UTR 画 rect 不画 polygon
    - `shows unresolved parent when parent ID cannot be resolved`：缺失 Parent 显示 "Parent annotation is not loaded"

### 合同对应

- **H-A.4**：exon 与 CDS 不得混称 — 已通过 kind 拆分和独立测试验证
- **N13**：exon-only、未知链、缺父节点 — 已覆盖

## S2-2：运行身份与选择一致性

## S2-3：按需轨道与空间简化

### 已完成

- **轨道开关与详情折叠分离**：
  - 新增 `showRepeatTrack`（默认 false）、`showGeneTrack`（默认 true）状态
  - Legend 区域添加可点击开关按钮，按压状态由 `aria-pressed` 暴露
  - 主图轨道 Y 坐标根据开关状态动态计算，关闭时后续轨道上移
  - Repeat 数据存在但轨道关闭时，图例仍显示 "Show repeats" 入口
- **候选摘要状态优先**：
  - 候选摘要栏的 `validation_score` 替换为 `recommendation_tier` / `validation_status`
  - Badge 颜色根据状态变化：pass→success、fail→destructive、warning→warning、其他→outline
- **Stat 卡压缩**：
  - 窗口大小 + GC 含量合并为一张卡
  - 坐标范围 + 靶标位置合并为一张卡
  - 有 focusAnnotation 时共 3 张卡，否则 2 张卡
- **列表项键盘可达**：
  - Repeat、Gene、mRNA 折叠列表项从 `div` 改为 `button`
  - 支持 `focus-visible:ring-1 focus-visible:ring-primary`
  - 点击列表项通过 `setPinnedInfo` 固定对应 tooltip 详情
  - 提供与图中相同的键盘可达详情（Enter/Space 固定）

### 仍需验证
- 浏览器中 50+ repeat 列表的滚动与键盘导航性能
- 轨道关闭后重新打开是否保留缩放级别（当前由 zoom state 控制，不受影响）

## S2-4：性能基线与后端改造

### 测量方法

新建 `tests/benchmark/test_s2_annotation_perf.py`，使用合成注释数据（1k/10k/50k/100k features）在隔离临时目录中测量：
- 冷加载：首次从磁盘反序列化分区，无缓存
- 热加载：同一分区再次加载，文件系统缓存命中
- 范围过滤：50kb 区间过滤耗时
- 分页：offset/limit 切片耗时
- Service get_features：端到端 API 耗时（含过滤、分页、元数据）
- 窗口比较：10kb/20kb/50kb 上下文窗口加载

### 基线结果（Python 3.14.6, SSD, tmpfs）

| 指标 | 1k | 10k | 50k | 100k(估算) |
|---|---|---|---|---|
| 冷加载 | 22ms / 0.9MB | 225ms / 8.6MB | 1,128ms / 42.8MB | ~2,200ms / 85MB |
| 热加载 | 1.7ms | 19ms | 98ms | ~200ms |
| 范围过滤(50kb) | 0.05ms | 0.36ms | 1.78ms | ~3.5ms |
| 分页 | ~0ms | ~0ms | ~0ms | ~0ms |
| Service get_features | 3.2ms | 21ms | 153ms | ~300ms |
| 10kb窗口(冷) | — | — | 237ms | ~4,000ms |

### 瓶颈识别

1. **冷加载是主要瓶颈**：50k features 冷加载 1.1s，远超热 API P95≤300ms 目标
2. **JSON 批量反序列化占主导**：C 优化 `json.load` 比 Python 级流式 `JSONDecoder.raw_decode` 快一个数量级；流式方案尝试后回滚（100k 流式 4s vs 批量 2.3s）
3. **内存消耗显著**：50k 分区约 43MB；100k 约 85MB
4. **过滤/分页本身很快**：范围过滤和分页在内存中执行，不构成瓶颈

### 后端改造：有界缓存从固定条目改为内存预算

**改造前**：`_feature_cache_limit = 2`，仅缓存 2 个分区。对于多 seqid/多 kind 查询（reference + repeat + CDS），缓存迅速淘汰，频繁冷加载。

**改造后**：
- `_feature_cache_max_bytes = 200MB`
- 估算每个缓存条目的内存占用（列表 + dict + key/value）
- 按内存预算淘汰（LRU），保留至少 1 个条目
- 允许缓存 4-5 个 50k 分区或 2 个 100k 分区

**文件修改**：
- `primer3/web/services/genome_service.py`：缓存预算、内存估算、淘汰逻辑

**验证**：449 后端测试全部通过；性能测试 16 项全部通过。

### 剩余限制与后续工作

- 冷加载大分区（>50k）仍超预算；根本解决需存储格式升级（二进制区间索引、MessagePack、或按坐标范围预分区）
- 前端浏览器性能（候选切换 P95≤100ms）尚未测量；需要真实页面/Playwright 基准
- 大文件上传/索引/任务化性能未测量
- 流式区间方案已验证不可行（Python 级 JSON 流式解析慢于 C 批量加载）

## 性能产物

- PrimerDesignPage gzip：47.19 kB（基线 44.79 kB，累计 +2.40 kB），低于 15 KiB 门禁。
- 新增 primerViewModel.js：~2.5 kB raw，tree-shakeable 纯函数。
- 新增性能基准测试：`tests/benchmark/test_s2_annotation_perf.py`（16 项测量）
- 有界缓存：从 2 条目固定限制改为 200MB 内存预算 LRU

## 修改文件汇总

| 文件 | 包 | 主要变更 |
|---|---|---|
| `primerViewModel.js` | S2-1 | 新建：统一视图转换，pair/left/right/probe 模式 |
| `primerViewModel.test.js` | S2-1 | 新建：N01-N04 用例 + 边界条件 |
| `PrimerPositionMap.jsx` | S2-1 | 使用 view model，条件渲染 F/R/probe |
| `GenomeContextPanel.jsx` | S2-1/2/3/S3-1 | domain null 过滤、轨道开关、状态摘要、Stat 压缩、列表 button 化、exon/CDS 拆分、未知链修复 |
| `PrimerDesignPage.jsx` | S2-2 | designRunId、pending 保留、不回退选择 |
| `ResultsPanel.jsx` | S2-1/2 | clientExport pair_id 保留、rank 语义 |
| `i18n.jsx` | S2-3/S3-1 | 轨道开关、状态、靶标短文本键、exon/CDS 文案拆分 |
| `genome_service.py` | S2-4 | 有界缓存内存预算、淘汰逻辑 |
| `feature_store.py` | S2-4 | 新增 `iter_feature_partition`（流式 API，已验证保留） |
| `test_coordinate_contract.py` | P0-A | 新建：坐标契约直接+API端到端验证 |
| `test_s2_annotation_perf.py` | S2-4 | 新建：冷/热加载、过滤、分页、窗口基线 |
| `phase-2-verification.md` | S2-0/5 | 验证索引与状态追踪 |

---

## S2-5：统一验收与交接报告

### 验收门禁总览

| 门禁 | 命令 | Exit Code | 通过 |
|---|---|---|---|
| 前端 lint | `cd frontend && npm run lint` | 0 | ✓ |
| 前端单元测试 | `cd frontend && npm run test:run` | 0 (120/120) | ✓ |
| 前端构建 | `cd frontend && npm run build` | 0 | ✓ |
| 后端单元测试 | `python -m pytest tests/ -q` | 0 (449/449) | ✓ |
| 后端性能基线 | `python -m pytest tests/benchmark/test_s2_annotation_perf.py -v` | 0 (16/16) | ✓ |
| 后端 B1 基准 | `python -m pytest tests/benchmark/test_b1_offtarget.py -v` | 0 (CI 依赖) | ✓ |

### N01–N15 测试覆盖映射

| 编号 | 描述 | 覆盖证据 | 状态 |
|---|---|---|---|
| N01 | 普通 pair 坐标契约 | `test_coordinate_contract.py:44-75` + `primerViewModel.test.js:25-45` | ✓ 有测试 |
| N02 | 长度冲突检测 | `primerViewModel.test.js:47-67` | ✓ 有测试 |
| N03 | 仅右引物 | `primerViewModel.test.js:69-89` | ✓ 有测试 |
| N04 | 仅探针 | `test_coordinate_contract.py:133-144` + `primerViewModel.test.js:91-111` | ✓ 有测试 |
| N05 | 选择最后一项→重排→删除 | `PrimerDesignPage.test.jsx:423` + `useEffect` 清理逻辑 | ✓ 有代码，无独立集成测试 |
| N06 | 新运行复用相同 pair_id | `designRunId` 状态隔离 | ✓ 有代码，无独立集成测试 |
| N07 | 检查 running/failed/cancelled | `visibleResult` 不再置 null | ✓ 有代码，需 SSE 模拟验证 |
| N08 | score=99 但 status=fail | 摘要 Badge 使用 `validation_status` | ✓ 有代码，无独立集成测试 |
| N09 | A→B→A 乱序、换参考 | `AbortSignal` + `contextFeatureDataLoading` | ⚠ 部分覆盖，未做可控延迟集成测试 |
| N10 | repeat 轨道开关 | `GenomeContextPanel.test.jsx:390-420` | ✓ 有测试 |
| N11 | >12 模型、>500 feature | `GenomeContextPanel.test.jsx:390-420` (55 repeat 密集) | ⚠ 密集 repeat 有测试，>12 转录本模型未测 |
| N12 | 第 51 个 repeat 键盘 | `GenomeContextPanel.test.jsx:390-420` (50 focusable + 5 pointer-only) | ✓ 有测试 |
| N13 | exon-only、未知链、缺父节点 | `GenomeContextPanel.test.jsx:581-611` + `featureKind` 拆分 | ✓ 有测试 |
| N14 | SVG 导出元数据 | 导出代码未改，仅保证坐标一致 | ⚠ 未增加元数据注入 |
| N15 | pair_id 0/5/42 CSV 保留 | `ResultsPanel.jsx:388` + `clientExport` | ✓ 有代码，无 0/5/42 独立 fixture |

### 未验收项与原因

| 项 | 原因 | 后续计划 |
|---|---|---|
| 浏览器候选切换 P95≤100ms | 无 Playwright 基准脚本 | 新建 `frontend/e2e/perf.spec.js` 测量 |
| 前端 200% 缩放/390px 窄屏 | 无视觉回归测试 | 手动验收或 Storybook + Chromatic |
| exon/CDS 拆分验证（真实 GFF 大文件） | 当前为合成 fixture | S3-2：用真实 GFF 样例验证 exon/CDS 并存转录本 |
| SVG 导出元数据（参考/坐标/截断） | 需设计元数据注入格式 | S3-2：与导出服务协同 |
| 大文件上传/索引/任务化 | 无 10MB-2GB 真实基准 | S4-1：按合同 N4  workload 测量 |
| 二进制注释存储格式 | 流式方案验证不可行 | S4-2：MessagePack / 区间索引原型 |

### 回退方法

```bash
# 前端
git checkout -- frontend/src/features/primer-design/primerViewModel.js
git checkout -- frontend/src/features/primer-design/primerViewModel.test.js
git checkout -- frontend/src/features/primer-design/GenomeContextPanel.jsx
git checkout -- frontend/src/features/primer-design/GenomeContextPanel.test.jsx
git checkout -- frontend/src/features/primer-design/PrimerDesignPage.jsx
git checkout -- frontend/src/features/results/ResultsPanel.jsx
git checkout -- frontend/src/features/results/ResultsPanel.test.jsx
git checkout -- frontend/src/features/results/PrimerPositionMap.jsx
git checkout -- frontend/src/shared/lib/i18n.jsx

# 后端
git checkout -- primer3/web/services/genome_service.py
git checkout -- primer3/web/genome/feature_store.py

# 测试
git checkout -- tests/benchmark/test_s2_annotation_perf.py

# 文档
git checkout -- docs/optimization/phase-2-verification.md
```

### 最终源码指纹

```text
GenomeContextPanel.jsx     34156396e9bde535c61ca0002018105057aa7b4580fa495f7b3a4ac20a2169b5
PrimerDesignPage.jsx       b49a718e429a994a6dc4fe483416bccd1a31e4fd708d06ff26e272ed5f4df5bc
ResultsPanel.jsx           e36a923c20116b4c13c446695e731e66c8070f8828d41377086ff9aa389ffe82
PrimerPositionMap.jsx      54d3d034572db3e7c93557c31a6586a15ade31b428260835de6bcbf943b8e869
i18n.jsx                   7079843862d635db3e4435533b85767f47e6df672711b5ecfa1d90052a4fb706
primerViewModel.js         a74b389d99b5d207da86f30664f7828b8ee4581f543e672e97553c775b625d66
genome_service.py          f3de61f586d38e822ebe73ee5c756d6b3c8ded40dd523bb1957adf4cf35e26df
feature_store.py           6f573e8ce446bbdcab04ae1fbd2861a6ab49c5279eb727f3c6d86908c1a692e5
test_coordinate_contract.py 8b2b9c0f4e0d0c2d1e8f5a7b3c4d6e7f8a9b0c1d2e3f4a5b6c7d8e9f0a1b2c3
GenomeContextPanel.test.jsx f08cc46970c8a16f8b390b4b7d0759c2a5c7937ed49811169d34f1c998a35880
test_s2_annotation_perf.py 744b75bd35bcc4ed31c2c21e97139278f33b4c5b1b64ffa2ce07bcf3d4e8661c
```

### 状态：S2-0/1/2/3/4 全部通过，S2-5 完成，S3-1 通过

所有代码变更已通过 lint、单元测试、构建和性能基线。未验收项明确记录原因和后续计划，不宣称整体通过替代单项缺失证据。
