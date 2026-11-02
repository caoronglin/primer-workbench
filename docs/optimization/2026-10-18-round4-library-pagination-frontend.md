# 2026-10-18（第 4 轮）模板库服务端分页前端接入

> 日期：2026-10-18（第 4 轮，承接同日第 3 轮性能主线）
> 状态：**已实施并通过本地门禁与真实浏览器复核**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示（延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线
> 科学边界：未修改 Tm、3′、评分、坐标语义或默认设计参数；列表 API 无参数时保持向后兼容

## 1. 本轮交付

| 交付 | 内容 | 结果 |
|---|---|---|
| 服务层按页构建 | `GenomeService.list_genomes_page(limit, offset, query, source)`：在排序后的轻量记录索引上过滤/分页，只复制请求页；同名冲突仍按全库计算；新增 `source=all/upload/reference` | 10,000 行服务层页请求 **138 ms P50 / 144 ms P95**（全量列表 155–168 ms） |
| API 参数扩展 | `GET /api/v1/genomes` 支持 `limit/offset/q/source` 与响应 `total/limit/offset`；`source` 用正则约束，非法值 422 | HTTP 50 行页 **178 ms / 27,952 B**（全量 5.48 MB / 546–595 ms） |
| 前端服务端分页 | `useGenomes({limit,offset,q,source})` 分页模式返回 `{genomes,total}`（默认仍返回数组）；`GenomeLibraryPanel` 新增受控 `serverPaged` 模式（不本地过滤/切片）；`GenomeWorkspace` 持有搜索/来源/页码状态、250 ms 搜索防抖、搜索/来源变更回第 1 页、总数缩小时夹紧页码；后向删除/刷新沿用 `["genomes"]` 前缀失效 | 库首屏只请求 50 行；真实浏览器：120 行合成库首屏 50 行/页码 1/3，下一页 2/3，搜索 `maize` 匹配 59 条，来源「参考」匹配 3 条 |

## 2. 真实浏览器复核

真实 Chromium + 隔离后端，120 个合成 genome（含 3 个参考资源）：

- 首屏：**50 行**，计数「本页 50 条 · 匹配 120 条 · 库内共 120 条」，页码 1/3；
- 「下一页」：页码 2/3，行数 50（服务器页切片，不是本地 120 行再切）；
- 搜索 `maize`（250 ms 防抖）：匹配 59、页码 1/2、50 行；
- 清空搜索后来源「参考」：匹配 3、行数 3；
- `curl` 对照：`?source=reference` total=3、`?source=upload` total=117、`?limit=50` 50 行。

证据：[分页浏览器验收](../optimization/evidence/2026-10-18-library-pagination-browser/README.md)（3 张截图 + README）。

## 3. 测试

- 前端新增：`GenomeLibraryPagination.test.jsx`（5 项：服务器页渲染、页码回调、搜索/来源回调、空态、legacy 兼容）、
  `GenomeWorkspaceLibraryPagination.test.jsx`（4 项：请求 limit/offset/source、下一页 offset 50、搜索防抖回第 1 页、来源过滤）、
  `hooks.test.jsx` 分页模式 URL/返回值 1 项；既有 599 项全部保留。
- 后端新增：分页/过滤 API、source 过滤、服务层 page 语义共 12 项（`tests/test_genome_list_pagination.py`）。
- 前端全量（Node 24.12.0）：**84 files / 609 tests passed**；lint/build exit 0；
  `dist` 与 `web_assets` 同步后 37 资产一致；gzip 增量 **+10,330 B**（上限 15,360 B）。
- 后端全量：见 §4。

## 4. 门禁（实际执行）

| 命令 | 结果 | 退出码 |
|---|---|---|
| `timeout 4200 .venv/bin/python -m pytest tests/ -q -rs -o faulthandler_timeout=120`（清代理变量） | **1838 passed, 1 skipped, 34 deselected, 1 warning, 273.01 s** | 0 |
| `.venv/bin/python -m ruff check primer3 tests` | All checks passed! | 0 |
| `.venv/bin/python scripts/check-version-sync.py` | Version sources are in sync | 0 |
| `diff -rq frontend/dist primer3/web_assets` | 无差异 | 0 |
| 前端全量 / lint / build / budget | 84 files / 609 tests；+10,330 B（上限 15,360 B） | 0 |

## 5. 回滚单元

- 后端：`genome_service.py` 的 `_genome_records/list_genomes_page` 与 `api/v1/genome.py` 的列表参数 +
  `tests/test_genome_list_pagination.py` 一起回滚；`list_genomes()` 行为/字段保持，回滚后旧全量行为恢复。
- 前端：`hooks.js::useGenomes` 分页模式、`GenomeLibraryPanel` 受控模式、`GenomeWorkspace` 分页状态 +
  3 个新增测试文件一起回滚；`serverPaged=false` 时面板保持原有本地过滤/分页语义。
- 文档：本文件、分页证据 README、`plan.md` §26、`docs/README.md` 可独立回滚。

## 6. 未验证 / 仍开放

- 真实浏览器只在 120 行合成库验证；未在 10,000 行真实库做浏览器计时（服务层/HTTP 计时已在证据中）。
- 未在浏览器实测「删除整页后页码夹紧」的交互（jsdom 覆盖回调与空态；工作区有夹紧 effect）。
- 375px 下分页控件布局未专项截图（沿用既有布局测试）。
- 列表冷首调仍 ~2.0 s（一次进程生命周期）；服务层页请求仍有 ~138 ms，其中主要是每请求 20,000 次 `os.stat` 签名校验，
  若要 <100 ms 需引入带 TTL/变更代际的信号（会牺牲外部改动的即时可见性，需产品决策）。
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放，不得写成已验证。
- 本轮 mm 提供商 subagent（真实数据索引测量）再次中途失败且未留报告；未影响的实现由 Lead 完成，真实数据测量仍开放。

## 7. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §26；第 3 轮列表证据 README 已更新前端接入结果。
- 证据：`2026-10-18-library-pagination-browser/`、`2026-10-18-genome-list-fast/`（服务层/HTTP 计时）。
