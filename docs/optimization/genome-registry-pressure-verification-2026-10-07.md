# 基因组读者注册表：删除独占修复与并发压力验收

> 日期：2026-10-07
> 状态：删除窗口独占已修复；原语及 HTTP 失败回归转绿，8 线程 / 50,000 次压力验证通过。完整后端重跑 1496 passed；首次门禁的既有计时抖动失败仍保留并披露，见收尾。
> 基线提交：`ca94882`；开始时工作树干净。
> 前序：[删除入口与并发保护](genome-library-delete-concurrency-verification.md)。本记录收口其中的 reader-registry 压力债，不代表所有同步读取路径均已受保护。

## 根因与失败证据

`GenomeReferenceRegistry.begin_delete` 持有 RLock 检查 readers，却未检查 `_deleting`。删除正文在 RLock 外执行，所以同一 ID 可以同时打开两个删除窗口。任一窗口退出都执行 set.discard，另一个尚未关闭的窗口失去保护，之后读者也能进入。RLock 只保护内存状态更新，本身不是贯穿删除正文的互斥锁。

先在 `tests/test_genome_delete_concurrency.py` 增加两项失败回归和一项异常退出清理检查，再运行：

```text
.venv/bin/python -m pytest tests/test_genome_delete_concurrency.py -q
2 failed, 11 passed，1.38 s，exit 1
```

- 原语回归：同线程嵌套 begin_delete 进入正文，报 `overlapping delete entered the protected window`。嵌套竞争也必须被挡住，重入不是许可。
- HTTP 回归：用 Event 在实际存储删除入口暂停第一个请求，第二个 DELETE 返回 **200 deleted:true**，将目录提前删除；第一个释放后收到 404。不存在随机 sleep 等待竞态的假设。
- 异常正文退出后再次 reference / begin_delete 可进入：已有 finally 路径原本正确，测试约束修复不破坏它。

## 最小修复及边界

只修改 `primer3/web/genome/references.py:begin_delete` 的原子准入检查为 `if readers or genome_id in self._deleting`，沿用 `ResourceBusyError` 的 409 契约与 details.operation=delete。读者占用给出 job_ids；竞争删除无 job_ids，消息说明正在移除。竞争删除在进入 try/finally 前抛出，因此不会清掉已获准删除者的窗口。

没有让全局 RLock 包住文件删除，不阻塞其他 ID，不改 services/repositories/API/执行器结构，也不引入重试或磁盘锁。

成功链路由新 HTTP 用例直接验证：第一个删除在存储边界暂停 → 第二个 DELETE 返回 409 resource_busy，目录仍在 → 同 ID 新读者仍受阻 → 释放第一个请求后它返回 200 deleted:true，目录已消失。用例使用 TestClient ASGI、真实路由/服务/存储与临时目录元数据夹具；不是 TCP 服务测量，也不是大型 FASTA 删除性能测量。

## 压力模型与测试验证力

新增 `scripts/benchmark_genome_registry.py:run_sample`，`tests/test_genome_registry_pressure.py` 从同一 harness 跑 seed 7/19/41 三项回归。

每批 8 个线程经 Barrier 同时起步，各执行 250 次操作，在 4 个内存 ID 上以固定伪随机计划竞争；约 2/3 reference、1/3 begin_delete。获准操作在窗口内 sleep(0) 主动让出线程，每第 11 个循环注入正文异常。独立 monitor 只包住不变量观察与计数更新，不覆盖正文或 sleep(0)。

每次获准窗口均检查：删除与删除不重叠，删除与读者不重叠，读者 ID 不复用。每批收尾检查：观测计数归零，registry.readers/job_ids 为空，全部 ID 能再次删除与读取。ResourceBusyError 计为预期竞争失败；注入异常不是资源繁忙，单独计数；总获准/阻塞操作数必须等于 2,000。

验证测试确实能抓到缺陷：在独立 Python 进程由 inspect 读取当前 begin_delete 源码，仅在进程内删除新增的 `or genome_id in self._deleting` 条件，然后运行三个压力测试。结果 **3 failed**，分别捕获 `delete overlapped a deletion` 与 `read overlapped a deletion`，0.18 s，exit 1。未改生产文件；失败不是靠统计阈值判定。复现命令：

```bash
.venv/bin/python -c 'import sys, inspect, textwrap; from contextlib import contextmanager; import pytest; from primer3.web.genome.references import GenomeReferenceRegistry; from primer3.web.errors import ResourceBusyError; source = textwrap.dedent(inspect.getsource(GenomeReferenceRegistry.begin_delete)).replace("if readers or genome_id in self._deleting:", "if readers:"); namespace = {"contextmanager": contextmanager, "ResourceBusyError": ResourceBusyError}; exec(source, namespace); GenomeReferenceRegistry.begin_delete = namespace["begin_delete"]; sys.exit(pytest.main(["tests/test_genome_registry_pressure.py", "-q"]))'
```

## 测量与环境

机器：AMD EPYC 7763，Linux 7.0.0-34-generic x86_64，glibc 2.43，Python 3.14.6。

数据是内存状态机，不含用户 FASTA。固定配置为 seed=7、workers=8、iterations=250、genomes=4、samples=25；各样本 seed 为 7–31，worker PRNG seed 为 sample_seed+worker。配置 SHA-256：`dd838f44841bd2381f0b6c81a7d3e981703eb6a725a54d67334ca30f6b36d542`。此哈希是配置指纹，不是生物数据摘要。

25 批共 **50,000 次**竞争尝试，无预热（每批含线程池创建与收尾 join）。记录最终脚本一次完整运行：

| 量 | 实测 |
|---|---:|
| 获准读者 | 28,642 |
| 获准删除 | 2,146 |
| 被占用读者 | 4,423 |
| 被占用删除 | 14,789 |
| 获准后注入异常 | 2,739（是获准操作的子集） |
| 每批整体耗时 P50 / P95 | 32.016 / 34.020 ms |

P50 是 25 批中位数，P95 为 nearest-rank 第 24 项。主验证是状态不变量；耗时是包含主动 yield、线程池及观察锁的压力 harness 时长，不代表删除 IO、真实请求延迟或生产吞吐。与完整后端门禁并行运行，未隔离 CPU 负载，不做性能提升比较。获准/阻塞计数随 OS 调度变化，不要求下次逐项相同。

```text
.venv/bin/python -m pytest tests/test_genome_delete_concurrency.py tests/test_genome_registry_pressure.py -q
16 passed，1.46 s，exit 0（最终脚本格式化后复验）
.venv/bin/python scripts/benchmark_genome_registry.py
25 批 / 50,000 次，不变量通过，exit 0
.venv/bin/python -m ruff check primer3 tests scripts/benchmark_genome_registry.py
All checks passed，exit 0
git diff --check
无输出，exit 0
```

定向测试的唯一警告为既有 Starlette/httpx 弃用提示。压力 harness 初稿的异常类命名触发 ruff N818，已改为 InjectedBodyError 并复验通过。

## 最终门禁与开放项

首次完整门禁 `.venv/bin/python -m pytest tests/ -q`：**1 failed, 1495 passed, 1 skipped, 34 deselected**，279.67 s，exit 1。唯一失败是既有 `tests/benchmark/test_p1_library_scale.py:154` 的单次耗时断言：cold 163.743 ms、warm 164.529 ms，却要求 first_ms >= second_ms。`get_genome_info` 的 hot 路径仍会刷新索引/注释状态并多次 deepcopy，缓存不意味着单次墙钟必更快；list_genomes 路径不调用本轮修改的删除注册表。

保持断言、阈值与代码不变，单独复验该 1000 行用例：1 passed，0.44 s，exit 0。该证据说明时间序关系在本环境不稳定；相同命令完整重跑后 **1496 passed, 1 skipped, 34 deselected**，278.91 s，exit 0。重跑日志 `/tmp/primer-registry-full-pytest-rerun.log`。最新完整门禁通过，但首次失败仍是待修的计时测试稳定性风险，后续不应继续把单次 cold>=warm 当作缓存契约。保留首次失败日志 `/tmp/primer-registry-full-pytest.log`，未用 skip、xfail 或放宽阈值消除失败。

无前端/静态资产改动，本轮未重复跑前端门禁，也未启动浏览器。

收口范围：P2-d 的进程内 reader-registry 并发压力；同 ID 删除独占、竞争删除不提前解锁、读者与删除互斥、异常清理及独立 ID 并行已验证。单进程内存锁不支持多进程/分布式共享；未登记 reference 的同步服务路径仍需逐项接入，不能由本测试推导为已保护。

未变更科学判据、坐标变换、默认参数。回滚单元：本轮 references 准入条件 + 新回归/压力 harness + 验证文档一个提交。

总目标仍开放：非 standard 密码表独立锁定与离线验收、合成三态与派生模板真实浏览器闭环、窄屏结果布局、键盘导航与真实 200% 缩放。
