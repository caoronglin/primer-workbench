# 基因组浏览器 P2-g：每页条数（参考注释 + TE 轨道共用）

> 日期：2026-10-03；目标轮次 7（同批，接续 P2-f 与浏览器验收）
> 状态：已实施并通过完整前端回归；同批在真实浏览器复核通过（TE 密集窗口）
> 基线提交：`4d18630`；本轮起点为 `bffda41`
> 父方案：[扩展设计 v2](genome-extension-ablation-2026-10-02.md)；前序：[P2-d](genome-feature-pagination-verification.md)、[P2-e](genome-annotation-selection-verification.md)、[P2-f](genome-repeat-pagination-verification.md)

## 为什么做这一项

P2-d 给参考注释接了服务端分页，P2-f 给 TE 轨道也接上了，但两处都把 `page_size` 写死为 500。窗口注释超过 500 条时，用户只能以 500 条为单位翻页：想粗看一个密集窗口的分布，只能一页一页点过去。这是 §B「保留全数据入口和已加载/总数」里唯一还写死的量。

## 实现与口径

- [GenomeContextPanel.jsx](../../frontend/src/features/primer-design/GenomeContextPanel.jsx)：新增导出常量 `GENOME_CONTEXT_PAGE_SIZES = [100, 250, 500]`。500 是服务端的硬上限（`page_size` 以 `le=500` 校验），因此选项只到 500，不提供会被 API 拒绝的档位。受控 props `featuresPageSize` / `onFeaturesPageSizeChange`，控件用共享 `Select`（与全站下拉同一套 listbox）。
- [PrimerDesignPage.jsx](../../frontend/src/features/primer-design/PrimerDesignPage.jsx)：`contextFeaturePageSize` 为**整个窗口**一个值，参考注释与 TE 轨道两条查询共用；`changeContextFeaturePageSize` 同时把两条轨道的页号复位为 1。理由：第 3 页 / 每页 500 与第 3 页 / 每页 100 是完全不同的记录，保留页号会把用户静默送到别处。每页条数本身随窗口大小一样，跨 scope 变化保留。
- [i18n.jsx](../../frontend/src/shared/lib/i18n.jsx)：`design.contextFeaturePageSize`（每页条数 / Records per page）、`design.contextFeaturePageSizeOption`（`{size} 条` / `{size}`）。
- 计数口径没有任何改动：仍全部来自服务端 `total` / `total_pages` / `has_more`，祖先闭包减法不变，未改回 `items.length`。

## 真实浏览器抓到的缺陷（已修）

第一版把控件放在**参考注释**那一行分页条里。在浏览器里换到只带 TE 注释、不带参考注释的 contig（`chrTE`，20 kb / 1,400 条 TE），参考分页行整行不渲染，控件跟着消失——尽管它同时管着 TE 轨道的分页。装配层当时没有这种窗口，覆盖不到。

修正：控件改为在任一轨道分页时都可达（参考行存在时放参考行，否则放 TE 行，且只渲染一次），并补了对应装配用例（`keeps the page-size control reachable when only the TE track has pages`）。这条缺陷是靠浏览器验收发现的，不是靠单测。

## 回归

`PageSize.integration.test.jsx`（4 项，真实 QueryClient + 真实 hooks + 真实面板，只换 `apiClient.get`）：

1. 改成 100 之后**两条轨道都**以 `page_size=100` 重新请求（断言的是 mock 收到的请求参数，不是从界面文案反推），摘要变成 `第 1 / 7 页 · 本页 100 条注释 · 窗口共 670 条`，实际绘制 100 条 TE；
2. 从第 2 页改成 250 后回到第 1 页，且新请求全部 `page=1`；
3. 选项恰为 `100/250/500`，且断言最大档 ≤ 服务端上限 500；
4. 只有 TE 轨道分页时控件仍然可达（第 1/4 项，见上）。

反证：去掉 owner 里的页号复位（产品与 harness 同时退回），第 2 项立刻失败于 `expected '第 2 / 3 页 …' to contain '第 1 / 3 页'`，随后从备份恢复，源码中 `DE-FIX` 标记为 0。

## 门禁

| 命令 | exit | 结果 |
|---|---|---|
| `npm run test:run --pool=threads --poolOptions.threads.singleThread=true` | 0 | 58 files / 453 tests |
| `npm run lint` | 0 | 1 次失败后修正：测试里留了一个未使用的形参，已删 |
| `npm run build`（`RAYON_NUM_THREADS=2 GOMAXPROCS=2`） | 0 | `✓ built in 2.70s` |
| `node scripts/sync-web-assets.mjs` | 0 | 33 assets |
| `diff -rq frontend/dist primer3/web_assets` | 0 | 无差异 |

真实浏览器（Chromium 单进程，受限启动同 [浏览器验收记录](genome-browser-acceptance-verification.md) 第 1 条边界）：TE 密集 contig `chrTE` 上 6 项全过、0 控制台错误——

- `第 1 / 2 页 · 本页 500 条 · 窗口共 715 条`，绘制 500，翻页可用；
- 翻页后 `第 2 / 2 页 · 本页 215 条 · 窗口共 715 条`，绘制 215，末页按钮禁用；
- 改成每页 100 条后 `第 1 / 8 页 · 本页 100 条 · 窗口共 715 条`，绘制 100；
- 选项为 `100 条 / 250 条 / 500 条`；
- 375 px 下横向溢出 0 px，控件与翻页按钮均可见。

产物：index 99.16 kB（gzip 37.76 kB）、PrimerDesignPage 177.92 kB（gzip 51.09 kB）。后端未改，未重跑 backend gate。

## 回滚单元

面板的 `GENOME_CONTEXT_PAGE_SIZES`、两个 `*PageSize` props 与 `renderPageSizeControl`；页面的 `contextFeaturePageSize` / `changeContextFeaturePageSize` 与两条查询的 `pageSize`；2 组 i18n；`PageSize.integration.test.jsx`；本轮构建产物。无 API / 后端改动。

## 置信度

B+。缺陷由真实浏览器发现、由装配测试与反证固定，全量前端回归与真实浏览器均绿。未覆盖：每页条数与窗口大小（10/20/50 kb）组合下的冷热性能；超大窗口（>5000 条）在每页 100 时的请求体与渲染成本；跨浏览器引擎。
