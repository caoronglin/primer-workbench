# 2026-10-09 核心流程审计与修复

- 日期：2026-10-09
- 状态：**修复已提交至独立分支，待 CI / 真实引擎回归验收；未发布**
- 基线提交：`4d18630826d5bbb459fb9fd1399e879276e2caeb`（main）
- 审计范围：设计请求 → 候选预筛 → 全基因组特异性任务 → 证据裁决；本地数据发现
- 审计方法：GitHub 连接器读取当前源码、已有测试、项目约束、最近提交与 Actions 状态。**不是**完整代码路径的动态执行证明。

## 已确认并修复

| 优先级 | 证据（基线源码） | 风险 | 修复 |
|---|---|---|---|
| P1 | `primer3/web/services/design_specificity_workflow.py:queue_automatic_blast` 只保留 pair_id / left_sequence / right_sequence，`_normalise_combined_pairs` 已能构造 `expected_target` | 默认 BLAST-only 设计流程丢失预期扩增子 1-based 染色体位置；BLAST 不能辨别预期目标和其他产物，可能导致结果分类失真 | BLAST-only 共用候选归一化；保持 `expected_target`、`pair_id`、坐标与产物长度 |
| P1 | `design_specificity_workflow.py:queue_automatic_specificity` 把 Bowtie-only 情况下的 `specificity_authoritative_engine` 改成 Bowtie | NCBI BLAST+ 不可用时，API 对权威来源的声明错误，与项目「BLAST 唯一负责判定」约定不符 | 固定权威引擎为 NCBI BLAST+；对仅有 Bowtie / 仅有 BLAST 的排队消息明确降级，不伪造已完成的最终判定 |
| P2 | `primer3/web/services/local_data_service.py:catalog_local_data` 使用 `sorted(root.rglob("*"))` 后再截取 5000，且用 `len(entries) >= MAX` 表示截断 | 大型共享数据树会先枚举排序所有路径，内存规模不受文件返回上限约束；恰好 5000 文件也误报截断 | 逐目录 `os.walk`、排序单个目录、忽略 symlink、遇到第 5001 个有效文件才报告 `truncated` |

## 回归覆盖（新增用例，待执行）

- `tests/test_design_specificity_workflow.py`：BLAST-only 显式 / 推导目标坐标、未知坐标不臆造；BLAST 不可用时不会把 Bowtie 升为权威；仅 BLAST 可用时提示真实状态（新增 4 例）。
- `tests/test_local_data_service.py`：恰好达到上限不截断，超过上限才截断；嵌套文件类别/确定性顺序；禁止跟随文件与目录符号链接（新增 3 例）。
- 科学阈值、Tm/ΔG 模型、3′ 延伸判据、BLAST 打分公式及前端 bundle **均未修改**。
- 本次未具备私有仓库的本地可执行检出；`pytest` / `ruff` / 真 BLAST、浏览器、内存压测 **未执行，不能声称通过**。历史 Actions 最近运行失败，原因需以具体运行日志为准，不能把历史通过数字当本分支验证结果。

## 待处理：独立验证后再修改

1. **P1：`PRIMER_FIRST_BASE_INDEX` 坐标契约。** `primer3_args.validate_raw_primer3_args` 允许原生参数传入，`design_service._attach_reference_interval` 当前按 0-based 的 `left_start`、`right_start` 换算。高级参数允许更改 Primer3 的输出起点；当设为非零时可能导致基因组坐标和预期产物错位。应加入 0/1 两种配置的运行回归，明确是否统一内部 0-based 再转换，而非直接禁用受支持参数。
2. **P2：`screen_specificity` 单设计标志未进入 API 分支。** `PrimerDesignRequest` 定义此字段，但 `api/v1/design.py` 在有引物/基因组时自动排队；文档约定默认自动 BLAST。需决定删除误导性标志还是定义用户可见的 opt-out 行为；改变默认行为需要独立产品决策。
3. **P2：真实引擎端到端测试。** 构造具有已知 on-target 与一条 off-target 的小型 FASTA，比较 BLAST-only / combined 两条路径的目标分类、裁决和前端排名，并覆盖 BLAST 不可用/失败/截断。若没有完整证据，必须继续标识 `not_screened`。
4. **P2：大型目录性能。** 在受控的 10 万+ 文件树测量峰值 RSS / P50 / P95；当前改动仅有复杂度层面的静态依据，没有性能测量。
5. **既有开放项目：** BED 边界语义回归、湿实验验证（不在仓库内）、外部 IMA 连接器；是否实现 k-mer 预筛应依赖真实数据和基准，不能直接改评分规则。

## 建议验收顺序

```bash
python -m pytest tests/test_design_specificity_workflow.py tests/test_local_data_service.py -q
python -m pytest tests/ -q
python -m ruff check primer3 tests
# 在具备 BLAST+ 和已索引参考基因组的环境复核两种自动路径
```

CI 结果、实际执行命令、退出码和数据集指纹应在合并前补充到本文件。回滚单元：本 PR 的两个服务文件、两份测试和审计文档；不得把尚未完成的验证标成已通过。
