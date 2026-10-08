# 核心分页与 ORF 消融验证

> 日期：2026-10-08（接续 2026-10-07 未提交工作）
> 状态：本轮实现、目标回归、配对消融和全量门禁完成；1511 passed。已恢复 0.0.0.0:8000，Tailscale 真实分页结果指纹一致。整体性能与浏览器验证债仍开放。
> 基线提交：`1f01b9a54c7b34d83dd19200218048cfc53bbeda`。

## 起点与必要性

TaskStartSnapshot：main @ `1f01b9a`，四份未提交文件为本会话上一轮工作：[`analysis.py`](../../primer3/analysis.py)、[`genome_service.py`](../../primer3/web/services/genome_service.py)、[`test_analysis.py`](../../tests/test_analysis.py)、[`test_feature_store.py`](../../tests/test_feature_store.py)。没有其他用户文件变更；本轮接续这些改动而非覆盖外部修改。

风险中等：修改活跃分页服务，但不改 API schema、默认轨道、坐标转换、科学标准、缓存预算或持久化格式。ArchitectureReviewRequired：请求内数据流复核；不需要新的存储架构。必要性来自真实分页耗时及未完成实现中的确定错误，不来自文件体量。

重入发现：上一轮使用不存在的 `self._last_annotation_provenance`，并行 provenance 列表既未返回也未随着类型过滤同步；若把它放到 singleton 上，还会产生并发请求交叉污染。本轮将原始 feature 与 provenance 作为一对在请求内迭代，不引入共享请求状态。

## 修改与边界

- `GenomeService._iter_annotation_features` 统一处理现有源选择、坐标范围和类型过滤，输出 `(原始记录, 来源)`；不修改缓存记录。
- `_load_annotation_features` 保留原签名及返回标签的列表契约，层级闭包、启动子等调用方仍获得完整已标记记录；它只是同一迭代器的物化消费方式，不是第二套过滤逻辑。
- `get_features` 对默认/参考轨道和不带 seqid 的 repeat 流计数所有匹配，但只保留页内记录，再调用 `_enrich_feature` 添加标签。来源绑定在记录上，类型过滤不会造成错位。
- 带范围的 repeat/te 分页保留历史坐标排序，仍需保留匹配记录的引用后排序；不将其描述为 O(page_size)。层级闭包仍物化完整参考范围。
- 搜索词转小写移到循环外。搜索字段与 JSON 序列化语义不变。
- `find_orf_candidates` 在同一阅读框首次确认后面再无 stop 时结束该框。旧实现已扫描到末尾，后续 ATG 不会找到 stop，继续扫描没有结果收益；普通有 stop 的路径未增加索引构建。保留 `_find_stop_codon` 单一所有者。

**没有省略默认混合轨道中的 repeat。**它们影响后续页、total 与筛选，即使第一页只显示 gff 也不代表其他轨道不应加载。没有扩容 200 MiB 缓存，没有新磁盘索引、SQLite、重试或轮询兜底。

复杂度收口：分页额外标签拷贝由 O(匹配记录数) 变为 O(页大小)，无排序路径额外选择容器也只保留页；底层仍会加载完整 seqid 分区，整体内存并非 O(页大小)。ORF 无 stop 尾部扫描由重复到末尾变为一次，扫描 O(n)，候选排序保留原契约。

## 更正继承判断

1. 上一轮拷贝用例里的 `_CountingDict` 数的是夹具包装次数，不是产品标签拷贝次数，`5000` 的失败不能证明真实复制量。本轮直接统计 `_enrich_feature`：10/100 条页分别展开 10/100 次；恢复提前展开的负对照得到 5010（5000 提前展开 + 10 页内展开），确实失败。
2. 上一轮“GC25/50/70”用了四个碱基等权抽样，只改变字符顺序，不能证明不同 GC 的收益；随机序列也不能称为真实生物序列。本轮用明确权重与固定种子生成，实测 GC 25.277%、49.933%、69.572%。只有真实玉米注释项使用真实用户库数据。
3. 缓存量 `893.5 MB` 是两层会计估计，不是文件大小或 RSS；分区加载包含 gff/repeat 等源，不能拿一个 gff 文件的 48.4 MB 解析时间解释全链路。此前“剩余 1.3 秒均为字典复制”不是隔离测量结论。本轮只认旧新配对差异，不归因所有差值为某一步。
4. 先前的完整预建 stop 索引方案在常规输入上回退，已撤回，最终只保留无 stop 分支结束。ORF 函数不是当前活跃 Web 路由调用方，收益限于库函数，不宣称网页整体提速。

## 可复现消融

脚本：[`benchmark-core-pagination-ablation.py`](../../scripts/benchmark-core-pagination-ablation.py)。旧实现直接从固定 Git 提交读取，在独立 module namespace 执行，与当前实现交替计时；先预热，再每侧七次采样，每次 GC 在计时外。每次都断言旧新完整结果相等，不只比较数量。P95 为 nearest-rank（七样本时为最大值），不是长期生产尾延迟估计。

```bash
.venv/bin/python scripts/benchmark-core-pagination-ablation.py --samples 7 \
  --real-genome 52f0663221e46f562eb0923c6dfa1bb43537abb7f13e0f637b5def2571de2c11 \
  > /tmp/primer-core-pagination-ablation.json
# exit 0
```

机器：AMD EPYC 7763、2 sockets / 256 逻辑 CPU；Linux 7.0.0-34 x86_64 / glibc 2.43；Python 3.14.6。pytest 9.1.1，ruff 0.16.9。消融先完成才启动全量 pytest，避免两个 CPU 工作互相干扰；没有固定 CPU 频率或清 OS page cache，故冷盘性能未测。

原始七次样本、机器信息、种子、输入/输出 SHA-256：[ablation.json](evidence/core-pagination-2026-10-08/ablation.json)。真实数据为现有库 `52f066…de2c11` 的 chr1：173,974 gff + 228,387 repeat = 402,361 条，第一页 200 条，默认混合轨道。指纹 `663f679c1548c373207ade58389fd5e46aa0bf87d57c3581753af4507cb20862` 按源名及对应 chr1 分区字节拼接计算；未重写注释文件。

| 场景 | 旧 P50/P95 ms | 新 P50/P95 ms | 解释 |
|---|---:|---:|---|
| 真实 chr1 分页 | 4644.996 / 4669.312 | 3730.780 / 3870.761 | P50 减少 19.7%；仍非低延迟 |
| 40k 内存源顺序分页 | 27.149 / 28.029 | 16.979 / 17.132 | P50 减少 37.5% |
| repeat 坐标排序页 | 16.721 / 17.750 | 14.839 / 17.144 | 收益较小，排序未移除 |
| 搜索页 | 85.606 / 86.958 | 76.309 / 78.505 | 字段及子串语义相同 |
| 6kb ATG 无 stop | 164.960 / 168.618 | 0.643 / 0.682 | 对抗库函数输入 |
| 24kb ATG 无 stop | 2660.675 / 2719.102 | 2.407 / 2.430 | 约 1105×，不代表生物数据或网页收益 |
| 60kb 随机 GC25 | 6.441 / 6.621 | 6.572 / 6.773 | 未证明普通路径加速，约 2% 增幅 |
| 60kb 随机 GC50 | 7.056 / 8.799 | 7.041 / 7.133 | P50 基本相同 |
| 60kb 随机 GC70 | 8.510 / 8.757 | 8.534 / 8.949 | 未证明普通路径加速 |

24kb/6kb 放大四倍时，旧 P50 放大 16.13 倍，新放大 3.75 倍；这是本机该对抗序列的形状证据。全部九项输出逐字段一致。

## 功能与负对照

```bash
.venv/bin/python -m pytest tests/test_feature_store.py tests/test_p1_promoter_contract.py tests/test_analysis.py -q
# 53 passed, 1 warning, 2.76 s, exit 0
.venv/bin/python -m ruff check primer3 tests scripts/benchmark-core-pagination-ablation.py
# All checks passed, exit 0
```

新增/补正回归覆盖：页内真实展开次数、标签保留、范围/链/搜索、类型过滤后的来源、8 线程 200 个交错参考/repeat 查询以及缓存记录不变。负对照只在单独 Python 进程内恢复提前展开和无 stop 后继续搜索，目标 pytest 得到 **2 failed**（复制 5010 vs 10，扫描 2000 vs 1，内层 exit 1；外层核对预期后 exit 0），磁盘代码未改。

额外 TestClient 真实路由复验：默认第一/第二页、repeat 排序、CDS 父级闭包、搜索+链、窗口、长度范围、offset/limit 八种请求，旧新各一次，16 个 HTTP-ASGI 响应均 200 且完整 JSON 相等，进程 exit 0。这是 ASGI 路由证据，不是 TCP/浏览器时延。

最终全量门禁：`.venv/bin/python -m pytest tests/ -q`，1511 passed、1 skipped、34 deselected、1 warning，289.72 s，exit 0。脚本状态报告改为实时 Git 状态后，再跑 `--samples 3` 无真实数据 smoke，exit 0；不以三次样本替换上表七次结果。最终 ruff、`git diff --check` 与 `diff -rq frontend/dist primer3/web_assets` 全部 exit 0。本轮没有改前端源文件或构建资产，不重跑前端性能门禁，也不拿历史前端计数作本轮证据。

运行复核：重入时 8000 已无监听，门禁后以原授权参数 `.venv/bin/primer --host 0.0.0.0 --port 8000 --no-browser` 恢复，原 `primer-data` 保留；监听 PID 3220989。回环与 `100.77.182.76:8000` 的 engine 请求均返回有效 JSON。经 Tailscale 真实 TCP 请求 chr1 默认第一页，200 items、total 402361，完整响应 SHA-256 等于消融旧新输出摘要 `8a422bfb0edd8662cef249eeedddd7603dbe5833d046167ffbd9969b700af819`，检查进程 exit 0。长驻服务后台任务 `bash-19` 保留给用户使用；这不是寿命或压力验收。

## 未覆盖与下一步

- 真实数据新分页仍约 3.7 s，主要剩余路径包括分区解析、缓存会计与过滤扫描；本轮不将其称为“问题全部解决”。下一步应单独 profile，并在保留准确 total、排序、源选择与 generation 锁契约的前提下评估索引页读方案。
- 没有测真实数据进程 RSS、冷盘、多进程注释替换与页读压力，也没有验证特定启动子工作负载的加速。
- 200% 浏览器缩放与全站键盘审计继续开放；本轮不改 UI。
- 已恢复加载本轮源码的服务并验证实际响应；尚未验收长驻稳定性和跨客户端压力。

回滚单元：本次核心函数、服务、两个测试文件、消融脚本与证据/索引记录一个本地提交；回滚后恢复原来的提前展开与 ORF 重复尾扫描，不改变数据格式。
