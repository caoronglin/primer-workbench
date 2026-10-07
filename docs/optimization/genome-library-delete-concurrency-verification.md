# P1 剩余项：删除入口与删除-设计并发保护

> 日期：2026-10-05
> 状态：**并发保护与删除入口已实施；2026-10-07 补修同 ID 删除独占并完成压力验收**。原实现漏查已有删除窗口，竞争删除可提前清掉保护标记；原语/HTTP 失败回归已转绿，8 线程 / 50,000 次压力验证通过，见 [删除独占与压力补验](genome-registry-pressure-verification-2026-10-07.md)。读者引用 + 删除互斥 + 409 已落地，删除入口与 409 呈现已完成。下文门禁及未验证列表保留 2026-10-05 历史基线，以补验记录为当前证据。服务端分页的 **10/1000/10000 基准已测完**（见 [库规模基准](genome-library-scale-benchmark-verification.md)：10,000 行热 P95 1,380 ms、5.48 MB payload，加分页有依据；1,000 行不需要），**服务端分页本身未实施**。参考安装的刷新恢复**已实施**（见 [参考安装恢复](genome-reference-install-recovery-verification.md)）。
> 基线提交：`a61caa8`（P3）
> 父方案：[扩展设计 v2](genome-extension-ablation-2026-10-02.md) §A

## 本批次边界

父方案 §A 列出五项：常驻列表、搜索/来源/分页、服务端分页、**删除入口**、**删除与设计并发保护**、**参考安装刷新恢复**。P1-a 已完成前三项中的库侧部分，本批次做后两项中风险最高的一项——并发保护——并补上删除入口。服务端分页与安装恢复未做。

## 缺陷的真实性

`GenomeService.delete_genome` 原本是"先删载荷、再清元数据"，中间没有任何检查：

```python
self.get_genome_info(genome_id)
deleted = self._uploads.delete_genome(genome_id)   # 索引与注释先消失
with self._meta_lock:
    self._genome_meta.pop(genome_id, None)          # 元数据后消失
```

与此同时，`_worker_loop` 会跑带 `genome_id` 元数据的后台任务（索引、BLAST/Bowtie 扫描、注释发布）。二者交错的结果是任务读到已删除的字节，或把注释发布到一个已经不存在的基因组上。这不是理论风险，是时序问题，只在慢任务里出现。

## 实现：读者引用 + 删除互斥

`primer3/web/genome/references.py` 的 `GenomeReferenceRegistry` 契约：

- `reference(genome_id, label, job_id=...)`：读者登记，`finally` 释放，异常路径不漏。
- `begin_delete(genome_id)`：排他窗口。有读者时抛 `ResourceBusyError`（409），`details.job_ids` 给出阻塞的任务 id；检查与实际删除在同一个排他窗口内完成，读者无法在两者之间插入。
- 反向也成立：删除窗口打开时新读者**快速失败**而不是去读即将消失的字节（`test_a_reader_registered_while_a_delete_is_running_still_sees_the_delete`）。
- 进程内、纯内存，**从不持久化**。进程崩溃带走它的读者，重启不会把陈旧计数变成永久占用——这正是父方案要求的不把内存计数持久化的理由。

挂载点是**执行器本身**而不是逐个服务：`_worker_loop` 从 job 元数据取 `genome_id`（兼容 `reference_genome_id` / `genomeId`），在整个 job body 期间持有引用。因此所有带 `genome_id` 的后台任务自动受保护，新增任务不需要记得登记。

`ResourceBusyError` 沿用既有 `AppError` 契约：409、`code: resource_busy`、`details.resource_type: "genome"`。

## 删除入口

`GenomeLibraryPanel` 每行右侧一个图标按钮，走 `ConfirmDialog` 二次确认。两个刻意的选择：

- **当前选中的模板不显示删除入口**。它正被工作区使用，服务器必然 409，给一个用户无法处理的错误不如不给入口。
- **删除能力由 `onDeleteGenome` prop 注入**而不是组件内 `useDeleteGenome`。面板因此不依赖 QueryClient，是纯展示 + 确认 + 错误呈现；现有面板测试无需加 Provider。409 消息从 `details.job_ids` 取值并点名阻塞的任务，而不是只说"失败"。

`onDeleted` 回调在删除成功后清掉工作区对已删基因组的本地视图（选择、待传文件、localStorage）。

## 门禁实测

| 命令 | 结果 |
|---|---|
| `.venv/bin/python -m pytest tests/ -q` | **1365 passed, 1 skipped, 34 deselected**（175.80s，exit 0） |
| `.venv/bin/python -m ruff check primer3 tests` | All checks passed（exit 0） |
| `.venv/bin/python scripts/check-version-sync.py` | Version sources are in sync（exit 0） |
| `cd frontend && npm run lint` | exit 0 |
| `npm run test:run -- …singleThread=true` | **61 files / 469 tests passed**（exit 0） |
| `npm run build` | exit 0 |
| `node scripts/check-frontend-budget.mjs` | **increment +683 B**（限 15360 B），无需重新基线 |
| `node scripts/sync-web-assets.mjs` | 34 assets |

新增测试：`tests/test_genome_delete_concurrency.py` 10 项（注册表原语 7 + 端点契约 3），`frontend/src/features/genome/GenomeLibraryDelete.test.jsx` 4 项。既有面板/集成测试的 14 处选择器收窄为 `/^Template…`（新增的删除按钮可访问名同样含模板名，不加锚点会同时命中两个按钮）。

## 破坏既有测试的地方

`GenomeLibraryPanel` 新增按钮后，既有测试的 `getAllByRole("button", { name: /Template \d/ })` 从 50 个变 100 个。这些断言本身没错，错的是选择器不再唯一；已改为锚定开头而不是放宽数量。

## 未验证与未做

- **并发压力于 2026-10-07 补验完成**。25 批 / 50,000 次注册表读者/删除竞争及异常清理通过；原语与存储事件屏障驱动的 HTTP 测试修复同 ID 删除重叠缺陷。范围是单进程注册表，不等于跨进程保护或大型文件删除性能。
- **真实浏览器未验收**。删除入口只经过 jsdom 装配与 axe 检查。
- **同步设计路径没有显式登记引用**。走执行器的后台任务已覆盖；同步端点（如 `/design` 的即时特异性检查）持有窗口极短且不在本批次范围内，需要时再补。
- **服务端分页未实施**。基准已测（`genome-library-scale-benchmark-verification.md`），结论是 10,000 行需要、1,000 行不需要；代码仍是客户端过滤 + 每页 50。DOM 侧已测：1 万行时 DOM 仍是 50 行，不是瓶颈。
- **参考安装刷新恢复未做**。
- 引用计数只对 `genome_id` 生效；`/promoters/design` 这类按区域读取的路径不经过执行器，不在保护范围内。

## 回滚单元

- 后端：`primer3/web/genome/references.py`（新）、`primer3/web/errors.py` 的 `ResourceBusyError`、`primer3/web/workers/executor.py` 的构造参数与 `_worker_loop`、`primer3/web/services/genome_service.py` 的 `delete_genome`、`primer3/web/app.py` 的两行状态暴露。
- 前端：`GenomeLibraryPanel.jsx` 的删除入口与 `onDeleteGenome` prop、`GenomeWorkspace.jsx` 的接线、`i18n.jsx` 的 4 个新键、两个测试文件的改动。
- 回滚后需 `node scripts/sync-web-assets.mjs`。
