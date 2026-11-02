# 2026-10-18 基因组列表 summary 视图（模板选择器轻量投影）

> 状态：已实施并通过门禁；`GET /api/v1/genomes` 默认行为不变，仅新增可选 `view=summary`；
> 前端 `useGenomes()`（无参、模板选择器使用）改为请求 summary；分页/全量调用保持不变。
> 环境：AMD EPYC 7763 / Linux 7.0.0-38 / Python 3.14.8；10,000 个合成 genome；fresh process，warm page cache。

## 问题

设计页等 6 个页面通过 `useGenomes()` 拉取**全量** `/api/v1/genomes`：10,000 行时 5.58 MB / 冷 3.9–4.2 s，
但选择器实际只消费 genome_id/name/indexed/sequence_count/seqids 等身份字段，且全量路径要对每行做
manifest 刷新（annotation 分区、specificity 目录）——这些派生字段选择器并不展示。

## 变更

- 后端 `GET /api/v1/genomes?view=summary`：复用同一个 TTL/懒加载记录索引，**不做逐行 manifest 刷新**，
  只投影选择器字段（id/name/indexed/sequence_count/seqids/has_gff/has_bed/has_fai/has_repeat/fai_filename/
  resource_id/is_demo_resource/status + 同名冲突计数）；支持同样的 `limit/offset/q/source` 与 `total`。
- 全量/分页 `GET /api/v1/genomes`（无 `view`）行为、字段、刷新语义完全不变。
- 前端 `useGenomes()`（无参数）改为请求 summary；带 `{limit,offset,q,source}` 的分页模式仍走全量页（库页需要完整行）；
  模板选择器需要的 `seqids` 等字段保留在 summary 中，`selectedGenome` 详情仍由 `useGenome(id)` 获取。

## 结果（10,000 行合成库，fresh process，HTTP）

| 端点 | 冷首调 | 热（TTL 内） | payload |
|---|---:|---:|---:|
| 全量 `GET /api/v1/genomes` | 3,884.4 ms | 563.8 ms | 5,575,219 B |
| `GET /api/v1/genomes?view=summary` | **747.6 ms（5.2×）** | **146.2 ms** | **2,480,963 B（−55.5%）** |

真实库（B73/烟草/大豆三行，只读）summary 返回的 `seqids` 长度分别为 20 / 4,748 / 685，与元数据一致。

## 测试

- 后端：summary 视图字段与全量行在 selector 字段上逐值一致；支持 `q`/`source`/分页；未知 `view` 返回 422；
  summary 不做 manifest 刷新（分区 manifest 存在但元数据未记录时 `has_gff` 仍为持久化值，而全量页会刷新为 True）。
  `tests/test_genome_list_pagination.py` **27 passed**。
- 前端：默认 `useGenomes()` 请求 `/api/v1/genomes?view=summary`（hooks 测试已更新）；全量前端 **609 passed**、
  lint/build/资源同步/预算通过（gzip 增量 +10,342 B，上限 15,360 B）。

## 复现

```bash
.venv/bin/python docs/optimization/evidence/2026-10-18-genome-list-summary/bench.py   # 建 10k 合成库并测全量 vs summary
.venv/bin/python -m pytest tests/test_genome_list_pagination.py -q -o addopts=''
```

原始结果：[result.json](result.json)；脚本：[bench.py](bench.py)。

## 未验证 / 限制

- summary 的 `has_gff`/`has_bed`/`has_fai` 等来自持久化元数据，**不**做 manifest 对账；选择器只用它判断「有没有」，
  展示派生状态（特征计数、specificity）的界面仍走全量/详情路径。
- payload 仍包含 `seqids`（真实大基因组单行可达数十 KB），因此真实库的收益小于合成 10k 库；未在真实 10k 行库测量。
- 前端 6 个页面的选择器已切到 summary，但真实浏览器中「选中模板→染色体下拉」的功能复核因 CDP 超时未完成
  （API 层 `seqids` 已用真实库 curl 验证）；下轮重试。
- warm page cache、单机；未做统计分布；未测 summary 并发/慢盘。
