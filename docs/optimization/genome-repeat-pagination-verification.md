# 基因组浏览器 P2-f：重复轨道分页复核与修正

> 日期：2026-10-03；目标轮次 7
> 状态：已实施并通过完整前端回归；真实浏览器同轮验收通过（见 [浏览器验收记录](genome-browser-acceptance-verification.md)）
> 基线提交：`4d18630`；本轮修正的代码随 `5b1bfbc` 入库，其缺陷在该提交中被一并带入，由本记录负责说明与修正
> 父方案：[扩展设计 v2](genome-extension-ablation-2026-10-02.md)；前序：[P2-d 参考注释分页](genome-feature-pagination-verification.md)、[P2-e 跨页模型选择](genome-annotation-selection-verification.md)

## 这轮是怎么开始的

「提交基线」时我用 `git add -A` 把整棵工作树收成 `5b1bfbc`。事后核对时间戳发现：`GenomeContextPanel.jsx`、`PrimerDesignPage.jsx`、`RepeatPagination.integration.test.jsx` 的最后修改时间是 **17:44**，晚于我最后一次完整回归（17:30），早于基线提交（17:50）——也就是说，一个我没写、也没跑过的 P2-f（重复/TE 轨道分页）切片在基线提交前 6 分钟进入了工作树，并被我一起提交。**基线提交因此带着 3 个红测试**，必须有人负责说清楚并修好，这篇就是那份记录。

跑一次该测试文件即可复现当时的状态：

```
Test Files  1 failed (1)
     Tests  2 failed | 1 passed (3)
AssertionError: expected [] to have a length of 500 but got +0        # test 1
AssertionError: expected '…第 2 / 3 页…' to contain '第 3 / 3 页'     # test 3
```

外加一个更早就红的：`GenomeContextPanel.test.jsx > renders repeat annotations on an independent accessible track`（P2-f 改了 `design.contextRepeatTruncated` 的文案，断言没跟着改）。

## 发现的四个问题

**F1｜轨道没有逐条可寻址的标记（真实缺陷）。** 面板给每条 TE 记录的是 `data-feature-id`，没有测试与排障都能直接用的 `data-repeat-label`。修正：TE 分组补 `data-repeat-label={fullLabel}`（一行，不改任何行为）。

**F2｜翻页时控件整行消失，末页从慢响应出发不可达（真实缺陷，同一根因两次发作）。** 一次页响应会整体替换记录集，`total_pages` 随之归零，于是分页行（含上一页/下一页）在每次点击后立刻卸载。P2-e 的“跨页选择”与 P2-d 的“可达末页”都建立在这个控件上。两个后果：

1. 控件随数据消失，用户每次翻页都要等一次完整往返；
2. 更严重的是“下一页”的目标页号由**响应里的** `page` 算出，响应在途时该值不可知，于是第二次点击仍指向同一页——慢响应下永远翻不到末页。

修正分两层，仍然只有一个状态 owner：

- 控件行改用“最近一次已知的总页数”（`useRef`）决定挂载与禁用，**页面上读到的每一个数字仍只来自实时响应**，在途时也不保留上一页的任何记录（P2-c 的口径不变）；
- 新增 `featuresRequestedPage` / `repeatFeaturesRequestedPage` 两个受控 props：控件从 owner **正在请求的页**前进，而不是从上一个响应推断。owner 传入时用 owner 的值，未传时回退到响应页（保持既有调用兼容）。`PrimerDesignPage` 传入 `contextFeaturePage` / `contextRepeatPage`；三个装配测试的 View（它们扮演 owner）同步传入。

反证：把 `featureControlPage` 退回“只用响应页”，新增回归用例立刻失败（`Unable to find [data-testid="feature-page-summary"]`，因为第二次点击又请求了第 2 页，测试永远等不到第 3 页）。

**F3｜“末页不该再显示部分视图提示”这个预期不成立（预期错误，未改产品）。** 该测试断言翻到第 3 / 3 页后 `role="status"` 为空。但第 3 页上第 1、2 页的记录**确实不在图上、也不在导出的 SVG 里**，“当前页之外的注释不在图内”这句仍然为真。把它藏起来会同时藏掉导出范围提示，属于把证据变弱。改的是测试：末页提示必须在场；只有当整个窗口一页装得下时才消失（单页用例已覆盖）。连带更正 [P2-d 记录](genome-feature-pagination-verification.md) 里“翻到末页时该提示自动消失”这句——按 `has_more || page > 1`，末页提示一直在，本轮实测复核。

**F4｜单测仍断言已下线的旧文案（预期过期）。** `more than 500 TE annotations` 属于被 P2-f 下线的“只显示最左侧 500 条”说法，改为断言新的分页文案。**没有删除任何断言**，只是让它指向当前契约。

## 未改动

计数口径仍全部来自服务端（`total` / `total_pages` / `has_more`）；TE 轨道没有祖先闭包，本页绘制数就是 `items.length`，这一点未引入任何推导；未改 Tm / 3′ 规则 / 评分 / 默认参数；未新增依赖；页面侧仍是单一状态 owner。

## 门禁

| 命令 | exit | 结果 |
|---|---|---|
| `npm run test:run --pool=threads --poolOptions.threads.singleThread=true` | 0 | 57 files / 449 tests（提交 `5b1bfbc` 时为 56 / 445，且其中含 3 个红测试） |
| `npm run lint` | 0 | 无 error / warning |
| `npm run build`（`RAYON_NUM_THREADS=2 GOMAXPROCS=2`） | 0 | `✓ built in 3.40s` |
| `node scripts/sync-web-assets.mjs` | 0 | 33 assets |
| `diff -rq frontend/dist primer3/web_assets` | 0 | 无差异 |

新增用例：`FeaturePagination.integration.test.jsx` 的“快速第二次点击仍能翻页，且被放弃的旧页响应不会覆盖当前页”（去修复后失败，见 F2）。`RepeatPagination.integration.test.jsx` 的 3 项（其中 2 项改前即红）与 `GenomeContextPanel.test.jsx` 全部通过。后端本轮未改，未重跑 backend gate。

产物：index 98.90 kB（gzip 37.71 kB）、PrimerDesignPage 177.09 kB（gzip 50.83 kB）。本轮构建同时修正了一处入库不一致：`5b1bfbc` 里的 `primer3/web_assets` 是 17:30 那次构建的产物，而该提交内的源码含 17:44 的 P2-f 改动，即入库的静态产物与入库源码并不对应；本轮重新构建并同步后 `dist` 与 `web_assets` 才真正一致，因此全部 chunk 的 hash 发生变化（共享 chunk 变更引发级联改名），不是额外改动。

## 回滚单元

面板的 `data-repeat-label`、两个 `last*PagesRef` 与两个 `*RequestedPage` props、`featureControlPage` / `repeatControlPage` 计算；`PrimerDesignPage` 新传的两个 props；三个装配测试 View 的对应一行；`GenomeContextPanel.test.jsx` 的一行断言；`RepeatPagination` 第三项的预期改写。回退后行为回到 `5b1bfbc`（含其 3 个红测试）。无 API/后端改动。

## 置信度

B+。缺陷是实测复现并修复的，反证有直接证据，完整前端回归全绿，且同一套交互在真实 Chromium 里逐条复核通过（见浏览器验收记录）。未覆盖：超密集（>500 页级）TE 窗口的冷热性能、重复轨道的模型选择（TE 记录没有独立的选中态，按设计不提供）。
