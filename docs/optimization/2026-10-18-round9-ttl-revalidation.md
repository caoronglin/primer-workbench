# 2026-10-18（第 9 轮）模板库 TTL 过期重建：按元数据版本复用索引

> 日期：2026-10-18（第 9 轮，承接性能主线）
> 状态：**已实施并通过门禁**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示（延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线
> 科学边界：列表字段/排序/冲突/过滤语义不变；TTL 过期后仍会看到外部元数据编辑与外部增删；服务层变更仍立即失效

## 1. 问题与变更

第 8 轮把冷首页降到 ~0.6 s，但 2 s TTL 过期后的重建仍要 **461.9 ms**：`_lazy_genome_records()` 会重新读取全部
10,000 个 `genome_meta.json`。第 9 轮增加**版本校验复用**（`_refresh_page_records`）：

- 缓存记录按 `genome_id` 保存上一次读取时的元数据文件版本 `(mtime_ns, size)`；
- TTL 过期时先对每个 genome 做一次元数据 `stat`：版本未变直接复用上一份记录，只对新/变更行重新读取轻量元数据；
- 同时用 `os.scandir` 扫描 uploads 目录，**外部新增/删除的 genome 会在 TTL 后被发现**（与 TTL 同步，而不是等重启/服务变更）；
- 名称变更的行在下一页被选中时会经 `get_genome_info` 完整刷新，TTL 语义与第 8 轮一致。

## 2. 结果（10,000 行合成库，fresh process，HTTP）

| 指标 | 第 8 轮 | 第 9 轮 |
|---|---:|---:|
| TTL 过期后首页 | 461.9 ms | **209.4 ms（2.2×）** |
| 冷进程首页 | 600.8–681.2 ms（第 8 轮） | 602.0–941.1 ms（同机本轮负载较高，代码冷路径仅多了目录扫描；见限制） |
| 第二页（TTL 内） | 15.8 ms | 16.4 ms |
| 全量 GET（独立 fresh process） | 4.4 s（本轮负载下） | 4.3 s（eager 路径未变） |

## 3. 测试

`tests/test_genome_list_pagination.py` 新增 2 项（共 **20 passed**）：

- TTL 过期时未变更行**不**再调用 `_read_index_metadata`（一次 stat/行复用它）；
- TTL 过期后能看到外部新增的 genome、也能移除外部删除的 genome。

既有列表/删除并发/同名冲突/feature store 定向回归 **64 passed**；懒加载、TTL、服务变更立即失效、全量即时刷新等测试继续通过。

## 4. 门禁（实际执行）

| 命令 | 结果 | 退出码 |
|---|---|---|
| `timeout 4200 .venv/bin/python -m pytest tests/ -q -rs -o faulthandler_timeout=120`（清代理变量） | **1855 passed, 1 skipped, 34 deselected, 1 warning, 485.05 s** | 0 |
| `.venv/bin/python -m ruff check primer3 tests` | All checks passed! | 0 |
| `.venv/bin/python scripts/check-version-sync.py` | Version sources are in sync | 0 |
| `diff -rq frontend/dist primer3/web_assets` | 无差异（本轮前端源码未改） | 0 |
| 前端全量（Node 24.12.0） | 沿用 84 files / 609 tests、lint/build/预算通过 | 0 |

## 5. 回滚单元

- 代码：`primer3/web/services/genome_service.py` 的 `_refresh_page_records`、`_page_records_versions`、`_scan_uploads_ids`
  与 TTL 重建分支 + `tests/test_genome_list_pagination.py` 新增 2 项一起回滚；回滚后 TTL 重建恢复为「重读全部轻量元数据」。
- 文档：本文件、列表证据 README 的第 9 轮小节、冷启动证据的交叉引用、`plan.md` §31、`docs/README.md` 可独立回滚。

## 6. 未验证 / 仍开放

- 本轮宿主负载明显更高（全量门禁 276 s、独立冷首页 602–941 ms 波动），冷首页数字不可与第 8 轮直接比较；TTL 重建 209.4 ms 为同代码同机对比（第 8 轮同脚本测得 461.9 ms）。
- 慢盘/冷盘、真实浏览器 LCP、并发库页请求未测。
- 外部新增/删除仍在 TTL 粒度内可见（≤2 s）；若要求更强即时性需要更短 TTL 或事件通知（产品取舍）。
- 全量 eager 冷加载 ~2–4 s 未优化（宿主负载相关）；上传 fuzz/并发压测等仍开放。
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放。

## 7. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §31；列表证据 README 增加第 9 轮小节；冷启动证据更新交叉引用。
