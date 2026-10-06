# P2-j 注释修订号纳入查询身份

> 日期：2026-10-05
> 状态：**已实施**，浏览器侧部分验收（见 [删除与 P2-j 验收](browser-acceptance-delete-p2j-2026-10-05.md)）。`annotation_revision` 进入 feature 查询身份；实测外部重新发布后页面**不会自动更新**，刷新或切回标签页后按新快照取。本页面上传触发重取的那条路径**未验通**。密集模型冷/热性能**已测量**（见 [密集模型性能](genome-dense-model-performance-verification.md)）：基因×模型配对是二次的（拟合指数 1.80），10⁵ 规模外推约 61 秒故未实测。
> 基线提交：`682e0c7`（P1 删除并发保护）
> 父方案：[扩展设计 v2](genome-extension-ablation-2026-10-02.md) §P2 line 198

## 问题

P2-h 的类型目录响应里带了 `annotation_revision`（取自分区 generation，每次重新发布注释都会变），但 P2-i 的页面上**没有任何地方消费它**：`useGenomeFeatures` 的查询身份是 `{page, pageSize, featureType, minLength, strand, seqid, start, end, track, includeAncestors}`，没有 revision。

后果是页面可能出现**两个快照并排**的情形：类型下拉来自修订 A 的目录，表格行来自修订 B 的 features。用户选了 `custom_wobble`，服务端按 B 过滤；下拉里显示的计数却是 A 的。这种不一致既没有报错也没有提示，只是安静地给错结果。

## 实施

`useGenomeFeatures` 新增 `revision` 参数并入查询身份。**不发给服务端**——服务没有这个参数，它只用于区分客户端缓存身份。注释写明了这一点，避免后来者把它当查询参数加进 URL。

页面上把 `useGenomeFeatureTypes` 的调用**上移**到 `useGenomeFeatures(contextFeatureData)` 之前，因为 revision 来自目录响应，而 `const` 有暂时性死区。附带的好处是顺序读起来也顺：先取身份，再按身份取数。

repeat 轨道**不**用参考轨的 revision：两者是不同 store、各有各的 generation，混用会让一个轨道的发布把另一个轨道的缓存作废。这条写进了代码注释。

## 关于"发布后立即失效"这件事的核实

我原以为 `useUploadGenomeSupportingFiles` 漏掉了类型目录，事实不是：它的 `onSuccess` 里有 `invalidateQueries({ queryKey: queryKeys.genomeDetail(id) })`，而 `genomeDetail` 就是 `["genomes", id]`，按前缀匹配覆盖了 `feature-types`。所以发布后目录本来就会重取，**没有那个缺陷**。第一版测试之所以全绿，是因为它测的东西已经成立了。

真正补上的缺口是 revision 让 features 与 catalog 绑定同一快照。

## 测试的验证力

第一版集成测试写成"invalidate catalog 后 features 请求数增加"，这个断言**没有验证力**：把 `revision` 改成 `null` 后它照样通过，因为 catalog 自己的重取就增加了总请求数。

改成两段：
1. 用 `String(call[0]).includes("/features?")` 只统计 features 端点的请求；
2. 断言**渲染结果**（"窗口共 1,200 条" → "窗口共 999 条"）而不是请求计数。

改完后把 `revision` 置为 `null`，测试如期失败（`expected … to contain '窗口共 999 条'`），置回则通过。这一步是确认测试真的在测东西，不是确认测试是绿的。

顺序也踩过一次坑：`invalidateQueries` 会 await 活跃的 refetch，放在替换 mock 之前的话，catalog 用旧 mock 返回相同 revision，revision 永不变化。修正为先替换 mock 再 invalidate。

## 门禁实测

| 命令 | 结果 |
|---|---|
| `.venv/bin/python -m ruff check primer3 tests` | All checks passed（exit 0） |
| `cd frontend && npm run lint` | exit 0 |
| `npm run test:run -- …singleThread=true` | **62 files / 474 tests passed**（exit 0） |
| `npm run build` | exit 0 |
| `node scripts/check-frontend-budget.mjs` | **increment +670 B**（限 15360 B） |
| `node scripts/sync-web-assets.mjs` | 34 assets |

后端未改动，本轮未重跑后端全量（最近一次全量 1365 passed 属于 `682e0c7` 的树，本轮无后端 diff）。

新增测试：`frontend/src/shared/api/annotationRevision.test.jsx` 4 项（key 唯一性、发布后失效、重新拉取）、`FeatureTypeFilter.integration.test.jsx` 新增 1 项集成用例。

## 未验证与未做

- **没有真实浏览器验收**。全部是 jsdom 装配级证据。
- **重复轨道的 revision 未处理**。repeat 目录接口本轮没有，`useGenomeFeatureTypes` 只对 reference track 调用。要让 repeat 也绑定快照，需要一个 repeat 的目录或修订来源，未做。
- **CDS 摘要那条查询（line 865，`featureType: "cds"`）没接 revision**。它不受类型筛选影响，绑 reference 轨道的 revision 会带来无谓重取；若将来该轨道的注释可能被重发布，需要另行处理。
- **P2 剩余的密集模型冷/热性能已测**（后续轮次），结论见 [密集模型性能](genome-dense-model-performance-verification.md)：`GenomeContextPanel` 逐基因 `find` 模型是二次配对，10⁵ 规模外推约 61 秒因此未实测；480 模型时首次挂载 401 ms、热 P50 249 ms。真实浏览器数字与翻页耗时仍未测。
- 客户端仍以 `staleTime: 5 * 60_000` 为准；revision 进入身份解决的是"同一缓存条目被不同快照复用"，不改变过期策略本身。

## 回滚单元

- `frontend/src/shared/api/hooks.js` 的 `useGenomeFeatures` 参数与查询身份。
- `frontend/src/features/primer-design/PrimerDesignPage.jsx` 的两处调用顺序与 `contextAnnotationRevision`。
- 两个测试文件的新增用例。
- 回滚后需 `node scripts/sync-web-assets.mjs`。
