# 2026-10-18（第 16 轮）真实浏览器模板选择复核与移动端布局验证

> 日期：2026-10-18（第 16 轮，验证轮）
> 状态：**无产品代码变更**；复验成功并记录；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示（延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线

## 1. 背景

第 13 轮把模板选择器切到 summary 视图后，真实浏览器「选中模板→染色体下拉」功能复核连续两轮失败
（第 14 轮宿主线程耗尽/浏览器会话变空白，第 15 轮同样会话变空白）。本轮在清理残留后台 job 后，
用「`open` 后单次长 eval」的稳定方式复验成功。

## 2. 结果

真实 `primer-data`（B73/烟草/大豆三个参考库，只读挂载），隔离后端：

| 项 | 观察 |
|---|---|
| 设计页选择真实 B73 模板（来自 `?view=summary`） | 坐标「染色体 / 序列 ID」下拉 **685 个**选项，前三个 `chr1, chr2, chr3`（与 B73 `seqids=685` 一致） |
| `GET /api/v1/genomes?view=summary` | 12 ms / 78,729 B（loopback 不 gzip，符合远程压缩策略） |
| 模板详情 `GET /api/v1/genomes/52f066…` | 14 ms / 8,698 B |
| 移动端 375×812 库页 | 3 行渲染、页码存在、无横向溢出（`scrollWidth <= innerWidth`） |
| 截图 | [design-page-real-b73-chromosomes.png](evidence/2026-10-18-browser-10k-library/design-page-real-b73-chromosomes.png)、[library-mobile-375.png](evidence/2026-10-18-browser-10k-library/library-mobile-375.png) |

此前的 jsdom 集成测试（`SummaryListShape.integration.test.jsx`）与本次真实浏览器复核共同覆盖了 summary 选择器链路。

## 3. 门禁说明

本轮未改产品代码（仅证据/文档/截图），工作树的产品文件与第 15 轮全量门禁时一致：
后端全量 **1899 passed / 1 skipped / 34 deselected, exit 0**（360.99 s）、前端 **85 files / 610 tests**、Ruff/版本同步/资源对账通过。
本轮复跑静态检查确认无新增代码问题（见 §4）。

## 4. 静态检查（实际执行）

| 命令 | 结果 | 退出码 |
|---|---|---|
| `RAYON_NUM_THREADS=1 .venv/bin/python -m ruff check primer3 tests` | All checks passed! | 0 |
| `.venv/bin/python scripts/check-version-sync.py` | Version sources are in sync | 0 |
| `diff -rq frontend/dist primer3/web_assets` | 无差异 | 0 |
| `git diff --check` | 无空白错误 | 0 |

## 5. 回滚单元

- 本轮无代码变更；回滚 = 删除本文件与两张截图/README 小节。

## 6. 未验证 / 仍开放

- INP/交互延迟、移动端更复杂页面（设计页/批量页）未测；移动端仅验证库页单一视口。
- 真实浏览器仍只做单次观察，无统计分布；真实 10k 行库的浏览器计时仅第 11/13 轮的合成库数据。
- 慢盘/冷盘、远程网络 gzip 墙钟、引物设计包装侧仍开放。
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放。

## 7. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §38；浏览器证据 README 增加第 16 轮小节。
