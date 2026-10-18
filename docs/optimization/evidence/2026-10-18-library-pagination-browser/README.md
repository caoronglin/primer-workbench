# 2026-10-18 模板库服务端分页的真实浏览器验收

> 环境：真实 Chromium（agent-browser 0.27.0，HeadlessChrome 154），后端 `http://127.0.0.1:8792`（隔离数据目录，服务的是本轮重新构建并同步后的 `primer3/web_assets`）。
> 数据：`.tool-tmp/browser-pagination/data` 下 120 个合成 genome 目录（`genome_meta.json`；其中 3 个带 `resource_id`/`is_demo_resource` 作为内置参考），名称交替 `maize line NNN` / `soy line NNN`。
> 本轮前端改为服务端分页：工作区持有 search/source/page 状态，`useGenomes({limit,offset,q,source})` 只取一页；面板在 `serverPaged` 模式下不再本地过滤/切片。

## 验收项与观察（DOM 实测，与截图同时记录）

| 项 | 操作 | 观察 | 判定 |
|---|---|---|---|
| 首屏只渲染一页 | 打开 `#/genome` | 行数（`button[aria-pressed]`）= **50**；计数 `本页 50 条 · 匹配 120 条 · 库内共 120 条`；页码 `第 1 / 3 页` | PASS |
| 翻页请求下一页 | 点击「下一页」 | 页码 `第 2 / 3 页`；行数 50；总匹配 120（服务器返回页切片，不是本地切 120 行） | PASS |
| 搜索走服务端 | 搜索框输入 `maize`（250 ms 防抖） | 匹配 **59** 条（120 中 60 条 maize，其中 1 条被参考资源名替换）；页码 `第 1 / 2 页`；行数 50 | PASS |
| 来源过滤走服务端 | 清空搜索后来源选择「参考」 | 匹配 **3** 条、行数 3；页码 1/1；仅显示 `reference assembly 0/1/2` | PASS |
| 组合过滤 | 搜索 + 来源同时生效 | 服务端按 `q` + `source` 联合过滤（空结果时显示「无匹配」）；这是预期语义 | PASS |
| API 直连对照 | `curl` 同参数 | `?limit=50` → 50 行；`?source=reference` → total=3；`?source=upload` → total=117 | PASS |

截图：`01-page-1-of-3.png`（首屏）、`02-search-maize.png`（服务端搜索）、`03-source-reference.png`（来源过滤）。

## 修复/实现要点

- `useGenomes(options)` 保持默认数组返回（其它选择器不变），带分页参数时返回 `{genomes,total}` 并请求 `/api/v1/genomes?limit=…&offset=…&q=…&source=…`。
- `GenomeLibraryPanel` 新增受控 `serverPaged` 模式：不再本地过滤/切片，只渲染服务器页；搜索/来源/页码通过回调交给工作区；旧 prop 驱动模式保留（单元测试与其它调用方不受影响）。
- 工作区对搜索做 250 ms 防抖，任何搜索/来源变化回到第 1 页，并在总数变化（删除/过滤）时夹紧当前页。
- 后端 `GET /api/v1/genomes` 的 `limit/offset/q/source` 与 `total` 由服务层 `list_genomes_page` 直接按页构建，不整表复制/序列化。

## 未验证 / 边界

- 真实浏览器只验证了 120 行合成库；未在 10,000 行真实库上做浏览器计时（服务层/HTTP 计时见 `../2026-10-18-genome-list-fast/README.md`）。
- 未验证删除后分页夹紧的真实交互（jsdom 覆盖了 page 回调与空态，工作区有夹紧 effect 但未在浏览器删除整页数据）。
- 未做移动端 375px 下分页控件布局的专项截图（沿用既有布局测试）。
