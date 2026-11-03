# 基因组重命名与后台索引的竞争：迟到的索引快照会写回旧名称

- 日期：2026-11-03
- 状态：已实施；定向回归通过，全量以远端 CI 为准
- 基线提交：`main@5dbe5da5b87841cb597109f9862afbbfe313f28e`

## 现象

`tests/test_genome_name_conflict_reporting.py::test_renaming_one_onto_another_is_reported_not_blocked` 在远端与本机间歇失败（`assert 1 == 2`）：把基因组 B 改名为与 A 相同后，列表里 B 的同名计数仍是 1，即 B 显示的仍是旧名称。

## 根因

上传模板时，`POST /api/v1/genomes/from-sequence` 会**异步**提交一个索引任务（`executor.submit(service.index_uploaded_genome, ...)`），同一流程也可能同步再索引一次。索引流程：

1. 读取 `genome_meta.json` 得到 `existing_info`（含当时的显示名）；
2. 构建 FASTA 索引与特异性索引（耗时较长）；
3. 用 `existing_info` 组装新的元数据并发布。

第 1 步读到的名称可能早于用户的重命名，而第 3 步的发布在 `_meta_lock` 下排队——重命名先拿到锁并写入新名称后，索引流程随后拿到锁，把**旧快照**整体写回磁盘。重命名被静默撤销，列表里该条目仍是旧名，同名计数自然为 1。

## 修复

`primer3/web/services/genome_service.py`：

- `_publish_genome_metadata(..., preserve_name=False)`：新增该开关。为真时，在**持锁期间**重新读取磁盘上的当前名称并采用它，因此发布永远以最新名称为准。
- `index_genome` 的发布改为 `preserve_name=True`：索引流程不决定显示名，只补充自己派生的字段。
- 显式重命名路径不传该开关，行为不变（`rename_genome` 仍以用户输入为准）。

这同时覆盖“发布快照陈旧”和“排队期间被抢先写入”两种情况，因为名称是在拿到锁之后才读取的。

## 验证

- 新增 `tests/test_genome_rename_metadata.py`（3 项）：
  - 索引流程读到旧名后、重命名抢先发布时，最终名称必须是新名（把发布点替换为“发布前先重命名”来确定性地复现竞争）；
  - 迟到的索引快照不得覆盖当前显示名；
  - 显式发布仍然可以设置显示名（重命名不被削弱）。
- 撤回修复后：前两项**语义失败**（`assert 'ref.fa' == 'Renamed'`），修复后 3 passed（0.82 s）。
- 定向：`pytest tests/test_genome_rename_metadata.py tests/test_genome_list_pagination.py tests/test_api_contract_docs.py tests/test_design_api_specificity.py -q` → 52 passed（exit 0）；`ruff check primer3 tests` exit 0。
- 原本失败的文件 `tests/test_genome_name_conflict_reporting.py` → **5 passed**（639.21 s，exit 0）。
- 远端全量（HEAD `4ac9e70`，quality run 41614072536）：后端 **1973 passed / 10 skipped**（含新增 3 项回归）、B1 真实引擎 4 passed、CI 消融门禁 5 passed；前端 89 test files 通过、bundle 增量 +2932 B（限额 15360 B）、wheel、docker、PR quality gate 全部 success；Python 3.15 兼容任务 success。
- 未验证：真实浏览器交互、真实 BLAST/Bowtie 全链路、跨主机时序。

## 回滚单元

`primer3/web/services/genome_service.py` 的 `preserve_name` 开关与 `index_genome` 的调用点，加上 `tests/test_genome_rename_metadata.py`；撤销即恢复旧行为。

## 交付产物（HEAD `4ac9e70`，portable run 41614078373）

| 平台 | 大小 | SHA-256 | 冻结冒烟 |
|---|---|---|---|
| Linux x86_64 | 381,764,622 B | `fe4bf6e67ebf9088a2a9356ff3d6917468424ef2c89b08885d3c80e44e2d1f6e` | 10/10 passed |
| macOS x86_64 | 270,424,009 B | `27c2e183a1f8969e0ea60a001f7f13746f47075d94275dda086b96cf8dbf1ac6` | 10/10 passed |
| Windows x86_64 | 199,786,782 B | `ff489c52648cd04b6851dffbf3ac3d3e6f7e8fbc0a40d75096fb109a14bbd3a5` | 10/10 passed |

三个归档侧车 `sha256sum -c` 全部通过；产物位于 `dist/remote/4ac9e70/`（仓库忽略目录）。未创建 tag、未发布 GitHub Release。

## 外部阻塞：最后两次文档提交的 CI 未能启动

`c1f767e6` 与 `3948004`（仅 `docs/optimization/*.md` 与 `plan.md`，共 13 行新增，**不含任何产品代码或编译资源**）的 GitHub Actions 任务全部未获得 runner：注解为 `The job was not started because recent account payments have failed or your spending limit needs to be increased`，任务在 2 秒内以 `runner_name=""` 结束。

这是账户计费/额度限制的外部条件，与本次改动无关：产品代码对应的 HEAD `4ac9e70` 的 quality、Python 3.15 与 portable 门禁全部通过（见上）。本仓库此前也有同一阻塞的记录（见 [便携交付记录](2026-10-29-portable-release.md)）。未改额度、未用旧产物顶替、未把该次运行写成通过。
