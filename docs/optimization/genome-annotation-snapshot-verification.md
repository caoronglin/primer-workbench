# 基因组浏览器 P2-c：窗口注释快照隔离

> 日期：2026-10-03；目标轮次 5
> 状态：已实施并通过前端回归；分页 UI、真实浏览器与密集模型验收仍开放
> 基线提交：`4d18630`；工作树既有修改未覆盖、未提交
> 父方案：[扩展设计 v2](genome-extension-ablation-2026-10-02.md)

## 复现的缺陷

`useGenomeFeatures` 带有 `placeholderData: (prev) => prev`。在真实 React Query 装配下，切换到另一条染色体、另一个基因组或另一个窗口时，旧窗口的注释数组会作为占位数据交给 `mapContextFeatures`，在新的 region 起点上重新投影并绘制。施工前实际装配层复现输出：

```
ANNOTATION_SNAPSHOT_BASELINE { window: 'chr2', staleAnnotationOnNewWindow: true, placeholder: 'true' }
```

即 chr1 的 `old-annotation` 结构出现在 chr2 窗口上，`isPlaceholderData` 为真。这是 P2-c 分页的硬前置：分页期间会多次更换查询键，若保留无条件占位，页与页之间同样会混绘。

## 修复

`hooks.js` 中 `useGenomeFeatures` 删除 `placeholderData` 一行；`useGenomes`、`useReferenceResources`、`useGenome`、`useGenomeRegionWindow` 本来就没有该选项，因此没有第二处需清理。参数、query key、请求 URL、AbortSignal 传播、staleTime 全部不变；没有新增缓存层、状态 owner、依赖或 fallback。TDD off/skipped：先在真实装配层复现，再做单行删除并回归。

按 query key 命中的原生缓存行为保留：切回原 scope 命中 5 分钟 staleTime 缓存，不再发请求；跨 scope 复用被取消，这正是被修复的行为。

## 回归

`AnnotationSnapshot.integration.test.jsx` 使用真实 QueryClient + 真实 `useGenomeRegionWindow`/`useGenomeFeatures` + 真实 `GenomeContextPanel`，只替换 `apiClient.get` 传输层，断言落在实际 SVG 结构标签上：

- 换染色体、换基因组、换窗口三种 scope 在请求未完成时都不出现旧结构，`isPlaceholderData` 为 false。
- 新查询完成后只绘制新注释，旧注释不再出现。
- 切回原 scope 命中缓存，无额外请求。
- 切换时旧请求的 signal 被 abort；旧请求迟到完成后不覆盖当前基因组。
- 卸载时挂起的注释请求 signal 被 abort。
- 新查询失败时显示 annotation 错误状态，且不复活另一条染色体的注释。

初次运行 6 项中 1 项失败：`new-annotation` 未出现。原因是区域测试替身缺少 `position`，`hasCoordinate` 为假使面板只渲染空态，不是被测缺陷。补齐与生产一致的 region 字段后 7 项通过；未放宽任何断言。

## 门禁

```bash
cd frontend
RAYON_NUM_THREADS=2 GOMAXPROCS=2 npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true
npm run lint
RAYON_NUM_THREADS=2 GOMAXPROCS=2 npm run build
cd .. && node scripts/sync-web-assets.mjs
```

- 完整前端 exit 0：54 files / 436 tests。
- lint exit 0；build exit 0；sync exit 0 且 `diff -rq frontend/dist primer3/web_assets` exit 0。
- 后端未修改，未重跑 backend gate。

## 未完成与回滚

未做：feature 分页 UI（已加载/总数/翻页/截断说明）、模型选择与分页协作、重复轨道分页、真实浏览器四档宽度与深浅主题、密集模型冷热性能。这些仍是 P2 剩余验收。

回滚单元：删除 `useGenomeFeatures` 的 `placeholderData` 一行与本轮新增装配测试；不涉及构建产物以外的跨文件改动。置信度 B：装配层与全量回归有直接证据，真实浏览器与分页未验证。整体 objective 保持 active。
