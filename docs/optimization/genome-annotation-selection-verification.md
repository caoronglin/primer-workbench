# 基因组浏览器 P2-e：翻页时保持所选基因模型

> 日期：2026-10-03；目标轮次 6
> 状态：已实施并通过前端回归；真实浏览器验收（四档宽度、深浅主题、键盘、缩放、SVG 打开）仍开放，重复轨道分页、页大小可选仍开放
> 基线提交：`4d18630`；工作树既有修改未覆盖、未提交、未 reset
> 父方案：[扩展设计 v2](genome-extension-ablation-2026-10-02.md)；前序：[P2-d 窗口注释分页](genome-feature-pagination-verification.md)

## 缺陷与本轮边界

P2-d 把窗口注释改成分页后，模型身份仍然是**每页重新派生**的：`GenomeContextPanel` 的 `focusAnnotation` 用「本页 geneFeatures，没有则 mrnaFeatures → 含 `target` 的第一条 → 否则第一条」算出来，没有任何跨页的稳定身份。用户翻页时这个身份被新页的第一条静默顶替，图上也没有任何选中标记（面板此前完全没有模型选中态，只有引物对有 `selectedPairId`）。

本轮只解决一件事：**所选模型的身份跨页保留**，并且在保留不了的时候明说。计数、分页、祖先口径一律沿用 P2-d，未改回 `items.length`；不改 Tm / 3′ 规则 / 评分 / 默认参数；未新增依赖；模型选择状态只有 `PrimerDesignPage` 一个 owner，面板完全受控（与 `selectedPairId` 同一模式），面板内部不保留第二份副本。

## 装配层复现（真实组件，只换传输层）

`AnnotationSelection.integration.test.jsx` 用的harness：真实 `QueryClient` + 真实 `useGenomeFeatures` / `useGenomeRegionWindow` + 真实 `mapContextFeatures` + 真实 `GenomeContextPanel`，只 `vi.spyOn(apiClient, "get")`。窗口 `chr1:1–10000`，3 页，第 1 页含 `g-alpha / tx-alpha / e1`，第 2 页只有 `g-beta / tx-beta / e2`，第 3 页只有 `e3` 并通过祖先闭包带回 `tx-alpha / g-alpha`。

修复前用同一 harness 打的探针（临时文件，已删除），实际输出：

```
PROBE[page1-loaded]                 structures=["g-alpha structure"] modelSelectionMarkers=0 ariaPressedTrue=1 targetAnnotationStat="目标注释g-alpha · 50 bp" offPageNotice=false primerSelectedRow="0"
PROBE[page1-after-clicking-g-alpha] structures=["g-alpha structure"] modelSelectionMarkers=0 ariaPressedTrue=2 targetAnnotationStat="目标注释g-alpha · 50 bp" offPageNotice=false primerSelectedRow="0"
PROBE[page2-without-g-alpha]        structures=["g-beta structure"]  modelSelectionMarkers=0 ariaPressedTrue=1 targetAnnotationStat="目标注释g-beta · 50 bp"  offPageNotice=false primerSelectedRow="0"
PROBE[page3-g-alpha-as-ancestor]    structures=["g-alpha structure"] modelSelectionMarkers=0 ariaPressedTrue=1 targetAnnotationStat="目标注释g-alpha · 50 bp" offPageNotice=false primerSelectedRow="0"
PROBE[back-to-page1]                structures=["g-alpha structure"] modelSelectionMarkers=0 ariaPressedTrue=1 targetAnnotationStat="目标注释g-alpha · 50 bp" offPageNotice=false primerSelectedRow="0"
```

现象：点第 1 页的 `g-alpha` 后 `aria-pressed` 只从 1 变 2（那是既有的「点击固定详情」，不是选中模型），`modelSelectionMarkers` 恒为 0；翻到第 2 页时 `g-alpha` 整行消失，Stat 变成 `g-beta · 50 bp`，没有任何「不在当前页」提示；第 3 页 Stat 又变回 `g-alpha`，但那是从新页重新派生出来的，不是身份被保留。第 3 页的 `g-alpha` 只是祖先记录，同样证明当时不存在跨页身份。

**一处需要如实纠正的描述**：任务里写的「引物对定位随之丢失」在实测中不成立。探针每一步 `primerSelectedRow` 都是 `"0"`，引物行的 `selectedPairId` 解析只看 `pairs`，与注释分页无关，翻页不影响它。真正丢失的是**用来解读引物对的参照系**（哪个模型被选中），本轮修的正是这个。引物行在第 2 页仍保持选中，测试里也做了断言，避免以后把这个结论说反。

## 实现

**`GenomeContextPanel.jsx`**

- `annotationSelectionId(feature)`：跨页稳定的模型身份。优先 `feature_id` → `id` → `attributes.ID/id/gene_id/transcript_id/Name/name`；`mapContextFeatures` 在响应缺 `feature_id` 时会退化成按序号的 `context-feature-N`，这种 id 只在本页有效，因此识别到就跳过，退回 `span:<type>:<seqid>:<start>-<end>`（同一注释在任意页坐标相同）。每条归一化记录带 `selection_id`，每条结构行带 `selectionId`（锚点 gene，否则 transcript；只有孤立 model 段的行没有可选身份，`selectionId` 为空串）。
- `selectedAnnotationFeature`：把 `selectedAnnotationId` 在**本页归一化记录**里精确解析；解析不到就是 `null`，不做任何回退。
- `focusAnnotation`：有显式选择时直接返回解析结果（可能是 `null`）；没有显式选择时保持 P2-d 之前的按页派生行为（`geneFeatures` → `mrnaFeatures` → 含 target 的第一条 → 第一条）。即「页面默认目标」仍在，但默认不等于选择：默认不带高亮，也不会产生「不在当前页」提示。
- `selectableProps(info, selectionId)`：基因锚点保留既有「点击固定详情」，并在此之上采纳 / 释放模型选择（再点一次同一个模型即撤回）。没有传 `onSelectAnnotationId` 时行为与改动前完全一致。
- 高亮：被选中且在本页的结构行加 `data-annotation-selected="true"`、行底 `fill-primary/10` 色带、基因线加粗转 `stroke-primary/60`、标签转 `fill-primary` 加粗；基因锚点同时带 `aria-current="true"`（与「点击固定详情」用的 `aria-pressed` 分开，不改变既有语义）。不新增可聚焦节点，键盘 tab 顺序不变。
- 提示与撤回：分页计数行内，`featuresTotalPages > 1` 且选择不在本页时显示 `role="status"` 的 `所选注释不在当前页（第 N / M 页）：<id>`，并提供「清除所选注释」按钮（置 `null`）。总页数为 1 时两者都不渲染。提示只报 ID，不补名称、跨度或坐标——那条注释的窗口数据确实不在本页，补出来就是编造。

**`PrimerDesignPage.jsx`**：新增 `selectedContextAnnotationId`，与 `contextFeaturePage` 在同一个 effect 里随 scope（genome / seqid / position / 窗口大小）复位为 `1` / `null`；以 `selectedAnnotationId` + `onSelectAnnotationId` 传给面板。

**`i18n.jsx`**：新增 `design.contextAnnotationSelectionOffPage`、`design.contextAnnotationSelectionClear`（中英）。

### 有意的取舍

- 选择不在本页时 Stat「目标注释」**不显示**，而不是继续显示翻页前那一页的旧值。理由同 P2-c：本页没有的数据不放到本页图上，提示承担「它不在这里」这一事实。
- 撤回选择后 Stat 回到按页派生的默认目标。因为没有显式选择时本来就有默认目标，这是既有行为；区别在于默认目标不带高亮、不产生提示。
- 服务端 `feature_id` 恒非空（读 `genome/gff_parser.py:146-148, 205`：ID → Name → 稳定 id → 坐标 id），这是代码阅读结论，不是运行时实测；`annotationSelectionId` 的坐标兜底是为缺 id 的响应准备的。

## 失败与修正

1. 复现探针和永久测试先写、先跑。修复前把 `selectableProps` 与 `focusAnnotation` 临时退回修复前语义（面板不再采纳选择、焦点回到按页派生、不显示提示），新文件 **4 failed | 1 passed**，失败点分别是 `expected [] to deeply equal [ 'g-alpha structure' ]` 和 `Unable to find an element by: [data-testid="annotation-selection-offpage"]`。第 5 项「1 页无提示」在修复前**平凡通过**（当时根本不存在该提示），文档如实记为「不构成有效反证」。随后从 `/tmp` 备份恢复源码，DE-FIX 标记 0 处、定向 5 文件 47 tests 全绿。
2. 装配测试第一次写时翻页辅助函数同时读了又改 `feature-page-summary`，出现自造的死等；改成「比较前后文本确认真的翻页了再断言」，而不是等一个可能永不出现的状态。
3. 没有为新提示放宽任何既有断言：`FeaturePagination` 的 4 项、`GenomeContextPanel` 的 27 项、review 的 14 项、页面 a11y 全部未改仍通过。

## 覆盖与未覆盖

`AnnotationSelection.integration.test.jsx`（5 项，均为装配层）：

1. 同页保持 + 祖先闭包：新页不含 `g-alpha` 自身记录、只经祖先带回时，仍高亮同一个模型、Stat 仍显示 `g-alpha · 50 bp`、锚点 `aria-current="true"`、无提示。
2. 不在当前页：提示文案含 `所选注释不在当前页（第 2 / 3 页）：g-alpha`；没有任何模型被高亮；**没有**别的模型顶上来冒充（断言不出现 `g-beta · 50 bp`）；同时断言引物行仍保持 `data-selected`（对应上文纠正）。
3. 切回原页恢复：第 2 页提示 → 翻回第 1 页 → 高亮与 Stat 恢复，提示消失。
4. 移动与撤回：第 2 页点 `g-beta` → 选择转移、提示消失；点「清除所选注释」→ 高亮与选择控件都消失、无色带。
5. 总页数 1：正常选中时无提示、无清除按钮；再用一个本页不存在的 id 挂载，同样无提示、也不渲染该 id 的 Stat。

未覆盖 / 未做：真实浏览器（四档宽度、深浅主题、键盘全流程、100%/200% 缩放、导出 SVG 打开）；重复轨道分页与页大小可选；类型目录接口；`PrimerDesignPage` 端到端（页面级测试是 mock hooks 的 a11y 用例，只证明新增 state/effect/props 没有破坏渲染）；跨 genome / 窗口切换时选择被清空属于设计决定，未做真实交互验证。

## 门禁

```bash
cd frontend
RAYON_NUM_THREADS=2 GOMAXPROCS=2 npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true
npm run lint
RAYON_NUM_THREADS=2 GOMAXPROCS=2 npm run build
cd .. && node scripts/sync-web-assets.mjs && diff -rq frontend/dist primer3/web_assets
```

| 命令 | exit | 结果 |
|---|---|---|
| `npm run test:run --pool=threads --poolOptions.threads.singleThread=true` | 0 | 56 files / 445 tests（本轮前 55 files / 440 tests，+1 文件 +5 测试） |
| `npm run lint` | 0 | 无 error / warning |
| `npm run build` | 0 | `✓ built in 3.52s`（复核重跑，产物字节与首次构建一致：注释改动不进产物） |
| `node scripts/sync-web-assets.mjs` | 0 | Synced frontend/dist -> primer3/web_assets (33 assets) |
| `diff -rq frontend/dist primer3/web_assets` | 0 | 无差异 |

产物增量（相对 P2-d 记录的同一口径）：index 98.35 → 98.60 kB（gzip 37.62 → 37.71 kB），PrimerDesignPage 173.30 → 175.17 kB（gzip 49.96 → 50.52 kB）。属功能增量，不作性能结论。

后端本轮未改动：P2-e 的全部变更都在 `frontend/` 与 `docs/`，`git status` 下 `primer3/` 确有大量既有未提交修改（P1-a 的 features 分页参数、`gff_parser` 的 feature_id 等，属前序轮次），本轮没有新增后端改动，也因此未重跑 backend gate。机器为当前工作机，Node v24.19.0 / vitest 2.1.9。

## 回滚单元

`PrimerDesignPage` 的 `selectedContextAnnotationId` 与两行 props、面板的 `POSITIONAL_FEATURE_ID` / `annotationSelectionId` / `selection_id` / `selectionId` / `selectedAnnotationFeature` / `focusAnnotation` 分支 / `selectableProps` / 结构行高亮 / 选择控件行、2 组 i18n、`AnnotationSelection.integration.test.jsx`，以及本轮重新生成的 `primer3/web_assets`。整体回退即恢复 P2-d 的面板行为（`focusAnnotation` 回到按页派生、结构行回到无高亮），无需回退后端或 API 契约。

## 置信度

B+。装配层复现、反证（去修复后失败）与完整前端回归都有直接证据；真实浏览器（宽度、主题、键盘、缩放、SVG 打开）**仍未验证**，不得据此宣称通过。`feature_id` 稳定性来自代码阅读而非运行时实测，已用坐标兜底降低风险。整体 objective 保持 active。