# 基因组浏览器 P2-i：注释类型筛选（并修正后端 `type` 形同虚设）

> 日期：2026-10-03；目标轮次 7（第四批）
> 状态：已实施；装配层 3 项 + 后端 6 项 + 完整前后端门禁 + 真实浏览器 4 项全部通过
> 基线提交：`4d18630`；本轮起点为 `7b7ed38`
> 父方案：[扩展设计 v2](genome-extension-ablation-2026-10-02.md) §B；接口见 [P2-h](genome-feature-type-catalog-verification.md)

## 这一轮最重要的事：浏览器抓出一个会撒谎的后端缺陷

UI 先做好了，装配测试也绿了。上真实浏览器点 `gene`，**chip 写着「仅显示 gene」，图和计数却还是全部 670 条**——因为 `GET /features?type=gene` 在服务端根本没有过滤。

查 `_load_annotation_features` 才发现：`type` 只有 `orf` / `bed` / `gff` / `cds` 四个**格式选择器**被识别，其它任何值（`gene`、`exon`、`mRNA`、`five_prime_UTR`、自定义类型）都走 `else` 分支把整批记录原样返回。也就是说 §B 说的「复用既有 `type` 参数」复用的是**一个不生效的参数**。装配层测不出来，是因为它 mock 了传输层；真实浏览器一连真实数据就露馅。

修正：非格式选择器的 `type` 值改为按记录的 `type` 字段匹配（大小写不敏感，响应里仍保留 GFF 原拼写）；`orf`/`bed`/`gff`/`cds` 保留原有格式语义（提为 `LEGACY_TYPE_SELECTORS`）。祖先闭包、分页计数不受影响——`total`/`total_pages` 随过滤后的集合走。

如果只上了 UI 没上这个修正，产品就是一台“显示 gene only 其实显示全部”的机器。**这条缺陷是靠浏览器验收发现的，不是靠单测。**

## 实现

- `useGenomeFeatureTypes(genomeId, { seqid, track })`（hooks.js）：新的查询键 `genomeFeatureTypes`，只按 scope 取一次——目录按契约统计整个选择，与窗口/页无关。
- `GenomeContextPanel`：分页行内新增「注释类型」下拉，选项 = `全部类型（当前 total）` + 目录返回的类型与计数；选中时显示 `仅显示 <type>` 标记；目录 `available: false` 时只保留「全部类型」并显示原因（把服务端 note 原样透出，不自行编造类型列表）。
- `PrimerDesignPage`：`contextFeatureType` 是唯一 owner，随 scope 变化复位；改类型或改每页条数都调用同一个 `resetContextPaging()`，两条轨道一起回到第 1 页。
- 筛选只作用于参考注释轨道；`repeat` 仍是 track，不出现在类型列表里（测试对此有断言）。

## 回归

**前端** `FeatureTypeFilter.integration.test.jsx`（3 项，真实 QueryClient + 真实 hooks + 真实面板）：选项来自目录且带计数、不含 repeat；改类型后请求带 `type=gene` 并回到第 1 页、摘要显示过滤后总数、标记出现/消失；目录不可用时只有「全部类型」且有说明。

**后端** `tests/test_feature_type_filter.py`（6 项）：`type=gene` 只回 gene；`exon` / `custom_wobble` / `five_prime_UTR` 逐字匹配且大小写不敏感；过滤后 `total`/`total_pages` 随之收窄；`include_ancestors` 仍然带回父记录；`cds` 的旧语义不变；**目录计数与过滤查询逐类型核对一致**。先红后绿：修 `type` 之前 5 项失败。

过程中两次是我的测试写错：把「回到全部类型」断言成“必须重新发请求”（React Query 缓存命中同样正确，改成断言渲染结果）；「不可用提示」断言的是我自己写的中文文案而不是服务端 note（改为两者都断言）。

修完 `type` 之后 `tests/test_p1_genome_dir_no_litter.py` 变红——它用 `type=gff` 断言“只读 GFF 来源的 2 条”，而我的第一版把 `gff` 也当普通类型匹配了，结果返回 0 条。这暴露了我对既有语义的理解缺口，于是把四个格式选择器显式列出，而不是靠 if 顺序隐含。

## 真实浏览器（Chromium 单进程，受限启动；chrDENSE）

4 项通过、0 控制台错误：

| 项 | 实测 |
|---|---|
| 初始 | 下拉显示 `全部类型（670 条）`，无筛选标记，摘要 `第 1 / 2 页 · 窗口共 670 条` |
| 选项来自目录 | `["全部类型（670 条）","CDS (390)","exon (390)","five_prime_UTR (130)","gene (130)","mRNA (130)"]` |
| 应用 gene | chip `仅显示 gene`，摘要 `第 1 / 1 页 · 本页 68 条注释 · 窗口共 68 条`（670 → 68） |
| 清除 | chip 消失，摘要回到 `窗口共 670 条` |

顺带在真实服务上验证了 P2-h 的诚实路径：夹具的注释是 P2-h 之前发布的，目录返回 `available:false` / `rebuild_required:true` / `types:[]` / `annotation_revision:null` 并附重建说明，页面此时只有「全部类型」且不显示任何编造的类型；重新附加一次同一个注释文件后，目录变为真实计数（`annotation_revision: gff:1459620…`），页面随即列出全部类型。

**一个需要说明的现象**：筛到 `gene` 后结构行从 51 变成 68。筛选是**记录级**的——只有 gene 记录时，每个基因锚点各占一行且没有 exon/CDS 段，而未筛选时同一基因的转录本/exon 合并成一行。这不是 bug，但也不是“模型级筛选”，文档与界面都不宣称后者。

## 门禁

| 命令 | exit | 结果 |
|---|---|---|
| `OPENBLAS_NUM_THREADS=1 pytest tests/ -q` | 0 | **1327 passed / 1 skipped / 34 deselected**（本轮前 1321） |
| `ruff check primer3 tests` | 0 | 通过 |
| `npm run test:run --pool=threads --poolOptions.threads.singleThread=true` | 0 | **59 files / 456 tests**（本轮前 58 / 453） |
| `npm run lint` | 0 | 通过 |
| `npm run build`（`RAYON_NUM_THREADS=2 GOMAXPROCS=2`） | 0 | `✓ built in 3.53s` |
| `sync-web-assets` / `diff -rq dist web_assets` | 0 / 0 | 一致 |

前端过程中新加 hook 导致 6 个 mock 了 hooks 模块的测试文件报 “No QueryClient set”，已按各自风格补 `useGenomeFeatureTypes` 桩；另外我在页面里把已解构的 `data` 又取了一次 `.data`、把 `isFetching` 取错了来源，被 a11y 用例当场抓住并修正。

## 未做

- 类型筛选只覆盖参考注释轨道（TE 轨道按设计不做类型筛选）；未做多选。
- 蛋白/polypeptide 类型未做特殊处理：目录按原样列出，若注释里有该类型则可筛选，但没有从 translation 生成蛋白序列（§B 明确禁止）。
- 未做浏览器端的键盘全流程与深浅主题下的下拉对比；未做目录计数与实际记录数在超大注释下的偏差监控。
- `annotation_revision` 仍未纳入查询身份与失效（P2-h 记录已列）。

## 回滚单元

后端：`LEGACY_TYPE_SELECTORS` 与 `_load_annotation_features` 的类型匹配分支、`tests/test_feature_type_filter.py`。前端：`useGenomeFeatureTypes` 与查询键、面板的类型下拉/标记/不可用提示、页面的 `contextFeatureType` 与 `resetContextPaging`、5 组 i18n、6 处测试桩、`FeatureTypeFilter.integration.test.jsx`、本轮构建产物。两端可独立回滚：前端回滚后 UI 不再提供筛选，后端回滚后 `type` 回到旧行为。

## 置信度

B+。缺陷由真实浏览器发现、由 6 项后端测试固定，完整前后端回归与浏览器复核均绿。未覆盖项如上；`type` 的四种格式选择器与四种旧语义只逐项验证了 `gff` 与 `cds`，`orf` / `bed` 沿用既有分支未改动。
