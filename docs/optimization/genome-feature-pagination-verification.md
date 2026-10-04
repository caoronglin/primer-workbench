# 基因组浏览器 P2-d：窗口注释分页与诚实计数

> 日期：2026-10-03；目标轮次 5（续）
> 状态：已实施并通过前端回归；重复轨道分页、模型跨页选择、真实浏览器仍开放
> 基线提交：`4d18630`；工作树既有修改未覆盖、未提交
> 父方案：[扩展设计 v2](genome-extension-ablation-2026-10-02.md)

## 为什么先做分页

P2-b 移除了客户端静默上限后，面板绘制全部已加载模型；`PrimerDesignPage` 仍固定请求 `page: 1, pageSize: 500`。窗口内注释超过 500 条时，第 501 条之后没有任何可达入口，只有一条说明文字。这是设计文档第 180 行“P2 分页代替静默 slice”的直接落点。P2-c 先修好跨窗口占位数据，因为翻页会多次更换查询键，若保留无条件占位，页与页之间会混绘。

## 实现与数据口径

- [PrimerDesignPage.jsx](../../frontend/src/features/primer-design/PrimerDesignPage.jsx)：新增 `contextFeaturePage` 状态，scope（genome / seqid / position / 窗口大小）变化时经 effect 复位为 1；查询改用该页号。新增 `contextFeatureSummary` useMemo。
- [GenomeContextPanel.jsx](../../frontend/src/features/primer-design/GenomeContextPanel.jsx)：新增受控 props（页号、总页数、总数、本页主记录数、祖先记录数、未解析父 id、翻页回调），在图例下方渲染一行计数与上一页/下一页。
- [i18n.jsx](../../frontend/src/shared/lib/i18n.jsx)：5 组新文案；`design.contextFeaturesTruncated` 改写为“分页显示、当前页之外不在图内”，不再声称固定 500 条。

计数一律来自服务端响应，不用 `items.length` 判断分页完成：祖先闭包在切片之后追加（`_annotation_ancestor_closure` 每个新增祖先计数 1），所以 `items.length` 可能超过 `page_size`。本页主记录数 = `items.length − annotation_context.ancestors_included`；“部分视图” = `has_more || page > 1`，只有整个窗口一页装得下时该提示才消失；翻到末页时导出旁边的“仅含当前页视图”标记随之消失（末页本身仍是部分视图，第 1/2 页的记录确实不在图内）。`unresolved_parent_ids` 直接点名，不伪造父节点。翻页按钮为受控 Button，首页/末页禁用。

> 2026-10-03 目标轮次 7 更正：本文件原写“翻到末页时该提示自动消失”，与代码不符。按 `has_more || page > 1`，多页窗口的末页提示仍然在场；只有在单页窗口才消失。已在 [P2-f 复核](genome-repeat-pagination-verification.md) 的 F3 用真实浏览器复核（末页提示在场，单页消失），产品行为未改。

后端 `page/page_size/total/total_pages/has_more/annotation_context` 契约未改，重复轨道仍为独立的 500 条左端截断并保留既有说明。

## 回归

`FeaturePagination.integration.test.jsx`：真实 QueryClient + 真实 `useGenomeFeatures`/`useGenomeRegionWindow`/真实 `GenomeContextPanel`，只替换 `apiClient.get`。响应按服务端实际形状构造——`items` 故意超过 `page_size`（500 主记录 + 祖先），以确认计数不是 `items.length`。

- 1300 条 / 3 页：第 1 页显示「第 1 / 3 页 · 本页 500 条注释（另含 1 条祖先记录）· 窗口共 1,300 条」，绘制 500 个 exon-box；点“下一页注释”两次到第 3 页，请求序列恰为 `[1,2,3]`，末页按钮 disabled，上一页可用，第 1 页记录不再出现。
- 单页窗口不渲染翻页按钮，也不显示部分视图标记。
- 未解析父 id 显示为具名 warning，不是空结构。
- 翻页请求未返回时，上一页的注释不留在图上。

失败与修正：首次运行 4 项中 1 项失败，原因是测试自身在等待“第 3 页”后才 resolve 该页响应，形成死锁；第二次失败暴露测试 harness 每次重渲染都重写 `onPageChange`，第二次点击落到空回调；第三次失败是误用 jest-dom 的 `toBeDisabled`。三次都属测试自身问题，改为先 resolve 响应、使用稳定回调、断言原生 `disabled` 属性；未放宽生产断言。

## 门禁

```bash
cd frontend
RAYON_NUM_THREADS=2 GOMAXPROCS=2 npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true
npm run lint
RAYON_NUM_THREADS=2 GOMAXPROCS=2 npm run build
cd .. && node scripts/sync-web-assets.mjs
```

- 完整前端 exit 0：55 files / 440 tests。
- lint exit 0；build exit 0；sync exit 0 且 `diff -rq frontend/dist primer3/web_assets` exit 0。
- 产物增量：index 97.74 → 98.35 kB（gzip 37.34 → 37.62 kB），PrimerDesignPage 170.79 → 173.30 kB（gzip 49.33 → 49.96 kB）。属功能增量，不作性能结论。
- 后端未修改，未重跑 backend gate。

## 未完成与回滚

未做：翻页时保持所选基因模型可见（跨页模型选择）、重复轨道分页、页大小可选、真实浏览器四档宽度/深浅主题/键盘、密集模型冷热性能。这些是 P2 剩余验收。

回滚单元：`PrimerDesignPage` 的页状态与 summary、面板 7 个 props 与计数行、5 组 i18n、装配测试与本次构建产物。置信度 B：装配层与全量回归有直接证据，真实浏览器与跨页模型选择未验证。整体 objective 保持 active。
