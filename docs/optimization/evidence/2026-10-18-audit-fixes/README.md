# 2026-10-18 独立审计发现的 4 项后端缺陷 — 修复与验证

> 基线：`main` @ `0d7c117` + 既有未提交工作树；本轮不改变 Tm、3′ 规则、评分常数、坐标或科学默认值。
> 来源：独立只读审计（另一 subagent）对新功能做代码审查并实际执行复现；Lead 决定修复口径后由实现者先写失败回归再修。

## 结论摘要

| # | 严重度 | 缺陷 | 修复位置 | 状态 |
|---|---|---|---|---|
| 1 | 中 | Gene ID→CDS 在 `Parent=t1,g1` 时把转录本片段并入基因伪转录本，可拼出跨转录本的嵌合 CDS 并因「最长」胜出 | `primer3/web/genome/gene_cds.py::extract_gene_cds`（基因键仅在无转录本解析时加入） | 已修复 |
| 2 | 中 | 环状删除接受 `end > L`，用 `(end-start)%L` 静默改变删除区间，并在响应中回显圆外 `deleted_end` | `primer3/web/genome/circular.py::plan_backbone`（拒绝 `end > L`，允许 `end == L`；`start=0,end=L` 仍判歧义） | 已修复 |
| 3 | 中 | 保留骨架 40–59 bp 默认产物区间倒置 `[60,50]`，Primer3 报语法错误并被包装成误导性的引擎失败 | `primer3/web/services/outward_design_service.py::_design_pairs`（无显式区间且 `retained < 60` 时显式 422，给出两种补救） | 已修复 |
| 4 | 低–中 | 模板元数据缺 `seqids` 时，多记录 FASTA 静默取第 1 条，违反 schema「不得静默读第一条 contig」的契约 | `primer3/web/services/outward_design_service.py::_resolve_sequence`（缺 `seqids` 且未指定 `seqid` 时探测第二条记录并报错） | 已修复 |

## 复现（审计阶段实际执行，修复前）

1. GFF3：gene `g1`；mRNA `t1`/`t2` 的 `Parent=g1`；CDS `1-3 Parent=t1,g1`、CDS `10-12 Parent=t2,g1`。
   修复前 `extract_gene_cds` 返回 `transcript_id="g1"`、`length=6`、`sequence=ACGCGT`（1-3 + 10-12 拼接），不属于任何声明转录本。
2. 环长 4000，delete `start=100,end=5000`：修复前 `deleted_length=900`、`deleted_end=5000`（圆外），实际等价于删 `[100,1000)`。
3. 环长 50 linearize / 删除后保留 50 bp：修复前默认区间 `[60,50]`，Primer3 抛 `Illegal element in PRIMER_PRODUCT_SIZE_RANGE`，被包装成「Primer3 could not design…」。
4. 双记录 FASTA + `info.seqids` 缺失 + 未传 `seqid`：修复前 `_resolve_sequence` 返回第 1 条（`a`），无错误。

## 修复口径（Lead 决定）

- **#1**：`Parent` 含基因但已解析到转录本时，只归入该转录本；基因键只承接「直接以基因为 Parent」的行。长度/字典序 tie-break 不变。
- **#2**：`end > L` → `ValueError`（映射 422），消息含 `template length L`、`0..L-1` 与「half-open end may equal L」；`end == L` 且 `start != 0` 合法（rotation_origin 0）；`start == 0, end == L` 仍是 `AmbiguousDeletionError`（同一端点 = 删空或删整圈，不能猜）。旧测试里的 `end = start + L` 拼写改为期望新的范围错误。
- **#3**：仅当调用方**未**显式给 `product_size_range` 且 `retained < MIN_PRODUCT_LENGTH(60)` 时，在调用引擎前抛 `ValidationError`（422），消息给出「缩短删除保留 ≥60 bp」或「显式给区间」两种补救；显式区间原样交给引擎判断；`retained >= 60` 默认值逐字节不变。
- **#4**：`seqids` 缺失且未指定 `seqid` 时，读完第 1 条后探测下一条；存在第二条则 drain 共享句柄后抛 `ValidationError`（提示传 `seqid`）。单记录、显式 `seqid` 路径保持。

## Red → green（可复现命令）

```bash
cd /mnt/data02/T25ronglin/code/primer
env -u ALL_PROXY -u all_proxy -u HTTP_PROXY -u http_proxy -u HTTPS_PROXY -u https_proxy \
    -u NO_PROXY -u no_proxy \
  .venv/bin/python -m pytest tests/test_gene_cds.py tests/test_circular_mapping.py tests/test_outward_design.py -q -rs -o addopts=''
# 修复后：97 passed, 0 failed, 0 skipped（20 + 28 + 49），exit 0
.venv/bin/python -m ruff check primer3 tests
# All checks passed! exit 0
```

- 修复前（在隔离副本中只回退这 4 处实现）：同一命令 **12 failed / 85 passed，exit 1**；
  失败分布：gene CDS 1、圆环删除 5（3 单元 + 服务 + HTTP）、短骨架产物区间 4（2 单元参数 + 2 HTTP 参数）、缺 `seqids` 2（服务 + HTTP）；对照组 `end==L`、`start=0,end=L` 歧义、60/65 bp、显式区间、单记录、显式 `seqid` 在修复前后均通过。
- 新增 HTTP 回归：短骨架 422（linearize 50 bp / delete 保留 50 bp，断言消息含 `50 bp`、`60`、`product_size_range` 且未调用引擎）；缺 `seqids` 多记录 422（消息含 `seqid`）；越界删除 422（消息含模板长度/规范范围，未进入引擎）。

## 回滚单元

每个缺陷的「产品修复 + 对应测试」为独立回滚单元：
`gene_cds.py` + `test_gene_cds.py`；`circular.py` + `test_circular_mapping.py`；`outward_design_service.py` 的 `_design_pairs` 片段 + 短骨架测试；`_resolve_sequence` 片段 + 缺 `seqids` 测试。互不依赖，也都不回滚既有 P4/CDS 工作。

## 仍开放 / 未验证

- `transformation.deleted_end` 仍回显请求里的字面 end；`end == L` 时返回 `L`（半开边界，不是 0..L-1）。契约未改。
- 元数据「有 `seqids` 但过期/不完整」（例如双记录文件只列 1 条）仍不会触发探测，可能静默取第 1 条；这是数据一致性问题的残留边界。
- 探测第二条记录需要 drain 其 chunks，超大第二条记录会产生读取耗时（有逐块取消检查）。
- 短骨架 60/65 bp 的真实引擎行为做过手工 sanity（60→`60-60` 3 对；65→`60-65` 3 对），提交的回归使用确定性 stub。
- 新 50 bp 校验的**异步任务链路**未单独覆盖（同步 422 已覆盖）；全量测试结果见主验证记录。
